from __future__ import annotations

import math
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from app.analysis_tasks.schemas import RoiInput, TaskProvenance


MIN_REAL_COACHING_CONFIDENCE = 0.55
MIN_COACHING_PATH_POINTS = 2
MIN_VALID_BACKGROUND_PAIRS = 1
COMPOSITION_TOLERANCE_MIN = 0.06
COMPOSITION_TOLERANCE_MAX = 0.18
COMPOSITION_STABILITY_MULTIPLIER = 2.5
HIGH_RESIDUAL_JITTER_THRESHOLD = 0.006
HIGH_ACCELERATION_THRESHOLD = 0.08
ENDING_SLOWDOWN_RATIO = 0.20
MIN_ENDING_SLOWDOWN_SECONDS = 0.5

CPU_MOTION_TYPES = {"push_in", "pull_out", "lateral_follow", "static_camera"}


COACHING_BY_MOTION: dict[str, dict[str, Any]] = {
    "推镜头": {
        "subject_scale_change": "increase",
        "movement_direction": "camera_forward",
        "speed_and_rhythm": "缓慢起步，保持匀速推进，在结束前平顺减速。",
        "shooting_steps": [
            "站在主体正前方并预留向前移动的安全通道。",
            "双手持机，将主体放在目标构图区后开始录制。",
            "用小步匀速靠近主体，保持手机高度和朝向稳定。",
            "到达目标景别前平顺减速，不要突然停机。",
        ],
        "common_mistakes": ["推进时步幅过大造成上下颠簸", "只用数码变焦代替真实移动", "结束时突然停止"],
    },
    "拉镜头": {
        "subject_scale_change": "decrease",
        "movement_direction": "camera_backward",
        "speed_and_rhythm": "先确认后方路线，再匀速后退并在结束前减速。",
        "shooting_steps": [
            "先检查身后地面和障碍物，必要时让同伴引导。",
            "从较近景别开始，双手持机锁定主体位置。",
            "用小步匀速后退，让主体逐渐变小并露出环境。",
            "到达目标范围后平顺减速并保持构图。",
        ],
        "common_mistakes": ["未确认退路就倒退拍摄", "后退速度忽快忽慢", "主体偏离目标构图区"],
    },
    "横移跟拍": {
        "subject_scale_change": "stable",
        "movement_direction": "lateral_follow",
        "speed_and_rhythm": "与主体同向、同速移动，起步和停止都保持缓和。",
        "shooting_steps": [
            "与主体保持相对固定的侧向距离并确认横移路线。",
            "让主体进入目标构图区后开始录制。",
            "身体侧向小步移动，速度与主体保持一致。",
            "持续检查主体大小和前方空间，结束前平顺减速。",
        ],
        "common_mistakes": ["摄影者速度与主体不一致", "横移时手机左右摆动", "主体大小变化过大"],
    },
    "固定机位": {
        "subject_scale_change": "stable",
        "movement_direction": "camera_static",
        "speed_and_rhythm": "摄影机保持静止，让主体运动形成节奏。",
        "shooting_steps": [
            "选择稳定支撑点并预先确定主体的进入和离开位置。",
            "将主体放入目标构图区，锁定手机高度和朝向。",
            "录制时保持摄影机不动，不追随主体进行补偿。",
            "主体完成动作后再停止录制，保留短暂停顿。",
        ],
        "common_mistakes": ["固定镜头中频繁追随主体", "手持机位持续微抖", "没有为主体路线预留空间"],
    },
}


def _composition_target(roi: RoiInput | None) -> dict[str, Any]:
    if roi is None:
        return {
            "center_x": 0.5,
            "center_y": 0.5,
            "tolerance_x": 0.16,
            "tolerance_y": 0.16,
            "description": "主体中心保持在画面中央目标区域。",
        }
    center_x = roi.x + roi.width / 2
    center_y = roi.y + roi.height / 2
    return {
        "center_x": round(center_x, 4),
        "center_y": round(center_y, 4),
        "tolerance_x": round(max(0.08, min(0.2, roi.width * 0.35)), 4),
        "tolerance_y": round(max(0.08, min(0.2, roi.height * 0.35)), 4),
        "description": "以参考视频首帧 ROI 中心为目标构图区，练习时保持相近留白。",
    }


