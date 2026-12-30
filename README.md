**English** | [简体中文](README.zh-CN.md)

# Windows Native Control

Give a desktop agent a way to observe a Windows application, perform one action, and check what changed.

**Local MCP server · Windows x64 · Python 3.14 · Technical preview**

[Quick start](#quick-start) · [How it works](#how-it-works) · [Benchmarks](#benchmarks) · [Release notes](releases/) · [GitHub Releases](https://github.com/nightko725814/windows-native-control/releases)

Native Control runs on the same Windows desktop as your application. The agent chooses a target and decides whether the task succeeded. Native Control checks the foreground window, sends mouse or keyboard input, and returns fresh evidence. For example, after typing into a field, the agent can check the text in the new frame instead of assuming the keystrokes arrived.

The server uses MCP over standard input and output (stdio). It has no built-in planning model and requires no additional inference API key. **Local execution does not mean your data stays local:** your MCP client may send screenshots and text to its model provider.

## Quick start

Use an interactive Windows session with Git, 64-bit Python 3.14 (including Tk, pip, and the Python launcher), and PowerShell. If you already have a copy or a registered server, check it before installing another one.

### 1. Prepare and check the environment

Run each step in PowerShell as a regular user. Stop if a check fails.

```powershell
git clone https://github.com/nightko725814/windows-native-control.git
cd windows-native-control
py -3.14 -m venv .venv
$py = (Resolve-Path .\.venv\Scripts\python.exe).Path
& $py -m pip install -r .\requirements.txt
& $py .\tools\check_tools.py
.\Install-NativeControl.ps1 -Python $py -CheckOnly
```

The in-process check should report `bound=false`. The installer should report `ready_for_live_test`. Neither check sends desktop input.

### 2. Test and install

The following step **sends real input to a temporary test window**. Move it to the indicated monitor, select **Start test**, and release the mouse. Repeat for each monitor. Cancel to stop. The installer will not overwrite an existing installation.

```powershell
$app = Join-Path $env:LOCALAPPDATA 'NativeControl\app'
.\Install-NativeControl.ps1 -Python $py -Destination $app
$entry = Join-Path $app 'scripts\native_realtime_mcp.py'
$report = Join-Path $env:LOCALAPPDATA 'NativeControl\installation-check.json'
& $py (Join-Path $app 'scripts\install_selftest.py') --verify-report $report
```

Continue only if the result is `verified`. Keep the repository and virtual environment in place. Copying a Skill does **not** register an MCP server.

### 3. Connect one client

In the same PowerShell session, choose **one** option below. The client starts the server. Do not launch a second copy manually. The linked walkthroughs are in Simplified Chinese.

| Client | How to register |
| --- | --- |
| [Codex Desktop / CLI](docs/clients.md#codex) | Run `codex mcp add native-realtime-control -- "$py" "$entry"` or merge the output of `.\tools\ClientConfig.ps1 -Format TOML` into your Codex configuration. |
| [Claude Desktop](docs/clients.md#claude) | Open **Settings → Developer → Edit Config**. Merge the server entry from `.\tools\ClientConfig.ps1` into `mcpServers`, then restart the client. |
| [Claude Code](docs/clients.md#claude) | Run `claude mcp add --transport stdio --scope local native-realtime-control -- "$py" "$entry"` in the intended project. |
| [Antigravity App / CLI](docs/clients.md#antigravity) | Use `agy mcp add --type stdio native-realtime-control "$py" "$entry"` or merge the JSON entry into the app's MCP configuration. |
| [DeepSeek Harness](docs/clients.md#deepseek) | Add a local stdio server in the MCP manager. For a managed profile, merge the output of `.\tools\ClientConfig.ps1 -Format DSH` under `config.servers`. |
| [ZCode](docs/clients.md#zcode) | In **Settings → MCP Servers**, add a server to the intended workspace and paste the output of `.\tools\ClientConfig.ps1` in full configuration mode. |

For other local MCP clients, use `native-realtime-control` as the server name, the absolute path printed by `$py` as the command, and the path printed by `$entry` as the only argument. The configuration generator prints paths; it does not edit client settings. Preserve existing entries and keep personal paths out of public commits.

### 4. Verify the connection

Open a new client session and ask:

> Call only the status tool on native-realtime-control. Report the bound field. Do not bind a window, capture a screenshot, or send input. If the tool is unavailable, report the error without switching tools.

A fresh server should return `bound: false`. This confirms connectivity, not desktop control. If it is already bound, check who owns the session before doing anything else.

For a read-only test, prepare one blank Notepad window with no sensitive content. Bring it to the foreground after sending this request:

> Use native-realtime-control to discover notepad.exe. If exactly one visible window matches and it is in the foreground, bind to the returned hwnd and pid with activate=false. Report the first frame's sequence number and image size, then stop this session. Do not type, click, or repeat any window text. If the target is ambiguous, stop without binding.

## How it works

```mermaid
flowchart TD
    A[Desktop agent: choose a goal and verify results] <-->|MCP over stdio| B[Session and tools]
    B --> C[Identify and bind the foreground window]
    C --> D[Frame capture and UI Automation]
    D --> E[Recent frames, regional changes and tracking]
    E -->|Image and frame ID| B
    B --> F{Pre-action checks}
    F -->|Pass| G[One Win32 SendInput action]
    F -->|Reject or report uncertainty| B
    G -->|Observe again| D
    H[Control ownership, handoff and checkpoints] --- B
    H --- F
```

- **Window selection.** Discover candidates by executable name, then bind by window handle and process ID. Changing the foreground window requires separate authorization.
- **Observation.** Inspect visible controls, wait for a region to change, compare recent frames, or track a visual target selected by the agent.
- **Guarded input.** Before a click, drag, scroll, shortcut, or text entry, recheck the frame, window identity, geometry, and input activity. Inspect fresh evidence before deciding what to do next.
- **Handoff and recovery.** Yield when a person takes over. Resume from a fresh observation, not a stale action. Record human contributions separately from agent results.

See the [architecture and index of all 26 tools](docs/architecture.md) (Simplified Chinese).

## Strengths

| Design choice | Practical benefit |
| --- | --- |
| Local capture and tracking | Frames can update while the agent reasons. For an authorized low-risk target, one tool call can track and click it. |
| Both controls and pixels | Inspect structured fields when available and use visual evidence when the application exposes no useful control tree. |
| Separate input and outcome states | The caller can distinguish a rejected action from an attempted one. If the outcome is uncertain, inspect it rather than repeating the input. |
| One MCP interface | Different clients can use the same execution layer, tests, and checkpoint rules without adding another vision model. |

## Areas for Continued Improvement

- **Moving targets.** Occlusion, similar objects, and large changes in shape can break tracking. The aim is to retain more valid targets without accepting the wrong ones.
- **End-to-end latency.** Local tracking does not eliminate model latency, tool round trips, or approval delays. A dedicated script may be faster for a fixed workflow.
- **Desktop coverage.** The server targets an interactive Windows foreground session. Occlusion checks sample points rather than isolating every pixel. Multi-monitor layouts, DPI changes, and custom controls need more testing.
- **Outcome verification.** The caller still decides whether the result satisfies the goal. Independent end-to-end tests across clients remain a priority. No controlled cross-product speed comparison is available.

## Benchmarks

The [first public preview](releases/8.2.0-r2.md) passed 100 regression tests on Windows. An in-process MCP client listed 26 tools and called `status`.

In the [synthetic tracking benchmark](tools/benchmark.py), enabling small scale changes kept the target within tolerance on **90 of 108** positive trajectories. The tracker lost 18 and correctly rejected **72 of 72** negative cases at the expected frame. These are component results, not desktop task completion rates or a guarantee against incorrect input.

```powershell
& $py .\tools\test_offline.py
& $py .\tools\check_tools.py
& $py .\tools\benchmark.py
```

## Safety and updates

Operate only on explicitly authorized windows. Keep credentials and private documents out of view, and leave client approvals enabled. If input is unexpected, press Esc and stop the session. Disable the server in the client if needed. The server is not an operating-system sandbox.

Each formal iteration has [English release notes](releases/) and a corresponding [GitHub Release](https://github.com/nightko725814/windows-native-control/releases). The [release workflow](docs/releases.md) publishes reviewed summaries, not local task records.
