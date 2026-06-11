"""
东财资金面与筹码层数据接入模块

封装东方财富数据中心公开 API，提供：
- 融资融券明细（RPT_MARGIN_TRADEDETAIL）
- 大宗交易明细（RPT_BLOCKTRADE_DETAIL）
- 股东户数变化（RPT_HOLDERNUM_CHG）
- 分红送转历史（RPT_SHAREBONUS_DET）
- 个股资金流向 120 日（push2his 接口）

V3.2 更新：所有东财接口统一使用 em_get() 限流防封

数据来源：
- https://datacenter-web.eastmoney.com/api/data/v1/get
- https://push2his.eastmoney.com/api/qt
"""

from typing import Any, Dict, List

import httpx
from loguru import logger

from app.data.signal.eastmoney_signal import em_get

# ---- 常量定义 ----
# 东财数据中心 Web API 基础地址
_DATACENTER_BASE_URL = "https://datacenter-web.eastmoney.com/api/data/v1/get"
# 东财 Push2 历史行情接口基础地址
_PUSH2_HIS_BASE_URL = "https://push2his.eastmoney.com/api/qt"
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
    构造东财数据中心接口专用请求头

    Returns:
        包含 User-Agent 和 Referer 的请求头字典
    """
    return {
        "User-Agent": _USER_AGENT,
        "Referer": "https://data.eastmoney.com/",
    }


async def _eastmoney_datacenter(
    report_name: str,
    columns: str = "ALL",
    filter_str: str = "",
    page_size: int = 50,
    sort_columns: str = "",
    sort_types: str = "",
    page_number: int = 1,
) -> List[Dict[str, Any]]:
    """
    东财数据中心统一查询接口（内部辅助函数）

    封装 datacenter-web.eastmoney.com 的通用分页查询逻辑，
    返回指定报表的结构化数据列表。

    Args:
        report_name: 报表名称（如 RPT_MARGIN_TRADEDETAIL）
        columns: 需要返回的列，逗号分隔，"ALL" 表示全部
        filter_str: 过滤条件字符串，如 '(SECURITY_CODE="600519")'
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


async def get_margin_trading(code: str) -> List[Dict[str, Any]]:
    """
    获取个股融资融券明细数据

    查询 RPT_MARGIN_TRADEDETAIL 报表，筛选指定股票代码，
    返回按日期降序的融资融券交易记录。

    Args:
        code: 股票代码，如 "600519"

    Returns:
        融资融券明细列表，每项包含：
        - trade_date: 交易日期
        - security_code: 证券代码
        - security_name: 证券名称
        - rzye: 融资余额（元）
        - rzmre: 融资买入额（元）
        - rzche: 融资偿还额（元）
        - rqye: 融券余额（元）
        - rqmcl: 融券卖出量（股）
        - rqchl: 融券偿还量（股）
        - rqyl: 融券余量（股）
        查询失败时返回空列表
    """
    if not code:
        logger.warning("[东财资金面] 融资融券查询：股票代码为空")
        return []

    filter_str = f'(SECURITY_CODE="{code}")'
    records = await _eastmoney_datacenter(
        report_name="RPT_MARGIN_TRADEDETAIL",
        columns="ALL",
        filter_str=filter_str,
        page_size=50,
        sort_columns="TRADE_DATE",
        sort_types="0",  # 按交易日期降序
    )

    # 标准化字段名，统一为小写语义化键名
    result = []
    for item in records:
        result.append({
            "trade_date": item.get("TRADE_DATE", ""),
            "security_code": item.get("SECURITY_CODE", code),
            "security_name": item.get("SECURITY_NAME_ABBR", ""),
            "rzye": item.get("RZYE", 0),         # 融资余额
            "rzmre": item.get("RZMRE", 0),        # 融资买入额
            "rzche": item.get("RZCHE", 0),        # 融资偿还额
            "rqye": item.get("RQYE", 0),          # 融券余额
            "rqmcl": item.get("RQMCL", 0),        # 融券卖出量
            "rqchl": item.get("RQCHL", 0),        # 融券偿还量
            "rqyl": item.get("RQYL", 0),          # 融券余量
        })

    logger.info(
        "[东财资金面] 融资融券明细获取成功: code={}, 共{}条",
        code, len(result),
    )
    return result


