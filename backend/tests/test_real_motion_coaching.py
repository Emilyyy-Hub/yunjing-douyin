import copy
import json
import tempfile
import unittest
from pathlib import Path

from app.analysis_tasks.executors import PracticeScoringExecutor, TaskExecutionFailure
from app.analysis_tasks.repository import AnalysisTaskRepository, utc_now
from app.analysis_tasks.schemas import AnalysisResultManifest, CreateAnalysisTaskRequest, ResultStatus, TaskProvenance
from app.analysis_tasks.service import AnalysisTaskService
from app.gaussian.schemas import GaussianDataMode
from app.practice.coaching import MIN_REAL_COACHING_CONFIDENCE, build_real_cpu_motion_coaching


ANALYSIS_ID = "analysis_0123456789abcdef01234567"
VIDEO_ID = "video_0123456789ab"


def real_outputs(motion_type: str) -> dict:
    scale = {"push_in": 0.2, "pull_out": -0.2}.get(motion_type, 0.0)
    background_scale = {"push_in": 0.08, "pull_out": -0.08}.get(motion_type, 0.0)
    background_x = 0.1 if motion_type == "lateral_follow" else 0.001
    movement = {
        "push_in": "toward_subject",
        "pull_out": "away_from_subject",
        "lateral_follow": "right",
        "static_camera": "stable",
    }[motion_type]
    subject_path = [
        {"t": 0.0, "x": 0.50, "y": 0.50, "z": 0.0},
        {"t": 4.0, "x": 0.52, "y": 0.49, "z": scale},
    ]
    camera_path = [
        {"t": 0.0, "x": 0.0, "y": 0.0, "z": 0.0},
        {"t": 4.0, "x": -background_x, "y": 0.002, "z": -background_scale},
    ]
    motion_analysis = {
        "status": "ready",
        "reason_code": None,
        "motion_type": motion_type,
        "confidence": 0.82,
        "confidence_semantics": "rule_signal_consistency_not_ml_probability",
        "classification_margin": 0.31,
        "rule_scores": {motion_type: 0.86, "static_camera": 0.25},
        "subject_scale_change": scale,
        "background_scale_change": background_scale,
        "background_translation": {"x": background_x, "y": -0.002},
        "background_rotation_radians": 0.001,
        "residual_jitter": 0.002,
        "subject_center_stability": 0.02,
        "composition_target": {"center_x": 0.51, "center_y": 0.50, "coordinate_space": "normalized_image_top_left"},
        "movement_direction": movement,
        "speed_and_rhythm": {
            "mean_subject_speed": 0.04,
            "peak_subject_speed": 0.07,
            "mean_absolute_acceleration": 0.03,
        },
        "motion_signals": {
            "subject_features": {
                "centers": [[0.50, 0.50], [0.52, 0.51]],
                "areas": [0.10, 0.10 * pow(2.718281828, scale)],
                "smoothed_speed": [0.03, 0.05],
                "smoothed_acceleration": [0.02, 0.04],
            },
            "background_motion_pairs": [{
                "valid": True,
                "smoothed_horizontal_translation": background_x,
                "smoothed_vertical_translation": -0.002,
                "smoothed_scale_change": background_scale,
                "residual_jitter": 0.002,
            }],
            "valid_background_pair_ratio": 1.0,
        },
    }
    return {
        "motion_analysis": motion_analysis,
        "subject_path": subject_path,
        "camera_path": camera_path,
        "roi_track": [
            {"frame_index": 0, "timestamp": 0.0, "bbox": {"x": 0.4, "y": 0.3, "width": 0.2, "height": 0.4}, "tracking_status": "tracked"},
            {"frame_index": 1, "timestamp": 4.0, "bbox": {"x": 0.42, "y": 0.31, "width": 0.2, "height": 0.4}, "tracking_status": "tracked"},
        ],
        "tracking_summary": {"status": "tracking_completed", "tracking_coverage": 1.0},
        "tracking_provenance": {"source": "user_video", "roi_source": "user_selected", "is_mock": False},
        "selected_roi": {"analysis_id": ANALYSIS_ID, "video_id": VIDEO_ID},
        "video_preprocessing": {"video_id": VIDEO_ID},
        "motion_analysis_provenance": {
            "source": "user_video",
            "analysis_method": "cpu_opencv_rule_based_motion_analysis",
            "roi_method": "cpu_opencv_tracker",
            "is_mock": False,
            "is_vggt": False,
            "is_3dgs": False,
            "camera_path_is_estimated_2d": True,
        },
    }


