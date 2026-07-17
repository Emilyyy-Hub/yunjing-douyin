from __future__ import annotations

import math
from typing import Any

from app.analysis_tasks.schemas import AnalysisResultManifest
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

# Real CPU reference-to-practice comparison thresholds.  These constants are
# intentionally named and fixed so a missing signal can never be hidden by
# reweighting the remaining metrics.
REAL_COMPARISON_SAMPLE_COUNT = 24
REAL_MIN_TRACKING_COVERAGE = 0.70
REAL_MIN_PATH_POINTS = 3
REAL_MIN_BACKGROUND_PAIRS = 2
STABILITY_REFERENCE_ALLOWANCE = 0.002
STABILITY_ERROR_LIMIT = 0.018
CENTER_PATH_ERROR_LIMIT = 0.35
SCALE_CURVE_ERROR_LIMIT = 0.50
DIRECTION_ERROR_LIMIT = 1.0
DIRECTION_STATIC_DISPLACEMENT_TOLERANCE = 0.002
RHYTHM_CURVE_ERROR_LIMIT = 1.25
JITTER_ISSUE_THRESHOLD = 0.018
CENTER_ISSUE_THRESHOLD = 0.12
SCALE_ISSUE_THRESHOLD = 0.22
DIRECTION_COSINE_ISSUE_THRESHOLD = 0.0
RHYTHM_RATIO_FAST_THRESHOLD = 1.45
RHYTHM_RATIO_SLOW_THRESHOLD = 0.55
ACCELERATION_ISSUE_ALLOWANCE = 0.20
REAL_ISSUE_MERGE_GAP_SECONDS = 0.5
REAL_ISSUE_MIN_DURATION_SECONDS = 0.2
SUPPORTED_REAL_ISSUE_TYPES = frozenset({
    "excessive_jitter",
    "subject_off_target",
    "scale_change_mismatch",
    "wrong_movement_direction",
    "rhythm_too_fast",
    "rhythm_too_slow",
    "abrupt_acceleration",
    "tracking_signal_degraded",
})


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


def _real_provenance() -> dict[str, Any]:
    return {
        "reference_source": "user_video",
        "practice_source": "user_video",
        "tracking_method": "cpu_opencv_mil_tracker",
        "motion_analysis_method": "cpu_opencv_optical_flow_ransac_rule_based_motion_analysis",
        "scoring_method": "deterministic_cpu_rule_based_reference_comparison",
        "description": "CPU OpenCV 与确定性规则评分，不是 AI 视觉模型评分。",
        "uses_external_model": False,
        "is_mock": False,
        "is_vggt": False,
        "is_3dgs": False,
    }


def _real_unavailable(
    reference_analysis_id: str,
    practice_video_id: str,
    missing: list[str],
    warnings: list[str],
    *,
    reason_code: str = "required_signals_unavailable",
) -> dict[str, Any]:
    return {
        "status": "score_unavailable",
        "reason_code": reason_code,
        "missing_signals": sorted(set(missing)),
        "explanation": "参考视频与练习视频的必需信号无法可靠比较，因此未生成任何分数。",
        "suggested_action": "请确认真实参考结果可用，重新选择练习主体 ROI，并使用清晰的 3～10 秒片段重试。",
        "reference_analysis_id": reference_analysis_id,
        "practice_video_id": practice_video_id,
        "overall_score": None,
        "stability_score": None,
        "subject_centering_score": None,
        "subject_scale_score": None,
        "movement_direction_score": None,
        "rhythm_score": None,
        "metric_weights": METRIC_WEIGHTS,
        "scoring_evidence": {},
        "issue_segments": [],
        "strengths": [],
        "weaknesses": [],
        "improvement_actions": [],
        "provenance": _real_provenance(),
        "warnings": warnings,
        "errors": [{"code": reason_code, "missing_signals": sorted(set(missing))}],
    }


def _finite_numbers(values: Any, minimum: int = 1) -> list[float] | None:
    if not isinstance(values, list) or len(values) < minimum:
        return None
    converted: list[float] = []
    for value in values:
        if not isinstance(value, (int, float)) or not math.isfinite(float(value)):
            return None
        converted.append(float(value))
    return converted


