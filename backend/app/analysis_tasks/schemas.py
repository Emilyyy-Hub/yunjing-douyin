from __future__ import annotations

import re
from datetime import datetime
from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

from app.gaussian.schemas import GaussianDataMode


ANALYSIS_ID_PATTERN = re.compile(r"^analysis_[0-9a-f]{24}$")
VIDEO_ID_PATTERN = re.compile(r"^video_[0-9a-f]{12}$")
SCENE_ID_PATTERN = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")


class TaskStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    AWAITING_INPUT = "awaiting_input"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"


class TaskType(str, Enum):
    MOTION_ANALYSIS = "motion_analysis"
    PRACTICE_SCORING = "practice_scoring"


class TaskStage(str, Enum):
    CREATED = "created"
    QUEUED = "queued"
    VALIDATING_VIDEO = "validating_video"
    PROBING_VIDEO = "probing_video"
    CLIPPING_VIDEO = "clipping_video"
    EXTRACTING_FRAMES = "extracting_frames"
    AWAITING_ROI = "awaiting_roi"
    VALIDATING_ROI = "validating_roi"
    TRACKING_SUBJECT = "tracking_subject"
    TRACKING_COMPLETED = "tracking_completed"
    ANALYZING_MOTION = "analyzing_motion"
    MOTION_ANALYSIS_COMPLETED = "motion_analysis_completed"
    ANALYZING_CAMERA = "analyzing_camera"
    VALIDATING_SCENE_PACKAGE = "validating_scene_package"
    CONVERTING_COORDINATES = "converting_coordinates"
    PREPARING_3DGS_INPUT = "preparing_3dgs_input"
    PREPARING_RESULT = "preparing_result"
    COMPLETED = "completed"


TASK_STAGE_ORDER = {stage: index for index, stage in enumerate(TaskStage)}


class ResultStatus(str, Enum):
    UNAVAILABLE = "unavailable"
    PARTIAL = "partial"
    READY = "ready"
    INVALID = "invalid"


class TaskErrorCode(str, Enum):
    INPUT_UNAVAILABLE = "input_unavailable"
    RUNTIME_UNAVAILABLE = "runtime_unavailable"
    SAMPLE_UNAVAILABLE = "sample_unavailable"
    SCHEMA_INVALID = "schema_invalid"
    CONVENTION_UNVERIFIED = "convention_unverified"
    RESULT_NOT_READY = "result_not_ready"
    TASK_NOT_FOUND = "task_not_found"
    TASK_INTERRUPTED = "task_interrupted"
    INTERNAL_ERROR = "internal_error"
    VIDEO_NOT_FOUND = "video_not_found"
    VIDEO_INVALID = "video_invalid"
    CLIP_INVALID = "clip_invalid"
    FFMPEG_UNAVAILABLE = "ffmpeg_unavailable"
    FFPROBE_UNAVAILABLE = "ffprobe_unavailable"
    CLIPPING_FAILED = "clipping_failed"
    FRAME_EXTRACTION_FAILED = "frame_extraction_failed"
    OUTPUT_UNAVAILABLE = "output_unavailable"
    ROI_INVALID = "roi_invalid"
    ROI_CONFLICT = "roi_conflict"
    TRACKER_UNAVAILABLE = "tracker_unavailable"
    TRACKING_FAILED = "tracking_failed"
    MOTION_ANALYSIS_FAILED = "motion_analysis_failed"


class AnalysisTaskError(BaseModel):
    code: TaskErrorCode
    message: str = Field(min_length=1)
    stage: TaskStage
    retryable: bool
    details: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_public_error(self) -> "AnalysisTaskError":
        public_payload = f"{self.message} {self.details}"
        if re.search(r"(?:[A-Za-z]:[\\/]|file:/{1,3}|Traceback \(most recent call last\))", public_payload):
            raise ValueError("task errors cannot expose local paths or Python tracebacks")
        return self


class TaskProvenance(BaseModel):
    source: str = Field(min_length=1)
    data_mode: GaussianDataMode
    is_real_inference: bool
    is_real_training: bool
    is_user_video: bool
    is_current_upload_result: bool

    @model_validator(mode="after")
    def validate_truthfulness(self) -> "TaskProvenance":
        if self.data_mode in (GaussianDataMode.MOCK, GaussianDataMode.PUBLIC_SAMPLE) and (
            self.is_real_inference or self.is_real_training or self.is_user_video or self.is_current_upload_result
        ):
            raise ValueError("mock and public_sample provenance cannot claim a user real result")
        return self


class RoiInput(BaseModel):
    x: float = Field(ge=0, le=1)
    y: float = Field(ge=0, le=1)
    width: float = Field(gt=0, le=1)
    height: float = Field(gt=0, le=1)

    @model_validator(mode="after")
    def validate_bounds(self) -> "RoiInput":
        if self.x + self.width > 1 or self.y + self.height > 1:
            raise ValueError("roi must stay inside normalized image bounds")
        return self


