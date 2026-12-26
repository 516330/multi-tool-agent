"""
agent.py —— Agent 核心逻辑：与 Ollama 通信并处理工具调用循环。

工作流程：
1. 把用户消息 + 工具定义发给 Ollama；
2. 如果模型返回工具调用请求，执行对应工具，把结果追加进对话；
3. 重复上述过程，直到模型给出纯文本回答（或达到最大轮数）。

只依赖标准库（urllib + json），无需安装第三方包。
"""
from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any, Dict, List

from config import config
from tools import call_tool, get_enabled_tools


class Agent:
    """本地多工具 AI Agent。"""

    def __init__(self) -> None:
        # 对话历史：system + 用户/助手消息 + 工具调用与结果
        self.messages: List[Dict[str, Any]] = []
        # 初始化 system 提示词
        self.messages.append({
            "role": "system",
            "content": config.agent.system_prompt,
        })
        # 缓存启用的工具定义（只初始化一次）
        self.tools = get_enabled_tools()

    # ------------------------------------------------------------------
    # 与 Ollama 的通信
    # ------------------------------------------------------------------
    def _call_ollama(self, messages: List[Dict[str, Any]]) -> Dict[str, Any]:
        """
        调用 Ollama 的 /api/chat 接口。

        :param messages: 完整对话历史
        :return: Ollama 返回的 JSON 响应（其中包含 message 字段）
        """
        url = f"{config.model.base_url}/api/chat"
        payload = {
            "model": config.model.model,
            "messages": messages,
            "tools": self.tools,  # 告诉模型有哪些工具可用
            "stream": False,      # 命令行版不需要流式输出
            "options": {
                "temperature": config.model.temperature,
                "num_predict": config.model.max_tokens,
            },
        }
        data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=data,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=config.model.timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.URLError as exc:
            raise RuntimeError(
                f"无法连接 Ollama（{config.model.base_url}）: {exc.reason}。"
                "请确认 Ollama 已启动且模型已拉取。"
            ) from exc
        except json.JSONDecodeError as exc:
            raise RuntimeError(f"Ollama 返回了非法 JSON: {exc}") from exc

    # ------------------------------------------------------------------
    # 工具调用循环
    # ------------------------------------------------------------------
    def _log_tool_call(self, name: str, arguments: Dict[str, Any]) -> None:
        """在控制台打印工具调用详情（verbose 模式）。"""
        if config.agent.verbose:
            print(f"\n[工具调用] {name}({arguments})")

    def _log_tool_result(self, result: str) -> None:
        """在控制台打印工具返回结果（verbose 模式）。"""
        if config.agent.verbose:
            # 截断过长结果，避免刷屏
            preview = result if len(result) <= 200 else result[:200] + "..."
            print(f"[工具结果] {preview}")

    def chat(self, user_input: str) -> str:
        """
        处理一轮用户输入，直到得到最终文本回答。

        :param user_input: 用户输入的问题
        :return: 模型的最终回答文本
        """
        # 1. 追加用户消息
        self.messages.append({"role": "user", "content": user_input})

        # 2. 工具调用循环：模型可能连续调用多轮工具
        for round_num in range(1, config.agent.max_tool_rounds + 1):
            response = self._call_ollama(self.messages)
            message = response.get("message", {})

            # ---- 情况 A：模型请求调用工具 ----
            tool_calls = message.get("tool_calls")
            if tool_calls:
                # 把助手的工具调用请求追加进对话历史
                self.messages.append(message)
                # 逐个执行工具调用
                for tool_call in tool_calls:
                    func = tool_call.get("function", {})
                    name = func.get("name", "")
                    arguments = func.get("arguments", {})
                    # 参数可能是 JSON 字符串，需要先解析
                    if isinstance(arguments, str):
                        try:
                            arguments = json.loads(arguments)
                        except json.JSONDecodeError:
                            # 参数非法时拒绝执行，而不是用空字典继续
                            result = f"错误: 工具 '{name}' 的参数不是合法 JSON，已拒绝执行"
                            self.messages.append({
                                "role": "tool",
                                "content": result,
                                "tool_call_id": tool_call.get("id", ""),
                            })
                            continue
                    self._log_tool_call(name, arguments)
                    result = call_tool(name, arguments)
                    self._log_tool_result(result)
                    # 工具结果作为 tool 角色消息追加，并带上对应的 tool_call_id
                    self.messages.append({
                        "role": "tool",
                        "content": result,
                        "tool_call_id": tool_call.get("id", ""),
                    })
                # 继续下一轮，让模型基于工具结果继续思考
                continue

            # ---- 情况 B：模型给出纯文本回答，循环结束 ----
            content = message.get("content", "").strip()
            self.messages.append({"role": "assistant", "content": content})
            return content if content else "（模型未返回内容）"

        # 3. 达到最大轮数仍未结束：返回兜底提示
        return (
            f"抱歉，工具调用超过了最大轮数（{config.agent.max_tool_rounds}），"
            "已停止。你可以换一种问法再试。"
        )

    # ------------------------------------------------------------------
    # 对话管理
    # ------------------------------------------------------------------
    def reset(self) -> None:
        """清空对话历史，只保留 system 提示词。"""
        self.messages = [self.messages[0]]

    def get_history(self) -> List[Dict[str, Any]]:
        """返回当前对话历史（用于调试或展示）。"""
        return self.messages
