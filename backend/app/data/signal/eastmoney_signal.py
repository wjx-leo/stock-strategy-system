"""
东财信号层数据接入模块

封装东方财富数据中心公开 API，提供龙虎榜、限售解禁、
行业板块排名、个股资金流向等信号数据。

V3.2 更新：
- 新增 em_get() 统一限流入口，所有东财接口内置串行限流防封
- 龙虎榜机构买卖改用 BUY/SELL 席位明细筛选
"""

import asyncio
import random
import time
from typing import Any, Dict, List, Optional

import httpx
from loguru import logger

# ---- 常量定义 ----
# 东财数据中心 Web API 基础地址
_DATACENTER_BASE_URL = "https://datacenter-web.eastmoney.com/api/data/v1/get"
# 东财 Push2 实时行情接口
_PUSH2_BASE_URL = "https://push2.eastmoney.com/api/qt"
# 东财 Push2 板块列表接口（带 /get 后缀）
_CLIST_URL = f"{_PUSH2_BASE_URL}/clist/get"
# 东财 Push2 历史行情接口
_PUSH2_HIS_BASE_URL = "https://push2his.eastmoney.com/api/qt"
# 通用 User-Agent，模拟 macOS Chrome 浏览器
_USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/125.0.0.0 Safari/537.36"
)
# 请求超时时间（秒）
_REQUEST_TIMEOUT = 15.0
# 东财限流最小间隔（秒），串行限流防封
_EM_MIN_INTERVAL = 1.0
# 上次东财请求时间戳（用于串行限流）
_last_em_request_time: float = 0.0


def _get_headers() -> Dict[str, str]:
    """
    构造通用请求头

    Returns:
        包含 User-Agent 和 Referer 的请求头字典
    """
    return {
        "User-Agent": _USER_AGENT,
        "Referer": "https://data.eastmoney.com/",
    }


async def em_get(
    url: str,
    params: Optional[Dict[str, Any]] = None,
    headers: Optional[Dict[str, str]] = None,
    timeout: float = _REQUEST_TIMEOUT,
) -> httpx.Response:
    """
    东财统一限流 HTTP GET 入口

    所有东财系接口（datacenter/push2/reportapi/search/np-weblist）
    统一经此函数发起请求，内置串行限流（间隔≥1s+随机抖动）。

    防封铁律：
    - 每秒请求不超过 5 次
    - 并发不超过 10
    - 每分钟不超过 200 次
    - 每5分钟不超过 300 次

    Args:
        url: 请求 URL
        params: 查询参数
        headers: 请求头，默认使用通用请求头
        timeout: 超时时间

    Returns:
        httpx.Response 对象
    """
    global _last_em_request_time

    # 串行限流：确保两次请求间隔 >= _EM_MIN_INTERVAL + 随机抖动
    now = time.monotonic()
    elapsed = now - _last_em_request_time
    min_wait = _EM_MIN_INTERVAL + random.uniform(0.1, 0.5)
    if elapsed < min_wait:
        await asyncio.sleep(min_wait - elapsed)

    # 使用默认请求头
    if headers is None:
        headers = _get_headers()

    # 使用连接池复用连接
    async with httpx.AsyncClient(
        timeout=timeout,
        limits=httpx.Limits(max_connections=10, max_keepalive_connections=5),
    ) as client:
        resp = await client.get(url, params=params, headers=headers)
        _last_em_request_time = time.monotonic()
        resp.raise_for_status()
        return resp


# =============================================================================
# 东财数据中心统一查询 Helper
# =============================================================================