async def get_block_trades(code: str) -> List[Dict[str, Any]]:
    """
    获取个股大宗交易明细数据

    查询 RPT_BLOCKTRADE_DETAIL 报表，筛选指定股票代码，
    返回按日期降序的大宗交易记录。

    Args:
        code: 股票代码，如 "600519"

    Returns:
        大宗交易明细列表，每项包含：
        - trade_date: 交易日期
        - security_code: 证券代码
        - security_name: 证券名称
        - trade_price: 成交价格
        - trade_volume: 成交量（股）
        - trade_amount: 成交金额（元）
        - buyer_name: 买方营业部
        - seller_name: 卖方营业部
        - premium_rate: 溢价率（%）
        查询失败时返回空列表
    """
    if not code:
        logger.warning("[东财资金面] 大宗交易查询：股票代码为空")
        return []

    filter_str = f'(SECURITY_CODE="{code}")'
    records = await _eastmoney_datacenter(
        report_name="RPT_BLOCKTRADE_DETAIL",
        columns="ALL",
        filter_str=filter_str,
        page_size=50,
        sort_columns="TRADE_DATE",
        sort_types="0",  # 按交易日期降序
    )

    # 标准化字段名
    result = []
    for item in records:
        result.append({
            "trade_date": item.get("TRADE_DATE", ""),
            "security_code": item.get("SECURITY_CODE", code),
            "security_name": item.get("SECURITY_NAME_ABBR", ""),
            "trade_price": item.get("DEAL_PRICE", 0),
            "trade_volume": item.get("DEAL_VOLUME", 0),
            "trade_amount": item.get("DEAL_AMOUNT", 0),
            "buyer_name": item.get("BUYER_NAME", ""),
            "seller_name": item.get("SALE_NAME", ""),
            "premium_rate": item.get("PREMIUM_RATIO", 0),
        })

    logger.info(
        "[东财资金面] 大宗交易明细获取成功: code={}, 共{}条",
        code, len(result),
    )
    return result


async def get_shareholder_count(code: str) -> List[Dict[str, Any]]:
    """
    获取个股股东户数变化数据

    查询 RPT_HOLDERNUM_CHG 报表，筛选指定股票代码，
    返回按日期降序的股东户数变化记录。

    Args:
        code: 股票代码，如 "600519"

    Returns:
        股东户数变化列表，每项包含：
        - end_date: 截止日期
        - security_code: 证券代码
        - security_name: 证券名称
        - holder_num: 股东户数
        - holder_num_change: 户数变动
        - holder_num_change_rate: 户数变动比例（%）
        - avg_amount: 户均持股金额（元）
        - avg_volume: 户均持股数量（股）
        查询失败时返回空列表
    """
    if not code:
        logger.warning("[东财资金面] 股东户数查询：股票代码为空")
        return []

    filter_str = f'(SECURITY_CODE="{code}")'
    records = await _eastmoney_datacenter(
        report_name="RPT_HOLDERNUM_CHG",
        columns="ALL",
        filter_str=filter_str,
        page_size=50,
        sort_columns="END_DATE",
        sort_types="0",  # 按截止日期降序
    )

    # 标准化字段名
    result = []
    for item in records:
        result.append({
            "end_date": item.get("END_DATE", ""),
            "security_code": item.get("SECURITY_CODE", code),
            "security_name": item.get("SECURITY_NAME_ABBR", ""),
            "holder_num": item.get("HOLDER_NUM", 0),
            "holder_num_change": item.get("HOLDER_NUM_CHANGE", 0),
            "holder_num_change_rate": item.get("HOLDER_NUM_RATIO", 0),
            "avg_amount": item.get("AVG_FREE_SHARES", 0),
            "avg_volume": item.get("AVG_AMOUNT", 0),
        })

    logger.info(
        "[东财资金面] 股东户数变化获取成功: code={}, 共{}条",
        code, len(result),
    )
    return result


async def get_dividend_history(code: str) -> List[Dict[str, Any]]:
    """
    获取个股分红送转历史数据

    查询 RPT_SHAREBONUS_DET 报表，筛选指定股票代码，
    返回按公告日期降序的分红送转记录。

    Args:
        code: 股票代码，如 "600519"

    Returns:
        分红送转历史列表，每项包含：
        - announce_date: 公告日期
        - security_code: 证券代码
        - security_name: 证券名称
        - report_year: 报告年度
        - bonus_shares: 每股送股（股）
        - transfer_shares: 每股转增（股）
        - dividend_per_share: 每股分红（元）
        - record_date: 股权登记日
        - ex_date: 除权除息日
        - pay_date: 派息日
        查询失败时返回空列表
    """
    if not code:
        logger.warning("[东财资金面] 分红送转查询：股票代码为空")
        return []

    filter_str = f'(SECURITY_CODE="{code}")'
    records = await _eastmoney_datacenter(
        report_name="RPT_SHAREBONUS_DET",
        columns="ALL",
        filter_str=filter_str,
        page_size=50,
        sort_columns="NOTICE_DATE",
        sort_types="0",  # 按公告日期降序
    )

    # 标准化字段名
    result = []
    for item in records:
        result.append({
            "announce_date": item.get("NOTICE_DATE", ""),
            "security_code": item.get("SECURITY_CODE", code),
            "security_name": item.get("SECURITY_NAME_ABBR", ""),
            "report_year": item.get("REPORT_YEAR", ""),
            "bonus_shares": item.get("BONUS_IT_RATIO", 0),
            "transfer_shares": item.get("TRANSFER_IT_RATIO", 0),
            "dividend_per_share": item.get("PRETAX_BONUS_RMB", 0),
            "record_date": item.get("EQUITY_RECORD_DATE", ""),
            "ex_date": item.get("EX_DIVIDEND_DATE", ""),
            "pay_date": item.get("DIVIDEND_DATE", ""),
        })

    logger.info(
        "[东财资金面] 分红送转历史获取成功: code={}, 共{}条",
        code, len(result),
    )
    return result


