import copy
import tempfile
import unittest
from pathlib import Path

import cv2
import numpy as np

from app.analysis_tasks.repository import AnalysisTaskRepository, utc_now
from app.analysis_tasks.schemas import (
    AnalysisResultManifest,
    CreateAnalysisTaskRequest,
    ResultStatus,
    TaskProvenance,
    TaskStage,
    TaskStatus,
    SubmitSubjectRoiRequest,
)
from app.analysis_tasks.service import AnalysisTaskService
from app.gaussian.schemas import GaussianDataMode
from app.practice.scoring import METRIC_WEIGHTS, SUPPORTED_REAL_ISSUE_TYPES, score_real_cpu_practice


REFERENCE_ID = "analysis_0123456789abcdef01234567"
REFERENCE_VIDEO_ID = "video_0123456789ab"
PRACTICE_VIDEO_ID = "video_abcdefabcdef"


def real_outputs(analysis_id: str, video_id: str, *, center_offset: float = 0.0, jitter: float = 0.001) -> dict:
    count = 9
    timestamps = [index * 0.5 for index in range(count)]
    centers = [[0.5 + center_offset, 0.5] for _ in timestamps]
    areas = [0.1 for _ in timestamps]
    subject_path = [{"t": t, "x": center[0], "y": 1 - center[1], "z": 0.0} for t, center in zip(timestamps, centers)]
    camera_path = [{"t": t, "x": 0.0, "y": 0.0, "z": 0.0} for t in timestamps]
    roi_track = [{
        "frame_index": index,
        "timestamp": timestamp,
        "bbox": {"x": center[0] - 0.1, "y": 0.3, "width": 0.2, "height": 0.4},
        "tracking_status": "tracked",
    } for index, (timestamp, center) in enumerate(zip(timestamps, centers))]
    pairs = [{
        "valid": True,
        "from_frame": index,
        "to_frame": index + 1,
        "horizontal_translation": jitter if index % 2 else -jitter,
        "vertical_translation": 0.0,
        "smoothed_horizontal_translation": 0.0,
        "smoothed_vertical_translation": 0.0,
        "smoothed_scale_change": 0.0,
        "residual_jitter": jitter,
    } for index in range(count - 1)]
    motion_analysis = {
        "status": "ready",
        "reason_code": None,
        "motion_type": "static_camera",
        "confidence": 0.9,
        "residual_jitter": jitter,
        "motion_signals": {
            "subject_features": {
                "centers": centers,
                "areas": areas,
                "smoothed_speed": [0.0 for _ in timestamps],
                "smoothed_acceleration": [0.0 for _ in timestamps],
            },
            "background_motion_pairs": pairs,
        },
    }
    return {
        "video_preprocessing": {"video_id": video_id},
        "selected_roi": {"analysis_id": analysis_id, "video_id": video_id},
        "roi_track": roi_track,
        "tracking_summary": {
            "status": "tracking_completed",
            "tracking_coverage": 1.0,
            "total_frame_count": count,
            "tracked_frame_count": count,
            "lost_frame_count": 0,
        },
        "motion_analysis": motion_analysis,
        "subject_path": subject_path,
        "camera_path": camera_path,
        "motion_analysis_provenance": {
            "source": "user_video",
            "analysis_method": "cpu_opencv_rule_based_motion_analysis",
            "is_mock": False,
            "is_vggt": False,
            "is_3dgs": False,
        },
    }


def manifest(analysis_id: str, video_id: str, outputs: dict | None = None) -> AnalysisResultManifest:
    return AnalysisResultManifest(
        analysis_id=analysis_id,
        result_status=ResultStatus.READY,
        data_mode=GaussianDataMode.USER_VIDEO_REAL,
        requested_outputs=["motion_analysis"],
        outputs=outputs or real_outputs(analysis_id, video_id),
        provenance=TaskProvenance(
            source="cpu_opencv_rule_based_motion_analysis",
            data_mode=GaussianDataMode.USER_VIDEO_REAL,
            is_real_inference=False,
            is_real_training=False,
            is_user_video=True,
            is_current_upload_result=True,
        ),
        generated_at=utc_now(),
    )


