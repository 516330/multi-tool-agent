"""
tools.py — Three tools: implementation and registration.

Contains:
1. calculate        - Safe math expression evaluation based on ast (no eval)
2. get_current_time - Returns the current date and time
3. get_weather      - Free weather lookup via Open-Meteo (geocoding first, then weather)

Every tool returns a string so it can be fed directly back to the model as a tool result.
"""
from __future__ import annotations

import ast
import json
import math
import operator
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from typing import Any, Callable, Dict

from config import config


# ===========================================================================
# Tool 1: calculate - safe math expression evaluation
# ===========================================================================

# Whitelist of allowed math functions: only these may appear in an expression.
_ALLOWED_FUNCTIONS: Dict[str, Callable[..., float]] = {
    "sqrt": math.sqrt,     # square root
    "sin": math.sin,       # sine (radians)
    "cos": math.cos,       # cosine (radians)
    "tan": math.tan,       # tangent (radians)
    "log": math.log,       # natural logarithm
    "log10": math.log10,   # base-10 logarithm
    "exp": math.exp,       # exponential e^x
    "abs": abs,            # absolute value
    "floor": math.floor,   # round down
    "ceil": math.ceil,     # round up
}

# Allowed math constants.
_ALLOWED_CONSTANTS: Dict[str, float] = {
    "pi": math.pi,
    "e": math.e,
}

# Whitelist of allowed operators: node type -> operator function.
_ALLOWED_OPERATORS: Dict[type, Callable[[Any, Any], Any]] = {
    ast.Add: operator.add,      # +
    ast.Sub: operator.sub,      # -
    ast.Mult: operator.mul,     # *
    ast.Div: operator.truediv,  # /
    ast.Mod: operator.mod,      # %
    ast.Pow: operator.pow,      # **
}

# Whitelist of unary operators: -x and +x.
_ALLOWED_UNARY_OPERATORS: Dict[type, Callable[[Any], Any]] = {
    ast.USub: operator.neg,
    ast.UAdd: operator.pos,
}


def _safe_eval_node(node: ast.AST) -> Any:
    """
    Recursively evaluate an AST node.

    Only whitelisted node types are allowed; everything else raises an error,
    which prevents arbitrary code execution at the root (much safer than eval).
    """
    # Root expression node
    if isinstance(node, ast.Expression):
        return _safe_eval_node(node.body)
    # Numeric literals (only int / float allowed)
    if isinstance(node, ast.Constant):
        if isinstance(node.value, (int, float)):
            return node.value
        raise ValueError(f"不支持的常量类型: {type(node.value).__name__}")
    # Binary operations: a + b, a * b, a ** b, etc.
    if isinstance(node, ast.BinOp):
        op_func = _ALLOWED_OPERATORS.get(type(node.op))
        if op_func is None:
            raise ValueError(f"不支持的运算符: {type(node.op).__name__}")
        left = _safe_eval_node(node.left)
        right = _safe_eval_node(node.right)
        return op_func(left, right)
    # Unary operations: -a, +a
    if isinstance(node, ast.UnaryOp):
        op_func = _ALLOWED_UNARY_OPERATORS.get(type(node.op))
        if op_func is None:
            raise ValueError(f"不支持的一元运算符: {type(node.op).__name__}")
        return op_func(_safe_eval_node(node.operand))
    # Function calls: only whitelisted function names are allowed
    if isinstance(node, ast.Call):
        if not isinstance(node.func, ast.Name):
            raise ValueError("只支持简单的函数调用，如 sqrt(9)")
        func_name = node.func.id
        if func_name not in _ALLOWED_FUNCTIONS:
            raise ValueError(f"不允许的函数: {func_name}")
        # Arguments must also be safe expressions, keyword arguments are not allowed
        args = [_safe_eval_node(arg) for arg in node.args]
        if node.keywords:
            raise ValueError("函数调用不允许使用关键字参数")
        return _ALLOWED_FUNCTIONS[func_name](*args)
    # Constant names: pi, e
    if isinstance(node, ast.Name):
        if node.id in _ALLOWED_CONSTANTS:
            return _ALLOWED_CONSTANTS[node.id]
        raise ValueError(f"不允许的变量名: {node.id}")
    # Reject any other node (attribute access, subscripts, comprehensions, lambdas, etc.)
    raise ValueError(f"不支持的表达式节点: {type(node).__name__}")