class RealMotionCoachingTests(unittest.TestCase):
    def test_four_motion_types_generate_signal_parameterized_coaching(self) -> None:
        for motion_type in ("push_in", "pull_out", "lateral_follow", "static_camera"):
            with self.subTest(motion_type=motion_type):
                outputs = real_outputs(motion_type)
                coaching = build_real_cpu_motion_coaching(ANALYSIS_ID, VIDEO_ID, "user_video_real", outputs, ["二维分析限制。"])
                self.assertEqual(coaching["status"], "ready", coaching)
                self.assertEqual(coaching["motion_type"], motion_type)
                self.assertEqual(coaching["subject_route"], outputs["subject_path"])
                self.assertEqual(coaching["camera_route"], outputs["camera_path"])
                self.assertEqual(coaching["evidence"]["subject_scale"]["log_area_change"], outputs["motion_analysis"]["subject_scale_change"])
                self.assertEqual(coaching["evidence"]["background_motion"]["horizontal_translation"], outputs["motion_analysis"]["background_translation"]["x"])
                self.assertEqual(coaching["evidence"]["estimated_camera_route_displacement"]["dx"], outputs["camera_path"][-1]["x"] - outputs["camera_path"][0]["x"])
                self.assertEqual(coaching["evidence"]["residual_jitter"], outputs["motion_analysis"]["residual_jitter"])
                self.assertEqual(coaching["evidence"]["classification"]["rule_confidence"], outputs["motion_analysis"]["confidence"])
                self.assertTrue(all("4.0 秒" in step for step in coaching["shooting_steps"][:1]))
                self.assertEqual(coaching["provenance"]["analysis_id"], ANALYSIS_ID)
                self.assertEqual(coaching["provenance"]["video_id"], VIDEO_ID)
                self.assertEqual(coaching["provenance"]["coaching_method"], "deterministic_rule_based_coaching")
                self.assertFalse(coaching["provenance"]["is_mock"])
                self.assertFalse(coaching["provenance"]["uses_external_model"])
                self.assertNotIn("Mock 参考", json.dumps(coaching, ensure_ascii=False))

    def test_same_real_input_is_deterministic(self) -> None:
        outputs = real_outputs("push_in")
        first = build_real_cpu_motion_coaching(ANALYSIS_ID, VIDEO_ID, "user_video_real", outputs, [])
        second = build_real_cpu_motion_coaching(ANALYSIS_ID, VIDEO_ID, "user_video_real", copy.deepcopy(outputs), [])
        self.assertEqual(first, second)
        self.assertIn("22.1%", " ".join(first["shooting_steps"]))

    def test_low_confidence_missing_signals_and_unavailable_analysis_never_fall_back_to_mock(self) -> None:
        low = real_outputs("lateral_follow")
        low["motion_analysis"]["confidence"] = MIN_REAL_COACHING_CONFIDENCE - 0.01
        unavailable = build_real_cpu_motion_coaching(ANALYSIS_ID, VIDEO_ID, "user_video_real", low, [])
        self.assertEqual(unavailable["status"], "coaching_unavailable")
        self.assertEqual(unavailable["reason_code"], "low_rule_confidence")
        self.assertIn("minimum_rule_confidence", unavailable["missing_signals"])
        self.assertEqual(unavailable["shooting_steps"], [])
        self.assertFalse(unavailable["provenance"]["is_mock"])

        missing = real_outputs("static_camera")
        del missing["motion_analysis"]["motion_signals"]
        unavailable = build_real_cpu_motion_coaching(ANALYSIS_ID, VIDEO_ID, "user_video_real", missing, [])
        self.assertEqual(unavailable["reason_code"], "required_motion_signals_missing")
        self.assertIn("motion_signals", unavailable["missing_signals"])

        invalid_source = real_outputs("push_in")
        invalid_source["motion_analysis_provenance"]["source"] = "built_in_mock_analysis"
        unavailable = build_real_cpu_motion_coaching(ANALYSIS_ID, VIDEO_ID, "user_video_real", invalid_source, [])
        self.assertEqual(unavailable["status"], "coaching_unavailable")
        self.assertIn("verified_user_video_provenance", unavailable["missing_signals"])
        self.assertFalse(unavailable["provenance"]["is_mock"])

    def test_real_coaching_does_not_implicitly_enable_practice_scoring(self) -> None:
        with tempfile.TemporaryDirectory(prefix="real_coaching_scoring_gate_") as temporary:
            service = AnalysisTaskService(AnalysisTaskRepository(Path(temporary) / "processed"))
            task = service.create(CreateAnalysisTaskRequest(
                task_type="practice_scoring",
                reference_analysis_id=ANALYSIS_ID,
                practice_video_id=VIDEO_ID,
                start_time=0,
                end_time=4,
                roi={"x": 0.1, "y": 0.2, "width": 0.3, "height": 0.5},
                data_mode=GaussianDataMode.USER_VIDEO_REAL,
                requested_outputs=["practice_scoring"],
            ))
            reference = AnalysisResultManifest(
                analysis_id=ANALYSIS_ID,
                result_status=ResultStatus.READY,
                data_mode=GaussianDataMode.USER_VIDEO_REAL,
                requested_outputs=["coaching"],
                outputs={"coaching": {"status": "ready"}},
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
            executor = PracticeScoringExecutor(lambda _: reference)
            with self.assertRaises(TaskExecutionFailure) as raised:
                executor.execute(task, lambda _stage, _progress: None)
            self.assertEqual(raised.exception.error.details["reason"], "real_cpu_practice_scoring_not_enabled")


if __name__ == "__main__":
    unittest.main()
