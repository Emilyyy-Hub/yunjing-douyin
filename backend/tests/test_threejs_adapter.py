import copy
import hashlib
import math
import unittest

from app.scene_contract.threejs_adapter import (
    CoordinateConversionError,
    VisualizationNormalizationConfig,
    convert_camera_analysis_to_threejs,
)
from tests.test_scene_contract import camera_payload


def _transpose3(matrix: list[list[float]]) -> list[list[float]]:
    return [[matrix[column][row] for column in range(3)] for row in range(3)]


def _quaternion_xyzw(rotation: list[list[float]]) -> list[float]:
    trace = rotation[0][0] + rotation[1][1] + rotation[2][2]
    root = math.sqrt(trace + 1.0) * 2.0
    return [
        (rotation[2][1] - rotation[1][2]) / root,
        (rotation[0][2] - rotation[2][0]) / root,
        (rotation[1][0] - rotation[0][1]) / root,
        0.25 * root,
    ]


def _camera_to_world(rotation: list[list[float]], position: list[float]) -> list[list[float]]:
    return [[*rotation[row], position[row]] for row in range(3)] + [[0.0, 0.0, 0.0, 1.0]]


def _world_to_camera(rotation: list[list[float]], position: list[float]) -> list[list[float]]:
    inverse_rotation = _transpose3(rotation)
    translation = [
        -sum(inverse_rotation[row][column] * position[column] for column in range(3))
        for row in range(3)
    ]
    return [[*inverse_rotation[row], translation[row]] for row in range(3)] + [[0.0, 0.0, 0.0, 1.0]]


def _fixture() -> dict:
    return camera_payload(hashlib.sha256(b"synthetic_test_fixture").hexdigest())


def _set_pose(payload: dict, rotation: list[list[float]], position: list[float]) -> None:
    camera = payload["cameras"][0]
    camera["canonical_pose"]["world_to_camera_4x4"] = _world_to_camera(rotation, position)
    camera["derived_pose"] = {
        "camera_to_world_4x4": _camera_to_world(rotation, position),
        "position_world": position,
        "quaternion_xyzw": _quaternion_xyzw(_transpose3(rotation)),
        "derived_from": "world_to_camera_4x4",
    }
    payload["trajectory"]["positions"][0]["position_world"] = position


def _append_camera(payload: dict, position: list[float], timestamp: float) -> None:
    index = len(payload["cameras"]) + 1
    frame_id = f"frame_{index:04d}"
    camera_id = f"camera_{index:04d}"
    frame = copy.deepcopy(payload["input_frames"][0])
    frame.update({"frame_index": index, "frame_id": frame_id, "frame_filename": f"{frame_id}.jpg", "relative_path": f"frames/{frame_id}.jpg", "timestamp_seconds": timestamp})
    camera = copy.deepcopy(payload["cameras"][0])
    camera.update({"frame_index": index, "frame_id": frame_id, "camera_id": camera_id, "frame_filename": f"{frame_id}.jpg", "timestamp_seconds": timestamp})
    camera["canonical_pose"]["world_to_camera_4x4"] = _world_to_camera([[1, 0, 0], [0, 1, 0], [0, 0, 1]], position)
    camera["derived_pose"].update({"camera_to_world_4x4": _camera_to_world([[1, 0, 0], [0, 1, 0], [0, 0, 1]], position), "position_world": position})
    payload["input_frames"].append(frame)
    payload["cameras"].append(camera)
    payload["trajectory"]["positions"].append({"camera_id": camera_id, "timestamp_seconds": timestamp, "position_world": position})
    payload["input_frame_count"] = index
    payload["trajectory"]["sample_count"] = index


