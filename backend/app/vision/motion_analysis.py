from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import cv2
import numpy as np


MIN_VALID_SUBJECT_FRAMES = 5
MIN_TRACKING_COVERAGE = 0.70
MAX_INTERPOLATED_GAP_FRAMES = 2
SUBJECT_SMOOTHING_WINDOW = 3

BACKGROUND_MAX_FEATURES = 400
BACKGROUND_QUALITY_LEVEL = 0.01
BACKGROUND_MIN_FEATURE_DISTANCE = 7
BACKGROUND_MASK_EXPANSION = 0.12
BACKGROUND_MIN_FEATURES = 18
BACKGROUND_MIN_INLIERS = 10
BACKGROUND_MIN_INLIER_RATIO = 0.45
BACKGROUND_MIN_VALID_PAIR_RATIO = 0.55
RANSAC_REPROJECTION_THRESHOLD_PIXELS = 2.5
GLOBAL_MOTION_SMOOTHING_WINDOW = 3
MAX_MEDIAN_RESIDUAL_JITTER = 0.025

SUBJECT_SCALE_CHANGE_THRESHOLD = 0.12
BACKGROUND_SCALE_CHANGE_THRESHOLD = 0.025
LATERAL_TRANSLATION_THRESHOLD = 0.025
STATIC_TRANSLATION_THRESHOLD = 0.018
STATIC_SCALE_THRESHOLD = 0.018
STATIC_ROTATION_THRESHOLD_RADIANS = math.radians(1.8)
SUBJECT_STABILITY_THRESHOLD = 0.035
MIN_CLASSIFICATION_SCORE = 0.48
MIN_CLASSIFICATION_MARGIN = 0.08


@dataclass
class MotionAnalysisResult:
    status: str
    motion_analysis: dict[str, Any]
    subject_path: list[dict[str, float]]
    camera_path: list[dict[str, float]]
    provenance: dict[str, Any]
    warnings: list[str]
    errors: list[dict[str, Any]]


def _clamp(value: float, minimum: float = 0.0, maximum: float = 1.0) -> float:
    return max(minimum, min(maximum, value))


def _moving_average(values: list[float], window: int) -> list[float]:
    if not values:
        return []
    radius = window // 2
    return [
        float(np.mean(values[max(0, index - radius): min(len(values), index + radius + 1)]))
        for index in range(len(values))
    ]


def _subject_samples(roi_track: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[int]]:
    samples: list[dict[str, Any] | None] = []
    long_gaps: list[int] = []
    for item in roi_track:
        bbox = item.get("bbox") if item.get("tracking_status") == "tracked" else None
        if not isinstance(bbox, dict):
            samples.append(None)
            continue
        x, y, width, height = (float(bbox[key]) for key in ("x", "y", "width", "height"))
        timestamp = float(item.get("timestamp", len(samples)))
        values = (x, y, width, height, timestamp)
        if not all(math.isfinite(value) for value in values) or width <= 0 or height <= 0:
            samples.append(None)
            continue
        samples.append({
            "frame_index": int(item.get("frame_index", len(samples))),
            "timestamp": timestamp,
            "x": x,
            "y": y,
            "width": width,
            "height": height,
            "center_x": x + width / 2,
            "center_y": y + height / 2,
            "area": width * height,
            "interpolated": False,
        })

    index = 0
    while index < len(samples):
        if samples[index] is not None:
            index += 1
            continue
        start = index
        while index < len(samples) and samples[index] is None:
            index += 1
        gap = index - start
        previous = samples[start - 1] if start > 0 else None
        following = samples[index] if index < len(samples) else None
        if gap <= MAX_INTERPOLATED_GAP_FRAMES and previous and following:
            for offset in range(gap):
                ratio = (offset + 1) / (gap + 1)
                interpolated = {
                    key: float(previous[key]) + ratio * (float(following[key]) - float(previous[key]))
                    for key in ("timestamp", "x", "y", "width", "height", "center_x", "center_y", "area")
                }
                interpolated.update({"frame_index": start + offset, "interpolated": True})
                samples[start + offset] = interpolated
        else:
            long_gaps.extend(range(start, index))
    return [sample for sample in samples if sample is not None], long_gaps