def build_motion_coaching(
    analysis_result: dict[str, Any],
    roi: RoiInput | None,
    provenance: TaskProvenance,
) -> dict[str, Any]:
    motion_type = str(analysis_result.get("shot_type", ""))
    template = COACHING_BY_MOTION.get(motion_type, COACHING_BY_MOTION["固定机位"])
    is_mock = provenance.data_mode.value == "mock"
    warnings = ["教学内容由确定性规则根据运镜类型、ROI 和路线生成。"]
    if is_mock:
        warnings.append("参考运镜和路线来自 Mock，不是 VGGT、3DGS 或真实三维摄影机分析。")
    return {
        "status": "ready",
        "motion_type": motion_type,
        "confidence": float(analysis_result.get("confidence", 0)),
        "subject_route": analysis_result.get("subject_path", []),
        "camera_route": analysis_result.get("camera_path", []),
        "composition_target": _composition_target(roi),
        "subject_scale_change": template["subject_scale_change"],
        "movement_direction": template["movement_direction"],
        "speed_and_rhythm": template["speed_and_rhythm"],
        "shooting_steps": template["shooting_steps"],
        "common_mistakes": template["common_mistakes"],
        "equipment_tips": [
            "优先使用 1 倍主摄，避免练习过程中切换镜头。",
            "双手持机、手肘贴近身体；有小型三脚架时可作为固定支撑。",
        ],
        "safety_notes": [analysis_result.get("safety_warning", "拍摄前检查移动路线和周围行人。")],
        "evidence": {
            "source": "mock_template",
            "classification_confidence": float(analysis_result.get("confidence", 0)),
        },
        "provenance": {
            "source": provenance.source,
            "data_mode": provenance.data_mode.value,
            "is_mock": is_mock,
            "is_rule_based_coaching": True,
            "coaching_method": "deterministic_rule_based_coaching",
            "is_real_inference": provenance.is_real_inference,
            "is_real_training": provenance.is_real_training,
        },
        "warnings": warnings,
    }


def _real_provenance(analysis_id: str, video_id: str | None, data_mode: str) -> dict[str, Any]:
    return {
        "source": "user_video",
        "analysis_id": analysis_id,
        "video_id": video_id,
        "data_mode": data_mode,
        "motion_analysis_method": "cpu_opencv_rule_based_motion_analysis",
        "coaching_method": "deterministic_rule_based_coaching",
        "subject_path_source": "tracked_roi_centers",
        "camera_path_source": "estimated_2d_background_motion",
        "is_mock": False,
        "is_vggt": False,
        "is_3dgs": False,
        "uses_external_model": False,
    }


def _coaching_unavailable(
    analysis_id: str,
    video_id: str | None,
    data_mode: str,
    motion_analysis: dict[str, Any],
    subject_path: list[dict[str, Any]],
    camera_path: list[dict[str, Any]],
    missing_signals: list[str],
    reason_code: str,
    warnings: list[str],
) -> dict[str, Any]:
    return {
        "status": "coaching_unavailable",
        "reason_code": reason_code,
        "missing_signals": missing_signals,
        "explanation": "当前真实二维运镜信号不足以生成可追溯的拍摄教学，系统未使用 Mock 文案补齐。",
        "suggested_action": "请重新选择主体清晰、背景纹理充足且运动连续的 3～10 秒片段，并重新框选主体。",
        "motion_type": motion_analysis.get("motion_type", "unavailable"),
        "confidence": float(motion_analysis.get("confidence", 0) or 0),
        "subject_route": subject_path,
        "camera_route": camera_path,
        "composition_target": motion_analysis.get("composition_target"),
        "subject_scale_change": motion_analysis.get("subject_scale_change"),
        "movement_direction": motion_analysis.get("movement_direction", "unavailable"),
        "speed_and_rhythm": motion_analysis.get("speed_and_rhythm", {}),
        "shooting_steps": [],
        "common_mistakes": [],
        "equipment_tips": [],
        "safety_notes": [],
        "evidence": {},
        "provenance": _real_provenance(analysis_id, video_id, data_mode),
        "warnings": warnings,
    }


