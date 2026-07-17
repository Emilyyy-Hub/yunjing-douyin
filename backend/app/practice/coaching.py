from __future__ import annotations

from typing import Any

from app.analysis_tasks.schemas import RoiInput, TaskProvenance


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
        "provenance": {
            "source": provenance.source,
            "data_mode": provenance.data_mode.value,
            "is_mock": is_mock,
            "is_rule_based_coaching": True,
            "is_real_inference": provenance.is_real_inference,
            "is_real_training": provenance.is_real_training,
        },
        "warnings": warnings,
    }
