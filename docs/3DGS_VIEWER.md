# Gaussian Splat Viewer

## 当前实现

前端使用固定版本 `@mkkellogg/gaussian-splats-3d@0.4.7`，支持真实 Gaussian `.ply`、`.splat` 和 `.ksplat`。Viewer 在用户点击加载后才动态导入，不替换现有 Camera Motion Viewer，也不改变 Mock 人物路线或摄影机路线。

Viewer 提供旋转、缩放、平移、重置视角、全屏、进度、失败重试和资源释放边界。卸载时会停止动画循环、释放 Viewer 和 renderer、断开 ResizeObserver、移除画布及事件监听器。当前禁用 SharedArrayBuffer worker 通道，避免把 COOP/COEP 作为基础运行条件。

## 公开样例配置

后端只读接口：

```http
GET /api/gaussian/samples/{scene_id}
```

前端只通过以下环境变量选择经过人工许可审核的 manifest：

```dotenv
VITE_GAUSSIAN_SAMPLE_ID=
```

仓库不内置默认 scene ID、远程模型 URL 或 Gaussian 文件。没有配置时 Viewer 明确显示“未配置”，不会创建 WebGL 实例或自动回退到公开样例。

manifest 必须明确声明 `data_mode=public_sample`、来源、资产许可、再分发权限、格式和文件大小，并将以下字段全部保持为 `false`：

- `is_real_training`
- `is_user_video`
- `is_current_upload_result`
- `vggt_real_inference_enabled`
- `user_video_3dgs_training_enabled`

公开样例不得写入用户任务目录，不得占用 `video_id`，不得表述为当前上传视频的重建结果。

## 自动验证

2026-07-16 验证结果：

- 前端 TypeScript 与 Vite 生产构建通过；
- Viewer boundary 测试通过，覆盖未配置、缺少 `data_mode`、格式不支持、真实性拒绝、组件挂载和幂等资源释放；
- 后端 24 项测试通过，包括 FFmpeg 7 项、公开样例 4 项、3DGS 输入验证 6 项、VGGT 防护 7 项；
- 临时 MP4 上传和 FFmpeg 抽帧组合回归通过，返回帧数与磁盘图片数一致；
- 生产产物未发现本机绝对路径或 Gaussian 模型资源；
- Viewer 库生成独立懒加载 chunk。

Vite 仍提示现有主 chunk 超过 500 kB；这是非阻断警告，本阶段不进行整体拆包重构。

## WebGL 验证状态

当前仓库、环境变量和 `backend/public-gaussian-samples` 均没有实际获批样例配置，因此没有加载真实 Gaussian 画面。以下项目仍为“等待人工 WebGL 视觉验收”：

- Gaussian 画面显示；
- 旋转、缩放和平移；
- 重置视角和全屏；
- 离开页面后的实际渲染停止；
- 重复进入页面的 WebGL 实例数量；
- 浏览器控制台在真实模型加载期间的错误；
- 画质、帧率、内存、显存和设备兼容性。

不得在完成真实样例浏览器验收前将上述项目标记为通过。
