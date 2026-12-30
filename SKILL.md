---
name: windows-native-control
description: Use the native-realtime-control MCP tools for authorized foreground Windows observation, guarded input and verification. Do not start another controller.
---

# Windows Native Control

- 先确认目标窗口和操作授权。只使用已注册的 native-realtime-control 服务，先查 status。若已有会话，不要重启、覆盖或抢占。
- discover 用精确的 exe 文件名。只在确认唯一且已授权的前台目标后用实际 hwnd、pid 调用 bind，默认 activate=false。绑定就会返回图像。
- 读取最新原图和帧序号。图像像素加 region 左上角偏移才是客户区坐标。时序拼图和预测位置不能点击。
- 一次只做一个明确授权的动作。用户接管、焦点变化或图像不确定时停止。不得自动重放可能已发送的输入；先检查真实结果。敏感操作必须另行确认。
- 仅在明确授权后使用自动交回和恢复。重新取得控制权后先 reconcile_handoff，标明 human_steps 或 unknown。不要把人工完成的步骤算作智能体成功。
- 仅经实际结果验证后才能报告完成。只读演示结束调用 stop；任务模式下 stop 会取消当前任务。不要在日志记录私密内容。
