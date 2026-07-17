from fastapi import APIRouter, BackgroundTasks, HTTPException, status

from app.analysis_tasks.repository import ResultResourceMissingError, TaskNotFoundError, TaskPathError
from app.analysis_tasks.schemas import (
    AnalysisResultManifest,
    AnalysisTaskError,
    AnalysisTaskStatusResponse,
    CreateAnalysisTaskRequest,
    CreateAnalysisTaskResponse,
    SubmitSubjectRoiRequest,
    TaskErrorCode,
    TaskStage,
)
from app.analysis_tasks.service import RoiSubmissionConflictError, RoiSubmissionValidationError, build_default_task_service


router = APIRouter(prefix="/api/analyze", tags=["analysis"])
task_service = build_default_task_service()


def _http_error(status_code: int, error: AnalysisTaskError) -> HTTPException:
    return HTTPException(status_code=status_code, detail=error.model_dump(mode="json"))


def _not_found() -> HTTPException:
    return _http_error(
        status.HTTP_404_NOT_FOUND,
        AnalysisTaskError(
            code=TaskErrorCode.TASK_NOT_FOUND,
            message="分析任务不存在。",
            stage=TaskStage.CREATED,
            retryable=False,
        ),
    )


@router.post("", response_model=CreateAnalysisTaskResponse, status_code=status.HTTP_202_ACCEPTED)
def create_analysis_task(
    request: CreateAnalysisTaskRequest,
    background_tasks: BackgroundTasks,
) -> CreateAnalysisTaskResponse:
    record = task_service.create(request)
    background_tasks.add_task(task_service.execute, record.analysis_id)
    return CreateAnalysisTaskResponse(analysis_id=record.analysis_id, status=record.status)


@router.get("/{analysis_id}", response_model=AnalysisTaskStatusResponse)
def get_analysis_task(analysis_id: str) -> AnalysisTaskStatusResponse:
    try:
        record = task_service.get(analysis_id)
    except (TaskNotFoundError, TaskPathError) as exc:
        raise _not_found() from exc
    return AnalysisTaskStatusResponse.from_record(record)


@router.get("/{analysis_id}/result", response_model=AnalysisResultManifest)
def get_analysis_result(analysis_id: str) -> AnalysisResultManifest:
    try:
        return task_service.get_result(analysis_id)
    except (TaskNotFoundError, TaskPathError) as exc:
        raise _not_found() from exc
    except ResultResourceMissingError as exc:
        try:
            task = task_service.get(analysis_id)
            stage = task.stage
        except (TaskNotFoundError, TaskPathError):
            raise _not_found() from exc
        raise _http_error(
            status.HTTP_409_CONFLICT,
            AnalysisTaskError(
                code=TaskErrorCode.RESULT_NOT_READY,
                message="分析结果尚未准备好。",
                stage=stage,
                retryable=True,
            ),
        ) from exc


@router.post("/{analysis_id}/roi", response_model=AnalysisTaskStatusResponse, status_code=status.HTTP_202_ACCEPTED)
def submit_subject_roi(
    analysis_id: str,
    request: SubmitSubjectRoiRequest,
    background_tasks: BackgroundTasks,
) -> AnalysisTaskStatusResponse:
    try:
        task = task_service.submit_roi(analysis_id, request)
    except (TaskNotFoundError, TaskPathError) as exc:
        raise _not_found() from exc
    except RoiSubmissionConflictError as exc:
        raise _http_error(
            status.HTTP_409_CONFLICT,
            AnalysisTaskError(
                code=TaskErrorCode.ROI_CONFLICT,
                message=str(exc),
                stage=TaskStage.AWAITING_ROI,
                retryable=False,
            ),
        ) from exc
    except RoiSubmissionValidationError as exc:
        raise _http_error(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            AnalysisTaskError(
                code=TaskErrorCode.ROI_INVALID,
                message=str(exc),
                stage=TaskStage.VALIDATING_ROI,
                retryable=False,
            ),
        ) from exc
    background_tasks.add_task(task_service.track_subject, analysis_id)
    return AnalysisTaskStatusResponse.from_record(task)