class FakePracticePreprocessor:
    def __init__(self, processed_root: Path) -> None:
        self.processed_root = processed_root

    def execute(self, task, report_progress):
        report_progress(TaskStage.VALIDATING_VIDEO, 15)
        report_progress(TaskStage.PROBING_VIDEO, 25)
        report_progress(TaskStage.CLIPPING_VIDEO, 35)
        report_progress(TaskStage.EXTRACTING_FRAMES, 45)
        frame_root = self.processed_root / "tasks" / task.analysis_id / "preprocessing" / "frames"
        frame_root.mkdir(parents=True, exist_ok=True)
        random = np.random.default_rng(17)
        background = random.integers(20, 220, size=(180, 320, 3), dtype=np.uint8)
        urls = []
        for index in range(9):
            frame = background.copy()
            cv2.rectangle(frame, (125, 45), (195, 145), (240, 240, 240), -1)
            cv2.line(frame, (125, 45), (195, 145), (0, 0, 0), 3)
            path = frame_root / f"frame_{index + 1:04d}.jpg"
            assert cv2.imwrite(str(path), frame)
            urls.append(f"/processed/tasks/{task.analysis_id}/preprocessing/frames/{path.name}")
        return AnalysisResultManifest(
            analysis_id=task.analysis_id,
            result_status=ResultStatus.PARTIAL,
            data_mode=GaussianDataMode.USER_VIDEO_REAL,
            requested_outputs=task.requested_outputs,
            outputs={"video_preprocessing": {
                "video_id": task.video_id,
                "source_video": {"url": f"/uploads/{task.video_id}.mp4"},
                "selected_clip": {"start_time": 0.0, "end_time": 4.0, "duration": 4.0, "url": f"/processed/tasks/{task.analysis_id}/preprocessing/clip.mp4"},
                "video_metadata": {"duration": 4.0, "width": 320, "height": 180, "fps": 10.0},
                "extracted_frames": urls,
                "first_frame": urls[0],
                "frame_count": len(urls),
                "frame_interval": 0.5,
                "processing_status": "awaiting_roi",
                "provenance": {"source": "ffmpeg_user_video_preprocessing", "roi_tracking_performed": False, "opencv_motion_analysis_performed": False},
                "warnings": [],
                "errors": [],
            }},
            provenance=TaskProvenance(
                source="ffmpeg_user_video_preprocessing",
                data_mode=GaussianDataMode.USER_VIDEO_REAL,
                is_real_inference=False,
                is_real_training=False,
                is_user_video=True,
                is_current_upload_result=True,
            ),
            generated_at=utc_now(),
        )


