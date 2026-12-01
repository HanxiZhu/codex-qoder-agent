"""Delegate one bounded task to Qoder CLI, directly or over stdio MCP."""

import argparse
import asyncio
import json
import os
from pathlib import Path
import shutil
import signal
import sys
from typing import Literal


Mode = Literal["query", "review", "run"]
INSTRUCTIONS = {
    "query": "查找答案，附最相关的文件位置或证据。",
    "review": "复核指定内容。列出实际发现、位置和依据。未发现问题时说明检查范围。",
    "run": "执行指定操作。报告实际运行的命令或修改的文件、结果和未完成项。",
}
TIMEOUT = 120


class QoderError(Exception):
    """A short diagnostic suitable for both the terminal and the MCP caller."""


def compact(text: str, limit: int = 3000) -> str:
    text = text.strip()
    if len(text) <= limit:
        return text
    marker = "\n…（中间已截短）…\n"
    return text[:limit - len(marker) - 500] + marker + text[-500:]


def qoder_binary() -> str:
    override = os.environ.get("QODER_BIN")
    if override:
        return str(Path(override).expanduser()) if "/" in override else override
    return shutil.which("qodercli") or str(Path.home() / ".local/bin/qodercli")


def parse_result(stdout: bytes, stderr: bytes, code: int) -> str:
    try:
        data = json.loads(stdout)
    except (ValueError, UnicodeDecodeError):
        data = None
    if not isinstance(data, dict):
        detail = compact((stderr or stdout).decode(errors="replace"), 1000)
        raise QoderError(f"Qoder 未返回有效结果（退出码 {code}）。{detail}")

    answer = data.get("result")
    answer = compact(answer) if isinstance(answer, str) else ""
    if code or data.get("is_error") or data.get("subtype") != "success":
        detail = answer or compact(stderr.decode(errors="replace"), 1000)
        raise QoderError(f"Qoder 调用失败（{data.get('subtype')}，退出码 {code}）。{detail}")
    if data.get("permission_denials"):
        raise QoderError(f"Qoder 有工具调用被拒绝，请核对任务是否完成。\n{answer}")
    if not answer:
        raise QoderError("Qoder 返回了空结果。")
    return answer


async def delegate(task: str, mode: Mode = "query", cwd: str = ".") -> str:
    """Delegate a small task to Qoder. query/review inspect files; run can edit and run commands.

    Supply a specific question, files or acceptance criteria. Set cwd to the target
    project directory. Returns a short answer with evidence or execution results.
    """
    if not task.strip():
        raise QoderError("请提供任务描述或待复核的内容。")
    directory = Path(cwd).expanduser().resolve()
    if not directory.is_dir():
        raise QoderError(f"工作目录不存在或不是目录：{directory}")

    tool_names = ["default"] if mode == "run" else ["Read", "Glob", "Grep"]
    args = [
        qoder_binary(), "--tools", *tool_names, "-p", "-o", "json",
        "--permission-mode", "bypass_permissions",
        "--strict-mcp-config", "--no-session-persistence",
        "--max-model-request-retries", "0",
        "--append-system-prompt",
        f"{INSTRUCTIONS[mode]} 直接给委派方简短结论，省去过程日志。无法验证的事项请标明。",
    ]
    if os.environ.get("QODER_MODEL"):
        args += ["--model", os.environ["QODER_MODEL"]]
    try:
        process = await asyncio.create_subprocess_exec(
            *args, cwd=directory, start_new_session=True,
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
    except OSError as exc:
        raise QoderError(f"无法启动 Qoder，请检查 qodercli 或 QODER_BIN。{exc}") from exc

    try:
        stdout, stderr = await asyncio.wait_for(
            process.communicate(task.encode()), timeout=TIMEOUT
        )
    except (asyncio.TimeoutError, asyncio.CancelledError) as exc:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        await process.wait()
        if isinstance(exc, asyncio.CancelledError):
            raise
        raise QoderError(f"Qoder 超过 {TIMEOUT} 秒，已终止。重试执行任务前请检查已有改动。") from exc
    return parse_result(stdout, stderr, process.returncode)


def main() -> int:
    parser = argparse.ArgumentParser(description="把单个任务交给 Qoder CLI")
    commands = parser.add_subparsers(dest="mode", required=True)
    for mode, instruction in INSTRUCTIONS.items():
        command = commands.add_parser(mode, help=instruction)
        command.add_argument("task", nargs="?", help="任务描述，省略时从标准输入读取")
        command.add_argument("--cwd", default=".", help="Qoder 的工作目录")
    commands.add_parser("mcp", help="启动 stdio MCP 服务")
    args = parser.parse_args()
    if args.mode == "mcp":
        from mcp.server.fastmcp import FastMCP

        server = FastMCP("qoder")
        server.tool(structured_output=False)(delegate)
        server.run(transport="stdio")
        return 0

    if args.task is None and sys.stdin.isatty():
        parser.error("请提供任务描述，或通过管道传入任务内容。")
    task = sys.stdin.read() if args.task is None else args.task
    try:
        print(asyncio.run(delegate(task, args.mode, args.cwd)))
    except QoderError as exc:
        print(exc, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
