import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from pydantic import ValidationError

from app.analysis_tasks.repository import AnalysisTaskRepository
from app.analysis_tasks.schemas import CreateAnalysisTaskRequest, TaskType
from app.analysis_tasks.service import AnalysisTaskService
from app.gaussian.schemas import GaussianDataMode
from app.practice.scoring import METRIC_WEIGHTS, score_practice
from app.practice.tracking import PracticeTrackResult
from app.practice.tracking import track_practice_roi
from app.services import frame_extractor


VIDEO_ID = "video_0123456789ab"
PRACTICE_VIDEO_ID = "video_abcdefabcdef"


def ready_track() -> PracticeTrackResult:
    samples = []
    for index in range(21):
        samples.append({
            "t": index * 0.2,
            "x": 0.1 + index * 0.01,
            "y": 0.2,
            "width": 0.3,
            "height": 0.5,
            "background_dx": 0.01,
            "background_dy": 0.0,
        })
    return PracticeTrackResult(
        status="ready",
        samples=samples,
        tracking_coverage=1.0,
        background_motion_coverage=1.0,
    )


def coaching() -> dict:
    return {
        "motion_type": "横移跟拍",
        "subject_route": [{"t": 0, "x": 0, "y": 0, "z": 0}, {"t": 4, "x": 4, "y": 0, "z": 0}],
        "camera_route": [{"t": 0, "x": 0, "y": 1, "z": 3}, {"t": 4, "x": 4, "y": 1, "z": 3}],
        "composition_target": {"center_x": 0.35, "center_y": 0.45, "tolerance_x": 0.12, "tolerance_y": 0.12},
        "subject_scale_change": "stable",
    }