class RealPracticeScoringTests(unittest.TestCase):
    def test_real_signal_comparison_is_deterministic_and_uses_fixed_weights(self) -> None:
        reference = manifest(REFERENCE_ID, REFERENCE_VIDEO_ID)
        practice = manifest("analysis_abcdefabcdefabcdefabcdef", PRACTICE_VIDEO_ID)
        first = score_real_cpu_practice(REFERENCE_ID, PRACTICE_VIDEO_ID, reference, practice)
        second = score_real_cpu_practice(REFERENCE_ID, PRACTICE_VIDEO_ID, reference, copy.deepcopy(practice))
        self.assertEqual(first, second)
        self.assertEqual(first["status"], "ready")
        self.assertEqual(first["metric_weights"], METRIC_WEIGHTS)
        for name in METRIC_WEIGHTS:
            self.assertGreaterEqual(first[name], 0.0)
            self.assertLessEqual(first[name], 100.0)
        expected = round(sum(first[name] * weight for name, weight in METRIC_WEIGHTS.items()), 1)
        self.assertEqual(first["overall_score"], expected)
        self.assertEqual(set(first["scoring_evidence"]), set(METRIC_WEIGHTS))
        self.assertEqual(SUPPORTED_REAL_ISSUE_TYPES, {
            "excessive_jitter", "subject_off_target", "scale_change_mismatch",
            "wrong_movement_direction", "rhythm_too_fast", "rhythm_too_slow",
            "abrupt_acceleration", "tracking_signal_degraded",
        })
        self.assertFalse(first["provenance"]["is_mock"])
        self.assertFalse(first["provenance"]["uses_external_model"])
        self.assertEqual(first["provenance"]["reference_source"], "user_video")

    def test_real_issues_come_from_aligned_signal_times(self) -> None:
        reference = manifest(REFERENCE_ID, REFERENCE_VIDEO_ID)
        outputs = real_outputs("analysis_abcdefabcdefabcdefabcdef", PRACTICE_VIDEO_ID, center_offset=0.3, jitter=0.03)
        practice = manifest("analysis_abcdefabcdefabcdefabcdef", PRACTICE_VIDEO_ID, outputs)
        result = score_real_cpu_practice(REFERENCE_ID, PRACTICE_VIDEO_ID, reference, practice)
        self.assertEqual(result["status"], "ready")
        issue_types = {issue["issue_type"] for issue in result["issue_segments"]}
        self.assertIn("excessive_jitter", issue_types)
        self.assertIn("subject_off_target", issue_types)
        for issue in result["issue_segments"]:
            self.assertGreaterEqual(issue["start_time"], 0.0)
            self.assertGreaterEqual(issue["end_time"], issue["start_time"])
            self.assertLessEqual(issue["end_time"], 4.0)
            self.assertTrue(issue["evidence"])

    def test_missing_or_unverified_real_signals_return_no_scores(self) -> None:
        practice = manifest("analysis_abcdefabcdefabcdefabcdef", PRACTICE_VIDEO_ID)
        unavailable = score_real_cpu_practice(REFERENCE_ID, PRACTICE_VIDEO_ID, None, practice)
        self.assertEqual(unavailable["status"], "score_unavailable")
        self.assertIsNone(unavailable["overall_score"])
        self.assertIsNone(unavailable["stability_score"])
        self.assertIn("reference_analysis_result", unavailable["missing_signals"])

        low_coverage = practice.model_copy(deep=True)
        low_coverage.outputs["tracking_summary"]["tracking_coverage"] = 0.2
        unavailable = score_real_cpu_practice(REFERENCE_ID, PRACTICE_VIDEO_ID, manifest(REFERENCE_ID, REFERENCE_VIDEO_ID), low_coverage)
        self.assertEqual(unavailable["status"], "score_unavailable")
        self.assertIn("practice_tracking_coverage", unavailable["missing_signals"])

        invalid_time = practice.model_copy(deep=True)
        invalid_time.outputs["subject_path"][2]["t"] = invalid_time.outputs["subject_path"][1]["t"]
        unavailable = score_real_cpu_practice(REFERENCE_ID, PRACTICE_VIDEO_ID, manifest(REFERENCE_ID, REFERENCE_VIDEO_ID), invalid_time)
        self.assertIn("practice_subject_path", unavailable["missing_signals"])

        unverified = practice.model_copy(deep=True)
        unverified.outputs["motion_analysis_provenance"]["source"] = "built_in_mock_analysis"
        unavailable = score_real_cpu_practice(REFERENCE_ID, PRACTICE_VIDEO_ID, manifest(REFERENCE_ID, REFERENCE_VIDEO_ID), unverified)
        self.assertIn("practice_verified_user_video_provenance", unavailable["missing_signals"])

        failed_motion = practice.model_copy(deep=True)
        failed_motion.outputs["motion_analysis"]["status"] = "analysis_unavailable"
        unavailable = score_real_cpu_practice(REFERENCE_ID, PRACTICE_VIDEO_ID, manifest(REFERENCE_ID, REFERENCE_VIDEO_ID), failed_motion)
        self.assertIn("practice_motion_analysis", unavailable["missing_signals"])

    def test_practice_task_reuses_preprocessing_roi_tracking_and_motion_pipeline(self) -> None:
        with tempfile.TemporaryDirectory(prefix="real_practice_pipeline_") as temporary:
            processed = Path(temporary) / "processed"
            repository = AnalysisTaskRepository(processed)
            service = AnalysisTaskService(repository, executors={
                GaussianDataMode.USER_VIDEO_REAL: FakePracticePreprocessor(processed),
            })
            reference_task = service.create(CreateAnalysisTaskRequest(
                video_id=REFERENCE_VIDEO_ID,
                start_time=0,
                end_time=4,
                data_mode=GaussianDataMode.USER_VIDEO_REAL,
                requested_outputs=["motion_analysis"],
            ))
            reference_url = repository.save_result(manifest(reference_task.analysis_id, REFERENCE_VIDEO_ID))
            repository.transition(
                reference_task.analysis_id,
                status=TaskStatus.RUNNING,
                stage=TaskStage.QUEUED,
                progress=10,
            )
            repository.transition(
                reference_task.analysis_id,
                status=TaskStatus.SUCCEEDED,
                stage=TaskStage.COMPLETED,
                progress=100,
                result_status=ResultStatus.READY,
                result_manifest=reference_url,
            )
            practice_task = service.create(CreateAnalysisTaskRequest(
                task_type="practice_scoring",
                reference_analysis_id=reference_task.analysis_id,
                practice_video_id=PRACTICE_VIDEO_ID,
                start_time=0,
                end_time=4,
                data_mode=GaussianDataMode.USER_VIDEO_REAL,
                requested_outputs=["practice_scoring"],
            ))
            awaiting = service.execute(practice_task.analysis_id)
            self.assertEqual(awaiting.status, TaskStatus.AWAITING_INPUT)
            self.assertEqual(awaiting.stage, TaskStage.AWAITING_ROI)
            self.assertIsNone(awaiting.roi)
            claimed = service.submit_roi(practice_task.analysis_id, SubmitSubjectRoiRequest(
                video_id=PRACTICE_VIDEO_ID,
                frame_index=0,
                coordinate_space="normalized_top_left",
                x=125 / 320,
                y=45 / 180,
                width=70 / 320,
                height=100 / 180,
            ))
            self.assertEqual(claimed.stage, TaskStage.VALIDATING_ROI)
            completed = service.track_subject(practice_task.analysis_id)
            self.assertEqual(completed.status, TaskStatus.SUCCEEDED)
            result = service.get_result(practice_task.analysis_id)
            self.assertEqual(result.outputs["reference_analysis_id"], reference_task.analysis_id)
            self.assertEqual(result.outputs["practice_video_id"], PRACTICE_VIDEO_ID)
            self.assertEqual(result.outputs["tracking_summary"]["status"], "tracking_completed")
            self.assertEqual(result.outputs["motion_analysis"]["status"], "ready")
            self.assertEqual(result.outputs["practice_scoring"]["status"], "ready")
            self.assertEqual(result.provenance.source, "cpu_opencv_rule_based_practice_scoring")


if __name__ == "__main__":
    unittest.main()