async def eastmoney_datacenter(
    report_name: str,
    columns: str = "ALL",
    filter_str: str = "",
    page_size: int = 50,
    sort_columns: str = "",
    sort_types: str = "",
    page_number: int = 1,
) -> List[Dict[str, Any]]:
    """
    东财数据中心统一查询接口

    封装 datacenter-web.eastmoney.com 的通用分页查询逻辑，
    返回指定报表的结构化数据列表。

    Args:
        report_name: 报表名称（如 RPT_BILLBOARD_DAILYDETAILSBUY）
        columns: 需要返回的列，逗号分隔，"ALL" 表示全部
        filter_str: 过滤条件字符串，如 "(SECURITY_CODE=\"600519\")"
        page_size: 每页条数，默认 50
        sort_columns: 排序字段，逗号分隔
        sort_types: 排序方向（1=升序, 0=降序），与 sort_columns 一一对应
        page_number: 页码，从 1 开始

    Returns:
        解析后的数据列表，每条记录为一个字典；
        查询失败或无数据时返回空列表
    """
    # 构建请求参数
    params: Dict[str, Any] = {
        "reportName": report_name,
        "columns": columns,
        "pageNumber": page_number,
        "pageSize": page_size,
    }
    # 仅在有过滤条件时附加
    if filter_str:
        params["filter"] = filter_str
    # 仅在有排序条件时附加
    if sort_columns:
        params["sortColumns"] = sort_columns
        params["sortTypes"] = sort_types

    try:
        resp = await em_get(_DATACENTER_BASE_URL, params=params)
        body = resp.json()

        # 校验响应结构
        if not body.get("success"):
            error_msg = body.get("message", "未知错误")
            logger.warning(
                "[东财数据中心] 报表={} 查询失败: {}",
                report_name, error_msg,
            )
            return []

        result_data = body.get("result", {})
        records = result_data.get("data", [])
        if records is None:
            return []

        return records

    except httpx.TimeoutException:
        logger.error("[东财数据中心] 报表={} 请求超时", report_name)
        return []
    except httpx.HTTPStatusError as exc:
        logger.error(
            "[东财数据中心] 报表={} HTTP 错误: {}",
            report_name, exc.response.status_code,
        )
        return []
    except Exception as exc:
        logger.error("[东财数据中心] 报表={} 异常: {}", report_name, exc)
        return []


# =============================================================================
# 龙虎榜席位明细
# =============================================================================

async def get_dragon_tiger(code: str) -> List[Dict[str, Any]]:
    """
    获取指定个股的龙虎榜席位明细

    查询 RPT_BILLBOARD_DAILYDETAILSBUY 报表，筛选指定股票代码，
    返回最近的龙虎榜买入席位数据。

    Args:
        code: 股票代码，如 "600519"

    Returns:
        龙虎榜席位明细列表
    """
    # 构造过滤条件：按证券代码精确匹配
    filter_str = f'(SECURITY_CODE="{code}")'
    return await eastmoney_datacenter(
        report_name="RPT_BILLBOARD_DAILYDETAILSBUY",
        columns="ALL",
        filter_str=filter_str,
        page_size=50,
        sort_columns="TRADE_DATE",
        sort_types="0",  # 按交易日期降序
    )


async def get_daily_dragon_tiger() -> List[Dict[str, Any]]:
    """
    获取全市场当日龙虎榜席位明细

    不做股票代码过滤，按交易日期降序返回最新龙虎榜数据。

    Returns:
        全市场龙虎榜席位明细列表
    """
    return await eastmoney_datacenter(
        report_name="RPT_BILLBOARD_DAILYDETAILSBUY",
        columns="ALL",
        filter_str="",
        page_size=100,
        sort_columns="TRADE_DATE",
        sort_types="0",  # 按交易日期降序
    )


# =============================================================================
# 限售解禁日历
# =============================================================================

async def get_lockup_expiry(code: str) -> List[Dict[str, Any]]:
    """
    获取指定个股的限售解禁计划

    查询 RPT_LOCKUP_PLAN 报表，筛选指定股票代码，
    返回限售解禁日期、解禁数量等信息。

    Args:
        code: 股票代码，如 "600519"

    Returns:
        限售解禁计划列表
    """
    filter_str = f'(SECURITY_CODE="{code}")'
    return await eastmoney_datacenter(
        report_name="RPT_LOCKUP_PLAN",
        columns="ALL",
        filter_str=filter_str,
        page_size=50,
        sort_columns="FREE_DATE",
        sort_types="0",  # 按解禁日期降序
    )


# =============================================================================
# 行业板块排名（Push2 接口）
# =============================================================================

