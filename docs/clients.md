# 安装与调用：五类桌面智能体

[通用安装](#install) · [Codex](#codex) · [Claude](#claude) · [Antigravity](#antigravity) · [DeepSeek Harness](#deepseek) · [ZCode](#zcode) · [第一次调用](#call) · [排错](#trouble)

**只装一份执行层，选择一个客户端注册。** 服务由客户端通过标准输入输出启动，不需要 HTTP 地址，不要再手动启动 Python 服务。这里说的「安装」有三步：准备 Python 环境、验证并复制执行层、在客户端注册 MCP。安装 Skill 只能提供操作说明。

## 可直接交给智能体的安装提示词

> 请阅读 https://github.com/nightko725814/windows-native-control 的 README 和 docs/clients.md，按当前客户端的步骤安装。先检查是否已有同名 MCP 服务、现有安装和活动任务；若有就报告，不重复安装或启动。只在本机独立目录准备虚拟环境并执行只读检查。展示将要写入的目录、配置差异和权限，等我确认后再进行交互式安装，由我在每台显示器的测试窗口点 Start test。只注册当前客户端，不改其他服务或审批策略。重载后仅调用 native-realtime-control 的 status 并报告实际结果，不绑定、不截图、不发送输入。不能完成的步骤列明原因。

<a id="install"></a>
## 1 · 通用安装

适用于本机交互式 Windows x64。准备 Git、64 位 Python 3.14（包含 Tk、pip 和 Python Launcher）、PowerShell。以下命令在同一个 PowerShell 窗口按段执行。使用普通用户权限。已有仓库或同名目录时先核对，不要重复克隆。

```powershell
git clone https://github.com/nightko725814/windows-native-control.git
cd windows-native-control
py -3.14 -m venv .venv
$py = (Resolve-Path .\.venv\Scripts\python.exe).Path
& $py -m pip install -r .\requirements.txt
& $py .\tools\check_tools.py
.\Install-NativeControl.ps1 -Python $py -CheckOnly
```

依赖安装需要联网。`check_tools.py` 在进程内核对工具和 `status`，不启动桌面控制流。首版预期显示 `26 tools; status: bound=false`。预检应显示 `ready_for_live_test`，此时还没有通过交互测试。任一步失败都先停下排错。

确认后执行以下命令。安装器会为每台显示器打开临时测试窗口。移到指定屏幕，点击 **Start test** 并松开鼠标；它会实际验证点击、Unicode 输入回读、前台和越界拦截。可以取消。不要在测试期间操作其他窗口。

```powershell
$app = Join-Path $env:LOCALAPPDATA 'NativeControl\app'
.\Install-NativeControl.ps1 -Python $py -Destination $app
$entry = Join-Path $app 'scripts\native_realtime_mcp.py'
$report = Join-Path $env:LOCALAPPDATA 'NativeControl\installation-check.json'
& $py (Join-Path $app 'scripts\install_selftest.py') --verify-report $report
```

仅在显示 `verified` 后继续。此报告对比环境指纹和测试过的显示器，不是对所有软件的兼容承诺。保留仓库和 `.venv`。安装器不覆盖已有目录；省略 `-Destination` 时默认复制到 Codex 的 Skill 目录，**并不会**注册 MCP。本文统一使用上面的独立目录。

<a id="stdio"></a>
## 2 · 取得通用配置

重新打开 PowerShell 时，在仓库根目录运行：

```powershell
$py = (Resolve-Path .\.venv\Scripts\python.exe).Path
$app = Join-Path $env:LOCALAPPDATA 'NativeControl\app'
$entry = (Resolve-Path (Join-Path $app 'scripts\native_realtime_mcp.py')).Path
$py
$entry
.\tools\ClientConfig.ps1
```

生成器仅打印配置，不修改客户端。若安装到别处，调整 `$app` 并加 `-Installation $app`。**不要把含个人目录的输出提交到仓库。** JSON 客户端只合并 `mcpServers` 内的新条目，保留其他服务。表单客户端填以下字段，填入变量实际输出的绝对路径，而不是变量名：

| 字段 | 值 |
| --- | --- |
| 服务名 | `native-realtime-control` |
| 传输 | `stdio` |
| command | `$py` 输出的 python.exe 完整路径 |
| args | 单个参数，即 `$entry` 的完整路径，路径中有空格也不拆分 |
| API Key、URL | 不填 |

<a id="codex"></a>
### Codex 桌面端 / CLI

二选一。CLI 先用 `codex mcp get native-realtime-control` 查重；只有确认未注册时才执行：

```powershell
codex mcp add native-realtime-control -- "$py" "$entry"
codex mcp get native-realtime-control
```

也可用 `.\tools\ClientConfig.ps1 -Format TOML` 生成 `[mcp_servers.native-realtime-control]` 配置块，合并进当前 Codex 配置（默认 `~/.codex/config.toml`）。确认桌面端和 CLI 使用同一配置目录，重载后开新会话。要使用 Skill，可另外按客户端约定导入本仓库的 [SKILL.md](../SKILL.md)，不是调用前提。[Codex MCP 文档](https://developers.openai.com/codex/mcp/)

<a id="claude"></a>
### Claude Desktop / Claude Code

- **Claude Desktop**：在桌面应用的 Settings → Developer → Edit Config 中打开配置，Windows 常用位置为 `%APPDATA%\Claude\claude_desktop_config.json`。备份后合并生成器的 JSON，完全退出并重新打开客户端。查看连接器中的工具。不是在远程连接器页面输入路径。[本地 MCP 配置](https://modelcontextprotocol.io/docs/develop/connect-local-servers)
- **Claude Code**：和 Desktop 分开管理。先查 `claude mcp get native-realtime-control`，确认未配置后再执行下面命令，在新会话用 `/mcp` 确认。`user` 作用域面向该用户；只想在当前项目使用时改成 `local`。[Claude Code MCP 文档](https://code.claude.com/docs/en/mcp)

```powershell
claude mcp add --transport stdio --scope user native-realtime-control -- "$py" "$entry"
```

<a id="antigravity"></a>
### Google Antigravity App / CLI

App 的 MCP Servers 区域使用 **Copy Config File Path** 找到当前配置（通常是 `~/.gemini/config/mcp_config.json`），合并 JSON 后重载服务。若界面隐藏了 MCP Servers，可切换到 Software Engineering 布局。本地 stdio 服务不填 Server URL。

CLI 可用 `agy mcp list` 查重。仅在未注册时执行以下命令，再用 `/mcp` 检查。App 与 CLI 若使用相同配置，勿添加第二次。[Antigravity MCP 文档](https://antigravity.google/docs/mcp/)

```powershell
agy mcp add --type stdio native-realtime-control "$py" "$entry"
```

<a id="deepseek"></a>
### DeepSeek Harness（DSH）

这里让 DSH **作为客户端**，不是把它自带的桌面控制工具开放给别的客户端。

1. 在 Desktop 的 Settings 找到 MCP 管理器，添加一台本地服务器，按[通用字段](#stdio)填写，启用后确认工具同步完成。
2. 若自行维护 profile，可改用 `.\tools\ClientConfig.ps1 -Format DSH`。它输出的是 YAML **单条映射**，合并进已有 `@deepseek-ai/dsh-mcp-manager` 的 `config.servers` 下，保持缩进；不是完整 profile。不要直接替换整个 servers 映射，也不要同时用两种方式注册。
3. 在允许该工具的会话中请求 `mcp__native-realtime-control__status`。若工具按需加载，先加载该服务的工具列表。协商时可能出现临时探测进程，不要再手动启动服务。

参考：[DSH 服务管理器](https://github.com/deepseek-ai/deepseek-harness/blob/master/packages/mcp/mcp-manager/README.zh.md) · [DSH 客户端与工具命名](https://github.com/deepseek-ai/deepseek-harness/blob/master/packages/mcp/mcp-client/README.zh.md)

<a id="zcode"></a>
### ZCode

在 **设置 → MCP 服务器 → 新建 MCP 服务器** 中优先选择当前可信工作区。以下二选一：

- **表单**：类型选 stdio，按[通用字段](#stdio)分别填名称、命令和一个参数。
- **完整配置**：粘贴 `.\tools\ClientConfig.ps1` 输出的整段 JSON。不要填到 HTTP/SSE 地址栏。

添加后确认服务已启用，在该作用域内新建 **ZCode Agent** 会话，请它只调用该服务的 `status`。若使用的是另一个外部 Agent，不要假定它自动继承 ZCode 的服务列表。[ZCode MCP 文档](https://www.zcode.network/cn/docs/mcp-services/)

<a id="call"></a>
## 3 · 第一次调用

**连接检查**：把下面一句发给已配置好的智能体，不是粘到 PowerShell。

> 只用 native-realtime-control。调用 status，给我返回的 bound 值。若没找到工具就停止，不启动程序，不截图，不输入。

初始应为 `false`。如果是 `true`，先弄清现有会话归属，不要擅自 stop 或重新绑定。

**只读演示**：先准备一个无敏感内容的空白记事本。发出下列指令后，将它切到前台。发现多个候选时不要猜测。

> 我授权读取这一个空白记事本窗口。用 native-realtime-control 的 discover 查找 notepad.exe，确认唯一可见且已在前台的窗口。用返回的 hwnd 和 pid 调用 bind，activate=false。报告首帧 seq 和图像大小，不复述文字，不操作鼠标键盘。完成后 stop。若无法确认窗口，停止并告知我。

**可选输入演示**：仅在另一次明确授权、空白且已聚焦的可丢弃编辑区使用。发送后保持目标前台。若客户端不能读取图像，不做输入。

> 仅对我已聚焦的空白记事本授权一次输入。重新 discover、bind 并确认编辑区。用最新 seq 调用一次 act_and_observe，kind 为 type_short，args 为 {"text":"NC demo"}。不要按回车，不保存。根据返回的新画面核对是否出现完整文字；无法核实时报告未验证，不重试。最后 stop。

工具参数示意（伪代码，不是固定坐标或可复用的会话 ID）：

```text
status({})
discover({"exe":"notepad.exe"})
bind({"exe":"notepad.exe","hwnd":<实际句柄>,"pid":<实际进程ID>,"activate":false})
observe({})  // 仅在首帧需要刷新时
act_and_observe({"seq":<最新有效帧号>,"kind":"type_short","args":{"text":"NC demo"}})
stop({})
```

<a id="trouble"></a>
## 4 · 排错、升级与撤销

- **工具未出现**：检查命令及参数是否各自为绝对路径、客户端是否运行在同一个 Windows 用户桌面、服务是否启用、配置作用域是否正确。服务不能从远程 Linux 容器直接控制本机前台。
- **只读正常但无图片**：确认客户端和当前模型支持 MCP 图像结果；若不支持，不凭猜测发送输入。
- **绑定或动作被拒绝**：核对焦点、遮挡、显示缩放、活动控制器和帧时效。不要为解决拒绝而提升权限、关闭保护或反复重放。
- **升级**：结束自己的任务，停用客户端条目。为新版使用新目录及独立虚拟环境，重做测试后再切换路径。失败则恢复备份配置和旧路径。显示器组合或环境指纹改变后重新验证。
- **卸载**：确认没有活动任务，禁用并移除本服务条目，恢复备份中其他配置。独立安装目录和虚拟环境可手动移除。任务记录和安装报告另行检查，不要整目录删除共享数据。

本仓库测试覆盖执行层和进程内 MCP 调用；配置生成器提供接入样例，不代表每款客户端、模型及版本都已通过端到端验收。