def _valid_path(value: Any) -> list[dict[str, float]] | None:
    if not isinstance(value, list) or len(value) < REAL_MIN_PATH_POINTS:
        return None
    path: list[dict[str, float]] = []
    previous_time: float | None = None
    for item in value:
        if not isinstance(item, dict):
            return None
        numbers = [item.get(key) for key in ("t", "x", "y", "z")]
        if any(not isinstance(number, (int, float)) or not math.isfinite(float(number)) for number in numbers):
            return None
        current = {key: float(item[key]) for key in ("t", "x", "y", "z")}
        if previous_time is not None and current["t"] <= previous_time:
            return None
        previous_time = current["t"]
        path.append(current)
    return path


def _extract_real_signals(manifest: AnalysisResultManifest | None, side: str) -> tuple[dict[str, Any] | None, list[str]]:
    missing: list[str] = []
    if manifest is None:
        return None, [f"{side}_analysis_result"]
    if manifest.data_mode.value != "user_video_real":
        missing.append(f"{side}_user_video_source")
    outputs = manifest.outputs
    motion = outputs.get("motion_analysis")
    provenance = outputs.get("motion_analysis_provenance")
    tracking = outputs.get("tracking_summary")
    roi_track = outputs.get("roi_track")
    subject_path = _valid_path(outputs.get("subject_path"))
    camera_path = _valid_path(outputs.get("camera_path"))
    if not isinstance(motion, dict) or motion.get("status") != "ready":
        missing.append(f"{side}_motion_analysis")
    if not isinstance(provenance, dict) or provenance.get("source") != "user_video" or provenance.get("is_mock") is not False:
        missing.append(f"{side}_verified_user_video_provenance")
    if not isinstance(tracking, dict) or tracking.get("status") != "tracking_completed":
        missing.append(f"{side}_tracking_result")
    elif not isinstance(tracking.get("tracking_coverage"), (int, float)) or float(tracking["tracking_coverage"]) < REAL_MIN_TRACKING_COVERAGE:
        missing.append(f"{side}_tracking_coverage")
    if subject_path is None:
        missing.append(f"{side}_subject_path")
    if camera_path is None:
        missing.append(f"{side}_camera_path")
    if not isinstance(roi_track, list) or len(roi_track) < REAL_MIN_PATH_POINTS:
        missing.append(f"{side}_roi_track")

    signals = motion.get("motion_signals") if isinstance(motion, dict) else None
    features = signals.get("subject_features") if isinstance(signals, dict) else None
    pairs = signals.get("background_motion_pairs") if isinstance(signals, dict) else None
    centers = features.get("centers") if isinstance(features, dict) else None
    areas = _finite_numbers(features.get("areas"), REAL_MIN_PATH_POINTS) if isinstance(features, dict) else None
    speeds = _finite_numbers(features.get("smoothed_speed"), REAL_MIN_PATH_POINTS) if isinstance(features, dict) else None
    accelerations = _finite_numbers(features.get("smoothed_acceleration"), REAL_MIN_PATH_POINTS) if isinstance(features, dict) else None
    if not isinstance(centers, list) or len(centers) < REAL_MIN_PATH_POINTS or any(
        not isinstance(point, list) or len(point) != 2 or any(not isinstance(number, (int, float)) for number in point)
        for point in centers
    ):
        missing.append(f"{side}_subject_centers")
    if areas is None:
        missing.append(f"{side}_subject_areas")
    if speeds is None:
        missing.append(f"{side}_speed_curve")
    if accelerations is None:
        missing.append(f"{side}_acceleration_curve")
    valid_pairs = [pair for pair in pairs if isinstance(pair, dict) and pair.get("valid")] if isinstance(pairs, list) else []
    if len(valid_pairs) < REAL_MIN_BACKGROUND_PAIRS:
        missing.append(f"{side}_background_motion")
    if missing:
        return None, missing
    return {
        "motion": motion,
        "tracking": tracking,
        "roi_track": roi_track,
        "subject_path": subject_path,
        "camera_path": camera_path,
        "centers": [[float(number) for number in point] for point in centers],
        "areas": areas,
        "speeds": speeds,
        "accelerations": accelerations,
        "background_pairs": valid_pairs,
    }, []


