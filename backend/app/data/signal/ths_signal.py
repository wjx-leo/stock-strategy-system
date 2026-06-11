"""
同花顺信号层数据接入模块

封装同花顺公开接口，提供当日强势股、北向资金实时/历史流向、
一致预期 EPS 等信号数据。
"""

import json
import os
import time
from datetime import datetime, date
from typing import Any, Dict, List, Optional

import httpx
from loguru import logger

# ---- 常量定义 ----
# 通用 User-Agent
_USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/125.0.0.0 Safari/537.36"
)
# 请求超时时间（秒）
_REQUEST_TIMEOUT = 15.0
# 北向历史数据本地缓存目录
_CACHE_DIR = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "data", "cache", "northbound"
)


def _get_headers() -> Dict[str, str]:
    """
    构造通用请求头

    Returns:
        包含 User-Agent 和常见 Referer 的请求头字典
    """
    return {
        "User-Agent": _USER_AGENT,
        "Referer": "https://www.10jqka.com.cn/",
        "Accept": "application/json, text/plain, */*",
    }


def _get_basic_headers() -> Dict[str, str]:
    """
    构造 basic.10jqka.com.cn 域名专用请求头

    Returns:
        适合一致预期等基本面数据接口的请求头
    """
    return {
        "User-Agent": _USER_AGENT,
        "Referer": "https://basic.10jqka.com.cn/",
        "Accept": "application/json, text/plain, */*",
    }


# =============================================================================
# 当日强势股 + 题材归因
# =============================================================================

async def get_hot_stocks() -> List[Dict[str, Any]]:
    """
    获取当日强势股列表及题材归因

    对接同花顺强势股公开接口，零鉴权，数据于 15:30 后更新。
    返回当日涨幅靠前的个股列表，包含涨跌幅、换手率、所属题材等。

    Returns:
        强势股列表，每项包含：
        - code: 股票代码
        - name: 股票名称
        - latest_price: 最新价
        - change_pct: 涨跌幅 (%)
        - turnover_rate: 换手率 (%)
        - volume: 成交量
        - amount: 成交额
        - theme: 题材/概念标签
        查询失败时返回空列表
    """
    # 同花顺强势股接口
    url = "https://dq.10jqka.com.cn/fuyao/hot_list_data/out/hot_list/v1/stock"
    params = {
        "stock_type": "a",
        "type": "hour",       # 小时级强势
        "list_type": "normal",
        "_": int(time.time() * 1000),  # 时间戳防缓存
    }

    try:
        async with httpx.AsyncClient(timeout=_REQUEST_TIMEOUT) as client:
            resp = await client.get(url, params=params, headers=_get_headers())
            resp.raise_for_status()
            body = resp.json()

        # 校验响应状态码
        if body.get("status_code") != 0 and body.get("code") != 0:
            # 兼容不同版本的返回格式
            if "data" not in body:
                logger.warning("[同花顺] 强势股接口返回异常: {}", body.get("message", ""))
                return []

        # 提取数据列表
        data_list = body.get("data", {}).get("stock_list", [])
        if data_list is None:
            # 尝试备用键名
            data_list = body.get("data", {}).get("list", [])
        if not data_list:
            return []

        result = []
        for item in data_list:
            result.append({
                "code": str(item.get("code", item.get("stock_code", ""))),
                "name": item.get("name", item.get("stock_name", "")),
                "latest_price": item.get("latest_price", item.get("price", 0)),
                "change_pct": item.get("change_pct", item.get("rate", 0)),
                "turnover_rate": item.get("turnover_rate", item.get("turnover", 0)),
                "volume": item.get("volume", item.get("vol", 0)),
                "amount": item.get("amount", item.get("money", 0)),
                "theme": item.get("reason", item.get("concept", item.get("tag", ""))),
            })

        return result

    except httpx.TimeoutException:
        logger.error("[同花顺] 强势股接口请求超时")
        return []
    except Exception as exc:
        logger.error("[同花顺] 强势股接口异常: {}", exc)
        return []


# =============================================================================
# 北向实时分钟级流向
# =============================================================================