def _subject_features(samples: list[dict[str, Any]]) -> dict[str, Any]:
    displacements = [0.0]
    horizontal_displacements = [0.0]
    vertical_displacements = [0.0]
    speeds = [0.0]
    scale_rates = [0.0]
    for previous, current in zip(samples, samples[1:]):
        horizontal_delta = current["center_x"] - previous["center_x"]
        vertical_delta = current["center_y"] - previous["center_y"]
        delta = math.hypot(horizontal_delta, vertical_delta)
        elapsed = max(current["timestamp"] - previous["timestamp"], 1e-6)
        displacements.append(delta)
        horizontal_displacements.append(horizontal_delta)
        vertical_displacements.append(vertical_delta)
        speeds.append(delta / elapsed)
        scale_rates.append(math.log(max(current["area"], 1e-9) / max(previous["area"], 1e-9)) / elapsed)
    smoothed_speeds = _moving_average(speeds, SUBJECT_SMOOTHING_WINDOW)
    accelerations = [0.0]
    for index in range(1, len(samples)):
        elapsed = max(samples[index]["timestamp"] - samples[index - 1]["timestamp"], 1e-6)
        accelerations.append((smoothed_speeds[index] - smoothed_speeds[index - 1]) / elapsed)
    return {
        "centers": [[round(sample["center_x"], 6), round(sample["center_y"], 6)] for sample in samples],
        "widths": [round(sample["width"], 6) for sample in samples],
        "heights": [round(sample["height"], 6) for sample in samples],
        "areas": [round(sample["area"], 6) for sample in samples],
        "frame_displacement": [round(value, 6) for value in displacements],
        "horizontal_displacement": [round(value, 6) for value in horizontal_displacements],
        "vertical_displacement": [round(value, 6) for value in vertical_displacements],
        "speed": [round(value, 6) for value in speeds],
        "smoothed_speed": [round(value, 6) for value in smoothed_speeds],
        "smoothed_acceleration": [round(value, 6) for value in _moving_average(accelerations, SUBJECT_SMOOTHING_WINDOW)],
        "scale_rate": [round(value, 6) for value in _moving_average(scale_rates, SUBJECT_SMOOTHING_WINDOW)],
    }


def _expanded_mask(shape: tuple[int, int], bbox: dict[str, Any] | None) -> np.ndarray:
    height, width = shape
    mask = np.full((height, width), 255, dtype=np.uint8)
    if not isinstance(bbox, dict):
        return mask
    x = float(bbox["x"])
    y = float(bbox["y"])
    box_width = float(bbox["width"])
    box_height = float(bbox["height"])
    x0 = max(0, int((x - BACKGROUND_MASK_EXPANSION) * width))
    y0 = max(0, int((y - BACKGROUND_MASK_EXPANSION) * height))
    x1 = min(width, int(math.ceil((x + box_width + BACKGROUND_MASK_EXPANSION) * width)))
    y1 = min(height, int(math.ceil((y + box_height + BACKGROUND_MASK_EXPANSION) * height)))
    cv2.rectangle(mask, (x0, y0), (x1, y1), 0, -1)
    return mask


