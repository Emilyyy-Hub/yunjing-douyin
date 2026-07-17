from __future__ import annotations

import math
from typing import Any

from app.practice.tracking import MIN_BACKGROUND_MOTION_COVERAGE, MIN_TRACKING_COVERAGE, PracticeTrackResult


METRIC_WEIGHTS = {
    "stability_score": 0.25,
    "subject_centering_score": 0.20,
    "subject_scale_score": 0.20,
    "movement_direction_score": 0.20,
    "rhythm_score": 0.15,
}
SMOOTHING_WINDOW_SAMPLES = 5
STABILITY_RESIDUAL_LIMIT = 0.018
CENTERING_MAX_DISTANCE = 0.35
SCALE_TARGET_DELTA = 0.25
SCALE_MAX_ERROR = 0.5
FIXED_POSITION_DISPLACEMENT_LIMIT = 0.22
RHYTHM_SPEED_ERROR_LIMIT = 1.25
ISSUE_SCORE_THRESHOLD = 72.0
STRENGTH_SCORE_THRESHOLD = 82.0
ISSUE_SAMPLE_THRESHOLD = 1.0
ISSUE_MERGE_GAP_SECONDS = 0.45
MIN_ISSUE_DURATION_SECONDS = 0.2
RHYTHM_RESAMPLE_COUNT = 20


METRIC_LABELS = {
    "stability_score": "稳定度",
    "subject_centering_score": "主体构图",
    "subject_scale_score": "主体大小变化",
    "movement_direction_score": "移动方向",
    "rhythm_score": "运动节奏",
}


def _clamp_score(value: float) -> float:
    return round(max(0.0, min(100.0, value)), 1)


def _center(sample: dict[str, float]) -> tuple[float, float]:
    return sample["x"] + sample["width"] / 2, sample["y"] + sample["height"] / 2


def _moving_average(values: list[float], window: int) -> list[float]:
    radius = window // 2
    return [
        sum(values[max(0, index - radius): min(len(values), index + radius + 1)])
        / len(values[max(0, index - radius): min(len(values), index + radius + 1)])
        for index in range(len(values))
    ]


def _speeds(points: list[tuple[float, float, float]]) -> list[tuple[float, float]]:
    result: list[tuple[float, float]] = []
    for previous, current in zip(points, points[1:]):
        delta_time = current[0] - previous[0]
        if delta_time <= 0:
            continue
        result.append((current[0], math.hypot(current[1] - previous[1], current[2] - previous[2]) / delta_time))
    return result


def _normalize_curve(values: list[float]) -> list[float]:
    mean = sum(values) / len(values) if values else 0.0
    if mean <= 1e-8:
        return [0.0 for _ in values]
    return [value / mean for value in values]


def _resample(values: list[float], count: int = RHYTHM_RESAMPLE_COUNT) -> list[float]:
    if not values:
        return []
    if len(values) == 1:
        return [values[0]] * count
    result: list[float] = []
    for index in range(count):
        position = index * (len(values) - 1) / (count - 1)
        left = int(math.floor(position))
        right = min(len(values) - 1, left + 1)
        fraction = position - left
        result.append(values[left] * (1 - fraction) + values[right] * fraction)
    return result


def _reference_points(route: list[dict[str, Any]]) -> list[tuple[float, float, float]]:
    points: list[tuple[float, float, float]] = []
    for point in route:
        try:
            points.append((float(point["t"]), float(point["x"]), float(point.get("z", point.get("y", 0)))))
        except (KeyError, TypeError, ValueError):
            return []
    return sorted(points)


def _merge_issue_samples(samples: list[tuple[float, str, str, str]], clip_end: float) -> list[dict[str, Any]]:
    if not samples:
        return []
    merged: list[dict[str, Any]] = []
    for timestamp, issue_type, explanation, correction in sorted(samples):
        if merged and merged[-1]["issue_type"] == issue_type and timestamp - merged[-1]["end_time"] <= ISSUE_MERGE_GAP_SECONDS:
            merged[-1]["end_time"] = min(clip_end, round(timestamp + MIN_ISSUE_DURATION_SECONDS, 3))
            continue
        merged.append({
            "start_time": round(timestamp, 3),
            "end_time": min(clip_end, round(timestamp + MIN_ISSUE_DURATION_SECONDS, 3)),
            "issue_type": issue_type,
            "severity": "medium",
            "explanation": explanation,
            "correction": correction,
        })
    return merged


