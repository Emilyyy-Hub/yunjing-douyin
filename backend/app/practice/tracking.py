from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.analysis_tasks.schemas import RoiInput


PRACTICE_FRAME_INTERVAL_SECONDS = 0.2
MAX_PRACTICE_FRAMES = 50
MIN_TRACKING_COVERAGE = 0.65
MIN_BACKGROUND_MOTION_COVERAGE = 0.5
MIN_BACKGROUND_FEATURES = 8
MAX_BACKGROUND_FEATURES = 160
OPTICAL_FLOW_QUALITY_LEVEL = 0.01
OPTICAL_FLOW_MIN_DISTANCE_PIXELS = 7


@dataclass
class PracticeTrackResult:
    status: str
    samples: list[dict[str, float]] = field(default_factory=list)
    tracking_coverage: float = 0.0
    background_motion_coverage: float = 0.0
    missing_signals: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def _tracker_factory(cv2: Any) -> Any | None:
    constructors = [
        getattr(cv2, "TrackerMIL_create", None),
        getattr(getattr(cv2, "legacy", None), "TrackerMIL_create", None),
    ]
    for constructor in constructors:
        if constructor:
            return constructor()
    return None


def _background_motion(cv2: Any, previous: Any, current: Any, roi_box: tuple[float, float, float, float]) -> tuple[float, float] | None:
    import numpy as np

    height, width = previous.shape[:2]
    x, y, roi_width, roi_height = roi_box
    mask = np.full(previous.shape, 255, dtype=np.uint8)
    x0 = max(0, int(x))
    y0 = max(0, int(y))
    x1 = min(width, int(x + roi_width))
    y1 = min(height, int(y + roi_height))
    mask[y0:y1, x0:x1] = 0
    points = cv2.goodFeaturesToTrack(
        previous,
        maxCorners=MAX_BACKGROUND_FEATURES,
        qualityLevel=OPTICAL_FLOW_QUALITY_LEVEL,
        minDistance=OPTICAL_FLOW_MIN_DISTANCE_PIXELS,
        mask=mask,
    )
    if points is None or len(points) < MIN_BACKGROUND_FEATURES:
        return None
    next_points, status, _ = cv2.calcOpticalFlowPyrLK(previous, current, points, None)
    if next_points is None or status is None:
        return None
    valid = status.reshape(-1) == 1
    if int(valid.sum()) < MIN_BACKGROUND_FEATURES:
        return None
    displacement = next_points[valid] - points[valid]
    median = np.median(displacement.reshape(-1, 2), axis=0)
    return float(median[0] / width), float(median[1] / height)


def track_practice_roi(
    frame_paths: list[Path],
    initial_roi: RoiInput,
    start_time: float,
    frame_interval: float = PRACTICE_FRAME_INTERVAL_SECONDS,
) -> PracticeTrackResult:
    try:
        import cv2
    except ImportError:
        return PracticeTrackResult(
            status="score_unavailable",
            missing_signals=["opencv_runtime"],
            warnings=["当前后端未安装 OpenCV CPU 运行时。"],
        )

    if len(frame_paths) < 2:
        return PracticeTrackResult(status="score_unavailable", missing_signals=["practice_frames"])
    first = cv2.imread(str(frame_paths[0]), cv2.IMREAD_COLOR)
    if first is None:
        return PracticeTrackResult(status="score_unavailable", missing_signals=["readable_practice_frames"])

    height, width = first.shape[:2]
    box = (
        int(round(initial_roi.x * width)),
        int(round(initial_roi.y * height)),
        int(round(initial_roi.width * width)),
        int(round(initial_roi.height * height)),
    )
    tracker = _tracker_factory(cv2)
    if tracker is None:
        return PracticeTrackResult(status="score_unavailable", missing_signals=["opencv_tracker"])
    initialized = tracker.init(first, box)
    if initialized is False:
        return PracticeTrackResult(status="score_unavailable", missing_signals=["initialized_practice_roi"])

    samples: list[dict[str, float]] = []
    successful_frames = 1
    background_frames = 0
    previous_gray = cv2.cvtColor(first, cv2.COLOR_BGR2GRAY)
    current_box = box

    def append_sample(index: int, tracked_box: tuple[float, float, float, float], motion: tuple[float, float] | None) -> None:
        x, y, box_width, box_height = tracked_box
        sample = {
            "t": round(start_time + index * frame_interval, 4),
            "x": max(0.0, min(1.0, x / width)),
            "y": max(0.0, min(1.0, y / height)),
            "width": max(0.0, min(1.0, box_width / width)),
            "height": max(0.0, min(1.0, box_height / height)),
        }
        if motion is not None:
            sample["background_dx"] = motion[0]
            sample["background_dy"] = motion[1]
        samples.append(sample)

    append_sample(0, current_box, (0.0, 0.0))
    background_frames += 1
    for index, frame_path in enumerate(frame_paths[1:MAX_PRACTICE_FRAMES], start=1):
        frame = cv2.imread(str(frame_path), cv2.IMREAD_COLOR)
        if frame is None:
            continue
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        motion = _background_motion(cv2, previous_gray, gray, current_box)
        ok, next_box = tracker.update(frame)
        previous_gray = gray
        if not ok:
            continue
        current_box = tuple(float(value) for value in next_box)
        x, y, box_width, box_height = current_box
        if box_width <= 1 or box_height <= 1 or x + box_width <= 0 or y + box_height <= 0 or x >= width or y >= height:
            continue
        successful_frames += 1
        if motion is not None:
            background_frames += 1
        append_sample(index, current_box, motion)

    total_frames = min(len(frame_paths), MAX_PRACTICE_FRAMES)
    tracking_coverage = successful_frames / total_frames
    background_coverage = background_frames / total_frames
    missing: list[str] = []
    if tracking_coverage < MIN_TRACKING_COVERAGE:
        missing.append("practice_roi_track_coverage")
    if background_coverage < MIN_BACKGROUND_MOTION_COVERAGE:
        missing.append("background_motion_track_coverage")
    return PracticeTrackResult(
        status="ready" if not missing else "score_unavailable",
        samples=samples,
        tracking_coverage=round(tracking_coverage, 4),
        background_motion_coverage=round(background_coverage, 4),
        missing_signals=missing,
        warnings=[] if not missing else ["练习视频跟踪有效覆盖率不足，未生成分数。"],
    )
