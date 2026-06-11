"""
东方财富全市场A股数据模块

通过东方财富数据中心 API 获取全市场A股列表数据，包含：
- 股票代码、名称
- 行业分类（申万一级行业）
- 概念板块标签

数据来源：datacenter-web.eastmoney.com RPT_F10_ORG_BASICINFO 报表
覆盖范围：全市场约 8000+ 只 A 股

数据缓存策略：
- 股票元数据（代码/名称/行业/概念）：缓存 1 小时
- 行业列表：从股票元数据中提取，缓存 1 小时
- 概念板块列表：缓存 1 小时
- 概念板块成分股：缓存 30 分钟
"""

import asyncio
import time
from typing import Any, Dict, List, Optional, Set

import httpx
from loguru import logger

# 东财数据中心 API 地址
_DATACENTER_URL = "https://datacenter-web.eastmoney.com/api/data/v1/get"
# 东财 Push2 API 地址
_PUSH2_URL = "https://push2.eastmoney.com/api/qt/clist/get"

# 请求头
_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/125.0.0.0 Safari/537.36"
    ),
    "Referer": "https://data.eastmoney.com/",
}

# 请求超时（秒）
_TIMEOUT = 30.0

# ==================== 模块级缓存 ====================

# 股票元数据缓存 [{code, name, industry, concepts}]
_stock_meta_cache: Optional[List[Dict[str, str]]] = None
_stock_meta_cache_ts: float = 0

# 行业列表缓存
_industry_cache: Optional[List[str]] = None
_industry_cache_ts: float = 0

# 概念板块列表缓存 [{code, name}]
_concept_board_cache: Optional[List[Dict[str, str]]] = None
_concept_board_cache_ts: float = 0

# 概念板块成分股缓存 {board_code: (Set[stock_code], timestamp)}
_concept_stock_cache: Dict[str, tuple] = {}

# 缓存过期时间（秒）
_META_TTL = 3600           # 股票元数据 1 小时
_INDUSTRY_TTL = 3600       # 行业列表 1 小时
_CONCEPT_BOARD_TTL = 3600  # 概念板块列表 1 小时
_CONCEPT_STOCK_TTL = 1800  # 概念成分股 30 分钟

# ETF元数据缓存
_etf_meta_cache: Optional[List[Dict[str, str]]] = None
_etf_meta_cache_ts: float = 0
_ETF_META_TTL = 3600  # ETF缓存1小时

# 请求限流
_last_request_time: float = 0
_MIN_REQUEST_INTERVAL = 0.5

# 异步锁：防止并发请求同时触发数据获取
_meta_fetch_lock = asyncio.Lock()


async def _async_throttle():
    """异步请求限流，避免频繁请求被封IP（不阻塞事件循环）"""
    global _last_request_time
    now = time.time()
    elapsed = now - _last_request_time
    if elapsed < _MIN_REQUEST_INTERVAL:
        await asyncio.sleep(_MIN_REQUEST_INTERVAL - elapsed)
    _last_request_time = time.time()


def _is_valid_stock_code(code: str) -> bool:
    """判断是否为有效的A股股票代码（6位数字，非指数）"""
    if not code or len(code) != 6 or not code.isdigit():
        return False
    # 过滤指数代码（以 99 开头的通常是指数）
    if code.startswith("99"):
        return False
    # 有效的 A 股代码前缀
    # - 沪市主板: 60xxxx
    # - 深市主板: 00xxxx
    # - 创业板: 30xxxx
    # - 科创板: 688xxx
    # - 北证: 8xxxxx, 4xxxxx, 920xxx
    return code[0] in ("0", "3", "4", "6", "8", "9")


# ================================================================
# 全市场A股元数据
# ================================================================

# 北证股票代码前缀
# 83xxxx: 新三板精选层
# 87xxxx: 新三板创新层
# 43xxxx: 新三板基础层
# 920xxx: 北交所新股（京A股）
_BJ_PREFIXES = ("83", "87", "43", "920")


def _is_bj_stock(code: str) -> bool:
    """判断是否为北证股票"""
    return len(code) == 6 and any(code.startswith(p) for p in _BJ_PREFIXES)