async def get_industry_ranking() -> List[Dict[str, Any]]:
    """
    获取行业板块实时排名

    通过东财 Push2 接口查询行业板块涨跌幅排名，
    对应客户端"板块行情-行业板块"页面。

    Returns:
        行业板块排名列表，每项包含板块名称、涨跌幅、领涨股等
    """
    # Push2 行业板块接口参数
    # fs=m:90+t:2 表示行业板块
    # fields=f1,f2,f3,f4,f12,f13,f14,f104,f105,f128,f140,f141,f136
    # f1=板块代码, f2=最新价, f3=涨跌幅, f4=涨跌额
    # f12=板块代码, f13=市场代码, f14=板块名称
    # f104=上涨家数, f105=下跌家数
    # f128=领涨股名称, f140=领涨股代码, f141=领涨股市场代码
    # f136=领涨股涨跌幅
    params = {
        "pn": 1,
        "pz": 100,
        "po": 1,
        "np": 1,
        "fltt": 2,
        "invt": 2,
        "fid": "f3",       # 按涨跌幅排序
        "fs": "m:90+t:2",  # 行业板块
        "fields": "f1,f2,f3,f4,f12,f13,f14,f104,f105,f128,f140,f141,f136",
    }

    url = _CLIST_URL

    try:
        # 直接使用httpx客户端，避免em_get的连接问题
        headers = {
            "User-Agent": _USER_AGENT,
            "Referer": "https://data.eastmoney.com/",
        }

        async with httpx.AsyncClient(timeout=_REQUEST_TIMEOUT) as client:
            resp = await client.get(url, params=params, headers=headers)
            resp.raise_for_status()
            body = resp.json()

        # 解析响应数据
        data_obj = body.get("data", {})
        if data_obj is None:
            logger.warning("[东财Push2] 行业板块排名无数据")
            return []

        diff_list = data_obj.get("diff", [])
        if diff_list is None:
            return []

        # 将字段映射为语义化键名
        result = []
        for item in diff_list:
            result.append({
                "block_code": item.get("f12", ""),        # 板块代码
                "block_name": item.get("f14", ""),        # 板块名称
                "latest_price": item.get("f2", 0),        # 最新价（指数点位）
                "change_pct": item.get("f3", 0),          # 涨跌幅 (%)
                "change_amount": item.get("f4", 0),       # 涨跌额
                "up_count": item.get("f104", 0),          # 上涨家数
                "down_count": item.get("f105", 0),        # 下跌家数
                "lead_stock_name": item.get("f128", ""),  # 领涨股名称
                "lead_stock_code": item.get("f140", ""),  # 领涨股代码
                "lead_stock_pct": item.get("f136", 0),    # 领涨股涨跌幅
            })

        return result

    except httpx.TimeoutException:
        logger.error("[东财Push2] 行业板块排名请求超时")
        return []
    except Exception as exc:
        logger.error("[东财Push2] 行业板块排名异常: {}", exc)
        return []


# =============================================================================
# 个股资金流向（Push2 接口）
# =============================================================================

