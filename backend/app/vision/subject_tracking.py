from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

MIN_SUBJECT_TRACKING_COVERAGE = 0.70
MIN_ROI_SIDE_PIXELS = 8


class SubjectTrackingRuntimeError(RuntimeError):
    pass


class TrackerUnavailableError(SubjectTrackingRuntimeError):
    pass


@dataclass
class SubjectTrackingResult:
    status: str
    roi_track: list[dict[str, Any]]
    tracking_summary: dict[str, Any]
    provenance: dict[str, Any]
    warnings: list[str]


def create_cpu_tracker(cv2: Any) -> tuple[Any, str] | tuple[None, None]:
    """Reuse the repository's MIL tracker first, then compatible contrib trackers."""
    candidates = [
        (getattr(cv2, "TrackerMIL_create", None), "MIL"),
        (getattr(getattr(cv2, "legacy", None), "TrackerMIL_create", None), "MIL-legacy"),
        (getattr(cv2, "TrackerCSRT_create", None), "CSRT"),
        (getattr(getattr(cv2, "legacy", None), "TrackerCSRT_create", None), "CSRT-legacy"),
        (getattr(cv2, "TrackerKCF_create", None), "KCF"),
        (getattr(getattr(cv2, "legacy", None), "TrackerKCF_create", None), "KCF-legacy"),
    ]
    for constructor, name in candidates:
        if constructor is not None:
            return constructor(), name
    return None, None


def _normalized_bbox(box: tuple[float, float, float, float], width: int, height: int) -> dict[str, float] | None:
    x, y, box_width, box_height = box
    x0 = max(0.0, min(float(width), x))
    y0 = max(0.0, min(float(height), y))
    x1 = max(0.0, min(float(width), x + box_width))
    y1 = max(0.0, min(float(height), y + box_height))
    if x1 - x0 < 1 or y1 - y0 < 1:
        return None
    return {
        "x": round(x0 / width, 6),
        "y": round(y0 / height, 6),
        "width": round((x1 - x0) / width, 6),
        "height": round((y1 - y0) / height, 6),
    }


def track_subject_frames(
    frame_paths: list[Path],
    initial_roi: Any,
    start_time: float,
    frame_interval: float,
    on_progress: Callable[[int, int], None] | None = None,
) -> SubjectTrackingResult:
    try:
        import cv2
    except ImportError as exc:
        raise TrackerUnavailableError("OpenCV CPU 运行时不可用。") from exc
    if not frame_paths:
        raise SubjectTrackingRuntimeError("当前任务没有可用于主体跟踪的帧序列。")

    first = cv2.imread(str(frame_paths[0]), cv2.IMREAD_COLOR)
    if first is None:
        raise SubjectTrackingRuntimeError("当前任务的真实首帧无法读取。")
    height, width = first.shape[:2]
    pixel_box = (
        int(round(initial_roi.x * width)),
        int(round(initial_roi.y * height)),
        int(round(initial_roi.width * width)),
        int(round(initial_roi.height * height)),
    )
    tracker, tracker_name = create_cpu_tracker(cv2)
    if tracker is None or tracker_name is None:
        raise TrackerUnavailableError("当前 OpenCV 不包含可用的 CPU Tracker。")
    initialized = tracker.init(first, pixel_box)
    if initialized is False:
        raise SubjectTrackingRuntimeError("OpenCV Tracker 无法使用所选 ROI 初始化。")

    total = len(frame_paths)
    track: list[dict[str, Any]] = []
    first_bbox = _normalized_bbox(pixel_box, width, height)
    if first_bbox is None:
        raise SubjectTrackingRuntimeError("所选 ROI 无法转换为有效像素框。")
    track.append({"frame_index": 0, "timestamp": round(start_time, 4), "bbox": first_bbox, "tracking_status": "tracked"})
    if on_progress:
        on_progress(1, total)

    tracked_count = 1
    lost_count = 0
    current_lost_run = 0
    longest_lost_run = 0
    touches_boundary = False
    for index, frame_path in enumerate(frame_paths[1:], start=1):
        timestamp = round(start_time + index * frame_interval, 4)
        frame = cv2.imread(str(frame_path), cv2.IMREAD_COLOR)
        status = "invalid"
        bbox = None
        if frame is not None and frame.shape[:2] == (height, width):
            ok, next_box = tracker.update(frame)
            if ok:
                bbox = _normalized_bbox(tuple(float(value) for value in next_box), width, height)
                if bbox is not None:
                    status = "tracked"
        if status == "tracked":
            tracked_count += 1
            current_lost_run = 0
            touches_boundary = touches_boundary or bool(
                bbox["x"] <= 0 or bbox["y"] <= 0
                or bbox["x"] + bbox["width"] >= 1
                or bbox["y"] + bbox["height"] >= 1
            )
        else:
            if frame is not None:
                status = "lost"
            lost_count += 1
            current_lost_run += 1
            longest_lost_run = max(longest_lost_run, current_lost_run)
        track.append({"frame_index": index, "timestamp": timestamp, "bbox": bbox, "tracking_status": status})
        if on_progress:
            on_progress(index + 1, total)

    coverage = tracked_count / total
    status = "tracking_completed" if coverage >= MIN_SUBJECT_TRACKING_COVERAGE else "analysis_unavailable"
    warnings = ["当前仅生成真实二维 ROI 轨迹，尚未进行运镜分类和摄影机路线推断。"]
    if lost_count:
        warnings.append("部分视频帧未能持续跟踪到主体。")
    if touches_boundary:
        warnings.append("主体 ROI 到达画面边缘，主体可能部分离开画面。")
    if initial_roi.width * width < MIN_ROI_SIDE_PIXELS * 2 or initial_roi.height * height < MIN_ROI_SIDE_PIXELS * 2:
        warnings.append("所选 ROI 较小，跟踪稳定性可能降低。")
    if status == "analysis_unavailable":
        warnings.append("主体跟踪覆盖率低于 0.70，结果不可用于后续运镜分析。")
    summary = {
        "status": status,
        "reason_code": "insufficient_tracking_coverage" if status == "analysis_unavailable" else None,
        "total_frame_count": total,
        "tracked_frame_count": tracked_count,
        "lost_frame_count": lost_count,
        "tracking_coverage": round(coverage, 4),
        "minimum_tracking_coverage": MIN_SUBJECT_TRACKING_COVERAGE,
        "longest_lost_run": longest_lost_run,
        "tracker_name": tracker_name,
        "opencv_version": cv2.__version__,
    }
    provenance = {
        "source": "user_video",
        "analysis_method": "cpu_opencv_tracker",
        "tracker_name": tracker_name,
        "roi_source": "user_selected",
        "is_mock": False,
        "is_vggt": False,
        "is_3dgs": False,
    }
    return SubjectTrackingResult(status=status, roi_track=track, tracking_summary=summary, provenance=provenance, warnings=warnings)