def _background_pair(previous: np.ndarray, current: np.ndarray, bbox: dict[str, Any] | None) -> dict[str, Any]:
    height, width = previous.shape
    features = cv2.goodFeaturesToTrack(
        previous,
        maxCorners=BACKGROUND_MAX_FEATURES,
        qualityLevel=BACKGROUND_QUALITY_LEVEL,
        minDistance=BACKGROUND_MIN_FEATURE_DISTANCE,
        mask=_expanded_mask((height, width), bbox),
    )
    feature_count = 0 if features is None else len(features)
    if features is None or feature_count < BACKGROUND_MIN_FEATURES:
        return {"valid": False, "reason": "insufficient_background_features", "feature_count": feature_count}
    next_points, statuses, _ = cv2.calcOpticalFlowPyrLK(
        previous, current, features, None, winSize=(21, 21), maxLevel=3,
        criteria=(cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 30, 0.01),
    )
    if next_points is None or statuses is None:
        return {"valid": False, "reason": "background_optical_flow_failed", "feature_count": feature_count}
    valid = statuses.reshape(-1) == 1
    source = features.reshape(-1, 2)[valid]
    target = next_points.reshape(-1, 2)[valid]
    finite = np.isfinite(source).all(axis=1) & np.isfinite(target).all(axis=1)
    source, target = source[finite], target[finite]
    if len(source) < BACKGROUND_MIN_FEATURES:
        return {"valid": False, "reason": "insufficient_background_flow", "feature_count": feature_count}
    matrix, inlier_mask = cv2.estimateAffinePartial2D(
        source, target, method=cv2.RANSAC,
        ransacReprojThreshold=RANSAC_REPROJECTION_THRESHOLD_PIXELS,
        maxIters=2000, confidence=0.99, refineIters=10,
    )
    if matrix is None or inlier_mask is None:
        return {"valid": False, "reason": "global_transform_unavailable", "feature_count": feature_count}
    inliers = inlier_mask.reshape(-1).astype(bool)
    inlier_count = int(np.count_nonzero(inliers))
    inlier_ratio = inlier_count / len(source)
    if inlier_count < BACKGROUND_MIN_INLIERS or inlier_ratio < BACKGROUND_MIN_INLIER_RATIO:
        return {
            "valid": False, "reason": "unstable_global_motion", "feature_count": feature_count,
            "inlier_count": inlier_count, "inlier_ratio": round(inlier_ratio, 6),
        }
    predicted = source @ matrix[:, :2].T + matrix[:, 2]
    residual = np.linalg.norm(predicted - target, axis=1)
    residual_jitter = float(np.median(residual[inliers]) / math.hypot(width, height))
    a, b = float(matrix[0, 0]), float(matrix[0, 1])
    scale = math.sqrt(a * a + b * b)
    rotation = math.atan2(float(matrix[1, 0]), a)
    image_center = np.array([width / 2.0, height / 2.0], dtype=np.float64)
    transformed_center = matrix[:, :2] @ image_center + matrix[:, 2]
    centered_translation = transformed_center - image_center
    return {
        "valid": True,
        "horizontal_translation": float(centered_translation[0]) / width,
        "vertical_translation": float(centered_translation[1]) / height,
        "scale_change": math.log(max(scale, 1e-9)),
        "rotation": rotation,
        "residual_jitter": residual_jitter,
        "feature_count": feature_count,
        "inlier_count": inlier_count,
        "inlier_ratio": inlier_ratio,
    }


def _background_motion(
    frame_paths: list[Path], roi_track: list[dict[str, Any]], on_progress: Callable[[int, int], None] | None,
) -> tuple[list[dict[str, Any]], list[dict[str, float]], str | None]:
    frames: list[np.ndarray] = []
    shape: tuple[int, int] | None = None
    for path in frame_paths:
        frame = cv2.imread(str(path), cv2.IMREAD_GRAYSCALE)
        if frame is None:
            return [], [], "invalid_frame_sequence"
        if shape is None:
            shape = frame.shape
        if frame.shape != shape:
            return [], [], "inconsistent_frame_dimensions"
        frames.append(frame)
    if len(frames) < MIN_VALID_SUBJECT_FRAMES:
        return [], [], "insufficient_frame_count"

    pairs: list[dict[str, Any]] = []
    total_pairs = len(frames) - 1
    for index in range(total_pairs):
        bbox = roi_track[index].get("bbox") if index < len(roi_track) else None
        item = _background_pair(frames[index], frames[index + 1], bbox)
        item.update({"from_frame": index, "to_frame": index + 1})
        pairs.append(item)
        if on_progress:
            on_progress(index + 1, total_pairs)
    valid = [pair for pair in pairs if pair["valid"]]
    if len(valid) / max(total_pairs, 1) < BACKGROUND_MIN_VALID_PAIR_RATIO:
        return pairs, [], "insufficient_background_motion_coverage"
    if float(np.median([pair["residual_jitter"] for pair in valid])) > MAX_MEDIAN_RESIDUAL_JITTER:
        return pairs, [], "unstable_global_motion"

    for key in ("horizontal_translation", "vertical_translation", "scale_change", "rotation", "residual_jitter"):
        smoothed = _moving_average([float(pair[key]) for pair in valid], GLOBAL_MOTION_SMOOTHING_WINDOW)
        for pair, value in zip(valid, smoothed):
            pair[f"smoothed_{key}"] = value

    cumulative_x = cumulative_y = cumulative_scale = cumulative_rotation = 0.0
    cumulative = [{"x": 0.0, "y": 0.0, "scale": 0.0, "rotation": 0.0}]
    for pair in pairs:
        if pair["valid"]:
            cumulative_x += pair["smoothed_horizontal_translation"]
            cumulative_y += pair["smoothed_vertical_translation"]
            cumulative_scale += pair["smoothed_scale_change"]
            cumulative_rotation += pair["smoothed_rotation"]
        cumulative.append({
            "x": cumulative_x, "y": cumulative_y,
            "scale": cumulative_scale, "rotation": cumulative_rotation,
        })
    return pairs, cumulative, None