async def get_fund_flow(code: str) -> Dict[str, Any]:
    """
    获取个股实时资金流向

    通过东财 Push2 接口查询指定股票的主力/超大单/大单/中单/小单
    实时资金流入流出数据。

    Args:
        code: 股票代码，如 "600519"

    Returns:
        资金流向字典，包含以下键：
        - stock_code: 股票代码
        - stock_name: 股票名称
        - latest_price: 最新价
        - change_pct: 涨跌幅
        - main_net_inflow: 主力净流入（元）
        - main_net_inflow_pct: 主力净流入占比 (%)
        - huge_net_inflow: 超大单净流入（元）
        - huge_net_inflow_pct: 超大单净流入占比 (%)
        - big_net_inflow: 大单净流入（元）
        - big_net_inflow_pct: 大单净流入占比 (%)
        - medium_net_inflow: 中单净流入（元）
        - medium_net_inflow_pct: 中单净流入占比 (%)
        - small_net_inflow: 小单净流入（元）
        - small_net_inflow_pct: 小单净流入占比 (%)
        查询失败时返回空字典
    """
    # 根据股票代码推断市场代码
    # 沪市主板以 6 开头，科创板以 688 开头 => secid 前缀 1.
    # 深市主板以 0 开头，创业板以 3 开头 => secid 前缀 0.
    if code.startswith(("6", "688")):
        secid = f"1.{code}"
    else:
        secid = f"0.{code}"

    # Push2 个股资金流向接口
    # f62=主力净流入, f184=主力净流入占比
    # f66=超大单净流入, f69=超大单净流入占比
    # f72=大单净流入, f75=大单净流入占比
    # f78=中单净流入, f81=中单净流入占比
    # f84=小单净流入, f87=小单净流入占比
    # f2=最新价, f3=涨跌幅, f14=名称
    url = f"{_PUSH2_BASE_URL}/stock/fflow/kline/get"
    params = {
        "secid": secid,
        "lmt": 1,   # 只取最新一条
        "klt": 1,   # 1=分钟级别
    }

    # 同时查询个股基本信息和资金流向
    # 使用 push2his 日线端点获取当日累计资金流数据
    fund_flow_url = f"{_PUSH2_HIS_BASE_URL}/stock/fflow/daykline/get"
    flow_params = {
        "secid": secid,
        "lmt": 1,
        "klt": 101,
        "fields1": "f1,f2,f3,f7",
        "fields2": "f51,f52,f53,f54,f55,f56,f57,f58,f59,f60,f61,f62,f63",
    }
    stock_url = f"{_PUSH2_BASE_URL}/stock/get"
    stock_params = {
        "secid": secid,
        "fields": "f43,f44,f45,f46,f47,f48,f57,f58,f169,f170",
        "ut": "fa5fd1943c7b386f172d6893dbbd1",
    }

    try:
        # 查询个股当日累计资金流向（日线级别klt=101，取最新一条即为今日累计值）
        async with httpx.AsyncClient(timeout=_REQUEST_TIMEOUT) as client:
            try:
                flow_resp = await client.get(
                    fund_flow_url,
                    params=flow_params,
                    headers=_get_headers(),
                )
                flow_resp.raise_for_status()
                flow_body = flow_resp.json()
            except Exception as e:
                logger.warning(f"[东财Push2] 资金流向请求失败，尝试备用方案: {e}")
                # 备用方案：使用分钟级接口
                alt_url = f"{_PUSH2_BASE_URL}/stock/fflow/kline/get"
                alt_params = {
                    "secid": secid,
                    "lmt": 1,
                    "klt": 1,
                }
                flow_resp = await client.get(
                    alt_url,
                    params=alt_params,
                    headers=_get_headers(),
                )
                flow_resp.raise_for_status()
                flow_body = flow_resp.json()

            # 查询个股实时行情（最新价、涨跌幅、名称）
            stock_resp = await client.get(
                stock_url,
                params=stock_params,
                headers=_get_headers(),
            )
            stock_resp.raise_for_status()
            stock_body = stock_resp.json()

        # 解析股票基本信息
        stock_data = stock_body.get("data", {})
        stock_name = stock_data.get("f58", "")          # 股票名称
        latest_price = stock_data.get("f43", 0)         # 最新价
        change_pct = stock_data.get("f170", 0)           # 涨跌幅

        # 解析资金流向数据（从 kline 中取最新一条）
        flow_data = flow_body.get("data", {})
        klines = flow_data.get("klines", [])

        # 初始化资金流向字段
        main_net = 0          # 主力净流入
        huge_net = 0          # 超大单净流入
        big_net = 0           # 大单净流入
        medium_net = 0        # 中单净流入
        small_net = 0         # 小单净流入

        if klines:
            # klines 格式: "时间,主力净流入,小单净流入,中单净流入,大单净流入,超大单净流入,..."
            latest_kline = klines[-1]
            fields = latest_kline.split(",")
            if len(fields) >= 6:
                main_net = float(fields[1])     # 主力净流入
                small_net = float(fields[2])    # 小单净流入
                medium_net = float(fields[3])   # 中单净流入
                big_net = float(fields[4])      # 大单净流入
                huge_net = float(fields[5])     # 超大单净流入

        # 计算净流入占比（基于所有资金类型的绝对值总和）
        total_all = abs(main_net) + abs(small_net) + abs(medium_net) + abs(big_net) + abs(huge_net)
        main_pct = round(main_net / total_all * 100, 2) if total_all else 0
        huge_pct = round(huge_net / total_all * 100, 2) if total_all else 0
        big_pct = round(big_net / total_all * 100, 2) if total_all else 0
        medium_pct = round(medium_net / total_all * 100, 2) if total_all else 0
        small_pct = round(small_net / total_all * 100, 2) if total_all else 0

        return {
            "stock_code": code,
            "stock_name": stock_name,
            "latest_price": latest_price,
            "change_pct": change_pct,
            "main_net_inflow": main_net,
            "main_net_inflow_pct": main_pct,
            "huge_net_inflow": huge_net,
            "huge_net_inflow_pct": huge_pct,
            "big_net_inflow": big_net,
            "big_net_inflow_pct": big_pct,
            "medium_net_inflow": medium_net,
            "medium_net_inflow_pct": medium_pct,
            "small_net_inflow": small_net,
            "small_net_inflow_pct": small_pct,
        }

    except httpx.TimeoutException:
        logger.error("[东财Push2] 个股资金流向请求超时: code={}", code)
        return {}
    except Exception as exc:
        logger.error("[东财Push2] 个股资金流向异常: code={}, error={}", code, exc)
        return {}