def calculate(expression: str) -> str:
    """
    Safely evaluate a math expression.

    Supports addition, subtraction, multiplication, division, parentheses,
    power (**), modulo (%), the functions sqrt, sin, cos, tan, log, log10,
    exp, abs, floor, ceil, and the constants pi and e.

    :param expression: Math expression string, e.g. "sqrt(2) * sin(pi / 4)"
    :return: String with the result; on error returns an error message.
    """
    try:
        # mode="eval" ensures only expressions can be parsed, not statements
        tree = ast.parse(expression, mode="eval")
        result = _safe_eval_node(tree)
        return f"计算结果: {expression} = {result}"
    except ZeroDivisionError:
        return "计算错误: 除数为零"
    except (ValueError, SyntaxError) as exc:
        return f"计算错误: {exc}"
    except OverflowError:
        return "计算错误: 数值溢出"


# ===========================================================================
# Tool 2: get_current_time - current date and time
# ===========================================================================

def get_current_time() -> str:
    """
    Return the current local date and time, no arguments.

    :return: A string such as "2026-12-24 10:06:30 Thursday".
    """
    now = datetime.now()
    weekdays = ["星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日"]
    weekday = weekdays[now.weekday()]
    return f"当前时间: {now.strftime('%Y-%m-%d %H:%M:%S')} {weekday}"


# ===========================================================================
# Tool 3: get_weather - Open-Meteo weather lookup
# ===========================================================================

# WMO weather code -> description (Open-Meteo uses the WMO standard).
_WMO_WEATHER_CODES: Dict[int, str] = {
    0: "晴",
    1: "大致晴",
    2: "局部多云",
    3: "阴",
    45: "雾",
    48: "凇雾",
    51: "小毛毛雨",
    53: "中等毛毛雨",
    55: "大毛毛雨",
    56: "冻毛毛雨",
    57: "强冻毛毛雨",
    61: "小雨",
    63: "中雨",
    65: "大雨",
    66: "冻雨",
    67: "强冻雨",
    71: "小雪",
    73: "中雪",
    75: "大雪",
    77: "雪粒",
    80: "小阵雨",
    81: "中阵雨",
    82: "强阵雨",
    85: "小阵雪",
    86: "大阵雪",
    95: "雷暴",
    96: "雷暴伴小冰雹",
    99: "雷暴伴大冰雹",
}