def _signal_score(value: float, threshold: float) -> float:
    return _clamp(value / max(threshold * 3, 1e-9))


def _classify(samples: list[dict[str, Any]], cumulative: list[dict[str, float]], valid_pairs: list[dict[str, Any]]) -> dict[str, Any]:
    subject_log_scale = math.log(max(samples[-1]["area"], 1e-9) / max(samples[0]["area"], 1e-9))
    background_log_scale = cumulative[-1]["scale"]
    background_x = cumulative[-1]["x"]
    background_y = cumulative[-1]["y"]
    background_rotation = cumulative[-1]["rotation"]
    background_translation = math.hypot(background_x, background_y)
    center_x = [sample["center_x"] for sample in samples]
    center_y = [sample["center_y"] for sample in samples]
    subject_stability = math.hypot(float(np.std(center_x)), float(np.std(center_y)))
    jitter = float(np.median([pair["residual_jitter"] for pair in valid_pairs]))
    horizontal_dominance = abs(background_x) / max(abs(background_x) + abs(background_y), 1e-9)
    horizontal_values = [float(pair["smoothed_horizontal_translation"]) for pair in valid_pairs]
    scale_values = [float(pair["smoothed_scale_change"]) for pair in valid_pairs]
    horizontal_consistency = abs(sum(horizontal_values)) / max(sum(abs(value) for value in horizontal_values), 1e-9)
    scale_consistency = abs(sum(scale_values)) / max(sum(abs(value) for value in scale_values), 1e-9)
    translation_excursion = max(math.hypot(point["x"], point["y"]) for point in cumulative)
    scale_excursion = max(abs(point["scale"]) for point in cumulative)
    rotation_excursion = max(abs(point["rotation"]) for point in cumulative)

    subject_push = _signal_score(max(subject_log_scale, 0), SUBJECT_SCALE_CHANGE_THRESHOLD)
    background_push = _signal_score(max(background_log_scale, 0), BACKGROUND_SCALE_CHANGE_THRESHOLD)
    subject_pull = _signal_score(max(-subject_log_scale, 0), SUBJECT_SCALE_CHANGE_THRESHOLD)
    background_pull = _signal_score(max(-background_log_scale, 0), BACKGROUND_SCALE_CHANGE_THRESHOLD)
    stable_residual = _clamp(1 - jitter / MAX_MEDIAN_RESIDUAL_JITTER)
    push = (
        0.30 * subject_push + 0.30 * background_push
        + 0.25 * min(subject_push, background_push)
        + 0.10 * scale_consistency + 0.05 * stable_residual
    )
    pull = (
        0.30 * subject_pull + 0.30 * background_pull
        + 0.25 * min(subject_pull, background_pull)
        + 0.10 * scale_consistency + 0.05 * stable_residual
    )
    lateral_signal = _signal_score(abs(background_x), LATERAL_TRANSLATION_THRESHOLD)
    subject_screen_stability = _clamp(1 - subject_stability / SUBJECT_STABILITY_THRESHOLD)
    lateral = (
        0.20 * lateral_signal
        + 0.10 * horizontal_dominance
        + 0.30 * subject_screen_stability
        + 0.25 * min(lateral_signal, subject_screen_stability)
        + 0.10 * horizontal_consistency
        + 0.05 * _clamp(1 - abs(background_log_scale) / BACKGROUND_SCALE_CHANGE_THRESHOLD)
    )
    static = (
        0.42 * _clamp(1 - translation_excursion / STATIC_TRANSLATION_THRESHOLD)
        + 0.28 * _clamp(1 - scale_excursion / STATIC_SCALE_THRESHOLD)
        + 0.20 * _clamp(1 - rotation_excursion / STATIC_ROTATION_THRESHOLD_RADIANS)
        + 0.10 * _clamp(1 - jitter / MAX_MEDIAN_RESIDUAL_JITTER)
    )
    scores = {"push_in": push, "pull_out": pull, "lateral_follow": lateral, "static_camera": static}
    ranked = sorted(scores.items(), key=lambda item: item[1], reverse=True)
    motion_type, best = ranked[0]
    margin = best - ranked[1][1]
    unsupported_rotation = rotation_excursion > STATIC_ROTATION_THRESHOLD_RADIANS * 2
    available = best >= MIN_CLASSIFICATION_SCORE and margin >= MIN_CLASSIFICATION_MARGIN and not unsupported_rotation
    confidence = _clamp(0.15 + 0.55 * best + 0.30 * _clamp(margin / 0.5)) if available else _clamp(best * 0.55)
    return {
        "status": "ready" if available else "analysis_unavailable",
        "reason_code": None if available else ("unsupported_rotation" if unsupported_rotation else "ambiguous_motion_signals"),
        "motion_type": motion_type if available else "unavailable",
        "confidence": round(confidence, 4),
        "confidence_semantics": "rule_signal_consistency_not_ml_probability",
        "rule_scores": {key: round(value, 6) for key, value in scores.items()},
        "classification_margin": round(margin, 6),
        "subject_scale_change": round(subject_log_scale, 6),
        "background_scale_change": round(background_log_scale, 6),
        "background_translation": {"x": round(background_x, 6), "y": round(background_y, 6)},
        "background_rotation_radians": round(background_rotation, 6),
        "residual_jitter": round(jitter, 6),
        "subject_center_stability": round(subject_stability, 6),
        "horizontal_direction_consistency": round(horizontal_consistency, 6),
        "scale_direction_consistency": round(scale_consistency, 6),
    }