def _composition_from_signals(motion_analysis: dict[str, Any]) -> dict[str, Any]:
    target = motion_analysis["composition_target"]
    stability = abs(float(motion_analysis["subject_center_stability"]))
    tolerance = round(max(
        COMPOSITION_TOLERANCE_MIN,
        min(COMPOSITION_TOLERANCE_MAX, stability * COMPOSITION_STABILITY_MULTIPLIER),
    ), 4)
    return {
        "center_x": round(float(target["center_x"]), 4),
        "center_y": round(float(target["center_y"]), 4),
        "tolerance_x": tolerance,
        "tolerance_y": tolerance,
        "description": f"将主体中心保持在 ({float(target['center_x']):.2f}, {float(target['center_y']):.2f}) 附近，允许约 ±{tolerance:.2f} 的二维归一化偏差。",
    }


def _real_evidence(motion_analysis: dict[str, Any], camera_path: list[dict[str, Any]]) -> dict[str, Any]:
    signals = motion_analysis["motion_signals"]
    features = signals["subject_features"]
    centers = features["centers"]
    start_center = centers[0]
    end_center = centers[-1]
    dx = float(end_center[0]) - float(start_center[0])
    dy = float(end_center[1]) - float(start_center[1])
    scale_change = float(motion_analysis["subject_scale_change"])
    background = motion_analysis["background_translation"]
    rhythm = motion_analysis["speed_and_rhythm"]
    camera_dx = float(camera_path[-1]["x"]) - float(camera_path[0]["x"])
    camera_dy = float(camera_path[-1]["y"]) - float(camera_path[0]["y"])
    return {
        "subject_center_displacement": {
            "start": [round(float(start_center[0]), 6), round(float(start_center[1]), 6)],
            "end": [round(float(end_center[0]), 6), round(float(end_center[1]), 6)],
            "dx": round(dx, 6),
            "dy": round(dy, 6),
            "distance": round((dx * dx + dy * dy) ** 0.5, 6),
        },
        "subject_scale": {
            "log_area_change": round(scale_change, 6),
            "area_ratio": round(math.exp(scale_change), 6),
        },
        "background_motion": {
            "horizontal_translation": round(float(background["x"]), 6),
            "vertical_translation": round(float(background["y"]), 6),
            "log_scale_change": round(float(motion_analysis["background_scale_change"]), 6),
            "rotation_radians": round(float(motion_analysis["background_rotation_radians"]), 6),
            "valid_pair_ratio": round(float(signals["valid_background_pair_ratio"]), 6),
        },
        "estimated_camera_route_displacement": {
            "dx": round(camera_dx, 6),
            "dy": round(camera_dy, 6),
        },
        "speed_and_acceleration": {
            "mean_subject_speed": round(float(rhythm["mean_subject_speed"]), 6),
            "peak_subject_speed": round(float(rhythm["peak_subject_speed"]), 6),
            "mean_absolute_acceleration": round(float(rhythm["mean_absolute_acceleration"]), 6),
        },
        "residual_jitter": round(float(motion_analysis["residual_jitter"]), 6),
        "classification": {
            "motion_type": motion_analysis["motion_type"],
            "rule_confidence": round(float(motion_analysis["confidence"]), 4),
            "classification_margin": round(float(motion_analysis["classification_margin"]), 6),
            "rule_scores": motion_analysis["rule_scores"],
        },
    }


