import type { CompletedAnalysisResponse } from "../types/analysis";

export const analysisStages = [
  "上传视频",
  "提取视频片段",
  "分析主体运动",
  "分析背景运动",
  "判断运镜类型",
  "生成三维路线",
  "生成拍摄建议"
];

export const mockAnalysis: CompletedAnalysisResponse = {
  analysis_id: "analysis_mock_001",
  status: "completed",
  result: {
    shot_type: "横移跟拍",
    confidence: 0.82,
    subject_path: [
      { t: 0, x: 0, y: 0, z: 0 },
      { t: 1, x: 1, y: 0, z: 0 },
      { t: 2, x: 2, y: 0, z: 0 },
      { t: 3, x: 3, y: 0, z: 0 },
      { t: 4, x: 4, y: 0, z: 0 }
    ],
    camera_path: [
      { t: 0, x: 0, y: 1.4, z: 3 },
      { t: 1, x: 1, y: 1.4, z: 3 },
      { t: 2, x: 2, y: 1.4, z: 3 },
      { t: 3, x: 3, y: 1.4, z: 3 },
      { t: 4, x: 4, y: 1.4, z: 3 }
    ],
    tips: [
      "与主体保持相对固定距离，平行向右移动。",
      "移动时使用小碎步，手机尽量贴近身体。",
      "让主体保持在画面中心偏右，避免边走边大幅摆臂。",
      "建议距离约 1.5 米，速度保持匀速慢走。"
    ],
    subject_instruction: "人物向右侧匀速行走，步幅稳定，不需要突然停顿。",
    camera_instruction: "摄影者与人物保持相对固定距离，平行向右移动，镜头始终跟住主体。",
    composition: "主体保持在画面中心偏右，头顶留出少量空间，背景线条尽量保持平稳。",
    device_advice: "双手持机，手肘贴近身体，使用 1 倍主摄，横向小碎步移动。",
    safety_warning: "不要在机动车道、楼梯边缘或拥挤场地倒退拍摄。"
  }
};
