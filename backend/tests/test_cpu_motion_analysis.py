import shutil
import tempfile
import unittest
from pathlib import Path

import cv2
import numpy as np

from app.vision.motion_analysis import (
    BACKGROUND_MIN_FEATURES,
    BACKGROUND_MIN_INLIERS,
    BACKGROUND_MIN_INLIER_RATIO,
    GLOBAL_MOTION_SMOOTHING_WINDOW,
    MAX_INTERPOLATED_GAP_FRAMES,
    MIN_CLASSIFICATION_MARGIN,
    _expanded_mask,
    analyze_cpu_motion,
)


class CpuMotionAnalysisTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp(prefix="yunjing_motion_analysis_"))
        random = np.random.default_rng(712)
        self.background = random.integers(20, 220, size=(180, 320, 3), dtype=np.uint8)
        self.count = 9

    def tearDown(self) -> None:
        shutil.rmtree(self.root, ignore_errors=True)

    def _fixture(self, kind: str) -> tuple[list[Path], list[dict]]:
        paths: list[Path] = []
        track: list[dict] = []
        center = (160, 90)
        for index in range(self.count):
            angle = 0
            if kind == "push_in":
                scale, tx = 1 + index * 0.025, 0
                roi_scale = 1 + index * 0.025
            elif kind == "pull_out":
                scale, tx = 1 - index * 0.018, 0
                roi_scale = 1 - index * 0.018
            elif kind == "lateral_follow":
                scale, tx, roi_scale = 1, index * 5, 1
            elif kind == "ambiguous":
                scale, tx, roi_scale = 1, (12 if index % 2 else -12), 1
            elif kind == "complex_rotation":
                scale, tx, roi_scale, angle = 1, 0, 1, index * 2
            else:
                scale, tx, roi_scale = 1, 0, 1
            matrix = cv2.getRotationMatrix2D(center, angle, scale)
            matrix[0, 2] += tx
            frame = cv2.warpAffine(self.background, matrix, (320, 180), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
            box_width, box_height = 58 * roi_scale, 92 * roi_scale
            x, y = center[0] - box_width / 2, center[1] - box_height / 2
            cv2.rectangle(frame, (round(x), round(y)), (round(x + box_width), round(y + box_height)), (245, 245, 245), -1)
            cv2.line(frame, (round(x), round(y)), (round(x + box_width), round(y + box_height)), (10, 10, 10), 3)
            path = self.root / f"{kind}_{index:02d}.jpg"
            self.assertTrue(cv2.imwrite(str(path), frame))
            paths.append(path)
            track.append({
                "frame_index": index,
                "timestamp": index * 0.5,
                "bbox": {"x": x / 320, "y": y / 180, "width": box_width / 320, "height": box_height / 180},
                "tracking_status": "tracked",
            })
        return paths, track

    @staticmethod
    def _summary(count: int, coverage: float = 1.0) -> dict:
        return {
            "status": "tracking_completed" if coverage >= 0.7 else "analysis_unavailable",
            "tracking_coverage": coverage,
            "total_frame_count": count,
        }

    def test_generated_videos_cover_four_supported_motion_classes(self) -> None:
        for expected in ("push_in", "pull_out", "lateral_follow", "static_camera"):
            with self.subTest(expected=expected):
                paths, track = self._fixture(expected)
                progress: list[tuple[int, int]] = []
                result = analyze_cpu_motion(paths, track, self._summary(len(track)), lambda done, total: progress.append((done, total)))
                self.assertEqual(result.status, "ready", result.motion_analysis)
                self.assertEqual(result.motion_analysis["motion_type"], expected, result.motion_analysis)
                self.assertGreater(result.motion_analysis["confidence"], 0)
                self.assertEqual(result.motion_analysis["confidence_semantics"], "rule_signal_consistency_not_ml_probability")
                self.assertGreaterEqual(result.motion_analysis["classification_margin"], MIN_CLASSIFICATION_MARGIN)
                self.assertEqual(progress[-1], (len(paths) - 1, len(paths) - 1))
                self.assertEqual(len(result.subject_path), len(track))
                self.assertEqual(len(result.camera_path), len(track))
                self.assertFalse(result.provenance["is_mock"])
                self.assertTrue(result.provenance["camera_path_is_estimated_2d"])
                self.assertNotIn(str(self.root), str(result))
                valid_pairs = [item for item in result.motion_analysis["motion_signals"]["background_motion_pairs"] if item["valid"]]
                self.assertTrue(all(item["feature_count"] >= BACKGROUND_MIN_FEATURES for item in valid_pairs))
                self.assertTrue(all(item["inlier_count"] >= BACKGROUND_MIN_INLIERS for item in valid_pairs))
                self.assertTrue(all(item["inlier_ratio"] >= BACKGROUND_MIN_INLIER_RATIO for item in valid_pairs))
                self.assertGreaterEqual(GLOBAL_MOTION_SMOOTHING_WINDOW, 3)

    def test_ambiguous_and_featureless_videos_do_not_force_a_classification(self) -> None:
        paths, track = self._fixture("ambiguous")
        ambiguous = analyze_cpu_motion(paths, track, self._summary(len(track)))
        self.assertEqual(ambiguous.status, "analysis_unavailable", ambiguous.motion_analysis)
        self.assertLess(ambiguous.motion_analysis["confidence"], 0.5)

        blank_paths = []
        for index in range(self.count):
            path = self.root / f"blank_{index}.jpg"
            cv2.imwrite(str(path), np.full((180, 320, 3), 90, dtype=np.uint8))
            blank_paths.append(path)
        featureless = analyze_cpu_motion(blank_paths, track, self._summary(len(track)))
        self.assertEqual(featureless.status, "analysis_unavailable")
        self.assertEqual(featureless.motion_analysis["reason_code"], "insufficient_background_motion_coverage")
        self.assertEqual(featureless.subject_path, [])
        self.assertEqual(featureless.camera_path, [])

        rotation_paths, rotation_track = self._fixture("complex_rotation")
        rotation = analyze_cpu_motion(rotation_paths, rotation_track, self._summary(len(rotation_track)))
        self.assertEqual(rotation.status, "analysis_unavailable")
        self.assertEqual(rotation.motion_analysis["reason_code"], "unsupported_rotation")

    def test_tracking_gate_timestamps_and_gap_policy_are_enforced(self) -> None:
        paths, track = self._fixture("static_camera")
        low_coverage = analyze_cpu_motion(paths, track, self._summary(len(track), 0.6))
        self.assertEqual(low_coverage.motion_analysis["reason_code"], "insufficient_tracking_coverage")

        invalid_time = [dict(item) for item in track]
        invalid_time[3] = {**invalid_time[3], "timestamp": invalid_time[2]["timestamp"]}
        invalid = analyze_cpu_motion(paths, invalid_time, self._summary(len(track)))
        self.assertEqual(invalid.motion_analysis["reason_code"], "non_monotonic_timestamps")

        short_gap = [dict(item) for item in track]
        for index in range(1, 1 + MAX_INTERPOLATED_GAP_FRAMES):
            short_gap[index] = {**short_gap[index], "bbox": None, "tracking_status": "lost"}
        interpolated = analyze_cpu_motion(paths, short_gap, self._summary(len(track), 0.75))
        self.assertEqual(interpolated.motion_analysis["motion_signals"]["interpolated_short_gap_frames"], [1, 2])

        offset_track = [{**item, "timestamp": item["timestamp"] + 8.0} for item in track]
        offset = analyze_cpu_motion(paths, offset_track, self._summary(len(track)))
        self.assertEqual(offset.subject_path[0]["t"], 0.0)
        self.assertEqual(offset.camera_path[0]["t"], 0.0)

    def test_background_feature_mask_excludes_expanded_subject_roi(self) -> None:
        mask = _expanded_mask((180, 320), {"x": 0.4, "y": 0.3, "width": 0.2, "height": 0.4})
        self.assertEqual(int(mask[90, 160]), 0)
        self.assertEqual(int(mask[5, 5]), 255)


if __name__ == "__main__":
    unittest.main()