def _resample_scalar(values: list[float], count: int = REAL_COMPARISON_SAMPLE_COUNT) -> list[float]:
    return _resample(values, count)


def _resample_xy(values: list[list[float]], count: int = REAL_COMPARISON_SAMPLE_COUNT) -> list[tuple[float, float]]:
    return list(zip(_resample_scalar([point[0] for point in values], count), _resample_scalar([point[1] for point in values], count)))


def _resample_path(path: list[dict[str, float]], count: int = REAL_COMPARISON_SAMPLE_COUNT) -> list[tuple[float, float, float]]:
    return list(zip(
        _resample_scalar([point["x"] for point in path], count),
        _resample_scalar([point["y"] for point in path], count),
        _resample_scalar([point["z"] for point in path], count),
    ))


def _curve_rms(left: list[float], right: list[float]) -> float:
    return math.sqrt(sum((a - b) ** 2 for a, b in zip(left, right)) / len(left))


def _background_jitter(pairs: list[dict[str, Any]]) -> list[float]:
    values: list[float] = []
    for pair in pairs:
        raw_x = float(pair.get("horizontal_translation", pair.get("smoothed_horizontal_translation", 0.0)))
        raw_y = float(pair.get("vertical_translation", pair.get("smoothed_vertical_translation", 0.0)))
        smooth_x = float(pair.get("smoothed_horizontal_translation", raw_x))
        smooth_y = float(pair.get("smoothed_vertical_translation", raw_y))
        residual = float(pair.get("residual_jitter", 0.0))
        values.append(math.hypot(raw_x - smooth_x, raw_y - smooth_y) + residual)
    return values


def _severity(ratio: float) -> str:
    if ratio >= 2.0:
        return "high"
    if ratio >= 1.25:
        return "medium"
    return "low"


def _merge_real_issues(samples: list[dict[str, Any]], clip_end: float) -> list[dict[str, Any]]:
    merged: list[dict[str, Any]] = []
    for sample in sorted(samples, key=lambda item: (item["start_time"], item["issue_type"])):
        start = max(0.0, min(clip_end, float(sample["start_time"])))
        end = max(start, min(clip_end, float(sample["end_time"])))
        sample = {**sample, "start_time": round(start, 3), "end_time": round(end, 3)}
        if merged and merged[-1]["issue_type"] == sample["issue_type"] and start - merged[-1]["end_time"] <= REAL_ISSUE_MERGE_GAP_SECONDS:
            merged[-1]["end_time"] = sample["end_time"]
            merged[-1]["severity"] = max((merged[-1]["severity"], sample["severity"]), key=("low", "medium", "high").index)
            merged[-1]["evidence"] = sample["evidence"]
        else:
            merged.append(sample)
    return merged


def _issue(
    timestamp: float,
    clip_end: float,
    issue_type: str,
    ratio: float,
    explanation: str,
    evidence: dict[str, Any],
    correction: str,
) -> dict[str, Any]:
    if issue_type not in SUPPORTED_REAL_ISSUE_TYPES:
        raise ValueError("unsupported real practice issue type")
    return {
        "start_time": timestamp,
        "end_time": min(clip_end, timestamp + REAL_ISSUE_MIN_DURATION_SECONDS),
        "issue_type": issue_type,
        "severity": _severity(ratio),
        "explanation": explanation,
        "evidence": evidence,
        "correction": correction,
    }


