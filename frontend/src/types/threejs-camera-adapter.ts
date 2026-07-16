export type ThreeJsScaleType = "relative" | "metric" | "normalized" | "unknown";

export interface ThreeJsTrajectoryPoint {
  camera_id: string;
  source_frame_id: string;
  timestamp_seconds: number;
  position_xyz: [number, number, number];
}

export interface ThreeJsCameraPose {
  camera_id: string;
  source_frame_id: string;
  timestamp_seconds: number;
  source_coordinate_system: "opencv_camera_from_world";
  target_coordinate_system: "threejs_display_world_y_up_camera_forward_minus_z";
  camera_to_world_threejs_4x4: number[][];
  position_xyz: [number, number, number];
  quaternion_xyzw: [number, number, number, number];
  forward_xyz: [number, number, number];
  up_xyz: [number, number, number];
  scale_type: ThreeJsScaleType;
  conversion_version: "opencv-to-threejs-1.0.0";
  warnings: string[];
}

export interface ThreeJsCameraAdapterResult {
  schema_version: "1.0.0-rc1";
  conversion_version: "opencv-to-threejs-1.0.0";
  source_coordinate_system: "opencv_camera_from_world";
  target_coordinate_system: "threejs_display_world_y_up_camera_forward_minus_z";
  scale_type: ThreeJsScaleType;
  cameras: ThreeJsCameraPose[];
  trajectory: ThreeJsTrajectoryPoint[];
  visualization_trajectory: ThreeJsTrajectoryPoint[] | null;
  normalization_transform: {
    method: "bounding_box_center_uniform_scale";
    matrix_4x4: number[][];
    center_xyz: [number, number, number];
    uniform_scale: number;
    target_max_extent: number;
  } | null;
  warnings: string[];
}