async def get_fund_flow_120d(code: str) -> List[Dict[str, Any]]:
    """
    获取个股资金流向 120 日数据

    通过东财 Push2 历史接口获取指定股票近 120 个交易日的
    主力/超大单/大单/中单/小单每日净流入数据。

    Args:
        code: 股票代码，如 "600519"

    Returns:
        120 日资金流向列表，每项包含：
        - trade_date: 交易日期
        - main_net_inflow: 主力净流入（元）
        - small_net_inflow: 小单净流入（元）
        - medium_net_inflow: 中单净流入（元）
        - big_net_inflow: 大单净流入（元）
        - huge_net_inflow: 超大单净流入（元）
        查询失败时返回空列表
    """
    if not code:
        logger.warning("[东财资金面] 资金流120日查询：股票代码为空")
        return []

    # 根据股票代码推断市场代码
    # 沪市主板以 6 开头，科创板以 688 开头 => secid 前缀 1.
    # 深市主板以 0 开头，创业板以 3 开头 => secid 前缀 0.
    if code.startswith(("6", "688")):
        secid = f"1.{code}"
    else:
        secid = f"0.{code}"

    # Push2 资金流向 kline 接口
    # klt=101 表示日线级别，lmt=120 表示取最近 120 条
    # f51=日期, f52=主力净流入, f53=小单净流入, f54=中单净流入
    # f55=大单净流入, f56=超大单净流入
    url = f"{_PUSH2_HIS_BASE_URL}/stock/fflow/daykline/get"
    params = {
        "secid": secid,
        "lmt": 120,   # 最近 120 个交易日
        "klt": 101,   # 日线级别
        "fields1": "f1,f2,f3,f7",
        "fields2": "f51,f52,f53,f54,f55,f56,f57,f58,f59,f60,f61,f62,f63",
    }

    try:
        logger.debug(
            "[东财资金面] 请求资金流120日: code={}, secid={}",
            code, secid,
        )

        resp = await em_get(url, params=params)
        body = resp.json()

        # 解析响应数据
        data_obj = body.get("data", {})
        if not data_obj:
            logger.warning("[东财资金面] 资金流120日无数据: code={}", code)
            return []

        klines = data_obj.get("klines", [])
        if not klines:
            logger.warning("[东财资金面] 资金流120日 klines 为空: code={}", code)
            return []

        # 解析 kline 数据
        # 格式: "日期,主力净流入,小单净流入,中单净流入,大单净流入,超大单净流入,..."
        result = []
        for kline in klines:
            fields = kline.split(",")
            if len(fields) < 6:
                continue

            result.append({
                "trade_date": fields[0],
                "main_net_inflow": _safe_float(fields[1]),
                "small_net_inflow": _safe_float(fields[2]),
                "medium_net_inflow": _safe_float(fields[3]),
                "big_net_inflow": _safe_float(fields[4]),
                "huge_net_inflow": _safe_float(fields[5]),
            })

        logger.info(
            "[东财资金面] 资金流120日获取成功: code={}, 共{}天",
            code, len(result),
        )
        return result

    except httpx.TimeoutException:
        logger.error("[东财资金面] 资金流120日请求超时: code={}", code)
        return []
    except httpx.HTTPStatusError as exc:
        logger.error(
            "[东财资金面] 资金流120日 HTTP 错误: code={}, status={}",
            code, exc.response.status_code,
        )
        return []
    except Exception as exc:
        logger.error("[东财资金面] 资金流120日异常: code={}, error={}", code, exc)
        return []


def _safe_float(value: str, default: float = 0.0) -> float:
    """
    安全地将字符串转换为浮点数

    Args:
        value: 待转换的字符串
        default: 转换失败时的默认值

    Returns:
        转换后的浮点数
    """
    if not value or value.strip() == "-":
        return default
    try:
        return float(value.strip())
    except (ValueError, TypeError):
        return default
