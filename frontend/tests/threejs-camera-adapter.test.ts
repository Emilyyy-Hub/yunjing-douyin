import assert from "node:assert/strict";
import { cameraAdapterResultToPath } from "../src/utils/threejs-camera-adapter";
import type { ThreeJsCameraAdapterResult } from "../src/types/threejs-camera-adapter";

const result: ThreeJsCameraAdapterResult = {
  schema_version: "1.0.0-rc1",
  conversion_version: "opencv-to-threejs-1.0.0",
  source_coordinate_system: "opencv_camera_from_world",
  target_coordinate_system: "threejs_display_world_y_up_camera_forward_minus_z",
  scale_type: "relative",
  cameras: [],
  trajectory: [
    { camera_id: "camera_0001", source_frame_id: "frame_0001", timestamp_seconds: 0, position_xyz: [1, -2, -3] },
  ],
  visualization_trajectory: null,
  normalization_transform: null,
  warnings: ["synthetic_test_fixture; not metric"],
};

assert.deepEqual(cameraAdapterResultToPath(result), [{ t: 0, x: 1, y: -2, z: -3 }]);

const normalized = structuredClone(result);
normalized.visualization_trajectory = [
  { camera_id: "camera_0001", source_frame_id: "frame_0001", timestamp_seconds: 0, position_xyz: [0, 0, 0] },
];
assert.deepEqual(cameraAdapterResultToPath(normalized), [{ t: 0, x: 0, y: 0, z: 0 }]);

console.log("Three.js camera adapter boundary tests passed.");
