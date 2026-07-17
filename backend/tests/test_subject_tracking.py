import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import cv2
import numpy as np
from fastapi import BackgroundTasks, HTTPException
from pydantic import ValidationError

from app.analysis_tasks.repository import AnalysisTaskRepository
from app.analysis_tasks.schemas import (
    AnalysisTaskStatusResponse,
    CreateAnalysisTaskRequest,
    SubmitSubjectRoiRequest,
    TaskErrorCode,
    TaskStage,
    TaskStatus,
)
from app.analysis_tasks.service import AnalysisTaskService, RoiSubmissionConflictError, RoiSubmissionValidationError
from app.api import analyze as analyze_api
from app.gaussian.schemas import GaussianDataMode
from app.services import frame_extractor
from app.vision.subject_tracking import SubjectTrackingResult, SubjectTrackingRuntimeError, TrackerUnavailableError


VIDEO_ID = "video_123456789abc"


class SubjectTrackingTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp(prefix="yunjing_subject_tracking_"))
        self.uploads = self.root / "uploads"
        self.processed = self.root / "processed"
        self.uploads.mkdir()
        self._write_moving_video(self.uploads / f"{VIDEO_ID}.mp4")
        self.path_patch = patch.multiple(frame_extractor, UPLOAD_DIR=self.uploads, PROCESSED_DIR=self.processed)
        self.path_patch.start()
        self.repository = AnalysisTaskRepository(self.processed)
        self.service = AnalysisTaskService(self.repository)
        self.original_api_service = analyze_api.task_service
        analyze_api.task_service = self.service

    def tearDown(self) -> None:
        analyze_api.task_service = self.original_api_service
        self.path_patch.stop()
        shutil.rmtree(self.root, ignore_errors=True)

    @staticmethod
    def _write_moving_video(path: Path) -> None:
        writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), 10, (320, 180))
        if not writer.isOpened():
            raise RuntimeError("test video writer failed")
        random = np.random.default_rng(23)
        background = random.integers(0, 90, size=(180, 320, 3), dtype=np.uint8)
        for index in range(40):
            frame = background.copy()
            x = 40 + index * 2
            cv2.rectangle(frame, (x, 45), (x + 70, 145), (240, 240, 240), -1)
            cv2.line(frame, (x, 45), (x + 70, 145), (0, 0, 0), 4)
            cv2.circle(frame, (x + 35, 80), 13, (20, 70, 225), -1)
            writer.write(frame)
        writer.release()

    def _prepare(self):
        task = self.service.create(CreateAnalysisTaskRequest(
            video_id=VIDEO_ID,
            start_time=0,
            end_time=4,
            data_mode=GaussianDataMode.USER_VIDEO_REAL,
            requested_outputs=["video_preprocessing", "motion_analysis", "subject_path", "camera_path", "coaching"],
        ))
        awaiting = self.service.execute(task.analysis_id)
        self.assertEqual(awaiting.status, TaskStatus.AWAITING_INPUT)
        return awaiting

    @staticmethod
    def _roi(video_id: str = VIDEO_ID, **overrides) -> SubmitSubjectRoiRequest:
        payload = {
            "video_id": video_id,
            "frame_index": 0,
            "coordinate_space": "normalized_top_left",
            "x": 40 / 320,
            "y": 45 / 180,
            "width": 70 / 320,
            "height": 100 / 180,
        }
        payload.update(overrides)
        return SubmitSubjectRoiRequest.model_validate(payload)

    def test_real_frames_user_roi_and_mil_produce_non_fixed_track(self) -> None:
        awaiting = self._prepare()
        claimed = self.service.submit_roi(awaiting.analysis_id, self._roi())
        self.assertEqual(claimed.stage, TaskStage.VALIDATING_ROI)
        self.assertEqual(claimed.video_id, VIDEO_ID)
        self.assertIsNotNone(claimed.roi)

        with patch.object(self.repository, "transition", wraps=self.repository.transition) as transitions:
            completed = self.service.track_subject(awaiting.analysis_id)
        self.assertEqual(completed.status, TaskStatus.SUCCEEDED, completed.model_dump_json())
        result = self.service.get_result(awaiting.analysis_id)
        self.assertEqual(result.result_status.value, "ready")
        self.assertEqual(result.requested_outputs, ["video_preprocessing", "motion_analysis", "subject_path", "camera_path", "coaching"])
        track = result.outputs["roi_track"]
        summary = result.outputs["tracking_summary"]
        self.assertEqual(summary["tracker_name"], "MIL")
        self.assertEqual(summary["opencv_version"], cv2.__version__)
        self.assertEqual(summary["total_frame_count"], len(track))
        self.assertEqual(summary["tracked_frame_count"] + summary["lost_frame_count"], len(track))
        self.assertAlmostEqual(summary["tracking_coverage"], summary["tracked_frame_count"] / len(track), places=4)
        tracked_x = [sample["bbox"]["x"] for sample in track if sample["tracking_status"] == "tracked"]
        self.assertGreater(len(tracked_x), 1)
        self.assertNotEqual(min(tracked_x), max(tracked_x))
        timestamps = [sample["timestamp"] for sample in track]
        self.assertEqual(timestamps, sorted(timestamps))
        self.assertTrue(all(sample["frame_index"] == index for index, sample in enumerate(track)))
        self.assertEqual(result.outputs["selected_roi"]["analysis_id"], awaiting.analysis_id)
        self.assertEqual(result.outputs["selected_roi"]["video_id"], VIDEO_ID)
        self.assertEqual(result.outputs["selected_roi"]["coordinate_space"], "normalized_top_left")
        self.assertFalse(result.outputs["tracking_provenance"]["is_mock"])
        self.assertEqual(result.outputs["motion_analysis"]["confidence_semantics"], "rule_signal_consistency_not_ml_probability")
        self.assertIn(result.outputs["motion_analysis"]["motion_type"], {"push_in", "pull_out", "lateral_follow", "static_camera"})
        self.assertEqual(result.outputs["processing_status"], "motion_analysis_completed")
        self.assertEqual(result.outputs["motion_analysis_provenance"]["source"], "user_video")
        self.assertTrue(result.outputs["motion_analysis_provenance"]["camera_path_is_estimated_2d"])
        self.assertEqual(len(result.outputs["subject_path"]), len(track))
        self.assertEqual(len(result.outputs["camera_path"]), len(track))
        self.assertEqual(result.outputs["coaching"]["status"], "ready")
        self.assertEqual(result.outputs["coaching"]["subject_route"], result.outputs["subject_path"])
        self.assertEqual(result.outputs["coaching"]["camera_route"], result.outputs["camera_path"])
        self.assertEqual(result.outputs["coaching"]["provenance"]["analysis_id"], awaiting.analysis_id)
        self.assertFalse(result.outputs["coaching"]["provenance"]["is_mock"])
        self.assertNotIn(str(self.root), result.model_dump_json())

        tracking_progress = [call.kwargs["progress"] for call in transitions.call_args_list if call.kwargs["stage"] == TaskStage.TRACKING_SUBJECT]
        expected_progress = [56] + [55 + round(40 * processed / len(track)) for processed in range(1, len(track) + 1)]
        self.assertEqual(tracking_progress, expected_progress)
        motion_progress = [call.kwargs["progress"] for call in transitions.call_args_list if call.kwargs["stage"] == TaskStage.ANALYZING_MOTION]
        expected_motion_progress = [95] + [95 + int(4 * processed / (len(track) - 1)) for processed in range(1, len(track))]
        self.assertEqual(motion_progress, expected_motion_progress)

        restored = AnalysisTaskRepository(self.processed).get(awaiting.analysis_id)
        restored_result = AnalysisTaskRepository(self.processed).get_result(awaiting.analysis_id)
        self.assertEqual(restored.roi.model_dump(), claimed.roi.model_dump(include={"x", "y", "width", "height"}))
        self.assertEqual(restored_result.outputs["tracking_summary"], summary)
        self.assertEqual(restored_result.outputs["motion_analysis"], result.outputs["motion_analysis"])
        self.assertEqual(restored_result.outputs["coaching"], result.outputs["coaching"])

    def test_roi_api_binds_task_and_rejects_duplicate_submission(self) -> None:
        awaiting = self._prepare()
        background = BackgroundTasks()
        response = analyze_api.submit_subject_roi(awaiting.analysis_id, self._roi(), background)
        self.assertIsInstance(response, AnalysisTaskStatusResponse)
        self.assertEqual(response.stage, TaskStage.VALIDATING_ROI)
        self.assertEqual(response.video_id, VIDEO_ID)
        self.assertEqual(len(background.tasks), 1)
        with self.assertRaises(HTTPException) as raised:
            analyze_api.submit_subject_roi(awaiting.analysis_id, self._roi(), BackgroundTasks())
        self.assertEqual(raised.exception.status_code, 409)
        self.assertEqual(raised.exception.detail["code"], "roi_conflict")

    def test_invalid_ids_state_binding_and_roi_are_rejected(self) -> None:
        with self.assertRaises(HTTPException) as raised:
            analyze_api.submit_subject_roi("analysis_ffffffffffffffffffffffff", self._roi(), BackgroundTasks())
        self.assertEqual(raised.exception.status_code, 404)

        awaiting = self._prepare()
        with self.assertRaises(RoiSubmissionValidationError):
            self.service.submit_roi(awaiting.analysis_id, self._roi("video_ffffffffffff"))
        with self.assertRaises(RoiSubmissionValidationError):
            self.service.submit_roi(awaiting.analysis_id, self._roi(width=0.01, height=0.01))
        with self.assertRaises(ValidationError):
            self._roi(x=0.9, width=0.2)
        with self.assertRaises(ValidationError):
            self._roi(frame_index=1)
        with self.assertRaises(ValidationError):
            self._roi(coordinate_space="display_pixels")

        manifest = self.repository.get_result(awaiting.analysis_id)
        preprocessing = manifest.outputs["video_preprocessing"]
        original_first = preprocessing["first_frame"]
        preprocessing["first_frame"] = preprocessing["extracted_frames"][1]
        self.repository.save_result(manifest)
        with self.assertRaises(RoiSubmissionValidationError):
            self.service.submit_roi(awaiting.analysis_id, self._roi())
        preprocessing["first_frame"] = original_first
        self.repository.save_result(manifest)

        self.service.submit_roi(awaiting.analysis_id, self._roi())
        with self.assertRaises(RoiSubmissionConflictError):
            self.service.submit_roi(awaiting.analysis_id, self._roi())

    def test_insufficient_coverage_is_analysis_unavailable_without_mock(self) -> None:
        awaiting = self._prepare()
        self.service.submit_roi(awaiting.analysis_id, self._roi())
        unavailable = SubjectTrackingResult(
            status="analysis_unavailable",
            roi_track=[
                {"frame_index": 0, "timestamp": 0.0, "bbox": self._roi().model_dump(include={"x", "y", "width", "height"}), "tracking_status": "tracked"},
                {"frame_index": 1, "timestamp": 0.5, "bbox": None, "tracking_status": "lost"},
            ],
            tracking_summary={
                "status": "analysis_unavailable", "reason_code": "insufficient_tracking_coverage",
                "total_frame_count": 2, "tracked_frame_count": 1, "lost_frame_count": 1,
                "tracking_coverage": 0.5, "minimum_tracking_coverage": 0.7,
                "longest_lost_run": 1, "tracker_name": "MIL", "opencv_version": cv2.__version__,
            },
            provenance={"source": "user_video", "analysis_method": "cpu_opencv_tracker", "tracker_name": "MIL", "roi_source": "user_selected", "is_mock": False, "is_vggt": False, "is_3dgs": False},
            warnings=["主体跟踪覆盖率低于 0.70，结果不可用于后续运镜分析。"],
        )
        with patch("app.analysis_tasks.service.track_subject_frames", return_value=unavailable):
            completed = self.service.track_subject(awaiting.analysis_id)
        result = self.service.get_result(completed.analysis_id)
        self.assertEqual(result.outputs["processing_status"], "analysis_unavailable")
        self.assertEqual(result.outputs["tracking_summary"]["reason_code"], "insufficient_tracking_coverage")
        self.assertNotIn("analysis_result", result.outputs)
        self.assertEqual(result.outputs["motion_analysis"]["reason_code"], "insufficient_tracking_coverage")
        self.assertEqual(result.outputs["camera_path"], [])
        self.assertEqual(result.outputs["coaching"]["status"], "coaching_unavailable")
        self.assertEqual(result.outputs["coaching"]["shooting_steps"], [])
        self.assertFalse(result.outputs["coaching"]["provenance"]["is_mock"])

    def test_tracking_failure_returns_failed_without_mock_trajectory(self) -> None:
        awaiting = self._prepare()
        self.service.submit_roi(awaiting.analysis_id, self._roi())
        with patch("app.analysis_tasks.service.track_subject_frames", side_effect=SubjectTrackingRuntimeError("真实帧无法读取。")):
            failed = self.service.track_subject(awaiting.analysis_id)
        self.assertEqual(failed.status, TaskStatus.FAILED)
        self.assertEqual(failed.error.code, TaskErrorCode.TRACKING_FAILED)
        self.assertFalse(any("Mock" in warning for warning in failed.warnings))

    def test_missing_cpu_tracker_returns_explicit_unavailable_error(self) -> None:
        awaiting = self._prepare()
        self.service.submit_roi(awaiting.analysis_id, self._roi())
        with patch("app.analysis_tasks.service.track_subject_frames", side_effect=TrackerUnavailableError("当前 OpenCV 不包含可用的 CPU Tracker。")):
            failed = self.service.track_subject(awaiting.analysis_id)
        self.assertEqual(failed.status, TaskStatus.FAILED)
        self.assertEqual(failed.error.code, TaskErrorCode.TRACKER_UNAVAILABLE)


if __name__ == "__main__":
    unittest.main()