async def _fetch_stock_meta_from_datacenter() -> List[Dict[str, str]]:
    """
    从东方财富数据中心获取全市场A股元数据（包含北证股票）

    使用 RPT_F10_ORG_BASICINFO 报表，分页获取全部A股的：
    - SECURITY_CODE: 股票代码
    - SECURITY_NAME_ABBR: 股票简称
    - BOARD_NAME_1LEVEL: 申万一级行业
    - BLGAINIAN: 所属概念板块（逗号分隔）

    Returns:
        股票元数据列表
    """
    all_stocks = []
    page = 1
    page_size = 500

    logger.info("开始从东财数据中心获取全市场股票元数据...")

    async with httpx.AsyncClient(timeout=_TIMEOUT) as client:
        while True:
            await _async_throttle()

            params = {
                "reportName": "RPT_F10_ORG_BASICINFO",
                "columns": "SECURITY_CODE,SECURITY_NAME_ABBR,BOARD_NAME_1LEVEL,BLGAINIAN,BLGAINIAN_CODE",
                "filter": '(SECURITY_TYPE="A股")',
                "pageSize": page_size,
                "pageNumber": page,
                "sortColumns": "SECURITY_CODE",
                "sortTypes": "1",
            }

            try:
                resp = await client.get(
                    _DATACENTER_URL,
                    params=params,
                    headers=_HEADERS,
                )
                resp.raise_for_status()
                body = resp.json()

                if not body.get("success"):
                    logger.warning(
                        "数据中心查询失败: {}",
                        body.get("message", "未知错误"),
                    )
                    break

                result = body.get("result", {})
                records = result.get("data", [])
                total = result.get("count", 0)

                if not records:
                    break

                for record in records:
                    code = str(record.get("SECURITY_CODE", ""))
                    name = str(record.get("SECURITY_NAME_ABBR", ""))
                    industry = record.get("BOARD_NAME_1LEVEL") or ""
                    concepts = record.get("BLGAINIAN") or ""
                    concept_codes = record.get("BLGAINIAN_CODE") or ""

                    # 过滤无效代码
                    if not _is_valid_stock_code(code):
                        continue

                    all_stocks.append({
                        "code": code,
                        "name": name,
                        "industry": industry,
                        "concepts": concepts,
                        "concept_codes": concept_codes,
                    })

                logger.debug(
                    "已获取第 {} 页，共 {}/{} 条",
                    page,
                    len(all_stocks),
                    total,
                )

                # 判断是否还有下一页
                if page * page_size >= total:
                    break

                page += 1

            except httpx.TimeoutException:
                logger.error("数据中心请求超时，第 {} 页", page)
                break
            except Exception as exc:
                logger.error("数据中心请求异常: {}", exc)
                break

    logger.info("东财数据中心股票元数据获取完成，共 {} 只", len(all_stocks))
    return all_stocks


async def _fetch_bj_stock_list() -> List[Dict[str, str]]:
    """
    从腾讯财经接口获取北证股票列表

    使用大批次（每次200只）批量查询腾讯财经接口，
    大幅减少HTTP请求数量，从400次降到100次以内。

    Returns:
        北证股票列表
    """
    logger.info("开始获取北证股票列表...")

    # 北证股票代码范围：830001~839999, 430001~439999, 920001~920999
    bj_codes = []
    for i in range(830001, 840000):
        bj_codes.append(str(i))
    for i in range(430001, 440000):
        bj_codes.append(str(i))
    for i in range(920001, 921000):
        bj_codes.append(str(i))

    # 大批次查询（腾讯财经实际支持每次200只以上）
    batch_size = 200
    result = []

    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            for i in range(0, len(bj_codes), batch_size):
                batch = bj_codes[i:i + batch_size]
                codes_str = ",".join([f"bj{c}" for c in batch])

                try:
                    resp = await client.get(
                        f"https://qt.gtimg.cn/q={codes_str}",
                        headers={"User-Agent": "Mozilla/5.0"},
                    )
                    resp.raise_for_status()
                    # 腾讯接口返回GBK编码，手动解码
                    data = resp.content.decode("gbk", errors="replace")

                    for line in data.strip().split(";"):
                        if not line.strip() or "=" not in line or '"' not in line:
                            continue

                        parts = line.split('"')
                        if len(parts) < 2:
                            continue

                        values = parts[1].split("~")
                        if len(values) < 3:
                            continue

                        name = values[1]
                        code = values[2]

                        if code and name and code.isdigit() and len(code) == 6:
                            result.append({
                                "code": code,
                                "name": name,
                                "industry": "",
                                "concepts": "",
                                "concept_codes": "",
                            })

                except Exception as e:
                    logger.warning(f"查询北证股票批次失败: {e}")
                    continue

    except Exception as exc:
        logger.error(f"获取北证股票列表失败: {exc}")
        return []

    logger.info(f"北证股票列表获取完成，共 {len(result)} 只")
    return result