class SubmitSubjectRoiRequest(RoiInput):
    video_id: str = Field(pattern=VIDEO_ID_PATTERN.pattern)
    frame_index: Literal[0]
    coordinate_space: str = Field(pattern=r"^normalized_top_left$")


class CreateAnalysisTaskRequest(BaseModel):
    task_type: TaskType = TaskType.MOTION_ANALYSIS
    video_id: str | None = None
    scene_id: str | None = None
    reference_analysis_id: str | None = None
    practice_video_id: str | None = None
    start_time: float | None = Field(default=None, ge=0)
    end_time: float | None = Field(default=None, gt=0)
    roi: RoiInput | None = None
    question: str | None = Field(default=None, max_length=2000)
    data_mode: GaussianDataMode = GaussianDataMode.MOCK
    requested_outputs: list[str] = Field(default_factory=lambda: ["analysis_result"], min_length=1)

    @model_validator(mode="after")
    def validate_request(self) -> "CreateAnalysisTaskRequest":
        if self.task_type == TaskType.PRACTICE_SCORING:
            if self.video_id or self.scene_id:
                raise ValueError("practice scoring binds practice_video_id instead of video_id or scene_id")
            if not self.reference_analysis_id or not ANALYSIS_ID_PATTERN.fullmatch(self.reference_analysis_id):
                raise ValueError("practice scoring requires a valid reference_analysis_id")
            if not self.practice_video_id or not VIDEO_ID_PATTERN.fullmatch(self.practice_video_id):
                raise ValueError("practice scoring requires a valid practice_video_id")
            if self.data_mode != GaussianDataMode.USER_VIDEO_REAL:
                raise ValueError("practice scoring requires user_video_real data_mode")
            if "practice_scoring" not in self.requested_outputs:
                raise ValueError("practice scoring must request practice_scoring output")
            if self.requested_outputs != ["practice_scoring"]:
                raise ValueError("practice scoring only supports the practice_scoring output")
            if self.roi is None:
                raise ValueError("practice scoring requires an initialized practice ROI")
        elif self.reference_analysis_id or self.practice_video_id:
            raise ValueError("motion analysis cannot bind practice scoring fields")

        if self.task_type == TaskType.PRACTICE_SCORING:
            bound_input_is_valid = True
        else:
            bound_input_is_valid = bool(self.video_id) != bool(self.scene_id)
        if not bound_input_is_valid:
            raise ValueError("exactly one of video_id or scene_id is required")
        if self.video_id and not VIDEO_ID_PATTERN.fullmatch(self.video_id):
            raise ValueError("video_id is invalid")
        if self.scene_id and not SCENE_ID_PATTERN.fullmatch(self.scene_id):
            raise ValueError("scene_id is invalid")
        if (self.start_time is None) != (self.end_time is None):
            raise ValueError("start_time and end_time must be provided together")
        if self.start_time is not None and self.end_time is not None:
            duration = self.end_time - self.start_time
            if duration < 3 or duration > 10:
                raise ValueError("analysis clip duration must be between 3 and 10 seconds")
        if self.task_type == TaskType.MOTION_ANALYSIS and self.data_mode == GaussianDataMode.PUBLIC_SAMPLE and not self.scene_id:
            raise ValueError("public_sample requires scene_id")
        if self.task_type == TaskType.MOTION_ANALYSIS and self.data_mode != GaussianDataMode.PUBLIC_SAMPLE and not self.video_id:
            raise ValueError("non-public analysis requires video_id")
        if self.task_type == TaskType.MOTION_ANALYSIS and self.data_mode == GaussianDataMode.USER_VIDEO_REAL:
            if self.start_time is None or self.end_time is None:
                raise ValueError("user_video_real preprocessing requires start_time and end_time")
        if len(set(self.requested_outputs)) != len(self.requested_outputs):
            raise ValueError("requested_outputs must be unique")
        if any(not item or len(item) > 64 or not re.fullmatch(r"[a-z][a-z0-9_]*", item) for item in self.requested_outputs):
            raise ValueError("requested_outputs contains an invalid name")
        return self