async def get_northbound_realtime() -> Dict[str, Any]:
    """
    获取北向资金实时分钟级流向数据

    对接同花顺北向资金实时流向接口，返回当日每个交易分钟的
    净流入数据（通常为 262 个时间点，对应 9:30-15:00）。

    Returns:
        北向实时流向字典，包含：
        - trade_date: 交易日期
        - total_net_inflow: 当日累计净流入（亿元）
        - sh_net_inflow: 沪股通累计净流入（亿元）
        - sz_net_inflow: 深股通累计净流入（亿元）
        - minute_flow: 分钟级流向列表，每项包含 time/net_inflow/sh_net/sz_net
        查询失败时返回空字典
    """
    # 同花顺北向资金实时接口
    url = "https://dq.10jqka.com.cn/fuyao/hot_list_data/out/north_money_realtime"
    params = {
        "_": int(time.time() * 1000),
    }

    try:
        async with httpx.AsyncClient(timeout=_REQUEST_TIMEOUT) as client:
            resp = await client.get(url, params=params, headers=_get_headers())
            resp.raise_for_status()
            body = resp.json()

        data = body.get("data", {})
        if not data:
            logger.warning("[同花顺] 北向实时数据为空")
            return {}

        # 解析分钟级流向数据
        minute_data = data.get("minute_data", data.get("list", []))
        minute_flow = []
        for item in minute_data:
            if isinstance(item, dict):
                minute_flow.append({
                    "time": item.get("time", item.get("t", "")),
                    "net_inflow": item.get("net_inflow", item.get("value", 0)),
                    "sh_net": item.get("sh_net", item.get("hgt", 0)),
                    "sz_net": item.get("sz_net", item.get("sgt", 0)),
                })
            elif isinstance(item, list) and len(item) >= 4:
                # 兼容数组格式: [时间, 净流入, 沪股通, 深股通]
                minute_flow.append({
                    "time": str(item[0]),
                    "net_inflow": item[1],
                    "sh_net": item[2],
                    "sz_net": item[3],
                })

        return {
            "trade_date": data.get("trade_date", data.get("date", "")),
            "total_net_inflow": data.get("total_net_inflow", data.get("north_money", 0)),
            "sh_net_inflow": data.get("sh_net_inflow", data.get("hgt_money", 0)),
            "sz_net_inflow": data.get("sz_net_inflow", data.get("sgt_money", 0)),
            "minute_flow": minute_flow,
        }

    except httpx.TimeoutException:
        logger.error("[同花顺] 北向实时流向请求超时")
        return {}
    except Exception as exc:
        logger.error("[同花顺] 北向实时流向异常: {}", exc)
        return {}


# =============================================================================
# 北向历史流向（本地自缓存）
# =============================================================================

def _ensure_cache_dir() -> str:
    """
    确保北向历史缓存目录存在

    Returns:
        缓存目录绝对路径
    """
    cache_dir = os.path.abspath(_CACHE_DIR)
    os.makedirs(cache_dir, exist_ok=True)
    return cache_dir


def _load_cache(cache_file: str) -> Optional[List[Dict[str, Any]]]:
    """
    从本地缓存文件加载北向历史数据

    Args:
        cache_file: 缓存文件绝对路径

    Returns:
        缓存的数据列表，缓存不存在或已过期时返回 None
    """
    if not os.path.exists(cache_file):
        return None

    try:
        with open(cache_file, "r", encoding="utf-8") as f:
            cache_obj = json.load(f)

        # 校验缓存有效期：当日内有效
        cached_date = cache_obj.get("date", "")
        today_str = date.today().strftime("%Y-%m-%d")
        if cached_date != today_str:
            return None

        return cache_obj.get("data", [])

    except (json.JSONDecodeError, IOError) as exc:
        logger.warning("[同花顺] 北向历史缓存读取失败: {}", exc)
        return None


def _save_cache(cache_file: str, data: List[Dict[str, Any]]) -> None:
    """
    将北向历史数据保存到本地缓存

    Args:
        cache_file: 缓存文件绝对路径
        data: 待缓存的数据列表
    """
    try:
        cache_obj = {
            "date": date.today().strftime("%Y-%m-%d"),
            "updated_at": datetime.now().isoformat(),
            "data": data,
        }
        with open(cache_file, "w", encoding="utf-8") as f:
            json.dump(cache_obj, f, ensure_ascii=False, indent=2)
        logger.debug("[同花顺] 北向历史缓存已更新: {}", cache_file)

    except IOError as exc:
        logger.error("[同花顺] 北向历史缓存写入失败: {}", exc)