async def get_stock_meta_list() -> List[Dict[str, str]]:
    """
    获取全市场股票元数据列表（带缓存）

    Returns:
        股票元数据列表，每个元素包含：
        - code: 股票代码
        - name: 股票名称
        - industry: 所属行业
        - concepts: 所属概念（逗号分隔字符串）
        - concept_codes: 概念板块代码（逗号分隔字符串）
    """
    global _stock_meta_cache, _stock_meta_cache_ts

    # 快速路径：缓存有效时直接返回（无需获取锁）
    if _stock_meta_cache is not None and time.time() - _stock_meta_cache_ts < _META_TTL:
        logger.debug("命中股票元数据缓存，共 {} 只", len(_stock_meta_cache))
        return _stock_meta_cache

    # 使用异步锁防止并发请求重复获取数据
    async with _meta_fetch_lock:
        # 双重检查：等待锁期间其他协程可能已完成数据获取
        if _stock_meta_cache is not None and time.time() - _stock_meta_cache_ts < _META_TTL:
            logger.debug("锁等待后命中缓存，共 {} 只", len(_stock_meta_cache))
            return _stock_meta_cache

        logger.info("缓存未命中，开始获取全市场股票元数据...")

        # 获取A股数据
        a_stocks = await _fetch_stock_meta_from_datacenter()

        # 获取北证股票数据
        bj_stocks = await _fetch_bj_stock_list()

        # 合并数据，北证股票可能在A股数据中已经存在，需要去重
        existing_codes = {s["code"] for s in a_stocks}
        for bj in bj_stocks:
            if bj["code"] not in existing_codes:
                a_stocks.append(bj)

        _stock_meta_cache = a_stocks
        _stock_meta_cache_ts = time.time()

        logger.info("股票元数据缓存已更新，共 {} 只", len(a_stocks))
        return a_stocks


# ================================================================
# ETF元数据
# ================================================================

# ETF代码范围：
# - 沪市ETF: 510xxx~518xxx, 560xxx, 588xxx
# - 深市ETF: 159xxx
_ETF_CODE_RANGES = [
    (510000, 519000),  # 沪市ETF 510xxx~518xxx
    (560000, 564000),  # 沪市ETF 560xxx~563xxx
    (588000, 590000),  # 沪市ETF 588xxx
    (159000, 160000),  # 深市ETF 159xxx
]

_etf_fetch_lock = asyncio.Lock()


async def _fetch_etf_list() -> List[Dict[str, str]]:
    """
    从腾讯财经接口批量获取ETF列表

    遍历ETF代码范围，使用腾讯财经接口批量查询，
    过滤出有效的ETF（名称非空且不是空数据占位符）。

    Returns:
        ETF元数据列表
    """
    logger.info("开始获取ETF列表...")

    # 生成所有待查询的ETF代码
    etf_codes = []
    for start, end in _ETF_CODE_RANGES:
        for i in range(start, end):
            etf_codes.append(str(i))

    batch_size = 200
    result = []

    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            for i in range(0, len(etf_codes), batch_size):
                batch = etf_codes[i:i + batch_size]
                # 根据代码前缀添加市场前缀
                codes_str = ",".join([
                    f"sh{c}" if c[0] == "5" else f"sz{c}"
                    for c in batch
                ])

                try:
                    await _async_throttle()
                    resp = await client.get(
                        f"https://qt.gtimg.cn/q={codes_str}",
                        headers={"User-Agent": "Mozilla/5.0"},
                    )
                    resp.raise_for_status()
                    # 腾讯接口返回GBK编码，手动解码
                    data = resp.content.decode("gbk", errors="replace")

                    for line in data.strip().split(";"):
                        if not line.strip() or "=" not in line or '"' not in line:
                            continue

                        parts = line.split('"')
                        if len(parts) < 2:
                            continue

                        values = parts[1].split("~")
                        if len(values) < 5:
                            continue

                        name = values[1]
                        code = values[2]

                        # 过滤无效数据（空名称、代码不匹配）
                        if not code or not name or not code.isdigit() or len(code) != 6:
                            continue
                        # 过滤空数据占位符（名称为"-"或全空格）
                        if name.strip() in ("-", "") or "退市" in name:
                            continue

                        result.append({
                            "code": code,
                            "name": name,
                            "industry": "ETF",
                            "concepts": "",
                            "concept_codes": "",
                        })

                except Exception as e:
                    logger.warning(f"获取ETF批次失败: {e}")
                    continue

    except Exception as exc:
        logger.error(f"获取ETF列表失败: {exc}")
        return []

    # 去重（按code）
    seen = set()
    unique_result = []
    for item in result:
        if item["code"] not in seen:
            seen.add(item["code"])
            unique_result.append(item)

    logger.info(f"ETF列表获取完成，共 {len(unique_result)} 只")
    return unique_result


