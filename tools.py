"""
tools.py —— 三个工具的实现与注册。

包含：
1. calculate          —— 基于 ast 的安全数学表达式计算（禁止 eval）
2. get_current_time   —— 返回当前日期时间
3. get_weather        —— Open-Meteo 免费天气查询（先地理编码，再查天气）

所有工具函数统一返回字符串，方便直接作为工具调用结果喂回给模型。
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
# 工具一：calculate —— 安全的数学表达式计算
# ===========================================================================

# 允许使用的数学函数白名单：只有这里的函数才能出现在表达式里。
_ALLOWED_FUNCTIONS: Dict[str, Callable[..., float]] = {
    "sqrt": math.sqrt,     # 平方根
    "sin": math.sin,       # 正弦（弧度）
    "cos": math.cos,       # 余弦（弧度）
    "tan": math.tan,       # 正切（弧度）
    "log": math.log,       # 自然对数
    "log10": math.log10,   # 常用对数
    "exp": math.exp,       # 指数 e^x
    "abs": abs,            # 绝对值
    "floor": math.floor,   # 向下取整
    "ceil": math.ceil,     # 向上取整
}

# 允许的数学常量。
_ALLOWED_CONSTANTS: Dict[str, float] = {
    "pi": math.pi,
    "e": math.e,
}

# 允许的运算符白名单：节点类型 -> 运算函数。
_ALLOWED_OPERATORS: Dict[type, Callable[[Any, Any], Any]] = {
    ast.Add: operator.add,      # +
    ast.Sub: operator.sub,      # -
    ast.Mult: operator.mul,     # *
    ast.Div: operator.truediv,  # /
    ast.Mod: operator.mod,      # %
    ast.Pow: operator.pow,      # **
}

# 一元运算符白名单：-x 和 +x。
_ALLOWED_UNARY_OPERATORS: Dict[type, Callable[[Any], Any]] = {
    ast.USub: operator.neg,
    ast.UAdd: operator.pos,
}


def _safe_eval_node(node: ast.AST) -> Any:
    """
    递归求值一个 AST 节点。

    只放行白名单内的节点类型，其他一律抛错，
    从根本上杜绝任意代码执行（比 eval 安全得多）。
    """
    # 表达式根节点
    if isinstance(node, ast.Expression):
        return _safe_eval_node(node.body)
    # 数字字面量（只允许 int / float）
    if isinstance(node, ast.Constant):
        if isinstance(node.value, (int, float)):
            return node.value
        raise ValueError(f"不支持的常量类型: {type(node.value).__name__}")
    # 二元运算：a + b、a * b、a ** b 等
    if isinstance(node, ast.BinOp):
        op_func = _ALLOWED_OPERATORS.get(type(node.op))
        if op_func is None:
            raise ValueError(f"不支持的运算符: {type(node.op).__name__}")
        left = _safe_eval_node(node.left)
        right = _safe_eval_node(node.right)
        return op_func(left, right)
    # 一元运算：-a、+a
    if isinstance(node, ast.UnaryOp):
        op_func = _ALLOWED_UNARY_OPERATORS.get(type(node.op))
        if op_func is None:
            raise ValueError(f"不支持的一元运算符: {type(node.op).__name__}")
        return op_func(_safe_eval_node(node.operand))
    # 函数调用：只允许白名单内的函数名
    if isinstance(node, ast.Call):
        if not isinstance(node.func, ast.Name):
            raise ValueError("只支持简单的函数调用，如 sqrt(9)")
        func_name = node.func.id
        if func_name not in _ALLOWED_FUNCTIONS:
            raise ValueError(f"不允许的函数: {func_name}")
        # 参数也必须是安全表达式，且不允许关键字参数
        args = [_safe_eval_node(arg) for arg in node.args]
        if node.keywords:
            raise ValueError("函数调用不允许使用关键字参数")
        return _ALLOWED_FUNCTIONS[func_name](*args)
    # 常量名：pi、e
    if isinstance(node, ast.Name):
        if node.id in _ALLOWED_CONSTANTS:
            return _ALLOWED_CONSTANTS[node.id]
        raise ValueError(f"不允许的变量名: {node.id}")
    # 其他任何节点（属性访问、下标、推导式、lambda 等）一律拒绝
    raise ValueError(f"不支持的表达式节点: {type(node).__name__}")


def calculate(expression: str) -> str:
    """
    安全地计算数学表达式。

    支持：加减乘除、括号、幂（**）、取模（%），
    以及 sqrt、sin、cos、tan、log、log10、exp、abs、floor、ceil 函数
    和常量 pi、e。

    :param expression: 数学表达式字符串，例如 "sqrt(2) * sin(pi / 4)"
    :return: 计算结果的字符串；出错时返回错误说明
    """
    try:
        # mode="eval" 保证只能解析表达式，不能解析语句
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
# 工具二：get_current_time —— 当前日期时间
# ===========================================================================

def get_current_time() -> str:
    """
    返回当前本地日期和时间，无参数。

    :return: 形如 "2026-12-24 10:06:30 星期四" 的字符串
    """
    now = datetime.now()
    weekdays = ["星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日"]
    weekday = weekdays[now.weekday()]
    return f"当前时间: {now.strftime('%Y-%m-%d %H:%M:%S')} {weekday}"


# ===========================================================================
# 工具三：get_weather —— Open-Meteo 天气查询
# ===========================================================================

# WMO 天气状况代码 -> 中文描述（Open-Meteo 使用 WMO 标准）。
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
    发送 GET 请求并解析 JSON 响应。

    :param url: 请求地址
    :param params: 查询参数
    :param timeout: 超时秒数
    :return: 解析后的 JSON 字典
    """
    query = urllib.parse.urlencode(params)
    full_url = f"{url}?{query}"
    req = urllib.request.Request(full_url, headers={"User-Agent": "local-agent/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def get_weather(city: str) -> str:
    """
    查询指定城市的当前天气：先地理编码拿经纬度，再查天气。

    流程：
    1. 调用 Open-Meteo 地理编码接口，把城市名解析成经纬度；
    2. 用经纬度调用天气预报接口，取当前温度、风速、天气状况。

    :param city: 城市名，例如 "北京" 或 "Shanghai"
    :return: 天气描述字符串；出错时返回错误说明
    """
    # 入参校验：非字符串或空白城市直接拦截，不发无意义请求
    if not isinstance(city, str) or not city.strip():
        return "查询失败: 城市名称为空，请提供有效的城市名称"
    city = city.strip()
    try:
        # ---- 第一步：地理编码，城市名 -> 经纬度 ----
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
        # 取第一个匹配结果（通常是最相关的）
        location = results[0]
        if not isinstance(location, dict):
            return f"查询失败: 城市 '{city}' 的地理信息异常，请稍后再试"
        latitude = location.get("latitude")
        longitude = location.get("longitude")
        if latitude is None or longitude is None:
            return f"查询失败: 城市 '{city}' 的地理信息不完整（缺少经纬度），请稍后再试"
        name = location.get("name", city)
        country = location.get("country", "")

        # ---- 第二步：根据经纬度查询当前天气 ----
        weather = _http_get_json(
            config.weather.weather_url,
            {
                "latitude": latitude,
                "longitude": longitude,
                "current": ",".join(config.weather.current_fields),
                "timezone": "auto",  # 自动使用当地时区
            },
            config.weather.timeout,
        )
        current = weather.get("current")
        if not isinstance(current, dict):
            return f"查询失败: 暂未获取到 '{city}' 的当前天气数据，请稍后再试"
        # 完整性校验：字段缺失或值为 None 都明确报错，绝不返回含 None 的假成功
        # 用 is None 判断，不会误伤合法的 0℃、零风速、天气代码 0
        null_fields = [
            f for f in config.weather.current_fields
            if current.get(f) is None
        ]
        if null_fields:
            return (
                f"查询失败: '{city}' 的天气数据不完整"
                f"（缺少或为空: {', '.join(null_fields)}），请稍后再试"
            )
        temperature = current["temperature_2m"]          # 温度 ℃
        wind_speed = current["wind_speed_10m"]           # 风速 km/h
        weather_code = current["weather_code"]           # WMO 天气代码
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
# 工具注册表：供模型工具调用（function calling）使用
# ===========================================================================

# 每个工具的描述与参数 JSON Schema，会随请求发送给 Ollama，
# 模型据此决定调用哪个工具、传什么参数。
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
                "properties": {},  # 无参数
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

# 工具名 -> 实现函数的映射，供分发调用。
_TOOL_IMPLEMENTATIONS: Dict[str, Callable[..., str]] = {
    "calculate": calculate,
    "get_current_time": get_current_time,
    "get_weather": get_weather,
}


def get_enabled_tools() -> list[Dict[str, Any]]:
    """
    返回启用状态的工具列表（过滤掉 config 中禁用的工具）。

    :return: 工具定义列表
    """
    return [
        tool for tool in TOOLS
        if config.enabled_tools.get(tool["function"]["name"], False)
    ]


def call_tool(name: str, arguments: Dict[str, Any]) -> str:
    """
    按名称分发并执行工具调用。

    :param name: 工具名称
    :param arguments: 工具参数字典
    :return: 工具执行结果的字符串
    """
    func = _TOOL_IMPLEMENTATIONS.get(name)
    if func is None:
        return f"错误: 未知工具 '{name}'"
    # 执行入口再次校验开关，防止工具被禁用后仍被直接调起
    if not config.enabled_tools.get(name, False):
        return f"错误: 工具 '{name}' 已被禁用，无法执行"
    try:
        return func(**arguments)
    except TypeError as exc:
        return f"错误: 工具 '{name}' 参数不正确（{exc}）"