class ThreeJsCoordinateAdapterTests(unittest.TestCase):
    def assertVectorAlmostEqual(self, actual, expected, places=7):
        self.assertEqual(len(actual), len(expected))
        for value, target in zip(actual, expected):
            self.assertAlmostEqual(value, target, places=places)

    def test_identity_faces_threejs_negative_z_and_uses_positive_y_up(self):
        result = convert_camera_analysis_to_threejs(_fixture())
        pose = result.cameras[0]
        self.assertVectorAlmostEqual(pose.forward_xyz, [0.0, 0.0, -1.0])
        self.assertVectorAlmostEqual(pose.up_xyz, [0.0, 1.0, 0.0])
        self.assertEqual(pose.source_frame_id, "frame_0001")

    def test_world_axes_use_full_display_world_basis_change(self):
        cases = (([2.0, 0.0, 0.0], [2.0, 0.0, 0.0]), ([0.0, 2.0, 0.0], [0.0, -2.0, 0.0]), ([0.0, 0.0, 2.0], [0.0, 0.0, -2.0]))
        identity = [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]]
        for source, expected in cases:
            with self.subTest(source=source):
                payload = _fixture(); _set_pose(payload, identity, source)
                self.assertVectorAlmostEqual(convert_camera_analysis_to_threejs(payload).cameras[0].position_xyz, expected)

    def test_left_turn_and_upward_pitch_keep_direction(self):
        yaw = -math.pi / 6
        yaw_rotation = [[math.cos(yaw), 0.0, math.sin(yaw)], [0.0, 1.0, 0.0], [-math.sin(yaw), 0.0, math.cos(yaw)]]
        payload = _fixture(); _set_pose(payload, yaw_rotation, [0.0, 0.0, 0.0])
        self.assertLess(convert_camera_analysis_to_threejs(payload).cameras[0].forward_xyz[0], 0.0)

        pitch = math.pi / 6
        pitch_rotation = [[1.0, 0.0, 0.0], [0.0, math.cos(pitch), -math.sin(pitch)], [0.0, math.sin(pitch), math.cos(pitch)]]
        payload = _fixture(); _set_pose(payload, pitch_rotation, [0.0, 0.0, 0.0])
        self.assertGreater(convert_camera_analysis_to_threejs(payload).cameras[0].forward_xyz[1], 0.0)

    def test_world_to_camera_is_inverted_and_input_is_not_mutated(self):
        payload = _fixture(); original = copy.deepcopy(payload)
        _set_pose(payload, [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]], [3.0, 4.0, 5.0])
        input_at_call = copy.deepcopy(payload)
        pose = convert_camera_analysis_to_threejs(payload).cameras[0]
        self.assertVectorAlmostEqual(pose.position_xyz, [3.0, -4.0, -5.0])
        self.assertEqual(payload, input_at_call)
        self.assertNotEqual(payload, original)

    def test_rotation_is_orthogonal_quaternion_normalized_and_axes_match_matrix(self):
        angle = math.pi / 5
        rotation = [[math.cos(angle), -math.sin(angle), 0.0], [math.sin(angle), math.cos(angle), 0.0], [0.0, 0.0, 1.0]]
        payload = _fixture(); _set_pose(payload, rotation, [0.0, 0.0, 0.0])
        pose = convert_camera_analysis_to_threejs(payload).cameras[0]
        matrix_rotation = [row[:3] for row in pose.camera_to_world_threejs_4x4[:3]]
        for row in range(3):
            for column in range(3):
                dot = sum(matrix_rotation[index][row] * matrix_rotation[index][column] for index in range(3))
                self.assertAlmostEqual(dot, 1.0 if row == column else 0.0, places=7)
        self.assertAlmostEqual(sum(value * value for value in pose.quaternion_xyzw), 1.0, places=7)
        self.assertVectorAlmostEqual(pose.forward_xyz, [-matrix_rotation[0][2], -matrix_rotation[1][2], -matrix_rotation[2][2]])
        self.assertVectorAlmostEqual(pose.up_xyz, [matrix_rotation[0][1], matrix_rotation[1][1], matrix_rotation[2][1]])

    def test_path_is_not_mirrored_and_relative_distances_are_preserved(self):
        payload = _fixture()
        _append_camera(payload, [1.0, 2.0, 3.0], 1.0)
        _append_camera(payload, [3.0, 2.0, 3.0], 2.0)
        result = convert_camera_analysis_to_threejs(payload)
        self.assertGreater(result.trajectory[2].position_xyz[0], result.trajectory[1].position_xyz[0])
        before = math.dist(payload["trajectory"]["positions"][1]["position_world"], payload["trajectory"]["positions"][2]["position_world"])
        after = math.dist(result.trajectory[1].position_xyz, result.trajectory[2].position_xyz)
        self.assertAlmostEqual(before, after, places=7)

    def test_rejects_nan_infinity_and_invalid_matrices(self):
        for invalid in (math.nan, math.inf):
            payload = _fixture(); payload["cameras"][0]["canonical_pose"]["world_to_camera_4x4"][0][0] = invalid
            with self.subTest(invalid=invalid), self.assertRaisesRegex(CoordinateConversionError, "schema_invalid"):
                convert_camera_analysis_to_threejs(payload)
        payload = _fixture(); payload["cameras"][0]["canonical_pose"]["world_to_camera_4x4"][3][3] = 2.0
        with self.assertRaisesRegex(CoordinateConversionError, "schema_invalid"):
            convert_camera_analysis_to_threejs(payload)

    def test_rejects_schema_invalid_and_unverified_convention(self):
        payload = _fixture(); payload["status"] = "schema_invalid"
        with self.assertRaisesRegex(CoordinateConversionError, "schema_invalid"):
            convert_camera_analysis_to_threejs(payload)
        payload = _fixture(); payload["canonical_coordinate_system"]["status"] = "convention_unverified"
        with self.assertRaisesRegex(CoordinateConversionError, "convention_unverified"):
            convert_camera_analysis_to_threejs(payload)

    def test_normalization_is_optional_separate_and_recorded(self):
        payload = _fixture(); _append_camera(payload, [2.0, 0.0, 0.0], 1.0)
        disabled = convert_camera_analysis_to_threejs(payload)
        self.assertIsNone(disabled.normalization_transform)
        self.assertIsNone(disabled.visualization_trajectory)
        self.assertVectorAlmostEqual(disabled.trajectory[1].position_xyz, [2.0, 0.0, 0.0])

        enabled = convert_camera_analysis_to_threejs(payload, VisualizationNormalizationConfig(enabled=True, target_max_extent=4.0))
        self.assertIsNotNone(enabled.normalization_transform)
        self.assertAlmostEqual(enabled.normalization_transform.uniform_scale, 2.0)
        self.assertVectorAlmostEqual(enabled.trajectory[1].position_xyz, [2.0, 0.0, 0.0])
        self.assertVectorAlmostEqual(enabled.visualization_trajectory[0].position_xyz, [-2.0, 0.0, 0.0])
        self.assertVectorAlmostEqual(enabled.visualization_trajectory[1].position_xyz, [2.0, 0.0, 0.0])


if __name__ == "__main__":
    unittest.main()
