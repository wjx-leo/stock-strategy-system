"""
同花顺一致预期 EPS 数据接入模块

封装同花顺基本面数据接口，直连 basic.10jqka.com.cn，
提供机构一致预期 EPS（每股收益预测）数据。

数据来源：
- basic.10jqka.com.cn/api/stockph/finance_forecast/{code}
"""

from typing import Any, Dict

import httpx
from loguru import logger

# ---- 常量定义 ----
# 同花顺基本面接口基础地址
_THS_BASE_URL = "https://basic.10jqka.com.cn"
# 一致预期财务预测接口路径模板
_FORECAST_PATH = "/api/stockph/finance_forecast/{code}"
# 通用 User-Agent，模拟 macOS Chrome 浏览器
_USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/125.0.0.0 Safari/537.36"
)
# 请求超时时间（秒）
_REQUEST_TIMEOUT = 15.0


def _get_headers() -> Dict[str, str]:
    """
    构造同花顺基本面接口专用请求头

    Returns:
        包含 User-Agent 和 Referer 的请求头字典
    """
    return {
        "User-Agent": _USER_AGENT,
        "Referer": "https://basic.10jqka.com.cn/",
        "Accept": "application/json, text/plain, */*",
    }


async def get_consensus_eps(code: str) -> Dict[str, Any]:
    """
    获取个股机构一致预期 EPS

    直连 basic.10jqka.com.cn 接口，获取券商分析师对该股票的
    一致预期每股收益（EPS）数据，包含当年、次年、历史滚动 EPS，
    以及覆盖该股票的分析师数量。

    Args:
        code: 股票代码，如 "600519"

    Returns:
        一致预期 EPS 字典，包含：
        - code: 股票代码
        - name: 股票名称
        - current_year: 当前预测年度
        - eps_forecast: 当年一致预期 EPS
        - eps_next_year: 次年一致预期 EPS
        - eps_ttm: 滚动 EPS (TTM)
        - analyst_count: 覆盖分析师数量
        - pe_forecast: 当年预期市盈率
        - pe_next_year: 次年预期市盈率
        - revenue_forecast: 当年预期营收（亿元）
        - net_profit_forecast: 当年预期净利润（亿元）
        查询失败时返回空字典
    """
    if not code:
        logger.warning("[同花顺一致预期] 股票代码为空")
        return {}

    # 构造财务预测接口地址
    forecast_url = f"{_THS_BASE_URL}{_FORECAST_PATH.format(code=code)}"

    try:
        async with httpx.AsyncClient(timeout=_REQUEST_TIMEOUT) as client:
            logger.debug("[同花顺一致预期] 请求财务预测: code={}", code)

            resp = await client.get(forecast_url, headers=_get_headers())
            resp.raise_for_status()
            body = resp.json()

        # 解析响应数据（兼容多种返回结构）
        data = body.get("data", body.get("result", {}))
        if not data:
            # 尝试从顶层提取
            if isinstance(body, dict) and any(
                k in body for k in ("eps", "eps_forecast", "this_year_eps")
            ):
                data = body
            else:
                logger.warning(
                    "[同花顺一致预期] 返回数据为空: code={}", code,
                )
                return {}

        # 获取股票名称（可能在不同字段）
        stock_name = data.get("stock_name", data.get("name", ""))

        # 获取当前预测年度
        current_year = data.get(
            "current_year",
            data.get("year", data.get("forecast_year", 0)),
        )

        # 提取当年一致预期 EPS
        # 兼容字段名：eps_forecast / this_year_eps / eps / predict_this_year_eps
        eps_forecast = _safe_float(
            data.get("eps_forecast", data.get("this_year_eps", data.get("eps", 0)))
        )

        # 提取次年一致预期 EPS
        eps_next_year = _safe_float(
            data.get("eps_next_year", data.get("next_year_eps", data.get("predict_next_year_eps", 0)))
        )

        # 提取滚动 EPS (TTM)
        eps_ttm = _safe_float(
            data.get("eps_ttm", data.get("rolling_eps", data.get("ttm_eps", 0)))
        )

        # 提取覆盖分析师数量
        analyst_count = _safe_int(
            data.get("analyst_count", data.get("researcher_num", data.get("count", 0)))
        )

        # 提取预期市盈率
        pe_forecast = _safe_float(
            data.get("pe_forecast", data.get("predict_this_year_pe", 0))
        )
        pe_next_year = _safe_float(
            data.get("pe_next_year", data.get("predict_next_year_pe", 0))
        )

        # 提取预期营收和净利润
        revenue_forecast = _safe_float(
            data.get("revenue_forecast", data.get("predict_this_year_revenue", 0))
        )
        net_profit_forecast = _safe_float(
            data.get("net_profit_forecast", data.get("predict_this_year_net_profit", 0))
        )

        result = {
            "code": code,
            "name": stock_name,
            "current_year": current_year,
            "eps_forecast": eps_forecast,
            "eps_next_year": eps_next_year,
            "eps_ttm": eps_ttm,
            "analyst_count": analyst_count,
            "pe_forecast": pe_forecast,
            "pe_next_year": pe_next_year,
            "revenue_forecast": revenue_forecast,
            "net_profit_forecast": net_profit_forecast,
        }

        logger.info(
            "[同花顺一致预期] 获取成功: code={}, 当年EPS={}, 次年EPS={}, 分析师={}",
            code, eps_forecast, eps_next_year, analyst_count,
        )
        return result

    except httpx.TimeoutException:
        logger.error("[同花顺一致预期] 请求超时: code={}", code)
        return {}
    except httpx.HTTPStatusError as exc:
        logger.error(
            "[同花顺一致预期] HTTP 错误: code={}, status={}",
            code, exc.response.status_code,
        )
        return {}
    except Exception as exc:
        logger.error("[同花顺一致预期] 异常: code={}, error={}", code, exc)
        return {}


def _safe_float(value: Any, default: float = 0.0) -> float:
    """
    安全地将值转换为浮点数

    Args:
        value: 待转换的值
        default: 转换失败时的默认值

    Returns:
        转换后的浮点数
    """
    if value is None:
        return default
    try:
        return float(value)
    except (ValueError, TypeError):
        return default


def _safe_int(value: Any, default: int = 0) -> int:
    """
    安全地将值转换为整数

    Args:
        value: 待转换的值
        default: 转换失败时的默认值

    Returns:
        转换后的整数
    """
    if value is None:
        return default
    try:
        return int(float(value))
    except (ValueError, TypeError):
        return default