class PracticeScoringTests(unittest.TestCase):
    def test_mock_coaching_matches_motion_roi_and_routes_and_stays_marked_mock(self) -> None:
        with tempfile.TemporaryDirectory(prefix="coaching_test_") as temporary:
            service = AnalysisTaskService(AnalysisTaskRepository(Path(temporary) / "processed"))
            task = service.create(CreateAnalysisTaskRequest(
                video_id=VIDEO_ID,
                start_time=0,
                end_time=4,
                roi={"x": 0.1, "y": 0.2, "width": 0.3, "height": 0.5},
                data_mode=GaussianDataMode.MOCK,
                requested_outputs=["analysis_result", "coaching"],
            ))
            service.execute(task.analysis_id)
            result = service.get_result(task.analysis_id)
            motion = result.outputs["analysis_result"]
            teaching = result.outputs["coaching"]
            self.assertEqual(teaching["status"], "ready")
            self.assertEqual(teaching["motion_type"], motion["shot_type"])
            self.assertEqual(teaching["subject_route"], motion["subject_path"])
            self.assertEqual(teaching["camera_route"], motion["camera_path"])
            self.assertAlmostEqual(teaching["composition_target"]["center_x"], 0.25)
            self.assertAlmostEqual(teaching["composition_target"]["center_y"], 0.45)
            self.assertTrue(teaching["provenance"]["is_mock"])
            self.assertEqual(teaching["provenance"]["source"], "built_in_mock_analysis")
            self.assertEqual(teaching["provenance"]["coaching_method"], "deterministic_rule_based_coaching")
            self.assertTrue(all(step for step in teaching["shooting_steps"]))

    def test_cpu_opencv_tracker_uses_practice_frames_and_produces_timed_roi_track(self) -> None:
        import cv2
        import numpy as np

        with tempfile.TemporaryDirectory(prefix="practice_tracker_test_") as temporary:
            frame_paths = []
            random = np.random.default_rng(7)
            background = random.integers(0, 120, size=(180, 320, 3), dtype=np.uint8)
            for index in range(21):
                frame = background.copy()
                x = 40 + index * 2
                cv2.rectangle(frame, (x, 45), (x + 70, 145), (240, 240, 240), -1)
                cv2.line(frame, (x, 45), (x + 70, 145), (0, 0, 0), 3)
                cv2.circle(frame, (x + 35, 80), 12, (20, 80, 220), -1)
                path = Path(temporary) / f"frame_{index + 1:04d}.jpg"
                self.assertTrue(cv2.imwrite(str(path), frame))
                frame_paths.append(path)
            result = track_practice_roi(
                frame_paths,
                CreateAnalysisTaskRequest.model_validate({
                    "video_id": VIDEO_ID,
                    "roi": {"x": 40 / 320, "y": 45 / 180, "width": 70 / 320, "height": 100 / 180},
                }).roi,
                0,
            )
            self.assertEqual(result.status, "ready")
            self.assertGreaterEqual(result.tracking_coverage, 0.65)
            self.assertGreaterEqual(result.background_motion_coverage, 0.5)
            self.assertGreater(result.samples[-1]["x"], result.samples[0]["x"])
            self.assertGreater(result.samples[-1]["t"], result.samples[0]["t"])

    def test_scores_are_bounded_and_overall_uses_fixed_weights(self) -> None:
        result = score_practice("analysis_0123456789abcdef01234567", PRACTICE_VIDEO_ID, coaching(), ready_track())
        self.assertEqual(result["status"], "ready")
        self.assertEqual(result["metric_weights"], METRIC_WEIGHTS)
        metric_names = list(METRIC_WEIGHTS)
        for name in metric_names:
            self.assertGreaterEqual(result[name], 0)
            self.assertLessEqual(result[name], 100)
        expected = round(sum(result[name] * METRIC_WEIGHTS[name] for name in metric_names), 1)
        self.assertEqual(result["overall_score"], expected)
        self.assertTrue(result["provenance"]["uses_practice_video_signals"])
        self.assertFalse(result["provenance"]["is_3d_camera_reconstruction"])
        for issue in result["issue_segments"]:
            self.assertGreaterEqual(issue["start_time"], 0)
            self.assertGreaterEqual(issue["end_time"], issue["start_time"])
            self.assertLessEqual(issue["end_time"], ready_track().samples[-1]["t"])

    def test_missing_required_signal_returns_score_unavailable_without_partial_total(self) -> None:
        track = ready_track()
        track.background_motion_coverage = 0.0
        for sample in track.samples:
            sample.pop("background_dx")
            sample.pop("background_dy")
        result = score_practice("analysis_0123456789abcdef01234567", PRACTICE_VIDEO_ID, coaching(), track)
        self.assertEqual(result["status"], "score_unavailable")
        self.assertIsNone(result["overall_score"])
        self.assertIn("background_motion_trajectory", result["missing_signals"])
        self.assertNotIn("stability_score", result)

    def test_practice_request_allows_roi_after_real_preprocessing(self) -> None:
        valid = {
            "task_type": "practice_scoring",
            "reference_analysis_id": "analysis_0123456789abcdef01234567",
            "practice_video_id": PRACTICE_VIDEO_ID,
            "start_time": 0,
            "end_time": 4,
            "roi": {"x": 0.1, "y": 0.2, "width": 0.3, "height": 0.5},
            "data_mode": "user_video_real",
            "requested_outputs": ["practice_scoring"],
        }
        request = CreateAnalysisTaskRequest.model_validate(valid)
        self.assertEqual(request.task_type, TaskType.PRACTICE_SCORING)
        without_roi = dict(valid)
        without_roi.pop("roi")
        self.assertIsNone(CreateAnalysisTaskRequest.model_validate(without_roi).roi)
        for field in ("reference_analysis_id", "practice_video_id"):
            invalid = dict(valid)
            invalid.pop(field)
            with self.subTest(field=field), self.assertRaises(ValidationError):
                CreateAnalysisTaskRequest.model_validate(invalid)

    def test_task_reuses_existing_repository_and_binds_reference_and_practice_video(self) -> None:
        with tempfile.TemporaryDirectory(prefix="practice_task_test_") as temporary:
            repository = AnalysisTaskRepository(Path(temporary) / "processed")
            service = AnalysisTaskService(repository)
            reference = service.create(CreateAnalysisTaskRequest(
                video_id=VIDEO_ID,
                start_time=0,
                end_time=4,
                roi={"x": 0.1, "y": 0.2, "width": 0.3, "height": 0.5},
                data_mode=GaussianDataMode.MOCK,
                requested_outputs=["analysis_result", "coaching"],
            ))
            service.execute(reference.analysis_id)
            practice = service.create(CreateAnalysisTaskRequest(
                task_type=TaskType.PRACTICE_SCORING,
                reference_analysis_id=reference.analysis_id,
                practice_video_id=PRACTICE_VIDEO_ID,
                start_time=0,
                end_time=4,
                roi={"x": 0.1, "y": 0.2, "width": 0.3, "height": 0.5},
                data_mode=GaussianDataMode.USER_VIDEO_REAL,
                requested_outputs=["practice_scoring"],
            ))
            fake_frames = [Path(f"frame_{index:04d}.jpg") for index in range(21)]
            with patch("app.analysis_tasks.executors.extract_clip_frames", return_value=fake_frames), patch(
                "app.analysis_tasks.executors.track_practice_roi", return_value=ready_track()
            ):
                completed = service.execute(practice.analysis_id)
            result = repository.get_result(completed.analysis_id)
            self.assertEqual(completed.task_type, TaskType.PRACTICE_SCORING)
            self.assertEqual(completed.reference_analysis_id, reference.analysis_id)
            self.assertEqual(completed.practice_video_id, PRACTICE_VIDEO_ID)
            self.assertEqual(result.outputs["reference_analysis_id"], reference.analysis_id)
            self.assertEqual(result.outputs["practice_video_id"], PRACTICE_VIDEO_ID)
            self.assertTrue(result.provenance.is_current_upload_result)
            self.assertFalse(result.provenance.is_real_inference)

    def test_ffmpeg_tracker_and_task_manifest_complete_cpu_scoring_flow(self) -> None:
        import cv2
        import numpy as np

        with tempfile.TemporaryDirectory(prefix="practice_e2e_test_") as temporary:
            root = Path(temporary)
            uploads = root / "uploads"
            processed = root / "processed"
            uploads.mkdir()
            processed.mkdir()
            video_path = uploads / f"{PRACTICE_VIDEO_ID}.mp4"
            writer = cv2.VideoWriter(str(video_path), cv2.VideoWriter_fourcc(*"mp4v"), 10, (320, 180))
            self.assertTrue(writer.isOpened())
            random = np.random.default_rng(11)
            background = random.integers(0, 100, size=(180, 320, 3), dtype=np.uint8)
            for index in range(40):
                frame = background.copy()
                x = 40 + index
                cv2.rectangle(frame, (x, 45), (x + 70, 145), (235, 235, 235), -1)
                cv2.line(frame, (x, 45), (x + 70, 145), (0, 0, 0), 3)
                cv2.circle(frame, (x + 35, 80), 12, (20, 80, 220), -1)
                writer.write(frame)
            writer.release()

            with patch.multiple(frame_extractor, UPLOAD_DIR=uploads, PROCESSED_DIR=processed):
                service = AnalysisTaskService(AnalysisTaskRepository(processed))
                reference = service.create(CreateAnalysisTaskRequest(
                    video_id=VIDEO_ID,
                    start_time=0,
                    end_time=4,
                    roi={"x": 40 / 320, "y": 45 / 180, "width": 70 / 320, "height": 100 / 180},
                    data_mode=GaussianDataMode.MOCK,
                    requested_outputs=["analysis_result", "coaching"],
                ))
                service.execute(reference.analysis_id)
                practice = service.create(CreateAnalysisTaskRequest(
                    task_type=TaskType.PRACTICE_SCORING,
                    reference_analysis_id=reference.analysis_id,
                    practice_video_id=PRACTICE_VIDEO_ID,
                    start_time=0,
                    end_time=4,
                    roi={"x": 40 / 320, "y": 45 / 180, "width": 70 / 320, "height": 100 / 180},
                    data_mode=GaussianDataMode.USER_VIDEO_REAL,
                    requested_outputs=["practice_scoring"],
                ))
                completed = service.execute(practice.analysis_id)
                manifest = service.get_result(completed.analysis_id)
            scoring = manifest.outputs["practice_scoring"]
            self.assertEqual(scoring["status"], "ready")
            self.assertEqual(scoring["practice_video_id"], PRACTICE_VIDEO_ID)
            self.assertTrue(scoring["provenance"]["uses_practice_video_signals"])
            self.assertGreater(scoring["signal_summary"]["sample_count"], 10)
            self.assertIsInstance(scoring["overall_score"], float)


if __name__ == "__main__":
    unittest.main()