async def get_northbound_history() -> List[Dict[str, Any]]:
    """
    获取北向资金历史流向数据（带本地日缓存）

    从同花顺接口获取近 30 个交易日的北向资金净流入数据，
    并在本地文件系统进行当日缓存，避免重复请求。

    Returns:
        北向历史流向列表，每项包含：
        - trade_date: 交易日期
        - sh_net: 沪股通净流入（亿元）
        - sz_net: 深股通净流入（亿元）
        - total_net: 北向合计净流入（亿元）
        查询失败时返回空列表
    """
    cache_dir = _ensure_cache_dir()
    cache_file = os.path.join(cache_dir, "northbound_history.json")

    # 尝试从本地缓存加载
    cached = _load_cache(cache_file)
    if cached is not None:
        logger.debug("[同花顺] 北向历史数据命中本地缓存，共 {} 条", len(cached))
        return cached

    # 缓存未命中，请求远程接口
    url = "https://dq.10jqka.com.cn/fuyao/hot_list_data/out/north_money_history"
    params = {
        "days": 30,
        "_": int(time.time() * 1000),
    }

    try:
        async with httpx.AsyncClient(timeout=_REQUEST_TIMEOUT) as client:
            resp = await client.get(url, params=params, headers=_get_headers())
            resp.raise_for_status()
            body = resp.json()

        data_list = body.get("data", {})
        # 兼容 data 为 dict 或 list 两种格式
        if isinstance(data_list, dict):
            data_list = data_list.get("list", data_list.get("history", []))
        if not data_list:
            logger.warning("[同花顺] 北向历史数据为空")
            return []

        result = []
        for item in data_list:
            if isinstance(item, dict):
                result.append({
                    "trade_date": item.get("trade_date", item.get("date", "")),
                    "sh_net": item.get("sh_net", item.get("hgt", 0)),
                    "sz_net": item.get("sz_net", item.get("sgt", 0)),
                    "total_net": item.get("total_net", item.get("north_money", 0)),
                })
            elif isinstance(item, list) and len(item) >= 4:
                result.append({
                    "trade_date": str(item[0]),
                    "sh_net": item[1],
                    "sz_net": item[2],
                    "total_net": item[3],
                })

        # 写入本地缓存
        _save_cache(cache_file, result)
        logger.info("[同花顺] 北向历史数据已缓存，共 {} 条", len(result))

        return result

    except httpx.TimeoutException:
        logger.error("[同花顺] 北向历史接口请求超时")
        return []
    except Exception as exc:
        logger.error("[同花顺] 北向历史接口异常: {}", exc)
        return []


# =============================================================================
# 一致预期 EPS
# =============================================================================

async def get_consensus_eps(code: str) -> Dict[str, Any]:
    """
    获取个股一致预期 EPS（每股收益预测）

    直连 basic.10jqka.com.cn 接口，获取券商分析师对该股票的
    一致预期每股收益（EPS）数据。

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
        查询失败时返回空字典
    """
    # 同花顺基本面一致预期接口
    # basic.10jqka.com.cn 提供个股财务预测数据
    url = f"https://basic.10jqka.com.cn/api/stockph/concept/{code}"
    # 备用接口：财务预测
    forecast_url = f"https://basic.10jqka.com.cn/api/stockph/finance_forecast/{code}"

    try:
        async with httpx.AsyncClient(timeout=_REQUEST_TIMEOUT) as client:
            # 先尝试获取个股概念信息（含名称）
            resp = await client.get(url, headers=_get_basic_headers())
            resp.raise_for_status()
            concept_body = resp.json()

            # 获取财务预测数据
            forecast_resp = await client.get(forecast_url, headers=_get_basic_headers())
            forecast_resp.raise_for_status()
            forecast_body = forecast_resp.json()

        # 解析股票名称
        stock_name = ""
        concept_data = concept_body.get("data", {})
        if concept_data:
            stock_name = concept_data.get("stock_name", concept_data.get("name", ""))

        # 解析财务预测数据
        forecast_data = forecast_body.get("data", {})
        if not forecast_data:
            # 尝试备用数据结构
            forecast_data = forecast_body.get("result", {})

        # 提取 EPS 相关字段
        eps_forecast = forecast_data.get(
            "eps_forecast",
            forecast_data.get("this_year_eps", forecast_data.get("eps", 0)),
        )
        eps_next_year = forecast_data.get(
            "eps_next_year",
            forecast_data.get("next_year_eps", 0),
        )
        eps_ttm = forecast_data.get(
            "eps_ttm",
            forecast_data.get("rolling_eps", 0),
        )
        analyst_count = forecast_data.get(
            "analyst_count",
            forecast_data.get("researcher_num", forecast_data.get("count", 0)),
        )
        current_year = forecast_data.get(
            "current_year",
            forecast_data.get("year", datetime.now().year),
        )

        return {
            "code": code,
            "name": stock_name,
            "current_year": current_year,
            "eps_forecast": eps_forecast,
            "eps_next_year": eps_next_year,
            "eps_ttm": eps_ttm,
            "analyst_count": analyst_count,
        }

    except httpx.TimeoutException:
        logger.error("[同花顺] 一致预期EPS请求超时: code={}", code)
        return {}
    except Exception as exc:
        logger.error("[同花顺] 一致预期EPS异常: code={}, error={}", code, exc)
        return {}