class AnalysisTaskRecord(BaseModel):
    analysis_id: str = Field(pattern=ANALYSIS_ID_PATTERN.pattern)
    status: TaskStatus
    stage: TaskStage
    progress: int = Field(ge=0, le=100)
    data_mode: GaussianDataMode
    task_type: TaskType = TaskType.MOTION_ANALYSIS
    video_id: str | None = None
    scene_id: str | None = None
    reference_analysis_id: str | None = None
    practice_video_id: str | None = None
    start_time: float | None = None
    end_time: float | None = None
    roi: RoiInput | None = None
    requested_outputs: list[str] = Field(min_length=1)
    result_status: ResultStatus
    result_manifest: str | None = None
    provenance: TaskProvenance
    warnings: list[str] = Field(default_factory=list)
    error: AnalysisTaskError | None = None
    created_at: datetime
    started_at: datetime | None = None
    updated_at: datetime
    finished_at: datetime | None = None

    @model_validator(mode="after")
    def validate_state(self) -> "AnalysisTaskRecord":
        if bool(self.video_id) == bool(self.scene_id):
            raise ValueError("task must bind exactly one video_id or scene_id")
        if self.task_type == TaskType.PRACTICE_SCORING:
            if self.video_id != self.practice_video_id or not self.reference_analysis_id or self.roi is None:
                raise ValueError("practice task bindings are incomplete")
        if self.result_manifest and (
            not self.result_manifest.startswith("/processed/tasks/")
            or "\\" in self.result_manifest
            or ".." in self.result_manifest.split("/")
        ):
            raise ValueError("result_manifest must be a safe processed task URL")
        if self.status == TaskStatus.SUCCEEDED:
            if self.stage != TaskStage.COMPLETED or self.progress != 100 or self.finished_at is None:
                raise ValueError("succeeded task must be completed at 100 percent")
            if self.result_status not in (ResultStatus.READY, ResultStatus.PARTIAL) or not self.result_manifest:
                raise ValueError("succeeded task requires a ready or partial result manifest")
        if self.status == TaskStatus.AWAITING_INPUT:
            if self.stage != TaskStage.AWAITING_ROI or self.progress != 50:
                raise ValueError("awaiting input task must stop at awaiting_roi and 50 percent")
            if self.result_status not in (ResultStatus.READY, ResultStatus.PARTIAL) or not self.result_manifest:
                raise ValueError("awaiting input task requires a readable preprocessing result")
        if self.status in (TaskStatus.FAILED, TaskStatus.CANCELLED):
            if self.finished_at is None:
                raise ValueError("terminal task must have finished_at")
            if self.result_status == ResultStatus.READY:
                raise ValueError("failed or cancelled task cannot expose a ready result")
        if self.status == TaskStatus.FAILED and self.error is None:
            raise ValueError("failed task requires a structured error")
        if self.result_status == ResultStatus.READY and not self.result_manifest:
            raise ValueError("ready result requires result_manifest")
        return self


class ResultArtifact(BaseModel):
    name: str = Field(min_length=1)
    status: ResultStatus
    url: str

    @model_validator(mode="after")
    def validate_url(self) -> "ResultArtifact":
        if not self.url.startswith("/processed/") or self.url.startswith("//") or "\\" in self.url or ".." in self.url.split("/"):
            raise ValueError("artifact URL must be a safe /processed relative URL")
        return self


def _contains_local_path(value: Any) -> bool:
    if isinstance(value, str):
        return bool(re.search(r"(?:^|[\s'\"])(?:[A-Za-z]:[\\/]|file:/{1,3})", value))
    if isinstance(value, dict):
        return any(_contains_local_path(item) for item in value.values())
    if isinstance(value, (list, tuple)):
        return any(_contains_local_path(item) for item in value)
    return False


class AnalysisResultManifest(BaseModel):
    schema_version: str = "1.0"
    analysis_id: str = Field(pattern=ANALYSIS_ID_PATTERN.pattern)
    result_status: ResultStatus
    data_mode: GaussianDataMode
    requested_outputs: list[str] = Field(min_length=1)
    outputs: dict[str, Any]
    artifacts: list[ResultArtifact] = Field(default_factory=list)
    provenance: TaskProvenance
    warnings: list[str] = Field(default_factory=list)
    errors: list[dict[str, Any]] = Field(default_factory=list)
    generated_at: datetime

    @model_validator(mode="after")
    def validate_result(self) -> "AnalysisResultManifest":
        if self.result_status not in (ResultStatus.READY, ResultStatus.PARTIAL):
            raise ValueError("persisted result manifest must be ready or partial")
        if _contains_local_path(self.model_dump(mode="python", exclude={"generated_at"})):
            raise ValueError("result manifest cannot expose a local absolute path")
        return self


class CreateAnalysisTaskResponse(BaseModel):
    analysis_id: str
    status: TaskStatus


class AnalysisTaskStatusResponse(BaseModel):
    analysis_id: str
    status: TaskStatus
    stage: TaskStage
    progress: int
    data_mode: GaussianDataMode
    task_type: TaskType
    video_id: str | None
    roi: RoiInput | None
    result_status: ResultStatus
    warnings: list[str]
    error: AnalysisTaskError | None
    updated_at: datetime

    @classmethod
    def from_record(cls, record: AnalysisTaskRecord) -> "AnalysisTaskStatusResponse":
        return cls(**record.model_dump(include=set(cls.model_fields)))
