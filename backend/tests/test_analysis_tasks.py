import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from fastapi import BackgroundTasks, HTTPException
from pydantic import ValidationError

from app.analysis_tasks.repository import (
    AnalysisTaskRepository,
    InvalidTaskTransitionError,
    ResultResourceMissingError,
    TaskPathError,
)
from app.analysis_tasks.schemas import (
    AnalysisResultManifest,
    AnalysisTaskError,
    CreateAnalysisTaskRequest,
    ResultArtifact,
    ResultStatus,
    TaskErrorCode,
    TaskProvenance,
    TaskStage,
    TaskStatus,
)
from app.analysis_tasks.service import AnalysisTaskService
from app.gaussian.schemas import GaussianDataMode
from app.api import analyze as analyze_api


VIDEO_ID = "video_0123456789ab"


class AnalysisTaskApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory(prefix="yunjing_tasks_test_")
        self.processed_root = Path(self.temporary.name) / "processed"
        self.repository = AnalysisTaskRepository(self.processed_root)
        self.service = AnalysisTaskService(self.repository)
        self.original_service = analyze_api.task_service
        analyze_api.task_service = self.service

    def tearDown(self) -> None:
        analyze_api.task_service = self.original_service
        self.temporary.cleanup()

    @staticmethod
    def _request(data_mode: GaussianDataMode = GaussianDataMode.MOCK) -> dict:
        return {
            "video_id": VIDEO_ID,
            "start_time": 0,
            "end_time": 4,
            "roi": {"x": 0.1, "y": 0.1, "width": 0.5, "height": 0.5},
            "question": "这个镜头怎么拍？",
            "data_mode": data_mode.value,
            "requested_outputs": ["analysis_result"],
        }

    def _create_pending(self, data_mode: GaussianDataMode = GaussianDataMode.MOCK):
        return self.service.create(CreateAnalysisTaskRequest.model_validate(self._request(data_mode)))

    def test_create_returns_202_and_unique_analysis_ids(self) -> None:
        first_background = BackgroundTasks()
        second_background = BackgroundTasks()
        first = analyze_api.create_analysis_task(CreateAnalysisTaskRequest.model_validate(self._request()), first_background)
        second = analyze_api.create_analysis_task(CreateAnalysisTaskRequest.model_validate(self._request()), second_background)
        route = next(route for route in analyze_api.router.routes if route.path == "/api/analyze" and "POST" in route.methods)

        self.assertEqual(route.status_code, 202)
        self.assertNotEqual(first.analysis_id, second.analysis_id)
        self.assertEqual(first.status, TaskStatus.PENDING)
        self.assertEqual(len(first_background.tasks), 1)

    def test_unknown_task_returns_structured_404(self) -> None:
        with self.assertRaises(HTTPException) as raised:
            analyze_api.get_analysis_task("analysis_ffffffffffffffffffffffff")

        self.assertEqual(raised.exception.status_code, 404)
        self.assertEqual(raised.exception.detail["code"], "task_not_found")

    def test_status_and_stage_only_advance_legally(self) -> None:
        task = self._create_pending()
        self.repository.transition(task.analysis_id, status=TaskStatus.RUNNING, stage=TaskStage.QUEUED, progress=10)
        with self.assertRaises(InvalidTaskTransitionError):
            self.repository.transition(task.analysis_id, status=TaskStatus.PENDING, stage=TaskStage.CREATED, progress=10)
        with self.assertRaises(InvalidTaskTransitionError):
            self.repository.transition(task.analysis_id, status=TaskStatus.RUNNING, stage=TaskStage.CREATED, progress=20)

    def test_progress_cannot_decrease(self) -> None:
        task = self._create_pending()
        self.repository.transition(task.analysis_id, status=TaskStatus.RUNNING, stage=TaskStage.QUEUED, progress=20)
        with self.assertRaisesRegex(InvalidTaskTransitionError, "cannot decrease"):
            self.repository.transition(task.analysis_id, status=TaskStatus.RUNNING, stage=TaskStage.ANALYZING_CAMERA, progress=19)

    def test_succeeded_task_cannot_return_to_running(self) -> None:
        task = self._create_pending()
        completed = self.service.execute(task.analysis_id)
        self.assertEqual(completed.status, TaskStatus.SUCCEEDED)
        with self.assertRaises(InvalidTaskTransitionError):
            self.repository.transition(completed.analysis_id, status=TaskStatus.RUNNING, stage=TaskStage.COMPLETED, progress=100)

    def test_unfinished_result_returns_result_not_ready(self) -> None:
        task = self._create_pending()
        with self.assertRaises(HTTPException) as raised:
            analyze_api.get_analysis_result(task.analysis_id)

        self.assertEqual(raised.exception.status_code, 409)
        self.assertEqual(raised.exception.detail["code"], "result_not_ready")

    def test_failed_task_never_returns_ready_result(self) -> None:
        task = self._create_pending(GaussianDataMode.USER_VIDEO_REAL)
        failed = self.service.execute(task.analysis_id)

        self.assertEqual(failed.status, TaskStatus.FAILED)
        self.assertEqual(failed.result_status, ResultStatus.INVALID)
        self.assertIsNone(failed.result_manifest)
        self.assertFalse(self.repository.result_path(task.analysis_id).exists())

    def test_mock_result_truthfulness_and_safe_manifest(self) -> None:
        task = self._create_pending()
        completed = self.service.execute(task.analysis_id)
        status_response = analyze_api.get_analysis_task(task.analysis_id)
        result = analyze_api.get_analysis_result(task.analysis_id)

        self.assertEqual(completed.result_status, ResultStatus.READY)
        self.assertEqual(status_response.status, TaskStatus.SUCCEEDED)
        self.assertEqual(status_response.progress, 100)
        self.assertEqual(result.data_mode, GaussianDataMode.MOCK)
        self.assertFalse(result.provenance.is_real_inference)
        self.assertFalse(result.provenance.is_real_training)
        self.assertFalse(result.provenance.is_user_video)
        self.assertNotIn(str(self.processed_root), result.model_dump_json())
        self.assertNotRegex(result.model_dump_json(), r"[A-Za-z]:[\\/]")

    def test_succeeded_can_report_partial_for_missing_requested_outputs(self) -> None:
        request = self._request()
        request["requested_outputs"] = ["analysis_result", "gaussian_model"]
        task = self.service.create(CreateAnalysisTaskRequest.model_validate(request))
        completed = self.service.execute(task.analysis_id)

        self.assertEqual(completed.status, TaskStatus.SUCCEEDED)
        self.assertEqual(completed.result_status, ResultStatus.PARTIAL)
        self.assertTrue(any("gaussian_model" in warning for warning in completed.warnings))

    def test_missing_artifact_cannot_be_persisted_as_ready(self) -> None:
        task = self._create_pending()
        manifest = AnalysisResultManifest(
            analysis_id=task.analysis_id,
            result_status=ResultStatus.READY,
            data_mode=GaussianDataMode.MOCK,
            requested_outputs=["analysis_result"],
            outputs={"analysis_result": {}},
            artifacts=[ResultArtifact(name="missing", status=ResultStatus.READY, url="/processed/missing/result.json")],
            provenance=TaskProvenance(
                source="synthetic_test_fixture",
                data_mode=GaussianDataMode.MOCK,
                is_real_inference=False,
                is_real_training=False,
                is_user_video=False,
                is_current_upload_result=False,
            ),
            warnings=[],
            generated_at=datetime.now(timezone.utc),
        )
        with self.assertRaises(ResultResourceMissingError):
            self.repository.save_result(manifest)
        self.assertFalse(self.repository.result_path(task.analysis_id).exists())

    def test_public_sample_unavailable_never_succeeds(self) -> None:
        request = self._request(GaussianDataMode.PUBLIC_SAMPLE)
        request.pop("video_id")
        request["scene_id"] = "missing-licensed-scene"
        task = self.service.create(CreateAnalysisTaskRequest.model_validate(request))
        failed = self.service.execute(task.analysis_id)

        self.assertEqual(failed.status, TaskStatus.FAILED)
        self.assertEqual(failed.error.code, TaskErrorCode.SAMPLE_UNAVAILABLE)
        self.assertIsNone(failed.result_manifest)

    def test_real_runtime_unavailable_does_not_fallback_to_mock(self) -> None:
        for mode in (GaussianDataMode.OFFLINE_REAL_SAMPLE, GaussianDataMode.USER_VIDEO_REAL):
            with self.subTest(mode=mode):
                task = self._create_pending(mode)
                failed = self.service.execute(task.analysis_id)
                self.assertEqual(failed.status, TaskStatus.FAILED)
                self.assertEqual(failed.error.code, TaskErrorCode.RUNTIME_UNAVAILABLE)
                self.assertEqual(failed.data_mode, mode)
                self.assertNotEqual(failed.provenance.source, "built_in_mock_analysis")

    def test_task_persists_and_can_be_reloaded(self) -> None:
        task = self._create_pending()
        reloaded = AnalysisTaskRepository(self.processed_root).get(task.analysis_id)

        self.assertEqual(reloaded, task)
        self.assertTrue(self.repository.task_path(task.analysis_id).is_file())

    def test_running_task_is_recovered_as_interrupted(self) -> None:
        task = self._create_pending()
        self.repository.transition(task.analysis_id, status=TaskStatus.RUNNING, stage=TaskStage.ANALYZING_CAMERA, progress=25)
        restarted = AnalysisTaskRepository(self.processed_root)

        self.assertEqual(restarted.recover_interrupted(), [task.analysis_id])
        recovered = restarted.get(task.analysis_id)
        self.assertEqual(recovered.status, TaskStatus.FAILED)
        self.assertEqual(recovered.error.code, TaskErrorCode.TASK_INTERRUPTED)
        self.assertEqual(recovered.progress, 25)

    def test_path_escape_is_rejected(self) -> None:
        with self.assertRaises(TaskPathError):
            self.repository.get("../outside")
        with self.assertRaises(HTTPException) as raised:
            analyze_api.get_analysis_task("../outside")
        self.assertEqual(raised.exception.status_code, 404)

    def test_result_manifest_rejects_local_absolute_paths(self) -> None:
        task = self._create_pending()
        with self.assertRaises(ValidationError):
            AnalysisResultManifest(
                analysis_id=task.analysis_id,
                result_status=ResultStatus.READY,
                data_mode=GaussianDataMode.MOCK,
                requested_outputs=["analysis_result"],
                outputs={"analysis_result": {"debug_path": "E:\\private\\result.json"}},
                artifacts=[],
                provenance=TaskProvenance(
                    source="synthetic_test_fixture",
                    data_mode=GaussianDataMode.MOCK,
                    is_real_inference=False,
                    is_real_training=False,
                    is_user_video=False,
                    is_current_upload_result=False,
                ),
                warnings=[],
                generated_at=datetime.now(timezone.utc),
            )

    def test_task_json_does_not_store_large_result_payload(self) -> None:
        task = self._create_pending()
        self.service.execute(task.analysis_id)
        payload = json.loads(self.repository.task_path(task.analysis_id).read_text(encoding="utf-8"))

        self.assertIsInstance(payload["result_manifest"], str)
        self.assertNotIn("outputs", payload)
        self.assertNotIn("camera_to_world", json.dumps(payload))


if __name__ == "__main__":
    unittest.main()