def _http_get_json(url: str, params: Dict[str, Any], timeout: int) -> Dict[str, Any]:
    """
    Send a GET request and parse the JSON response.

    :param url: Request URL
    :param params: Query parameters
    :param timeout: Timeout in seconds
    :return: The parsed JSON dictionary
    """
    query = urllib.parse.urlencode(params)
    full_url = f"{url}?{query}"
    req = urllib.request.Request(full_url, headers={"User-Agent": "local-agent/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def get_weather(city: str) -> str:
    """
    Look up the current weather for a city: geocode to get coordinates, then fetch weather.

    Steps:
    1. Call the Open-Meteo geocoding API to resolve the city name to coordinates;
    2. Use the coordinates to call the forecast API for current temperature, wind, and condition.

    :param city: City name, e.g. "Beijing" or "Shanghai"
    :return: Weather description string; on error returns an error message.
    """
    # Input validation: reject non-strings or blank cities directly, no pointless request
    if not isinstance(city, str) or not city.strip():
        return "查询失败: 城市名称为空，请提供有效的城市名称"
    city = city.strip()
    try:
        # ---- Step 1: geocoding, city name -> coordinates ----
        geo = _http_get_json(
            config.weather.geocoding_url,
            {
                "name": city,
                "count": config.weather.count,
                "language": config.weather.language,
                "format": "json",
            },
            config.weather.timeout,
        )
        results = geo.get("results")
        if not results:
            return f"查询失败: 找不到城市 '{city}'，请检查城市名称"
        # Take the first match (usually the most relevant one)
        location = results[0]
        if not isinstance(location, dict):
            return f"查询失败: 城市 '{city}' 的地理信息异常，请稍后再试"
        latitude = location.get("latitude")
        longitude = location.get("longitude")
        if latitude is None or longitude is None:
            return f"查询失败: 城市 '{city}' 的地理信息不完整（缺少经纬度），请稍后再试"
        name = location.get("name", city)
        country = location.get("country", "")

        # ---- Step 2: query current weather using the coordinates ----
        weather = _http_get_json(
            config.weather.weather_url,
            {
                "latitude": latitude,
                "longitude": longitude,
                "current": ",".join(config.weather.current_fields),
                "timezone": "auto",  # use the local timezone automatically
            },
            config.weather.timeout,
        )
        current = weather.get("current")
        if not isinstance(current, dict):
            return f"查询失败: 暂未获取到 '{city}' 的当前天气数据，请稍后再试"
        # Completeness check: missing keys or None values raise a clear error, never a fake success with None
        # Using is None keeps valid 0 C, zero wind, and weather code 0 working
        null_fields = [
            f for f in config.weather.current_fields
            if current.get(f) is None
        ]
        if null_fields:
            return (
                f"查询失败: '{city}' 的天气数据不完整"
                f"（缺少或为空: {', '.join(null_fields)}），请稍后再试"
            )
        temperature = current["temperature_2m"]          # temperature C
        wind_speed = current["wind_speed_10m"]           # wind speed km/h
        weather_code = current["weather_code"]           # WMO weather code
        condition = _WMO_WEATHER_CODES.get(weather_code, f"未知代码({weather_code})")
        return (
            f"{name}（{country}）当前天气: "
            f"{condition}, 温度 {temperature}℃, 风速 {wind_speed} km/h"
        )
    except urllib.error.HTTPError as exc:
        if exc.code == 429:
            return "查询失败: 天气服务请求过于频繁（429），请稍后再试"
        return f"查询失败: 天气服务返回 HTTP {exc.code}，请稍后再试"
    except urllib.error.URLError as exc:
        return f"查询失败: 网络错误（{exc.reason}），请检查网络连接"
    except TimeoutError:
        return "查询失败: 请求天气服务超时，请稍后再试"
    except OSError as exc:
        return f"查询失败: 网络连接异常（{exc}），请稍后再试"
    except (json.JSONDecodeError, UnicodeDecodeError):
        return "查询失败: 天气服务返回了无效数据，请稍后再试"


# ===========================================================================
# Tool registry: used for model tool calls (function calling)
# ===========================================================================

# Description and JSON Schema for each tool, sent to Ollama so the
# model can decide which tool to call and with what arguments.
TOOLS: list[Dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "calculate",
            "description": (
                "安全地计算数学表达式。支持加减乘除、括号、幂（**）、取模（%），"
                "以及 sqrt、sin、cos、tan、log、log10、exp 等函数和常量 pi、e。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "expression": {
                        "type": "string",
                        "description": "数学表达式，例如 'sqrt(2) * sin(pi/4)'",
                    },
                },
                "required": ["expression"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_current_time",
            "description": "获取当前的日期和时间。",
            "parameters": {
                "type": "object",
                "properties": {},
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_weather",
            "description": "查询指定城市的当前天气，返回温度、风速和天气状况。",
            "parameters": {
                "type": "object",
                "properties": {
                    "city": {
                        "type": "string",
                        "description": "城市名称，例如 '北京' 或 'Shanghai'",
                    },
                },
                "required": ["city"],
                "additionalProperties": False,
            },
        },
    },
]

# Tool name -> implementation function, used for dispatch.
_TOOL_IMPLEMENTATIONS: Dict[str, Callable[..., str]] = {
    "calculate": calculate,
    "get_current_time": get_current_time,
    "get_weather": get_weather,
}


def get_enabled_tools() -> list[Dict[str, Any]]:
    """
    Return the enabled tools (filter out tools disabled in the config).

    :return: List of tool definitions
    """
    return [
        tool for tool in TOOLS
        if config.enabled_tools.get(tool["function"]["name"], False)
    ]


def call_tool(name: str, arguments: Dict[str, Any]) -> str:
    """
    Dispatch and execute a tool call by name.

    :param name: Tool name
    :param arguments: Tool arguments dictionary
    :return: String returned by the tool
    """
    func = _TOOL_IMPLEMENTATIONS.get(name)
    if func is None:
        return f"错误: 未知工具 '{name}'"
    # Re-check the switch at the execution entry, so a disabled tool cannot be invoked directly
    if not config.enabled_tools.get(name, False):
        return f"错误: 工具 '{name}' 已被禁用，无法执行"
    try:
        return func(**arguments)
    except TypeError as exc:
        return f"错误: 工具 '{name}' 参数不正确（{exc}）"