def _shooting_guidance(
    motion_type: str,
    duration: float,
    composition: dict[str, Any],
    evidence: dict[str, Any],
    movement_direction: str,
) -> tuple[list[str], list[str], list[str]]:
    scale_percent = abs((evidence["subject_scale"]["area_ratio"] - 1) * 100)
    background = evidence["background_motion"]
    center = evidence["subject_center_displacement"]
    rhythm = evidence["speed_and_acceleration"]
    slowdown = max(MIN_ENDING_SLOWDOWN_SECONDS, duration * ENDING_SLOWDOWN_RATIO)
    target = f"({composition['center_x']:.2f}, {composition['center_y']:.2f})"
    pace = rhythm["mean_subject_speed"]
    jitter = evidence["residual_jitter"]
    acceleration = rhythm["mean_absolute_acceleration"]

    if motion_type == "push_in":
        steps = [
            f"以主体中心 {target} 为初始构图，先确认前方至少可连续移动 {duration:.1f} 秒。",
            f"双手持机向主体前进，使主体面积在全片中约增加 {scale_percent:.1f}%；参考主体平均二维速度 {pace:.3f}/秒控制步幅。",
            f"推进时把主体中心限制在目标点 ±{composition['tolerance_x']:.2f} 内，并保持背景累计缩放趋势 {background['log_scale_change']:+.3f}。",
            f"在最后 {slowdown:.1f} 秒逐步减速并稳定收尾；参考平均绝对加速度 {acceleration:.3f}/秒²，避免突然停机。",
        ]
        mistakes = ["主体面积增幅与参考信号不一致", "推进过程中主体中心超出目标容差", "最后阶段没有减速导致画面突停"]
        safety = ["推进前清理前方路线，避免只盯屏幕而碰撞主体或障碍物。"]
    elif motion_type == "pull_out":
        steps = [
            f"从主体中心 {target} 的较近构图开始，先检查可安全后退 {duration:.1f} 秒的完整路线。",
            f"面向主体小步后退，使主体面积约减少 {scale_percent:.1f}%；参考平均二维速度 {pace:.3f}/秒保持连续移动。",
            f"后退时保持主体中心在目标点 ±{composition['tolerance_x']:.2f} 内，并让背景缩放趋势接近 {background['log_scale_change']:+.3f}。",
            f"最后 {slowdown:.1f} 秒平顺减速，停稳后再结束录制；全程由同伴观察后方障碍物。",
        ]
        mistakes = ["未检查退路就开始倒退", "主体缩小比例与参考信号差异过大", "倒退时横向偏移破坏构图"]
        safety = ["后退拍摄必须先清空路线，优先安排同伴引导，禁止在楼梯、车道或边缘区域倒退。"]
    elif motion_type == "lateral_follow":
        side = "向右" if movement_direction == "right" else "向左"
        steps = [
            f"在主体侧面建立中心 {target} 的构图，并确认{side}横移路线可持续 {duration:.1f} 秒。",
            f"摄影者{side}小步跟随，复现背景水平累计运动 {background['horizontal_translation']:+.3f}，同时保持主体平均二维速度约 {pace:.3f}/秒。",
            f"用主体中心累计偏移 dx={center['dx']:+.3f}、dy={center['dy']:+.3f} 检查跟随距离，将偏差控制在 ±{composition['tolerance_x']:.2f}。",
            f"最后 {slowdown:.1f} 秒同步降低横移速度，停止后保持构图片刻再结束录制。",
        ]
        mistakes = ["摄影者横移方向与背景趋势相反", "跟随距离变化导致主体中心漂移", "横移速度忽快忽慢"]
        safety = [f"横移前检查{side}地面和行人，移动时保留周边视野，不要只看手机屏幕。"]
    else:
        steps = [
            f"将手机固定在稳定支撑面，把主体中心预置在 {target}，计划连续录制 {duration:.1f} 秒。",
            f"保持机位不动，以背景累计平移 x={background['horizontal_translation']:+.3f}、y={background['vertical_translation']:+.3f} 作为稳定度参照。",
            f"让主体按真实二维位移 dx={center['dx']:+.3f}、dy={center['dy']:+.3f} 完成走位，不用转动手机追随补偿。",
            f"主体动作结束后继续保持机位 {slowdown:.1f} 秒，再停止录制，避免触碰手机造成收尾抖动。",
        ]
        mistakes = ["固定镜头中途追随主体", "没有为主体真实位移预留构图空间", "触碰手机导致开头或收尾抖动"]
        safety = ["确认支架和手机放置牢固，不要占用通道或把设备放在易跌落边缘。"]

    if jitter >= HIGH_RESIDUAL_JITTER_THRESHOLD:
        mistakes.append(f"参考画面残差抖动为 {jitter:.4f}，练习时未额外控制手部微抖")
    if acceleration >= HIGH_ACCELERATION_THRESHOLD:
        mistakes.append(f"参考加速度变化为 {acceleration:.3f}/秒²，起停过猛会进一步放大节奏突变")
    return steps, mistakes, safety


