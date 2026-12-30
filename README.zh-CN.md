[English](README.md) | **简体中文**

# Windows Native Control

**让桌面智能体看见 Windows 窗口、执行一次操作，再检查结果。**

本地 MCP 服务 · Windows x64 · Python 3.14 · 技术预览

[安装和首次调用](docs/clients.md) · [架构与工具索引](docs/architecture.md) · [版本日志](releases/) · [GitHub Releases](https://github.com/nightko725814/windows-native-control/releases)

Native Control 是桌面智能体的执行层，适用于能启动本地 stdio MCP 服务的客户端。智能体决定目标和下一步；Native Control 负责观察指定窗口、校验输入条件、发送鼠标键盘事件并返回新证据。它不自带规划模型，也不要求额外的推理 API 密钥。客户端仍可能将图像和文本发送到自己的模型服务。

## 从哪里开始

| 你在使用 | 安装与调用 |
| --- | --- |
| Codex 桌面端 / CLI | [生成 TOML 或用 codex mcp add 注册](docs/clients.md#codex) |
| Claude Desktop / Claude Code | [合并本地 JSON 或通过 CLI 注册](docs/clients.md#claude) |
| Antigravity App / CLI | [导入 stdio 配置或使用 agy](docs/clients.md#antigravity) |
| DeepSeek Harness | [在 Settings 添加本地服务，按命名空间调用](docs/clients.md#deepseek) |
| ZCode | [通过表单配置或导入 JSON](docs/clients.md#zcode) |
| 其他 MCP 客户端 | [本地进程与参数](docs/clients.md#stdio) |

先按[通用安装步骤](docs/clients.md#install)完成环境检查。**复制 Skill 不等于注册 MCP**。只在一个客户端启用该服务，打开新会话后可直接说：

> 请只调用 native-realtime-control 的 status，报告 bound 字段。不要绑定窗口、截图或输入。如果工具不可用，请报告原因，不要替换成其他控制方式。

新会话预期返回 `bound: false`。这仅验证连接。[下一步：用空白窗口做只读观察和一次可验证输入](docs/clients.md#call)。

## 架构与功能

```mermaid
flowchart TD
    A[桌面智能体：理解目标、选择动作、判断结果] <-->|stdio MCP| B[会话与工具层]
    B --> C[窗口发现与前台绑定]
    C --> D[连续采集 / UI Automation]
    D --> E[最新帧、区域变化、时序与跟踪]
    E -->|图像与帧序号| B
    B --> F{动作前复核}
    F -->|通过| G[Win32 SendInput 单次输入]
    F -->|拒绝或不确定| B
    G -->|重新观察| D
    H[控制权、人工交接与任务检查点] --- B
    H --- F
```

- **限定窗口**：先发现进程，再按窗口句柄和进程 ID 绑定。切换前台需单独授权。
- **看清变化**：读取可见控件和窗口画面，按区域等待变化，比较短时序画面，跟踪已指定的视觉目标。
- **带检查的输入**：点击、拖动、滚动、快捷键与文本输入。操作前复核帧、窗口、几何和输入活动，返回操作后证据。
- **交接与续接**：人工接管时让出控制权；恢复后必须重新观察。任务可以保存检查点、挂起或恢复，不把人工步骤算作智能体成功。

## 优势

| 设计 | 实际价值 |
| --- | --- |
| 采集和跟踪在本地持续运行 | 智能体推理期间仍可更新画面。对已授权的低风险目标，可把跟踪和点击合并为一次工具调用。 |
| 控件信息与像素证据并用 | 有结构化控件时可核对字段；缺少控件树时仍能观察可见内容。 |
| 输入和结果分开记录 | 发送了按键不代表应用接受了输入。结果未知时停止重放，降低重复操作风险。 |
| 同一套工具供不同客户端调用 | 迁移客户端时可复用执行层、测试和检查点规则，无须另接一个视觉模型。 |

## 需要持续改进的地方

- **动态目标**：遮挡、近似目标和大幅形变仍可能导致丢失。需要在不增加误接受的前提下提高连续跟踪率。
- **响应时间**：本地跟踪不能消除模型推理、工具往返和客户端审批的等待。固定流程可能更适合专用脚本。
- **窗口与权限**：目前面向 Windows 交互式前台桌面；遮挡检测基于采样，并非逐像素隔离。需要扩大多屏、缩放和非标准控件测试覆盖。
- **结果验证**：语义判断仍依赖调用方；需增加可独立复核的端到端测试和不同客户端的实机验证。没有同条件跨产品速度排名。

## 如何读评测结果

首个公开快照 [8.2.0-r2](releases/8.2.0-r2.md) 在 Windows 上通过 100 项回归测试，内存 MCP 客户端列出 26 个工具并调用了 `status`。

公开的[合成跟踪基准](tools/benchmark.py)包含 108 条有效轨迹、72 条末帧应拒绝的轨迹。启用小幅尺度适配后，90/108 条连续定位成功，18 条丢失，72/72 条在预期帧拒绝。这是**跟踪组件**的结果，不是实际桌面任务成功率，也不是零误操作保证。

```powershell
.\.venv\Scripts\python.exe tools\test_offline.py
.\.venv\Scripts\python.exe tools\check_tools.py
.\.venv\Scripts\python.exe tools\benchmark.py
```

## 使用边界与更新

仅操作有明确授权的窗口。不要展示密码、令牌或私密文档；保留客户端审批。遇到意外输入时按 Esc 并停止会话，必要时从客户端禁用服务。项目不提供系统级隔离。

每个正式迭代在仓库中保留独立的英文[版本日志](releases/)，并发布到 [GitHub Releases](https://github.com/nightko725814/windows-native-control/releases)。只公开通用功能与可复现的汇总结果，不收集或上传本机任务记录。见[发布流程](docs/releases.md)。
