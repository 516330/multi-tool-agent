"""
main.py —— 命令行入口。

启动本地多工具 AI Agent，提供交互式 REPL：
- 直接输入问题即可对话；
- 支持少量内置命令（/help、/reset、/history、/tools、/exit）。

运行方式：
    python main.py
"""
from __future__ import annotations

import sys

from config import config
from agent import Agent


# 内置命令说明
_COMMANDS_HELP = """
可用命令:
  /help      显示本帮助信息
  /reset     清空对话历史（开始新对话）
  /history   查看当前对话历史（调试用）
  /tools     列出当前启用的工具
  /verbose   切换工具调用详情的打印开关
  /exit      退出程序（也可输入 quit / exit）
"""


def print_banner() -> None:
    """打印启动横幅，显示当前配置概要。"""
    print("=" * 60)
    print("  本地多工具 AI Agent（Python 3 + Ollama）")
    print("=" * 60)
    print(f"  模型:     {config.model.model}")
    print(f"  服务地址: {config.model.base_url}")
    # enabled_tools 是 {工具名: 开关} 字典，遍历 items 取启用的名字。
    enabled = ", ".join(name for name, on in config.enabled_tools.items() if on)
    print(f"  工具:     {enabled}")
    print("  输入 /help 查看命令，/exit 退出")
    print("=" * 60)


def print_history(agent: Agent) -> None:
    """打印当前对话历史（调试用）。"""
    print("\n--- 对话历史 ---")
    for msg in agent.get_history():
        role = msg.get("role", "?")
        content = msg.get("content", "")
        # 工具调用消息没有 content，单独展示
        if not content and msg.get("tool_calls"):
            names = [tc.get("function", {}).get("name") for tc in msg["tool_calls"]]
            print(f"[{role}] 请求调用工具: {names}")
        else:
            # 长内容截断显示
            preview = content if len(content) <= 120 else content[:120] + "..."
            print(f"[{role}] {preview}")
    print("--- 历史结束 ---\n")


def print_tools() -> None:
    """打印当前启用的工具及其描述。"""
    print("\n--- 启用的工具 ---")
    from tools import TOOLS  # 延迟导入，避免循环依赖的隐患
    for tool in TOOLS:
        name = tool["function"]["name"]
        if config.enabled_tools.get(name, False):
            desc = tool["function"].get("description", "")
            print(f"  • {name}: {desc}")
    print()


def handle_command(cmd: str, agent: Agent) -> bool:
    """
    处理内置命令。

    :param cmd: 用户输入的命令（以 / 开头）
    :param agent: Agent 实例
    :return: True 表示命令已处理，False 表示不是已知命令
    """
    cmd = cmd.strip().lower()
    if cmd in ("/help", "/？"):
        print(_COMMANDS_HELP)
        return True
    if cmd == "/reset":
        agent.reset()
        print("对话历史已清空。")
        return True
    if cmd == "/history":
        print_history(agent)
        return True
    if cmd == "/tools":
        print_tools()
        return True
    if cmd == "/verbose":
        config.agent.verbose = not config.agent.verbose
        state = "开启" if config.agent.verbose else "关闭"
        print(f"工具调用详情打印已{state}。")
        return True
    if cmd in ("/exit", "/quit", "/q"):
        print("再见！")
        sys.exit(0)
    # 未知命令：提示用户
    print(f"未知命令: {cmd}，输入 /help 查看可用命令。")
    return True


def main() -> None:
    """主循环：读取用户输入 -> 交给 Agent 处理 -> 打印回答。"""
    print_banner()
    agent = Agent()
    while True:
        try:
            user_input = input("\n你: ").strip()
        except (KeyboardInterrupt, EOFError):
            # Ctrl+C 或 Ctrl+D 退出
            print("\n再见！")
            break
        # 空输入直接跳过
        if not user_input:
            continue
        # 内置命令以 / 开头
        if user_input.startswith("/"):
            handle_command(user_input, agent)
            continue
        # 兼容帮助里承诺的裸 exit / quit
        if user_input.lower() in ("exit", "quit"):
            print("\n再见！")
            break
        # 普通对话：交给 Agent 处理
        try:
            answer = agent.chat(user_input)
            print(f"\n助手: {answer}")
        except RuntimeError as exc:
            # Agent 抛出的运行错误（如 Ollama 连不上）
            print(f"\n[错误] {exc}")
        except Exception as exc:  # noqa: BLE001
            # 兜底：打印任何未预料的异常，方便排查
            print(f"\n[未预期错误] {type(exc).__name__}: {exc}")


if __name__ == "__main__":
    main()
