import asyncio
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi import UploadFile
from pydantic import ValidationError

from app.analysis_tasks.repository import AnalysisTaskRepository
from app.analysis_tasks.schemas import AnalysisTaskError, CreateAnalysisTaskRequest, ResultStatus, TaskErrorCode, TaskStage, TaskStatus
from app.analysis_tasks.service import AnalysisTaskService
from app.api.videos import upload_video
from app.gaussian.schemas import GaussianDataMode
from app.services import frame_extractor, video_storage
from app.services.frame_extractor import (
    FFmpegNotInstalledError,
    FrameExtractionError,
    ProcessingOutputError,
    VideoClipError,
)


class CpuVideoPreprocessingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.ffmpeg = frame_extractor._find_binary("ffmpeg")
        frame_extractor._find_binary("ffprobe")

    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp(prefix="yunjing_cpu_preprocessing_"))
        self.source_dir = self.root / "source"
        self.upload_dir = self.root / "uploads"
        self.processed_dir = self.root / "processed"
        self.source_dir.mkdir()
        self.upload_dir.mkdir()
        self.source_video = self.source_dir / "valid.mp4"
        self._generate_video(self.source_video, 5.0)
        self.path_patch = patch.multiple(frame_extractor, UPLOAD_DIR=self.upload_dir, PROCESSED_DIR=self.processed_dir)
        self.storage_patch = patch.object(video_storage, "UPLOAD_DIR", self.upload_dir)
        self.path_patch.start()
        self.storage_patch.start()
        self.repository = AnalysisTaskRepository(self.processed_dir)
        self.service = AnalysisTaskService(self.repository)

    def tearDown(self) -> None:
        self.storage_patch.stop()
        self.path_patch.stop()
        shutil.rmtree(self.root, ignore_errors=True)

    def _generate_video(self, path: Path, duration: float) -> None:
        subprocess.run(
            [
                self.ffmpeg, "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=160x120:rate=10",
                "-t", str(duration), "-c:v", "mpeg4", "-pix_fmt", "yuv420p", "-y", str(path),
            ],
            check=True,
        )

    def _request(self, video_id: str, *, start_time: float = 0, end_time: float = 4) -> CreateAnalysisTaskRequest:
        return CreateAnalysisTaskRequest(
            video_id=video_id,
            start_time=start_time,
            end_time=end_time,
            data_mode=GaussianDataMode.USER_VIDEO_REAL,
            requested_outputs=["video_preprocessing"],
        )

    def _store_source(self, video_id: str = "video_0123456789ab") -> str:
        shutil.copy2(self.source_video, self.upload_dir / f"{video_id}.mp4")
        return video_id

    def test_uploaded_mp4_is_bound_clipped_extracted_and_persisted(self) -> None:
        with self.source_video.open("rb") as stream:
            uploaded = asyncio.run(upload_video(UploadFile(file=stream, filename="valid.mp4", headers={"content-type": "video/mp4"})))

        preview_name = uploaded.preview_url.removeprefix("/uploads/")
        preview_path = self.upload_dir / preview_name
        self.assertEqual(uploaded.preview_url, f"/uploads/{uploaded.video_id}.preview.mp4")
        self.assertTrue(preview_path.is_file())
        self.assertEqual(frame_extractor.probe_video(preview_path)["codec"], "h264")
        self.assertNotRegex(uploaded.model_dump_json(), r"[A-Za-z]:[\\/]")

        request = self._request(uploaded.video_id)
        task = self.service.create(request)
        with patch.object(self.repository, "transition", wraps=self.repository.transition) as transitions:
            completed = self.service.execute(task.analysis_id)

        self.assertEqual(completed.status, TaskStatus.AWAITING_INPUT)
        self.assertEqual(completed.stage, TaskStage.AWAITING_ROI)
        self.assertEqual(completed.progress, 50)
        self.assertEqual(completed.result_status, ResultStatus.READY)
        result = self.service.get_result(task.analysis_id)
        preprocessing = result.outputs["video_preprocessing"]
        self.assertEqual(preprocessing["video_id"], uploaded.video_id)
        self.assertEqual(preprocessing["selected_clip"]["start_time"], 0)
        self.assertEqual(preprocessing["selected_clip"]["end_time"], 4)
        self.assertEqual(preprocessing["processing_status"], "awaiting_roi")
        self.assertGreaterEqual(preprocessing["frame_count"], 7)
        self.assertEqual(preprocessing["frame_count"], len(preprocessing["extracted_frames"]))
        self.assertEqual(preprocessing["first_frame"], preprocessing["extracted_frames"][0])
        self.assertTrue(result.provenance.is_current_upload_result)
        self.assertFalse(result.provenance.is_real_inference)
        self.assertFalse(preprocessing["provenance"]["roi_tracking_performed"])
        self.assertFalse(preprocessing["provenance"]["opencv_motion_analysis_performed"])

        stages = [call.kwargs["stage"] for call in transitions.call_args_list]
        self.assertEqual(
            stages,
            [
                TaskStage.QUEUED,
                TaskStage.QUEUED,
                TaskStage.VALIDATING_VIDEO,
                TaskStage.PROBING_VIDEO,
                TaskStage.CLIPPING_VIDEO,
                TaskStage.EXTRACTING_FRAMES,
                TaskStage.AWAITING_ROI,
            ],
        )
        persisted = AnalysisTaskRepository(self.processed_dir).get(task.analysis_id)
        restored_result = AnalysisTaskRepository(self.processed_dir).get_result(task.analysis_id)
        self.assertEqual(persisted.status, TaskStatus.AWAITING_INPUT)
        self.assertEqual(restored_result.outputs["video_preprocessing"]["frame_count"], preprocessing["frame_count"])

        payload = result.model_dump_json()
        self.assertNotIn(str(self.root), payload)
        self.assertNotRegex(payload, r"[A-Za-z]:[\\/]")
        for artifact in result.artifacts:
            local = self.processed_dir / artifact.url.removeprefix("/processed/")
            self.assertTrue(local.is_file(), artifact.url)

    def test_missing_video_is_queryable_failure(self) -> None:
        task = self.service.create(self._request("video_ffffffffffff"))
        failed = self.service.execute(task.analysis_id)
        restored = AnalysisTaskRepository(self.processed_dir).get(task.analysis_id)
        self.assertEqual(failed.status, TaskStatus.FAILED)
        self.assertEqual(restored.error.code, TaskErrorCode.VIDEO_NOT_FOUND)
        self.assertEqual(restored.stage, TaskStage.VALIDATING_VIDEO)
        self.assertNotIn(str(self.root), restored.model_dump_json())

    def test_corrupt_video_is_queryable_failure(self) -> None:
        video_id = "video_aaaaaaaaaaaa"
        (self.upload_dir / f"{video_id}.mp4").write_bytes(b"not a video")
        task = self.service.create(self._request(video_id))
        failed = self.service.execute(task.analysis_id)
        self.assertEqual(failed.error.code, TaskErrorCode.VIDEO_INVALID)
        self.assertEqual(failed.stage, TaskStage.PROBING_VIDEO)

    def test_clip_past_video_duration_is_rejected(self) -> None:
        video_id = self._store_source()
        task = self.service.create(self._request(video_id, start_time=2, end_time=6))
        failed = self.service.execute(task.analysis_id)
        self.assertEqual(failed.error.code, TaskErrorCode.CLIP_INVALID)
        self.assertEqual(failed.error.details["video_duration"], 5.0)

    def test_ffmpeg_unavailable_has_stable_error(self) -> None:
        video_id = self._store_source()
        original_find = frame_extractor._find_binary

        def find_binary(name: str) -> str:
            if name == "ffmpeg":
                raise FFmpegNotInstalledError("hidden local detail")
            return original_find(name)

        task = self.service.create(self._request(video_id))
        with patch.object(frame_extractor, "_find_binary", side_effect=find_binary):
            failed = self.service.execute(task.analysis_id)
        self.assertEqual(failed.error.code, TaskErrorCode.FFMPEG_UNAVAILABLE)
        self.assertEqual(failed.error.details, {"tool": "ffmpeg"})
        self.assertNotIn("hidden local detail", failed.model_dump_json())

    def test_ffprobe_unavailable_has_stable_error(self) -> None:
        video_id = self._store_source()
        original_find = frame_extractor._find_binary

        def find_binary(name: str) -> str:
            if name == "ffprobe":
                raise FFmpegNotInstalledError("hidden local detail")
            return original_find(name)

        task = self.service.create(self._request(video_id))
        with patch.object(frame_extractor, "_find_binary", side_effect=find_binary):
            failed = self.service.execute(task.analysis_id)
        self.assertEqual(failed.error.code, TaskErrorCode.FFPROBE_UNAVAILABLE)
        self.assertEqual(failed.stage, TaskStage.PROBING_VIDEO)

    def test_clip_frame_and_output_failures_have_distinct_codes(self) -> None:
        cases = [
            ("create_cpu_analysis_clip", VideoClipError("private"), TaskErrorCode.CLIPPING_FAILED),
            ("extract_cpu_analysis_frames", FrameExtractionError("private"), TaskErrorCode.FRAME_EXTRACTION_FAILED),
            ("create_cpu_analysis_clip", ProcessingOutputError("无法创建视频处理输出目录。"), TaskErrorCode.OUTPUT_UNAVAILABLE),
        ]
        for index, (target, exception, expected) in enumerate(cases):
            with self.subTest(expected=expected):
                video_id = f"video_{index + 1:012x}"
                self._store_source(video_id)
                task = self.service.create(self._request(video_id))
                with patch(f"app.analysis_tasks.executors.{target}", side_effect=exception):
                    failed = self.service.execute(task.analysis_id)
                self.assertEqual(failed.error.code, expected)
                self.assertEqual(failed.status, TaskStatus.FAILED)

    def test_invalid_request_ranges_fail_before_task_creation(self) -> None:
        video_id = self._store_source()
        for start, end in [(-1, 3), (4, 4), (0, 2), (0, 11)]:
            with self.subTest(start=start, end=end), self.assertRaises(ValidationError):
                self._request(video_id, start_time=start, end_time=end)

    def test_mock_flow_remains_available(self) -> None:
        video_id = self._store_source()
        task = self.service.create(
            CreateAnalysisTaskRequest(
                video_id=video_id,
                start_time=0,
                end_time=4,
                roi={"x": 0.1, "y": 0.1, "width": 0.5, "height": 0.5},
                data_mode=GaussianDataMode.MOCK,
                requested_outputs=["analysis_result", "coaching"],
            )
        )
        completed = self.service.execute(task.analysis_id)
        self.assertEqual(completed.status, TaskStatus.SUCCEEDED)
        self.assertEqual(self.service.get_result(task.analysis_id).provenance.source, "built_in_mock_analysis")

    def test_manifest_contains_only_json_serializable_processing_data(self) -> None:
        video_id = self._store_source()
        task = self.service.create(self._request(video_id))
        self.service.execute(task.analysis_id)
        payload = json.loads(self.repository.result_path(task.analysis_id).read_text(encoding="utf-8"))
        self.assertEqual(payload["outputs"]["video_preprocessing"]["errors"], [])

    def test_public_task_error_rejects_local_paths_and_tracebacks(self) -> None:
        for details in [
            {"path": "E:\\private\\video.mp4"},
            {"debug": "Traceback (most recent call last): hidden"},
        ]:
            with self.subTest(details=details), self.assertRaises(ValidationError):
                AnalysisTaskError(
                    code=TaskErrorCode.INTERNAL_ERROR,
                    message="处理失败。",
                    stage=TaskStage.PROBING_VIDEO,
                    retryable=False,
                    details=details,
                )


if __name__ == "__main__":
    unittest.main()