def build_real_cpu_motion_coaching(
    analysis_id: str,
    video_id: str | None,
    data_mode: str,
    outputs: dict[str, Any],
    warnings: list[str],
) -> dict[str, Any]:
    motion_analysis = outputs.get("motion_analysis")
    subject_path = outputs.get("subject_path")
    camera_path = outputs.get("camera_path")
    motion_provenance = outputs.get("motion_analysis_provenance")
    roi_track = outputs.get("roi_track")
    tracking_summary = outputs.get("tracking_summary")
    tracking_provenance = outputs.get("tracking_provenance")
    selected_roi = outputs.get("selected_roi")
    preprocessing = outputs.get("video_preprocessing")
    missing: list[str] = []
    if data_mode != "user_video_real":
        missing.append("user_cpu_data_mode")
    if not isinstance(motion_analysis, dict):
        motion_analysis = {}
        missing.append("motion_analysis")
    if not isinstance(subject_path, list) or len(subject_path) < MIN_COACHING_PATH_POINTS:
        subject_path = subject_path if isinstance(subject_path, list) else []
        missing.append("subject_path")
    if not isinstance(camera_path, list) or len(camera_path) < MIN_COACHING_PATH_POINTS:
        camera_path = camera_path if isinstance(camera_path, list) else []
        missing.append("camera_path")
    if not isinstance(roi_track, list) or not roi_track:
        missing.append("roi_track")
    if not isinstance(tracking_summary, dict) or tracking_summary.get("status") != "tracking_completed":
        missing.append("tracking_summary")
    if (
        not isinstance(tracking_provenance, dict)
        or tracking_provenance.get("source") != "user_video"
        or tracking_provenance.get("roi_source") != "user_selected"
        or tracking_provenance.get("is_mock") is not False
    ):
        missing.append("verified_tracking_provenance")
    if (
        not isinstance(selected_roi, dict)
        or selected_roi.get("analysis_id") != analysis_id
        or selected_roi.get("video_id") != video_id
    ):
        missing.append("analysis_video_roi_binding")
    if not isinstance(preprocessing, dict) or preprocessing.get("video_id") != video_id:
        missing.append("video_preprocessing_binding")
    expected_provenance = (
        isinstance(motion_provenance, dict)
        and motion_provenance.get("source") == "user_video"
        and motion_provenance.get("analysis_method") == "cpu_opencv_rule_based_motion_analysis"
        and motion_provenance.get("roi_method") == "cpu_opencv_tracker"
        and motion_provenance.get("is_mock") is False
    )
    if not expected_provenance:
        missing.append("verified_user_video_provenance")

    signals = motion_analysis.get("motion_signals")
    if not isinstance(signals, dict):
        missing.append("motion_signals")
    else:
        features = signals.get("subject_features")
        if not isinstance(features, dict) or len(features.get("centers", [])) < MIN_COACHING_PATH_POINTS:
            missing.append("subject_features")
        valid_pairs = [pair for pair in signals.get("background_motion_pairs", []) if isinstance(pair, dict) and pair.get("valid")]
        if len(valid_pairs) < MIN_VALID_BACKGROUND_PAIRS:
            missing.append("valid_background_motion")

    confidence = float(motion_analysis.get("confidence", 0) or 0)
    motion_type = str(motion_analysis.get("motion_type", "unavailable"))
    required_fields = (
        "composition_target", "subject_scale_change", "movement_direction", "speed_and_rhythm",
        "background_translation", "background_scale_change", "background_rotation_radians",
        "residual_jitter", "classification_margin", "rule_scores",
    )
    missing.extend(field for field in required_fields if field not in motion_analysis)
    missing = list(dict.fromkeys(missing))
    if motion_analysis.get("status") != "ready" or motion_type not in CPU_MOTION_TYPES:
        return _coaching_unavailable(
            analysis_id, video_id, data_mode, motion_analysis, subject_path, camera_path, missing,
            str(motion_analysis.get("reason_code") or "motion_analysis_unavailable"), warnings,
        )
    if confidence < MIN_REAL_COACHING_CONFIDENCE:
        return _coaching_unavailable(
            analysis_id, video_id, data_mode, motion_analysis, subject_path, camera_path,
            [*missing, "minimum_rule_confidence"], "low_rule_confidence", warnings,
        )
    if missing:
        return _coaching_unavailable(
            analysis_id, video_id, data_mode, motion_analysis, subject_path, camera_path,
            missing, "required_motion_signals_missing", warnings,
        )

    composition = _composition_from_signals(motion_analysis)
    evidence = _real_evidence(motion_analysis, camera_path)
    duration = max(0.0, float(subject_path[-1]["t"]) - float(subject_path[0]["t"]))
    coaching_direction = str(motion_analysis["movement_direction"])
    if motion_type == "lateral_follow":
        coaching_direction = "right" if evidence["estimated_camera_route_displacement"]["dx"] > 0 else "left"
    steps, mistakes, safety = _shooting_guidance(
        motion_type, duration, composition, evidence, coaching_direction,
    )
    jitter = evidence["residual_jitter"]
    equipment = [
        "使用 1 倍主摄并锁定焦段，避免练习过程中切换镜头或用数码变焦改变尺度信号。",
        (
            f"参考残差抖动为 {jitter:.4f}，建议使用小型稳定器或双手贴身持机。"
            if jitter >= HIGH_RESIDUAL_JITTER_THRESHOLD
            else f"参考残差抖动为 {jitter:.4f}，双手持机并将手肘贴近身体即可先完成练习。"
        ),
    ]
    coaching_warnings = list(dict.fromkeys([
        *warnings,
        "教学只基于二维图像信号和规则，不包含深度、相机内外参或真实三维摄影机路线。",
        "复杂环绕、显著旋转、多主体和遮挡场景不在当前确定性教学范围内。",
    ]))
    return {
        "status": "ready",
        "motion_type": motion_type,
        "confidence": confidence,
        "subject_route": subject_path,
        "camera_route": camera_path,
        "composition_target": composition,
        "subject_scale_change": motion_analysis["subject_scale_change"],
        "movement_direction": coaching_direction,
        "speed_and_rhythm": {
            **motion_analysis["speed_and_rhythm"],
            "duration_seconds": round(duration, 4),
            "summary": f"全片 {duration:.1f} 秒，主体平均二维速度 {evidence['speed_and_acceleration']['mean_subject_speed']:.3f}/秒，平均绝对加速度 {evidence['speed_and_acceleration']['mean_absolute_acceleration']:.3f}/秒²。",
        },
        "shooting_steps": steps,
        "common_mistakes": mistakes,
        "equipment_tips": equipment,
        "safety_notes": safety,
        "evidence": evidence,
        "provenance": _real_provenance(analysis_id, video_id, data_mode),
        "warnings": coaching_warnings,
    }