async def get_etf_meta_list() -> List[Dict[str, str]]:
    """
    获取ETF元数据列表（带缓存）

    Returns:
        ETF元数据列表
    """
    global _etf_meta_cache, _etf_meta_cache_ts

    # 快速路径：缓存有效时直接返回
    if _etf_meta_cache is not None and time.time() - _etf_meta_cache_ts < _ETF_META_TTL:
        logger.debug("命中ETF元数据缓存，共 {} 只", len(_etf_meta_cache))
        return _etf_meta_cache

    # 使用异步锁防止并发请求重复获取
    async with _etf_fetch_lock:
        # 双重检查
        if _etf_meta_cache is not None and time.time() - _etf_meta_cache_ts < _ETF_META_TTL:
            logger.debug("锁等待后命中ETF缓存，共 {} 只", len(_etf_meta_cache))
            return _etf_meta_cache

        etf_list = await _fetch_etf_list()
        _etf_meta_cache = etf_list
        _etf_meta_cache_ts = time.time()

        logger.info("ETF元数据缓存已更新，共 {} 只", len(etf_list))
        return etf_list


# ================================================================
# 行业列表
# ================================================================

async def get_all_industries() -> List[str]:
    """
    获取所有行业分类名称列表

    从全市场股票元数据中提取去重后的行业名称列表并排序返回。

    Returns:
        行业名称列表，已排序
    """
    global _industry_cache, _industry_cache_ts

    if _industry_cache is not None and time.time() - _industry_cache_ts < _INDUSTRY_TTL:
        return _industry_cache

    stocks = await get_stock_meta_list()
    industry_set: Set[str] = set()
    for stock in stocks:
        ind = stock.get("industry", "")
        if ind:
            industry_set.add(ind)

    industries = sorted(industry_set)

    _industry_cache = industries
    _industry_cache_ts = time.time()

    logger.info("提取行业列表完成，共 {} 个行业", len(industries))
    return industries


# ================================================================
# 概念板块
# ================================================================

async def get_concept_boards() -> List[Dict[str, str]]:
    """
    获取所有概念板块列表

    从股票元数据的概念标签中提取去重的概念列表。
    每个概念包含名称和代码。

    Returns:
        概念板块列表，每个元素包含 name 和 code
    """
    global _concept_board_cache, _concept_board_cache_ts

    if _concept_board_cache is not None and time.time() - _concept_board_cache_ts < _CONCEPT_BOARD_TTL:
        return _concept_board_cache

    stocks = await get_stock_meta_list()

    # 从所有股票的概念字段中提取去重的概念
    concept_map: Dict[str, str] = {}  # name -> code

    for stock in stocks:
        concepts_str = stock.get("concepts", "")
        codes_str = stock.get("concept_codes", "")
        if not concepts_str:
            continue

        concept_names = [c.strip() for c in concepts_str.split(",") if c.strip()]
        concept_code_list = [c.strip() for c in codes_str.split(",") if c.strip()]

        for i, name in enumerate(concept_names):
            if name and name not in concept_map:
                # 匹配对应位置的代码
                code = concept_code_list[i] if i < len(concept_code_list) else ""
                concept_map[name] = code

    # 转换为列表并排序
    boards = [
        {"name": name, "code": code}
        for name, code in sorted(concept_map.items())
    ]

    _concept_board_cache = boards
    _concept_board_cache_ts = time.time()

    logger.info("概念板块列表提取完成，共 {} 个概念", len(boards))
    return boards


async def search_concept_stocks(keyword: str) -> Set[str]:
    """
    按概念关键词搜索匹配的股票代码

    在所有股票的概念标签中模糊匹配关键词，
    返回所有匹配到的股票代码集合。

    Args:
        keyword: 概念关键词（如 "央企改革"、"人工智能"、"新能源"）

    Returns:
        匹配到的股票代码集合
    """
    if not keyword:
        return set()

    kw = keyword.strip().lower()

    # 从股票元数据中直接匹配概念标签
    stocks = await get_stock_meta_list()
    matched_codes: Set[str] = set()

    for stock in stocks:
        concepts_str = stock.get("concepts", "").lower()
        if kw in concepts_str:
            matched_codes.add(stock["code"])

    logger.info("概念关键词 '{}' 共匹配 {} 只股票", keyword, len(matched_codes))
    return matched_codes