def _unavailable(reason: str, warnings: list[str]) -> MotionAnalysisResult:
    provenance = _provenance()
    return MotionAnalysisResult(
        status="analysis_unavailable",
        motion_analysis={
            "status": "analysis_unavailable", "reason_code": reason,
            "motion_type": "unavailable", "confidence": 0.0,
            "confidence_semantics": "rule_signal_consistency_not_ml_probability",
        },
        subject_path=[], camera_path=[], provenance=provenance,
        warnings=warnings,
        errors=[{"code": reason, "message": "现有真实二维信号不足以可靠判断运镜类型。"}],
    )


def _provenance() -> dict[str, Any]:
    return {
        "source": "user_video",
        "analysis_method": "cpu_opencv_rule_based_motion_analysis",
        "roi_method": "cpu_opencv_tracker",
        "background_motion_method": "shi_tomasi_pyr_lk_ransac_affine_partial_2d",
        "coordinate_space": "normalized_image_top_left_with_scale_proxy_for_viewer",
        "is_mock": False,
        "is_vggt": False,
        "is_3dgs": False,
        "camera_path_is_estimated_2d": True,
    }


def analyze_cpu_motion(
    frame_paths: list[Path], roi_track: list[dict[str, Any]], tracking_summary: dict[str, Any],
    on_progress: Callable[[int, int], None] | None = None,
) -> MotionAnalysisResult:
    base_warnings = [
        "人物路线和摄影机路线均为归一化二维教学估计，不是真实三维轨迹。",
        "结果不包含深度、相机内参、相机外参或真实三维场景重建。",
        "复杂环绕、显著旋转和多主体场景可能无法可靠分类。",
    ]
    coverage = float(tracking_summary.get("tracking_coverage", 0))
    if tracking_summary.get("status") != "tracking_completed" or coverage < MIN_TRACKING_COVERAGE:
        return _unavailable("insufficient_tracking_coverage", base_warnings)
    if len(frame_paths) != len(roi_track) or len(frame_paths) < MIN_VALID_SUBJECT_FRAMES:
        return _unavailable("insufficient_or_misaligned_frames", base_warnings)
    timestamps = [item.get("timestamp") for item in roi_track]
    if any(not isinstance(value, (int, float)) or not math.isfinite(float(value)) for value in timestamps):
        return _unavailable("invalid_timestamps", base_warnings)
    if any(float(current) <= float(previous) for previous, current in zip(timestamps, timestamps[1:])):
        return _unavailable("non_monotonic_timestamps", base_warnings)

    samples, long_gaps = _subject_samples(roi_track)
    if len(samples) < MIN_VALID_SUBJECT_FRAMES:
        return _unavailable("insufficient_valid_subject_frames", base_warnings)
    subject_features = _subject_features(samples)
    pairs, cumulative, background_error = _background_motion(frame_paths, roi_track, on_progress)
    if background_error:
        result = _unavailable(background_error, base_warnings)
        result.motion_analysis["subject_features"] = subject_features
        result.motion_analysis["background_motion_pairs"] = pairs
        return result

    valid_pairs = [pair for pair in pairs if pair["valid"]]
    classification = _classify(samples, cumulative, valid_pairs)
    path_start_time = float(roi_track[0]["timestamp"])
    subject_path = [
        {
            "t": round(sample["timestamp"] - path_start_time, 4),
            "x": round(sample["center_x"], 6),
            "y": round(1.0 - sample["center_y"], 6),
            "z": round(math.log(max(sample["area"], 1e-9) / max(samples[0]["area"], 1e-9)), 6),
        }
        for sample in samples
    ]
    camera_path = [
        {
            "t": round(float(roi_track[index]["timestamp"]) - path_start_time, 4),
            "x": round(-motion["x"], 6),
            "y": round(motion["y"], 6),
            "z": round(-motion["scale"], 6),
        }
        for index, motion in enumerate(cumulative)
    ]
    direction_x = classification["background_translation"]["x"]
    direction_y = classification["background_translation"]["y"]
    if classification["motion_type"] == "push_in":
        movement_direction = "toward_subject"
    elif classification["motion_type"] == "pull_out":
        movement_direction = "away_from_subject"
    elif classification["motion_type"] == "static_camera":
        movement_direction = "stable"
    elif classification["motion_type"] == "lateral_follow":
        movement_direction = "right" if direction_x > 0 else "left"
    else:
        movement_direction = "unavailable"
    classification.update({
        "composition_target": {
            "center_x": round(float(np.median([sample["center_x"] for sample in samples])), 6),
            "center_y": round(float(np.median([sample["center_y"] for sample in samples])), 6),
            "coordinate_space": "normalized_image_top_left",
        },
        "movement_direction": movement_direction,
        "speed_and_rhythm": {
            "mean_subject_speed": round(float(np.mean(subject_features["smoothed_speed"])), 6),
            "peak_subject_speed": round(float(np.max(subject_features["smoothed_speed"])), 6),
            "mean_absolute_acceleration": round(float(np.mean(np.abs(subject_features["smoothed_acceleration"]))), 6),
        },
        "motion_signals": {
            "subject_features": subject_features,
            "tracking_distribution": {
                "total_frame_count": int(tracking_summary.get("total_frame_count", len(roi_track))),
                "tracked_frame_count": int(tracking_summary.get("tracked_frame_count", len(samples))),
                "lost_frame_count": int(tracking_summary.get("lost_frame_count", len(roi_track) - len(samples))),
                "tracking_coverage": coverage,
                "longest_lost_run": int(tracking_summary.get("longest_lost_run", 0)),
            },
            "background_motion_pairs": pairs,
            "valid_background_pair_ratio": round(len(valid_pairs) / max(len(pairs), 1), 6),
            "interpolated_short_gap_frames": [sample["frame_index"] for sample in samples if sample["interpolated"]],
            "unfilled_long_gap_frames": long_gaps,
        },
        "subject_path": subject_path,
        "camera_path": camera_path,
        "path_display_semantics": {
            "subject_z": "log_roi_area_change_proxy_not_depth",
            "camera_z": "inverse_global_scale_change_proxy_not_depth",
        },
        "provenance": _provenance(),
        "warnings": base_warnings,
    })
    errors = []
    if classification["status"] == "analysis_unavailable":
        errors.append({"code": classification["reason_code"], "message": "规则信号存在歧义，未强行输出运镜分类。"})
    return MotionAnalysisResult(
        status=classification["status"], motion_analysis=classification,
        subject_path=subject_path, camera_path=camera_path,
        provenance=_provenance(), warnings=base_warnings, errors=errors,
    )
