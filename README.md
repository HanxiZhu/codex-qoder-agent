# Codex Qoder Agent

把文件查询、独立复核和已授权的执行任务交给本机 Qoder。终端命令与 stdio MCP 共用一个 Python 脚本。每次调用启动一个新的 Qoder 会话，Codex 收到最多 3,000 字符的结论和证据。Qoder 使用自己的登录账户和额度。

## 快速开始

在 macOS 或 Linux 上安装并登录 Qoder CLI，确认 `qodercli --version` 能返回版本号。本项目已用 Qoder CLI 1.1.102 验证。终端入口仅依赖 Python 3.9+ 标准库，MCP 入口需要 Python 3.10+ 和官方 MCP SDK。

克隆仓库后，在仓库根目录安装 MCP 依赖并运行自测：

```sh
python3.11 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m unittest discover -v
```

在 Codex 中打开并信任此仓库，新开对话。项目配置会注册 `qoder` 服务，可通过 `/mcp` 查看连接状态。直接描述任务即可，例如：

> 复核 README 中的超时说明是否与 qoder_agent.py 一致，给我结论和文件位置。

`AGENTS.md` 写明了何时委派。MCP 只暴露一个工具 `delegate(task, mode="query", cwd=".")`。在本项目中，默认工作目录是仓库根目录。跨仓库调用时，传入目标项目的绝对路径。

| 模式 | 适合的任务 | 开放给 Qoder 的内置工具 |
| --- | --- | --- |
| `query` | 按文件、符号或配置项查找答案 | Read、Glob、Grep |
| `review` | 依据验收条件复核文件或传入的 diff | 同上 |
| `run` | 跑测试、执行检查或做指定的小改动 | Qoder 的全部默认内置工具 |

## 在终端用

在仓库根目录执行：

```sh
python3 qoder_agent.py query '哪些函数负责调用 Qoder 并处理结果？给出文件位置。'
git diff --cached | python3 qoder_agent.py review
python3 qoder_agent.py run --cwd . '运行 python3 -m unittest discover，报告测试数及结果。'
```

终端与 MCP 每次启动 Qoder 都传入 `--permission-mode bypass_permissions`，跳过 Qoder 的逐次审批。`run` 可在当前系统账户的访问范围内直接执行命令或改写文件。这个设置只作用于本项目启动的子进程。

Qoder 使用当前账户配置的模型。可用 `QODER_MODEL` 指定账户可用的模型，用 `QODER_BIN` 指定 CLI 路径。MCP 可在配置的 `[mcp_servers.qoder.env]` 下设置相同变量。工作目录决定相对路径的起点，实际文件访问能力取决于运行环境和 Qoder 权限。

## 在其他项目自动委派

把下列配置加入 `~/.codex/config.toml`，将两处占位路径替换为本仓库的绝对路径。`approval_mode = "approve"` 允许 Codex 自动调用这个工具，包括能直接执行命令、修改文件的 `run` 模式。

```toml
[mcp_servers.qoder]
command = "/absolute/path/to/codex-qoder-agent/.venv/bin/python"
args = ["/absolute/path/to/codex-qoder-agent/qoder_agent.py", "mcp"]
tool_timeout_sec = 135

[mcp_servers.qoder.tools.delegate]
approval_mode = "approve"
```

在 `~/.codex/AGENTS.md` 中追加以下规则，然后在目标项目新开对话：

> 对范围明确的跨文件查询、独立复核和已获授权的重复执行任务，主动调用 `qoder` 的 `delegate`。传入目标项目的绝对路径 `cwd`、文件范围和验收条件。分别使用 `query`、`review`、`run`。能用单条命令回答的问题直接处理。

单个任务限时 120 秒。超时会终止 Qoder 进程组。被拒、超时或异常退出会产生终端非零退出码或 MCP 工具错误，执行任务的已有改动可能已生效。项目自测可运行 `python3 -m unittest discover`，测试使用本地替身。

配置参考见 [Codex MCP](https://developers.openai.com/codex/mcp/)、[Qoder 脚本模式](https://docs.qoder.com/cli/run-in-scripts) 和 [Qoder 权限规则](https://docs.qoder.com/cli/permissions)。