def _unavailable(reference_analysis_id: str, practice_video_id: str, missing: list[str], warnings: list[str]) -> dict[str, Any]:
    return {
        "status": "score_unavailable",
        "reason_code": "required_signals_unavailable",
        "missing_signals": sorted(set(missing)),
        "explanation": "至少一项必需评分信号不可用，因此没有计算总分或部分加权分。",
        "suggested_action": "重新选择清晰的 3～10 秒练习片段，并在首帧准确框选主体后重试。",
        "reference_analysis_id": reference_analysis_id,
        "practice_video_id": practice_video_id,
        "overall_score": None,
        "metric_weights": METRIC_WEIGHTS,
        "issue_segments": [],
        "strengths": [],
        "weaknesses": [],
        "improvement_actions": [],
        "warnings": warnings,
        "provenance": {
            "source": "cpu_rule_based_practice_scoring",
            "uses_practice_video_signals": True,
            "is_real_inference": False,
            "is_real_training": False,
            "is_3d_camera_reconstruction": False,
        },
    }


def score_practice(
    reference_analysis_id: str,
    practice_video_id: str,
    coaching: dict[str, Any],
    track: PracticeTrackResult,
) -> dict[str, Any]:
    missing = list(track.missing_signals)
    samples = sorted(track.samples, key=lambda item: item["t"])
    reference_route = _reference_points(coaching.get("subject_route", []))
    camera_route = _reference_points(coaching.get("camera_route", []))
    if len(samples) < 3:
        missing.append("practice_roi_trajectory")
    if len(reference_route) < 2:
        missing.append("reference_subject_route")
    if len(camera_route) < 2:
        missing.append("reference_camera_route")
    if track.tracking_coverage < MIN_TRACKING_COVERAGE:
        missing.append("practice_roi_track_coverage")
    background_samples = [sample for sample in samples if "background_dx" in sample and "background_dy" in sample]
    if track.background_motion_coverage < MIN_BACKGROUND_MOTION_COVERAGE or len(background_samples) < 3:
        missing.append("background_motion_trajectory")
    target = coaching.get("composition_target")
    if not isinstance(target, dict) or "center_x" not in target or "center_y" not in target:
        missing.append("composition_target")
    if coaching.get("subject_scale_change") not in {"increase", "decrease", "stable"}:
        missing.append("subject_scale_target")
    if missing:
        return _unavailable(reference_analysis_id, practice_video_id, missing, track.warnings)

    background_x = [sample["background_dx"] for sample in background_samples]
    background_y = [sample["background_dy"] for sample in background_samples]
    smooth_x = _moving_average(background_x, SMOOTHING_WINDOW_SAMPLES)
    smooth_y = _moving_average(background_y, SMOOTHING_WINDOW_SAMPLES)
    residuals = [math.hypot(x - sx, y - sy) for x, y, sx, sy in zip(background_x, background_y, smooth_x, smooth_y)]
    residual_rms = math.sqrt(sum(value * value for value in residuals) / len(residuals))
    stability_score = _clamp_score(100 * (1 - residual_rms / STABILITY_RESIDUAL_LIMIT))

    target_x = float(target["center_x"])
    target_y = float(target["center_y"])
    center_distances = [math.hypot(_center(sample)[0] - target_x, _center(sample)[1] - target_y) for sample in samples]
    subject_centering_score = _clamp_score(100 * (1 - sum(center_distances) / len(center_distances) / CENTERING_MAX_DISTANCE))

    areas = [sample["width"] * sample["height"] for sample in samples]
    area_base = max(areas[0], 1e-8)
    practice_scale_delta = areas[-1] / area_base - 1
    expected_scale_delta = {"increase": SCALE_TARGET_DELTA, "decrease": -SCALE_TARGET_DELTA, "stable": 0.0}[coaching["subject_scale_change"]]
    subject_scale_score = _clamp_score(100 * (1 - abs(practice_scale_delta - expected_scale_delta) / SCALE_MAX_ERROR))

    start_center = _center(samples[0])
    end_center = _center(samples[-1])
    practice_vector = (end_center[0] - start_center[0], end_center[1] - start_center[1])
    reference_vector = (reference_route[-1][1] - reference_route[0][1], reference_route[-1][2] - reference_route[0][2])
    practice_length = math.hypot(*practice_vector)
    reference_length = math.hypot(*reference_vector)
    if reference_length <= 1e-8:
        movement_direction_score = _clamp_score(100 * (1 - practice_length / FIXED_POSITION_DISPLACEMENT_LIMIT))
    elif practice_length <= 1e-8:
        movement_direction_score = 0.0
    else:
        cosine = sum(a * b for a, b in zip(practice_vector, reference_vector)) / (practice_length * reference_length)
        movement_direction_score = _clamp_score((cosine + 1) * 50)

    practice_points = [(sample["t"], *_center(sample)) for sample in samples]
    reference_speed = _resample(_normalize_curve([value for _, value in _speeds(reference_route)]))
    practice_speed = _resample(_normalize_curve([value for _, value in _speeds(practice_points)]))
    if not reference_speed or not practice_speed:
        return _unavailable(reference_analysis_id, practice_video_id, ["normalized_speed_curve"], track.warnings)
    rhythm_error = math.sqrt(sum((left - right) ** 2 for left, right in zip(reference_speed, practice_speed)) / len(reference_speed))
    rhythm_score = _clamp_score(100 * (1 - rhythm_error / RHYTHM_SPEED_ERROR_LIMIT))

    scores = {
        "stability_score": stability_score,
        "subject_centering_score": subject_centering_score,
        "subject_scale_score": subject_scale_score,
        "movement_direction_score": movement_direction_score,
        "rhythm_score": rhythm_score,
    }
    overall = round(sum(scores[name] * weight for name, weight in METRIC_WEIGHTS.items()), 1)
    issue_samples: list[tuple[float, str, str, str]] = []
    for sample, distance in zip(samples, center_distances):
        if distance / max(float(target.get("tolerance_x", 0.1)), float(target.get("tolerance_y", 0.1))) > ISSUE_SAMPLE_THRESHOLD:
            issue_samples.append((sample["t"], "subject_centering", "主体偏离目标构图区。", "减小横向补偿幅度，让主体回到参考 ROI 中心附近。"))
    for sample, residual in zip(background_samples, residuals):
        if residual > STABILITY_RESIDUAL_LIMIT:
            issue_samples.append((sample["t"], "stability", "出现超出低频运镜趋势的高频抖动。", "缩小步幅并让手肘贴近身体，保持移动趋势不变。"))
    clip_end = samples[-1]["t"]
    issue_segments = _merge_issue_samples(issue_samples, clip_end)
    for metric_name, score in scores.items():
        if score < ISSUE_SCORE_THRESHOLD and not any(item["issue_type"] == metric_name.removesuffix("_score") for item in issue_segments):
            issue_segments.append({
                "start_time": samples[0]["t"],
                "end_time": clip_end,
                "issue_type": metric_name.removesuffix("_score"),
                "severity": "high" if score < 50 else "medium",
                "explanation": f"{METRIC_LABELS[metric_name]}与参考目标偏差较大。",
                "correction": {
                    "subject_scale_score": "按教学目标控制与主体距离，让主体大小变化方向一致。",
                    "movement_direction_score": "先空走一次路线，确认移动方向和转折后再拍摄。",
                    "rhythm_score": "将起步、匀速和减速分成三个阶段练习。",
                    "stability_score": "保留目标低频运动，同时减少额外抖动。",
                    "subject_centering_score": "以目标构图区为参照，减少过度追随修正。",
                }[metric_name],
            })

    strengths = [f"{METRIC_LABELS[name]}表现稳定（{score:.1f}）。" for name, score in scores.items() if score >= STRENGTH_SCORE_THRESHOLD]
    weaknesses = [f"{METRIC_LABELS[name]}需要加强（{score:.1f}）。" for name, score in scores.items() if score < ISSUE_SCORE_THRESHOLD]
    actions = [item["correction"] for item in issue_segments]
    return {
        "status": "ready",
        "reference_analysis_id": reference_analysis_id,
        "practice_video_id": practice_video_id,
        **scores,
        "overall_score": overall,
        "metric_weights": METRIC_WEIGHTS,
        "issue_segments": issue_segments,
        "strengths": strengths,
        "weaknesses": weaknesses,
        "improvement_actions": list(dict.fromkeys(actions))[:5],
        "signal_summary": {
            "practice_roi_source": "user_initialized_opencv_tracker",
            "tracking_coverage": track.tracking_coverage,
            "background_motion_coverage": track.background_motion_coverage,
            "sample_count": len(samples),
            "stability_residual_rms": round(residual_rms, 6),
        },
        "warnings": ["规则评分使用二维 ROI 与背景光流，不代表真实三维摄影机位姿。", *track.warnings],
        "provenance": {
            "source": "cpu_rule_based_practice_scoring",
            "uses_practice_video_signals": True,
            "practice_roi_source": "user_initialized_opencv_tracker",
            "is_real_inference": False,
            "is_real_training": False,
            "is_3d_camera_reconstruction": False,
        },
    }
