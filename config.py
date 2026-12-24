"""
config.py —— 本地多工具 AI Agent 的全局配置。

集中管理模型、Ollama 服务、工具开关以及天气 API 相关参数，
方便后续统一修改，避免在多个文件里散落魔法字符串。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict


# ---------------------------------------------------------------------------
# 模型与 Ollama 服务配置
# ---------------------------------------------------------------------------
@dataclass
class ModelConfig:
    """模型与 Ollama 推理服务配置。"""

    # 本地 Ollama 默认地址；如改端口或远程主机，只需改这里。
    base_url: str = "http://localhost:11434"
    # 使用的模型名称（需支持工具调用）。
    model: str = "qwen4:35b-a3b"
    # 单次对话最大 token 数；过大可能拖慢本地推理。
    max_tokens: int = 1024
    # 采样温度：0 更确定，1 更灵活。工具调用场景一般不宜太高。
    temperature: float = 0.2
    # 请求超时时间（秒），防止本地模型卡死导致程序无响应。
    timeout: int = 120


# ---------------------------------------------------------------------------
# 天气工具配置（Open-Meteo，免费且无需 API Key）
# ---------------------------------------------------------------------------
@dataclass
class WeatherConfig:
    """Open-Meteo 天气查询相关配置。"""

    # 地理编码接口：城市名 -> 经纬度。
    geocoding_url: str = "https://geocoding-api.open-meteo.com/v1/search"
    # 天气查询接口：经纬度 -> 当前天气。
    weather_url: str = "https://api.open-meteo.com/v1/forecast"
    # 地理编码默认查询语言；中文城市名也通常能正确匹配。
    language: str = "zh"
    # 每次地理编码最多返回候选城市数量。
    count: int = 5
    # 请求超时时间（秒）。
    timeout: int = 15
    # 需要返回的当前天气字段（Open-Meteo 支持的 current 参数）。
    current_fields: tuple[str, ...] = (
        "temperature_2m",          # 当前温度（℃）
        "wind_speed_10m",          # 10 米高度风速（km/h）
        "weather_code",            # 天气状况代码（WMO 标准）
    )


# ---------------------------------------------------------------------------
# Agent 行为配置
# ---------------------------------------------------------------------------
@dataclass
class AgentConfig:
    """Agent 运行行为配置。"""

    # 系统提示词：告诉模型它可以调用哪些工具、何时调用。
    system_prompt: str = (
        "你是一个本地运行的多工具助手。"
        "当用户的问题需要精确计算、当前时间或实时天气时，"
        "请调用对应的工具获取信息，再基于工具结果回答。"
        "不要编造工具返回的数据。"
    )
    # 单次任务允许的最大工具调用轮数，防止模型陷入死循环。
    max_tool_rounds: int = 5
    # 是否在控制台打印工具调用详情，方便调试。
    verbose: bool = True


# ---------------------------------------------------------------------------
# 顶层配置对象
# ---------------------------------------------------------------------------
@dataclass
class AppConfig:
    """汇总所有子配置，作为全局唯一配置入口。"""

    model: ModelConfig = field(default_factory=ModelConfig)
    weather: WeatherConfig = field(default_factory=WeatherConfig)
    agent: AgentConfig = field(default_factory=AgentConfig)
    # 启用/禁用工具开关：若不想让模型使用某个工具，可在这里关掉。
    enabled_tools: Dict[str, bool] = field(
        default_factory=lambda: {
            "calculate": True,
            "get_current_time": True,
            "get_weather": True,
        }
    )

    def to_dict(self) -> Dict[str, Any]:
        """转成字典，便于打印或写入日志。"""
        return {
            "model": {
                "base_url": self.model.base_url,
                "model": self.model.model,
                "max_tokens": self.model.max_tokens,
                "temperature": self.model.temperature,
                "timeout": self.model.timeout,
            },
            "weather": {
                "geocoding_url": self.weather.geocoding_url,
                "weather_url": self.weather.weather_url,
                "language": self.weather.language,
                "count": self.weather.count,
                "timeout": self.weather.timeout,
            },
            "agent": {
                "system_prompt": self.agent.system_prompt,
                "max_tool_rounds": self.agent.max_tool_rounds,
                "verbose": self.agent.verbose,
            },
            "enabled_tools": self.enabled_tools,
        }


# 全局配置实例：其他文件直接 `from config import config` 使用。
config = AppConfig()