def score_real_cpu_practice(
    reference_analysis_id: str,
    practice_video_id: str,
    reference: AnalysisResultManifest | None,
    practice: AnalysisResultManifest,
) -> dict[str, Any]:
    """Compare two verified user-video CPU analyses without Mock fallback."""
    reference_signals, reference_missing = _extract_real_signals(reference, "reference")
    practice_signals, practice_missing = _extract_real_signals(practice, "practice")
    warnings = [
        "评分比较的是归一化二维 OpenCV 信号，不是真实三维摄影机位姿测量。",
        "本结果由确定性 CPU 规则生成，不使用外部模型或 AI 视觉模型。",
    ]
    missing = [*reference_missing, *practice_missing]
    if reference is not None and reference.analysis_id != reference_analysis_id:
        missing.append("reference_analysis_id_binding")
    preprocessing = practice.outputs.get("video_preprocessing")
    if not isinstance(preprocessing, dict) or preprocessing.get("video_id") != practice_video_id:
        missing.append("practice_video_id_binding")
    if missing or reference_signals is None or practice_signals is None:
        return _real_unavailable(reference_analysis_id, practice_video_id, missing, warnings)

    ref = reference_signals
    current = practice_signals
    clip_end = float(current["subject_path"][-1]["t"])
    if clip_end <= 0:
        return _real_unavailable(reference_analysis_id, practice_video_id, ["practice_timestamp_range"], warnings, reason_code="invalid_timestamps")

    reference_jitter = _background_jitter(ref["background_pairs"])
    practice_jitter = _background_jitter(current["background_pairs"])
    reference_jitter_rms = math.sqrt(sum(value * value for value in reference_jitter) / len(reference_jitter))
    practice_jitter_rms = math.sqrt(sum(value * value for value in practice_jitter) / len(practice_jitter))
    excess_jitter = max(0.0, practice_jitter_rms - reference_jitter_rms - STABILITY_REFERENCE_ALLOWANCE)
    stability_score = _clamp_score(100 * (1 - excess_jitter / STABILITY_ERROR_LIMIT))

    reference_centers = _resample_xy(ref["centers"])
    practice_centers = _resample_xy(current["centers"])
    center_errors = [math.hypot(a[0] - b[0], a[1] - b[1]) for a, b in zip(practice_centers, reference_centers)]
    center_rms = math.sqrt(sum(value * value for value in center_errors) / len(center_errors))
    subject_centering_score = _clamp_score(100 * (1 - center_rms / CENTER_PATH_ERROR_LIMIT))

    reference_scale = _resample_scalar([math.log(max(value, 1e-9) / max(ref["areas"][0], 1e-9)) for value in ref["areas"]])
    practice_scale = _resample_scalar([math.log(max(value, 1e-9) / max(current["areas"][0], 1e-9)) for value in current["areas"]])
    scale_errors = [abs(a - b) for a, b in zip(practice_scale, reference_scale)]
    scale_rms = _curve_rms(practice_scale, reference_scale)
    subject_scale_score = _clamp_score(100 * (1 - scale_rms / SCALE_CURVE_ERROR_LIMIT))

    ref_subject = _resample_path(ref["subject_path"])
    practice_subject = _resample_path(current["subject_path"])
    ref_camera = _resample_path(ref["camera_path"])
    practice_camera = _resample_path(current["camera_path"])
    direction_errors: list[float] = []
    direction_cosines: list[float] = []
    for reference_curve, practice_curve in ((ref_subject, practice_subject), (ref_camera, practice_camera)):
        for ref_a, ref_b, cur_a, cur_b in zip(reference_curve, reference_curve[1:], practice_curve, practice_curve[1:]):
            ref_delta = tuple(b - a for a, b in zip(ref_a[:2], ref_b[:2]))
            cur_delta = tuple(b - a for a, b in zip(cur_a[:2], cur_b[:2]))
            ref_length = math.sqrt(sum(value * value for value in ref_delta))
            cur_length = math.sqrt(sum(value * value for value in cur_delta))
            if ref_length <= DIRECTION_STATIC_DISPLACEMENT_TOLERANCE and cur_length <= DIRECTION_STATIC_DISPLACEMENT_TOLERANCE:
                cosine = 1.0
            elif ref_length <= DIRECTION_STATIC_DISPLACEMENT_TOLERANCE or cur_length <= DIRECTION_STATIC_DISPLACEMENT_TOLERANCE:
                cosine = -1.0
            else:
                cosine = max(-1.0, min(1.0, sum(a * b for a, b in zip(ref_delta, cur_delta)) / (ref_length * cur_length)))
            direction_cosines.append(cosine)
            direction_errors.append((1 - cosine) / 2)
    direction_error = sum(direction_errors) / len(direction_errors)
    movement_direction_score = _clamp_score(100 * (1 - direction_error / DIRECTION_ERROR_LIMIT))

    reference_speed = _resample_scalar(_normalize_curve(ref["speeds"]))
    practice_speed = _resample_scalar(_normalize_curve(current["speeds"]))
    reference_acceleration = _resample_scalar(_normalize_curve([abs(value) for value in ref["accelerations"]]))
    practice_acceleration = _resample_scalar(_normalize_curve([abs(value) for value in current["accelerations"]]))
    speed_error = _curve_rms(practice_speed, reference_speed)
    acceleration_error = _curve_rms(practice_acceleration, reference_acceleration)
    rhythm_error = 0.7 * speed_error + 0.3 * acceleration_error
    rhythm_score = _clamp_score(100 * (1 - rhythm_error / RHYTHM_CURVE_ERROR_LIMIT))

    scores = {
        "stability_score": stability_score,
        "subject_centering_score": subject_centering_score,
        "subject_scale_score": subject_scale_score,
        "movement_direction_score": movement_direction_score,
        "rhythm_score": rhythm_score,
    }
    overall = round(sum(scores[name] * weight for name, weight in METRIC_WEIGHTS.items()), 1)
    sample_times = [clip_end * index / (REAL_COMPARISON_SAMPLE_COUNT - 1) for index in range(REAL_COMPARISON_SAMPLE_COUNT)]
    issues: list[dict[str, Any]] = []
    for index, value in enumerate(practice_jitter):
        if value > JITTER_ISSUE_THRESHOLD:
            timestamp = clip_end * (index + 1) / max(len(practice_jitter), 1)
            issues.append(_issue(timestamp, clip_end, "excessive_jitter", value / JITTER_ISSUE_THRESHOLD, "背景高频运动超过抖动阈值。", {"observed_jitter": round(value, 6), "threshold": JITTER_ISSUE_THRESHOLD}, "保留目标低频运镜趋势，同时缩短步幅并让手肘贴近身体。"))
    for timestamp, value in zip(sample_times, center_errors):
        if value > CENTER_ISSUE_THRESHOLD:
            issues.append(_issue(timestamp, clip_end, "subject_off_target", value / CENTER_ISSUE_THRESHOLD, "练习视频中的主体位置偏离参考构图路线。", {"normalized_center_error": round(value, 6), "threshold": CENTER_ISSUE_THRESHOLD}, "以参考主体位置为构图目标，减少过度追随和反复修正。"))
    for timestamp, value in zip(sample_times, scale_errors):
        if value > SCALE_ISSUE_THRESHOLD:
            issues.append(_issue(timestamp, clip_end, "scale_change_mismatch", value / SCALE_ISSUE_THRESHOLD, "主体大小变化与参考推拉趋势不一致。", {"log_area_curve_error": round(value, 6), "threshold": SCALE_ISSUE_THRESHOLD}, "调整与主体的距离，让 ROI 面积按相同方向和近似速率变化。"))
    local_cosines = direction_cosines[: REAL_COMPARISON_SAMPLE_COUNT - 1]
    for timestamp, cosine in zip(sample_times[1:], local_cosines):
        if cosine < DIRECTION_COSINE_ISSUE_THRESHOLD:
            issues.append(_issue(timestamp, clip_end, "wrong_movement_direction", 1 + abs(cosine), "练习片段的局部移动方向与参考路线相反。", {"direction_cosine": round(cosine, 6), "minimum": DIRECTION_COSINE_ISSUE_THRESHOLD}, "先空走一遍参考路线，再在拍摄时保持相同移动方向。"))
    for timestamp, practice_value, reference_value in zip(sample_times, practice_speed, reference_speed):
        ratio = practice_value / max(reference_value, 1e-6)
        if reference_value > 0.1 and ratio > RHYTHM_RATIO_FAST_THRESHOLD:
            issues.append(_issue(timestamp, clip_end, "rhythm_too_fast", ratio / RHYTHM_RATIO_FAST_THRESHOLD, "练习运动快于对齐后的参考节奏。", {"speed_ratio": round(ratio, 6), "threshold": RHYTHM_RATIO_FAST_THRESHOLD}, "放慢这一阶段，并为受控减速预留时间。"))
        elif reference_value > 0.1 and ratio < RHYTHM_RATIO_SLOW_THRESHOLD:
            issues.append(_issue(timestamp, clip_end, "rhythm_too_slow", RHYTHM_RATIO_SLOW_THRESHOLD / max(ratio, 1e-6), "练习运动慢于对齐后的参考节奏。", {"speed_ratio": round(ratio, 6), "threshold": RHYTHM_RATIO_SLOW_THRESHOLD}, "保持路线和构图目标不变，逐步提高移动速度。"))
    for timestamp, practice_value, reference_value in zip(sample_times, practice_acceleration, reference_acceleration):
        if practice_value > reference_value + ACCELERATION_ISSUE_ALLOWANCE:
            excess = practice_value - reference_value
            issues.append(_issue(timestamp, clip_end, "abrupt_acceleration", excess / ACCELERATION_ISSUE_ALLOWANCE, "加速度变化比参考片段更突兀。", {"normalized_acceleration_excess": round(excess, 6), "allowance": ACCELERATION_ISSUE_ALLOWANCE}, "把动作拆分为起步、匀速和减速三段，并平滑衔接。"))
    first_timestamp = float(current["roi_track"][0].get("timestamp", 0.0))
    for item in current["roi_track"]:
        if item.get("tracking_status") != "tracked":
            timestamp = max(0.0, float(item.get("timestamp", first_timestamp)) - first_timestamp)
            issues.append(_issue(timestamp, clip_end, "tracking_signal_degraded", 1.5, "该时间段内主体跟踪器失去了可靠的 ROI 信号。", {"frame_index": item.get("frame_index"), "tracking_status": item.get("tracking_status")}, "选择更清晰、对比更强的主体或更短片段，并重新初始化 ROI。"))
    issue_segments = _merge_real_issues(issues, clip_end)

    scoring_evidence = {
        "stability_score": {"signals": ["background_motion_pairs", "residual_jitter"], "formula": "reference-adjusted high-frequency jitter RMS", "reference_rms": round(reference_jitter_rms, 6), "practice_rms": round(practice_jitter_rms, 6)},
        "subject_centering_score": {"signals": ["motion_signals.subject_features.centers"], "formula": "aligned normalized center-path RMS error", "rms_error": round(center_rms, 6)},
        "subject_scale_score": {"signals": ["motion_signals.subject_features.areas"], "formula": "aligned log ROI-area curve RMS error", "rms_error": round(scale_rms, 6)},
        "movement_direction_score": {"signals": ["subject_path", "camera_path"], "formula": "mean local 2D route-direction cosine error", "mean_error": round(direction_error, 6)},
        "rhythm_score": {"signals": ["smoothed_speed", "smoothed_acceleration"], "formula": "70% normalized speed-curve error + 30% normalized acceleration-curve error", "speed_rms_error": round(speed_error, 6), "acceleration_rms_error": round(acceleration_error, 6)},
    }
    strengths = [f"{METRIC_LABELS[name]}与参考匹配良好（{score:.1f}）。" for name, score in scores.items() if score >= STRENGTH_SCORE_THRESHOLD]
    weaknesses = [f"{METRIC_LABELS[name]}需要加强（{score:.1f}）。" for name, score in scores.items() if score < ISSUE_SCORE_THRESHOLD]
    actions = list(dict.fromkeys(item["correction"] for item in issue_segments))[:5]
    return {
        "status": "ready",
        "reference_analysis_id": reference_analysis_id,
        "practice_video_id": practice_video_id,
        **scores,
        "overall_score": overall,
        "metric_weights": METRIC_WEIGHTS,
        "scoring_evidence": scoring_evidence,
        "issue_segments": issue_segments,
        "strengths": strengths,
        "weaknesses": weaknesses,
        "improvement_actions": actions,
        "provenance": _real_provenance(),
        "warnings": warnings,
        "errors": [],
    }
