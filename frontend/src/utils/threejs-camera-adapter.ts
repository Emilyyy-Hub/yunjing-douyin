import type { PathPoint } from "../types/analysis";
import type { ThreeJsCameraAdapterResult } from "../types/threejs-camera-adapter";

/**
 * Maps an already-converted backend trajectory into the existing Viewer point
 * boundary. This function intentionally does not accept or interpret OpenCV
 * matrices.
 */
export function cameraAdapterResultToPath(result: ThreeJsCameraAdapterResult): PathPoint[] {
  if (result.target_coordinate_system !== "threejs_display_world_y_up_camera_forward_minus_z") {
    throw new Error(`Unsupported camera display coordinate system: ${result.target_coordinate_system}`);
  }

  const source = result.visualization_trajectory ?? result.trajectory;
  return source.map((point) => ({
    t: point.timestamp_seconds,
    x: point.position_xyz[0],
    y: point.position_xyz[1],
    z: point.position_xyz[2],
  }));
}
