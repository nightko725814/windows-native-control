# Native Control 的一次操作如何完成

## 1. 明确授权范围

[入口](../scripts/native_realtime_mcp.py)把工具注册到 FastMCP，使用 stdio，不监听 HTTP 端口。智能体持有任务目标，服务保存当前会话。`discover` 枚举精确进程名对应的候选窗口，**不启动程序**。`bind` 用实际 hwnd 和 pid 确认目标并取得协作式独占锁；只有另行授权才可用 `activate=true` 切换前台。锁只约束遵守同一协议的进程，不能拦截第三方输入。

[窗口检查](../scripts/wincontrol.py)复核前台、窗口与线程身份、标题锚点、可见性、可用性、几何位置和 DPI。采集范围为可见客户区或指定矩形。遮挡检查只检查若干采样点，截图可能包含覆盖物。先关闭敏感弹层。区域截图也不是 UI Automation 权限隔离，`inspect_controls` 面向绑定窗口。

## 2. 把连续画面变成决策证据

[采集流](../scripts/realtime.py)默认 6 fps（可设 1–15），结合窗口事件唤醒。最近 24 帧在环形缓冲中轮换；可固定最多 4 帧，每帧最长 12 秒。固定帧不是长期输入许可。默认普通动作的时效上限为 2.5 秒。

[编码器](../scripts/visual_pipeline.py)优先处理最新画面，传输时使用 PNG 或受大小预算限制的 JPEG；输入复核使用本地原图。`observe_event` 用于等待局部改变，`observe_sequence` 的拼图只帮助理解运动。点击必须使用本次会话实际交付的独立帧。若图像上的像素点为 (u,v)，应传入客户区坐标 (region.x + u, region.y + v)，不能使用桌面绝对坐标或缩放后的预览图坐标。

## 3. 两条输入路径

**一般操作**：`act_and_observe` 接收帧序号、操作类型和参数。输入前重新采样并核对窗口、画面、指针与输入活动。输入屏障会使发送前已采集但延迟发布的帧失去下一次决策资格。可选的稳定画面延长检查不适用于有重大后果的提交操作。

**移动目标**：由智能体先选出有语义的矩形（宽高各 24–160 像素）。[目标跟踪器](../scripts/dynamic_tracker.py)在本地寻找可区分的匹配，运动预测只作参考，不用预测位置点击。允许小幅尺度变化时，MCP 入口还要求提供 1–4 个稳定状态区域 `context_regions`。允许范围外的相似对象可以否决本次匹配，但不能扩大允许移动的距离。

- 仅观察：`track_target` → `tracked_state`。
- 已明确授权的低风险单击：先跟踪再 `click_tracked`，或一次 `click_visual_target` 完成匹配、复核和单击。不要同时使用两条路径。
- 有歧义、丢失、过期或接管时停止。不能用跟踪许可代替对发送、删除、支付等行为的授权。

## 4. 如何判断是否成功

| 返回状态 | 调用方应做什么 |
| --- | --- |
| `decision_rejected_no_new_action` | 本次未执行，重新观察后再决策 |
| `action_sent_not_verified` | 检查返回的新画面、可读字段或独立结果 |
| `action_maybe_partial_do_not_replay` / `action_sent_state_unknown` | 操作可能生效，禁止盲目重放 |
| `yielded_to_user` | 等待交回控制权，不再输入 |

画面变化只是线索。比如验证文本时，应核对目标字段的实际内容，而非仅检查焦点或局部颜色。`complete_task` 接受调用方的核验描述，返回 `independently_scored=false`，本身不构成独立评测。

## 5. 交接与任务边界

任务模式先 `begin_task` 再 `bind`。人工接管时让出控制权；明确交回后 `resume_control`，或对事先授权的自动交回任务使用 `handback_status` 等待静默条件。静默检测不是身份识别。先在新帧上 `reconcile_handoff`，人工步骤标 `human_steps`，无法判断则标 `unknown`。仅继续未完成的部分。

`park_task` 释放当前流；`resume_parked` 建立新流，旧帧不得复用。完成、取消、阻塞、待复核和放弃是终态。进程正常退出不代表任务成功。可选的 [Codex 恢复包装器](../scripts/recovery_supervisor.py)会启动用户指定的本机 CLI，需单独授权，符合条件的异常退出最多恢复一次。它不是通用客户端功能，不随安装或 MCP 启动而运行，也不是安全沙箱。

## 26 个 MCP 工具

| 分组 | 工具 |
| --- | --- |
| 连接与窗口 | `status` · `discover` · `bind` · `stop` |
| 观察 | `observe` · `observe_sequence` · `observe_event` · `wait_visual` · `inspect_controls` |
| 目标与操作 | `track_target` · `tracked_state` · `click_tracked` · `click_visual_target` · `act_and_observe` |
| 任务 | `begin_task` · `attach_task` · `checkpoint_task` · `park_task` · `resume_parked` · `recover_task` · `complete_task` |
| 交接 | `yield_control` · `resume_control` · `handback_status` · `wait_idle_handback` · `reconcile_handoff` |

## 数据去向

窗口标题、图像、控件信息与返回值可进入客户端上下文。任务检查点保存在 `%LOCALAPPDATA%\NativeControl\tasks`，只写必要的脱敏摘要。恢复包装器输出和备用 [JSON Lines 入口](../scripts/realtime_session.py)主动保存的帧可能包含敏感内容，须单独管理。仓库的发布流程不读取这些目录。不要在没有授权时使用另一条入口并行控制桌面。
