"""
行情数据 API 路由模块

提供股票行情相关接口:
- 实时行情查询
- K线数据获取
- 五档盘口查询
- 股票筛选列表（基于东方财富全市场数据）
- 行业列表 / 概念板块列表
- 个股详情聚合(行情+估值+资金流+研报+新闻)
- 智能选股
- 大盘指数行情
- 涨跌停统计
- 行业/概念资金流向
"""

import asyncio
import re
from typing import List, Optional, Dict, Any
from pydantic import BaseModel, Field

import httpx
from fastapi import APIRouter, HTTPException, Query
from loguru import logger
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_session
from app.data.market.tencent_client import get_tencent_client
from app.data.market.mootdx_client import get_mootdx_client
from app.data.market.eastmoney_stock_list import (
    get_stock_meta_list,
    get_etf_meta_list,
    get_all_industries,
    get_concept_boards,
    search_concept_stocks,
)
from app.data.signal.eastmoney_signal import get_fund_flow, em_get, get_industry_ranking
from app.models.database import Strategy

# 创建路由器实例
router = APIRouter()

# ==================== 首页大盘指数代码定义 ====================
# 主要大盘指数及其代码和市场前缀
_INDEX_CODES = [
    {"code": "000001", "market": "sh", "name": "上证指数"},
    {"code": "399001", "market": "sz", "name": "深证成指"},
    {"code": "399006", "market": "sz", "name": "创业板指"},
    {"code": "000688", "market": "sh", "name": "科创50"},
    {"code": "899050", "market": "bj", "name": "北证50"},
]


@router.get("/quote/{code}", summary="获取单只股票实时行情")
async def get_quote(code: str):
    """
    获取单只股票的实时行情快照

    Args:
        code: 股票代码，如 "600000"、"000001"

    Returns:
        包含最新价、涨跌幅、成交量等实时行情数据
    """
    try:
        # 使用腾讯财经接口获取实时行情
        client = get_tencent_client()
        quote = client.get_single_quote(code)

        if quote is None:
            raise HTTPException(
                status_code=404,
                detail=f"未找到股票 {code} 的行情数据"
            )

        return {
            "code": 200,
            "message": "获取成功",
            "data": quote,
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"获取股票行情异常: code={code}, error={e}")
        raise HTTPException(status_code=500, detail=f"获取行情失败: {str(e)}")


@router.get("/kline/{code}", summary="获取K线数据")
async def get_kline(
    code: str,
    category: int = Query(4, description="K线周期: 4=日线,5=周线,6=月线,7=1分钟,8=5分钟,9=15分钟,10=30分钟,11=60分钟"),
    offset: int = Query(100, description="获取K线数量，默认100", ge=1, le=800),
):
    """
    获取指定股票的K线数据

    支持多种周期类型：
    - 沪深股票：通过mootdx通达信协议获取
    - 北交所股票（8/4/9开头）：通过东方财富API获取

    Args:
        code: 股票代码
        category: K线周期类型
        offset: 获取的K线数量

    Returns:
        K线数据列表，包含日期、开高低收、成交量、成交额
    """
    try:
        # 参数校验: K线周期有效范围
        valid_categories = [4, 5, 6, 7, 8, 9, 10, 11]
        if category not in valid_categories:
            raise HTTPException(
                status_code=400,
                detail=f"无效的K线周期类型: {category}，有效值: {valid_categories}"
            )

        # 判断是否为北交所股票（代码以8、4、9开头）
        is_bj_stock = code[0] in ("8", "4", "9")

        if is_bj_stock:
            # 北交所股票使用东方财富API获取K线
            klines = await _get_bj_klines(code, category, offset)
        else:
            # 沪深股票使用mootdx获取K线
            client = get_mootdx_client()
            klines = client.get_klines(code, category=category, offset=offset)

        if klines is None:
            raise HTTPException(
                status_code=404,
                detail=f"未找到股票 {code} 的K线数据"
            )

        return {
            "code": 200,
            "message": "获取成功",
            "data": klines,
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"获取K线数据异常: code={code}, error={e}")
        raise HTTPException(status_code=500, detail=f"获取K线数据失败: {str(e)}")


async def _get_bj_klines(code: str, category: int, offset: int) -> Optional[List[Dict[str, Any]]]:
    """
    获取北交所股票K线数据（通过东方财富API）

    Args:
        code: 股票代码
        category: K线周期类型
        offset: 获取的K线数量

    Returns:
        K线数据列表
    """
    import time
    import requests as sync_requests

    # 东方财富K线API周期映射
    klt_map = {
        7: 1,      # 1分钟
        8: 5,      # 5分钟
        9: 15,     # 15分钟
        10: 30,    # 30分钟
        11: 60,    # 60分钟
        4: 101,    # 日线
        5: 102,    # 周线
        6: 103,    # 月线
    }

    klt = klt_map.get(category, 101)
    secid = f"0.{code}"

    url = "https://push2his.eastmoney.com/api/qt/stock/kline/get"
    params = {
        "secid": secid,
        "fields1": "f1,f2,f3,f4,f5,f6",
        "fields2": "f51,f52,f53,f54,f55,f56,f57,f58,f59,f60,f61",
        "klt": klt,
        "fqt": 1,
        "lmt": offset,
        "end": "20500101",
        "ut": "fa5fd1943c7b386f172d6893dbbd1",
    }

    headers = {
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
        "Referer": "https://quote.eastmoney.com/",
    }

    # 重试机制：东财API偶尔会断开连接
    for attempt in range(3):
        try:
            resp = sync_requests.get(url, params=params, headers=headers, timeout=15)
            resp.raise_for_status()
            body = resp.json()

            data = body.get("data", {})
            if not data:
                logger.warning(f"获取北交所K线数据为空: {code}, 响应: {body.get('rc', 'unknown')}")
                if attempt < 2:
                    time.sleep(1)
                    continue
                return None

            klines_data = data.get("klines", [])
            if not klines_data:
                logger.warning(f"获取北交所K线数据klines为空: {code}")
                if attempt < 2:
                    time.sleep(1)
                    continue
                return None

            # 解析K线数据
            klines = []
            for line in klines_data:
                parts = line.split(",")
                if len(parts) >= 7:
                    kline = {
                        "datetime": parts[0],
                        "open": float(parts[1]),
                        "close": float(parts[2]),
                        "high": float(parts[3]),
                        "low": float(parts[4]),
                        "volume": int(parts[5]),
                        "amount": float(parts[6]),
                    }
                    klines.append(kline)

            logger.info(f"成功获取北交所K线数据: {code}, {len(klines)}条")
            return klines

        except Exception as e:
            logger.warning(f"获取北交所K线数据第{attempt+1}次尝试失败: {code}, 错误: {str(e)}")
            if attempt < 2:
                time.sleep(1)  # 等待1秒后重试

    logger.error(f"获取北交所K线数据最终失败: {code}")
    return None


@router.get("/orderbook/{code}", summary="获取五档盘口")
async def get_orderbook(code: str):
    """
    获取指定股票的五档买卖盘口数据

    支持沪深股票和北交所股票：
    - 沪深股票：通过mootdx获取
    - 北交所股票（8/4/9开头）：通过新浪财经API获取

    Args:
        code: 股票代码，如 "600000"

    Returns:
        五档买盘和卖盘的价格与数量
    """
    try:
        # 判断是否为北交所股票
        is_bj_stock = code[0] in ("8", "4", "9")

        if is_bj_stock:
            # 北交所股票使用新浪财经API获取五档盘口
            orderbook = await _get_bj_orderbook(code)
        else:
            # 沪深股票使用mootdx获取五档盘口
            client = get_mootdx_client()
            orderbook = client.get_orderbook(code)

        if orderbook is None:
            raise HTTPException(
                status_code=404,
                detail=f"未找到股票 {code} 的盘口数据"
            )

        return {
            "code": 200,
            "message": "获取成功",
            "data": orderbook,
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"获取五档盘口异常: code={code}, error={e}")
        raise HTTPException(status_code=500, detail=f"获取盘口数据失败: {str(e)}")


async def _get_bj_orderbook(code: str) -> Optional[Dict[str, Any]]:
    """
    获取北交所股票五档盘口数据（通过新浪财经API）

    Args:
        code: 股票代码

    Returns:
        五档盘口数据字典
    """
    import time
    import requests as sync_requests

    url = f"https://hq.sinajs.cn/list=bj{code}"
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        "Referer": "https://finance.sina.com.cn/",
    }

    # 重试机制
    for attempt in range(3):
        try:
            resp = sync_requests.get(url, headers=headers, timeout=10)
            resp.encoding = "gbk"
            text = resp.text.strip()

            # 解析新浪行情数据
            # 格式: var hq_str_bj920003="名称,开盘,昨收,当前,最高,最低,买一价,卖一价,成交量,成交额,买一量,买一价,买二量,买二价,..."
            match = re.search(r'="(.+)"', text)
            if not match:
                logger.warning(f"无法解析北交所盘口数据: {code}")
                return None

            fields = match.group(1).split(",")
            if len(fields) < 30:
                logger.warning(f"北交所盘口数据字段不足: {code}, {len(fields)}个字段")
                return None

            # 解析五档盘口数据
            # 索引10-29为五档买卖盘: 买一量,买一价,买二量,买二价,...,卖一量,卖一价,...
            def safe_float(idx: int) -> float:
                try:
                    return float(fields[idx]) if fields[idx] else 0.0
                except (IndexError, ValueError):
                    return 0.0

            def safe_int(idx: int) -> int:
                try:
                    return int(float(fields[idx])) if fields[idx] else 0
                except (IndexError, ValueError):
                    return 0

            orderbook = {
                "code": code,
                "market": 0,
                # 五档买盘
                "bid1": safe_float(11),
                "bid_vol1": safe_int(10),
                "bid2": safe_float(13),
                "bid_vol2": safe_int(12),
                "bid3": safe_float(15),
                "bid_vol3": safe_int(14),
                "bid4": safe_float(17),
                "bid_vol4": safe_int(16),
                "bid5": safe_float(19),
                "bid_vol5": safe_int(18),
                # 五档卖盘
                "ask1": safe_float(21),
                "ask_vol1": safe_int(20),
                "ask2": safe_float(23),
                "ask_vol2": safe_int(22),
                "ask3": safe_float(25),
                "ask_vol3": safe_int(24),
                "ask4": safe_float(27),
                "ask_vol4": safe_int(26),
                "ask5": safe_float(29),
                "ask_vol5": safe_int(28),
            }

            logger.info(f"成功获取北交所五档盘口: {code}")
            return orderbook

        except Exception as e:
            logger.warning(f"获取北交所盘口第{attempt+1}次尝试失败: {code}, 错误: {str(e)}")
            if attempt < 2:
                time.sleep(1)

    logger.error(f"获取北交所盘口最终失败: {code}")
    return None


@router.get("/stocks", summary="股票筛选列表")
async def get_stock_list(
    keyword: Optional[str] = Query(None, description="关键词模糊搜索（股票代码或名称）"),
    industry: Optional[str] = Query(None, description="行业筛选"),
    concept: Optional[str] = Query(None, description="板块/概念/题材模糊搜索"),
    pe_min: Optional[float] = Query(None, description="PE最小值"),
    pe_max: Optional[float] = Query(None, description="PE最大值"),
    mcap_min: Optional[float] = Query(None, description="市值最小值(亿)"),
    mcap_max: Optional[float] = Query(None, description="市值最大值(亿)"),
    change_min: Optional[float] = Query(None, description="涨跌幅最小值(%)"),
    change_max: Optional[float] = Query(None, description="涨跌幅最大值(%)"),
    page: int = Query(1, description="页码", ge=1),
    page_size: int = Query(50, description="每页条数", ge=1, le=100),
):
    """
    股票筛选列表接口（基于东方财富全市场数据）

    支持全市场约 8000+ 只A股的搜索和筛选:
    - 关键词模糊搜索：按代码或名称匹配全市场股票
    - 行业筛选：按申万行业分类筛选
    - 概念/题材筛选：按东方财富概念标签筛选
    - 数值筛选：PE/市值/涨跌幅范围

    数据来源：东方财富数据中心 + 腾讯财经实时行情。
    """
    try:
        # 从东方财富获取全市场A股元数据（代码/名称/行业/概念，含缓存）
        stock_meta_list = await get_stock_meta_list()

        if not stock_meta_list:
            logger.warning("获取全市场股票元数据为空")
            return {
                "code": 200,
                "message": "获取成功",
                "data": {"items": [], "total": 0, "page": page, "page_size": page_size},
            }

        # 第一步：关键词模糊搜索（匹配代码或名称）
        filtered_meta = stock_meta_list
        if keyword:
            kw = keyword.strip().lower()
            filtered_meta = [
                s for s in filtered_meta
                if kw in s["code"].lower() or kw in s["name"].lower()
            ]

        # 第二步：行业筛选（模糊匹配行业名称）
        if industry:
            ind = industry.strip().lower()
            filtered_meta = [
                s for s in filtered_meta
                if ind in s.get("industry", "").lower()
            ]

        # 第三步：概念/题材筛选（在概念标签中模糊匹配关键词）
        if concept:
            concept_stocks = await search_concept_stocks(concept)
            if concept_stocks:
                filtered_meta = [
                    s for s in filtered_meta
                    if s["code"] in concept_stocks
                ]
            else:
                filtered_meta = []

        # 元数据筛选后的总数
        meta_total = len(filtered_meta)

        # 第四步：分页后获取实时行情
        start_idx = (page - 1) * page_size
        end_idx = start_idx + page_size
        paged_meta = filtered_meta[start_idx:end_idx]

        # 用腾讯财经批量获取当前页的实时行情
        paged_codes = [s["code"] for s in paged_meta]
        quote_map: dict = {}

        if paged_codes:
            client = get_tencent_client()
            quotes = client.tencent_quote(paged_codes)
            if quotes:
                for q in quotes:
                    code = q.get("code", "")
                    if code:
                        quote_map[code] = q

        # 合并元数据和行情数据
        items = []
        for meta in paged_meta:
            code = meta["code"]
            q = quote_map.get(code, {})
            item = {
                "code": code,
                "name": meta["name"],
                "industry": meta.get("industry", ""),
                "price": q.get("price", 0),
                "change_pct": q.get("change_pct", 0),
                "pe_ttm": q.get("pe_ttm", 0),
                "pb": q.get("pb", 0),
                "mcap_yi": q.get("float_mcap_yi", 0),
                "total_mcap_yi": q.get("mcap_yi", 0),
                "turnover_pct": q.get("turnover_pct", 0),
                "amount_wan": q.get("amount_wan", 0),
            }
            items.append(item)

        # 第五步：应用数值筛选（基于实时行情数据）
        if pe_min is not None:
            items = [s for s in items if s["pe_ttm"] and s["pe_ttm"] >= pe_min]
        if pe_max is not None:
            items = [s for s in items if s["pe_ttm"] and s["pe_ttm"] <= pe_max]
        if mcap_min is not None:
            items = [s for s in items if s["mcap_yi"] and s["mcap_yi"] >= mcap_min]
        if mcap_max is not None:
            items = [s for s in items if s["mcap_yi"] and s["mcap_yi"] <= mcap_max]
        if change_min is not None:
            items = [s for s in items if s["change_pct"] is not None and s["change_pct"] >= change_min]
        if change_max is not None:
            items = [s for s in items if s["change_pct"] is not None and s["change_pct"] <= change_max]

        return {
            "code": 200,
            "message": "获取成功",
            "data": {
                "items": items,
                "total": meta_total,
                "page": page,
                "page_size": page_size,
            },
        }

    except Exception as e:
        logger.error(f"获取股票筛选列表异常: {e}")
        raise HTTPException(status_code=500, detail=f"获取股票列表失败: {str(e)}")


@router.get("/industries", summary="获取行业列表")
async def get_industries():
    """
    获取所有行业分类名称列表

    返回东方财富申万行业分类的去重排序列表，用于前端行业筛选下拉框。
    """
    try:
        industries = await get_all_industries()
        return {
            "code": 200,
            "message": "获取成功",
            "data": industries,
        }
    except Exception as e:
        logger.error(f"获取行业列表异常: {e}")
        raise HTTPException(status_code=500, detail=f"获取行业列表失败: {str(e)}")


@router.get("/etfs", summary="ETF筛选列表")
async def get_etf_list(
    keyword: Optional[str] = Query(None, description="关键词模糊搜索（ETF代码或名称）"),
    strategy_id: Optional[int] = Query(None, description="选股策略ID"),
    min_change_pct: Optional[float] = Query(None, description="最小涨跌幅(%)"),
    max_change_pct: Optional[float] = Query(None, description="最大涨跌幅(%)"),
    min_turnover: Optional[float] = Query(None, description="最小换手率(%)"),
    max_turnover: Optional[float] = Query(None, description="最大换手率(%)"),
    page: int = Query(1, description="页码", ge=1),
    page_size: int = Query(50, description="每页条数", ge=1, le=100),
):
    """
    ETF筛选列表接口

    支持全市场ETF的搜索和筛选:
    - 关键词模糊搜索：按代码或名称匹配
    - 策略筛选：根据策略ID应用策略规则
    - 涨跌幅范围筛选
    - 换手率范围筛选
    - 分页获取

    数据来源：腾讯财经实时行情。
    """
    try:
        # 获取ETF元数据列表（带缓存）
        etf_meta_list = await get_etf_meta_list()

        if not etf_meta_list:
            logger.warning("获取ETF元数据为空")
            return {
                "code": 200,
                "message": "获取成功",
                "data": {"items": [], "total": 0, "page": page, "page_size": page_size},
            }

        # 关键词模糊搜索
        filtered_meta = etf_meta_list
        if keyword:
            kw = keyword.strip().lower()
            filtered_meta = [
                s for s in filtered_meta
                if kw in s["code"].lower() or kw in s["name"].lower()
            ]

        # 获取所有筛选后的代码，批量获取行情数据
        all_codes = [s["code"] for s in filtered_meta]
        quote_map: dict = {}

        if all_codes:
            # 分批获取行情数据（每批200个）
            batch_size = 200
            for i in range(0, len(all_codes), batch_size):
                batch_codes = all_codes[i:i + batch_size]
                try:
                    client = get_tencent_client()
                    quotes = client.tencent_quote(batch_codes)
                    if quotes:
                        for q in quotes:
                            code = q.get("code", "")
                            if code:
                                quote_map[code] = q
                except Exception as e:
                    logger.warning(f"获取ETF行情批次{i//batch_size}失败: {e}")

        # 合并元数据和行情数据
        all_items = []
        for meta in filtered_meta:
            code = meta["code"]
            q = quote_map.get(code, {})
            item = {
                "code": code,
                "name": meta["name"],
                "price": q.get("price", 0),
                "change_pct": q.get("change_pct", 0),
                "amount_wan": q.get("amount_wan", 0),
                "turnover_pct": q.get("turnover_pct", 0),
            }
            all_items.append(item)

        # 应用涨跌幅筛选
        if min_change_pct is not None:
            all_items = [i for i in all_items if i["change_pct"] >= min_change_pct]
        if max_change_pct is not None:
            all_items = [i for i in all_items if i["change_pct"] <= max_change_pct]

        # 应用换手率筛选
        if min_turnover is not None:
            all_items = [i for i in all_items if i["turnover_pct"] >= min_turnover]
        if max_turnover is not None:
            all_items = [i for i in all_items if i["turnover_pct"] <= max_turnover]

        # 应用策略筛选
        if strategy_id:
            from sqlalchemy import select
            from app.models.database import Strategy
            # 使用依赖注入获取数据库会话
            from app.core.database import get_session
            async for session in get_session():
                query = select(Strategy).where(Strategy.id == strategy_id)
                result = await session.execute(query)
                strategy = result.scalar_one_or_none()
                if strategy and strategy.parameters:
                    params = strategy.parameters
                    # 根据策略参数筛选ETF
                    if "keyword" in params and params["keyword"]:
                        strat_kw = params["keyword"].strip().lower()
                        all_items = [
                            i for i in all_items
                            if strat_kw in i["code"].lower() or strat_kw in i["name"].lower()
                        ]
                    if "min_change_pct" in params and params["min_change_pct"]:
                        all_items = [i for i in all_items if i["change_pct"] >= params["min_change_pct"]]
                    if "max_change_pct" in params and params["max_change_pct"]:
                        all_items = [i for i in all_items if i["change_pct"] <= params["max_change_pct"]]
                    if "min_turnover" in params and params["min_turnover"]:
                        all_items = [i for i in all_items if i["turnover_pct"] >= params["min_turnover"]]
                    if "max_turnover" in params and params["max_turnover"]:
                        all_items = [i for i in all_items if i["turnover_pct"] <= params["max_turnover"]]

        # 筛选后的总数
        total = len(all_items)

        # 分页
        start_idx = (page - 1) * page_size
        end_idx = start_idx + page_size
        items = all_items[start_idx:end_idx]

        return {
            "code": 200,
            "message": "获取成功",
            "data": {
                "items": items,
                "total": total,
                "page": page,
                "page_size": page_size,
            },
        }

    except Exception as e:
        logger.error(f"获取ETF列表异常: {e}")
        raise HTTPException(status_code=500, detail=f"获取ETF列表失败: {str(e)}")


@router.get("/concepts", summary="获取概念板块列表")
async def get_concepts():
    """
    获取所有概念板块列表

    返回东方财富概念板块的代码和名称列表，用于前端概念筛选下拉框。
    """
    try:
        boards = await get_concept_boards()
        return {
            "code": 200,
            "message": "获取成功",
            "data": boards,
        }
    except Exception as e:
        logger.error(f"获取概念板块列表异常: {e}")
        raise HTTPException(status_code=500, detail=f"获取概念板块列表失败: {str(e)}")


@router.get("/stock/{code}/detail", summary="个股详情聚合")
async def get_stock_detail(code: str):
    """
    获取个股详情聚合数据

    聚合以下数据源:
    - 实时行情 (腾讯财经)
    - 估值指标 (PE/PB/市值/换手率)
    - 资金流向 (东方财富)
    - 研报列表 (占位，需接入研报数据源)
    - 新闻列表 (占位，需接入新闻数据源)
    - 买卖信号 (占位，需接入信号引擎)

    Args:
        code: 股票代码

    Returns:
        聚合后的个股详情数据
    """
    try:
        # 获取实时行情
        client = get_tencent_client()
        quote = client.get_single_quote(code)

        if quote is None:
            raise HTTPException(
                status_code=404,
                detail=f"未找到股票 {code} 的行情数据"
            )

        # 构建估值指标
        valuation = {
            "pe_ttm": quote.get("pe_ttm", 0),
            "pb": quote.get("pb", 0),
            "mcap_yi": quote.get("float_mcap_yi", 0),
            "turnover_pct": quote.get("turnover_pct", 0),
        }

        # 获取资金流向数据(异步调用)
        try:
            fund_flow_data = await get_fund_flow(code)
            # 将单条资金流数据转换为数组格式
            fund_flow = []
            if fund_flow_data:
                main_inflow = fund_flow_data.get("main_net_inflow", 0)
                retail_inflow = (fund_flow_data.get("small_net_inflow", 0) +
                                 fund_flow_data.get("medium_net_inflow", 0))
                total_inflow = main_inflow + retail_inflow
                fund_flow.append({
                    "date": "today",
                    "main_inflow": main_inflow / 10000,
                    "retail_inflow": retail_inflow / 10000,
                    "total_inflow": total_inflow / 10000,
                })
        except Exception as e:
            logger.warning(f"获取资金流向失败: code={code}, error={e}")
            fund_flow = []

        # 研报列表(需接入研报数据源，当前返回示例结构)
        reports = []

        # 新闻列表(需接入新闻数据源，当前返回示例结构)
        news = []

        # 买卖信号(需接入信号引擎，当前返回示例结构)
        signals = []

        return {
            "code": 200,
            "message": "获取成功",
            "data": {
                "quote": quote,
                "valuation": valuation,
                "fund_flow": fund_flow,
                "reports": reports,
                "news": news,
                "signals": signals,
            },
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"获取个股详情异常: code={code}, error={e}")
        raise HTTPException(status_code=500, detail=f"获取个股详情失败: {str(e)}")


# ============================================================
# 智能选股 API
# ============================================================

class StockSelectionRequest(BaseModel):
    """智能选股请求模型"""
    strategy_id: Optional[int] = Field(None, description="选股策略ID")
    industries: Optional[List[str]] = Field(None, description="行业筛选")
    min_market_cap: Optional[float] = Field(None, description="最小市值(亿元)")
    max_market_cap: Optional[float] = Field(None, description="最大市值(亿元)")
    min_pe: Optional[float] = Field(None, description="最小PE(TTM)")
    max_pe: Optional[float] = Field(None, description="最大PE(TTM)")
    min_pb: Optional[float] = Field(None, description="最小PB")
    max_pb: Optional[float] = Field(None, description="最大PB")
    min_change_pct: Optional[float] = Field(None, description="最小涨跌幅(%)")
    max_change_pct: Optional[float] = Field(None, description="最大涨跌幅(%)")
    min_turnover: Optional[float] = Field(None, description="最小换手率(%)")
    max_turnover: Optional[float] = Field(None, description="最大换手率(%)")


@router.post("/stock-selection", summary="智能选股")
async def stock_selection(request: StockSelectionRequest):
    """
    智能选股接口

    根据筛选条件从全市场股票中筛选符合条件的股票。

    Args:
        request: 选股请求参数，包含策略ID和各种筛选条件

    Returns:
        符合条件的股票列表
    """
    try:
        # 获取全市场股票元数据
        all_stocks = await get_stock_meta_list()

        # 如果指定了策略，获取策略信息
        strategy = None
        if request.strategy_id:
            try:
                async for session in get_session():
                    stmt = select(Strategy).where(Strategy.id == request.strategy_id)
                    result = await session.execute(stmt)
                    strategy = result.scalar_one_or_none()
                    break
            except Exception as e:
                logger.warning(f"获取选股策略失败: {e}")

        # 第一步：基于元数据进行初步筛选
        filtered_meta = all_stocks

        # 行业筛选
        if request.industries:
            filtered_meta = [
                s for s in filtered_meta
                if s.get("industry", "") in request.industries
            ]

        # 跳过ST股票和非股票代码
        filtered_meta = [
            s for s in filtered_meta
            if s.get("code", "") and len(s.get("code", "")) == 6
            and s.get("code", "")[0] in ("0", "3", "6")
            and "ST" not in s.get("name", "")
        ]

        # 限制处理数量（避免请求过多导致超时）
        max_process = 500
        if len(filtered_meta) > max_process:
            filtered_meta = filtered_meta[:max_process]

        # 第二步：获取实时行情数据
        codes = [s["code"] for s in filtered_meta]
        quote_map: dict = {}

        if codes:
            client = get_tencent_client()
            try:
                quotes = client.tencent_quote(codes)
                if quotes:
                    for q in quotes:
                        code = q.get("code", "")
                        if code:
                            quote_map[code] = q
            except Exception as e:
                logger.warning(f"获取实时行情失败: {e}")

        # 第三步：合并数据并应用数值筛选
        filtered_stocks = []
        for meta in filtered_meta:
            code = meta.get("code", "")
            name = meta.get("name", "")
            q = quote_map.get(code, {})

            # 获取数值字段
            price = q.get("price", 0)
            change_pct = q.get("change_pct", 0)
            pe = q.get("pe_ttm", 0)
            pb = q.get("pb", 0)
            mcap = q.get("float_mcap_yi", 0)  # 流通市值（亿）
            turnover = q.get("turnover_pct", 0)

            # 市值筛选
            if request.min_market_cap and mcap < request.min_market_cap:
                continue
            if request.max_market_cap and mcap > request.max_market_cap:
                continue

            # PE筛选
            if request.min_pe and pe < request.min_pe:
                continue
            if request.max_pe and pe > request.max_pe:
                continue

            # PB筛选
            if request.min_pb and pb < request.min_pb:
                continue
            if request.max_pb and pb > request.max_pb:
                continue

            # 涨跌幅筛选
            if request.min_change_pct is not None and change_pct < request.min_change_pct:
                continue
            if request.max_change_pct is not None and change_pct > request.max_change_pct:
                continue

            # 换手率筛选
            if request.min_turnover and turnover < request.min_turnover:
                continue
            if request.max_turnover and turnover > request.max_turnover:
                continue

            # 添加到结果列表
            filtered_stocks.append({
                "code": code,
                "name": name,
                "price": price,
                "change_pct": change_pct,
                "pe_ttm": pe,
                "pb": pb,
                "mcap_yi": mcap,
                "turnover_pct": turnover,
            })

        # 限制返回数量
        max_results = 100
        if len(filtered_stocks) > max_results:
            filtered_stocks = filtered_stocks[:max_results]

        logger.info(f"智能选股完成: 筛选出 {len(filtered_stocks)} 只股票")

        return {
            "code": 200,
            "message": "选股成功",
            "data": {
                "items": filtered_stocks,
                "total": len(filtered_stocks),
                "strategy": strategy.name if strategy else None,
            },
        }

    except Exception as e:
        logger.error(f"智能选股异常: {e}")
        raise HTTPException(status_code=500, detail=f"选股失败: {str(e)}")


# ============================================================
# 首页大盘指数 API
# ============================================================

@router.get("/indices", summary="获取大盘指数行情")
async def get_market_indices():
    """
    获取主要大盘指数的实时行情数据

    返回上证指数、深证成指、创业板指、科创50、北证50的：
    - 最新点位、涨跌幅、涨跌额
    - 成交量、成交额

    数据来源：腾讯财经实时行情接口
    """
    try:
        client = get_tencent_client()
        # 构建带市场前缀的指数代码列表
        codes = [f"{idx['market']}{idx['code']}" for idx in _INDEX_CODES]
        quotes = client.tencent_quote(codes)

        if not quotes:
            logger.warning("获取大盘指数行情为空")
            return {
                "code": 200,
                "message": "获取成功",
                "data": [],
            }

        # 将行情数据与指数定义合并
        result = []
        quote_map = {q.get("code", ""): q for q in quotes}

        for idx in _INDEX_CODES:
            q = quote_map.get(idx["code"], {})
            result.append({
                "code": idx["code"],
                "name": idx["name"],
                "price": q.get("price", 0),
                "change_pct": q.get("change_pct", 0),
                "change_amt": q.get("change_amt", 0),
                "volume": q.get("amount_wan", 0),
                "high": q.get("high", 0),
                "low": q.get("low", 0),
                "open": q.get("open", 0),
                "last_close": q.get("last_close", 0),
            })

        return {
            "code": 200,
            "message": "获取成功",
            "data": result,
        }

    except Exception as e:
        logger.error(f"获取大盘指数异常: {e}")
        raise HTTPException(status_code=500, detail=f"获取大盘指数失败: {str(e)}")




# ============================================================
# 首页聚合 API（一次性返回所有首页数据）
# ============================================================

@router.get("/homepage", summary="获取首页所有数据")
async def get_homepage_data():
    """
    聚合接口：一次性返回首页所有数据

    包含：
    - 大盘指数行情
    """
    def fetch_indices():
        """获取大盘指数"""
        try:
            client = get_tencent_client()
            codes = [f"{idx['market']}{idx['code']}" for idx in _INDEX_CODES]
            quotes = client.tencent_quote(codes)
            quote_map = {q.get("code", ""): q for q in (quotes or [])}
            result = []
            for idx in _INDEX_CODES:
                q = quote_map.get(idx["code"], {})
                result.append({
                    "code": idx["code"], "name": idx["name"],
                    "price": q.get("price", 0),
                    "change_pct": q.get("change_pct", 0),
                    "change_amt": q.get("change_amt", 0),
                    "volume": q.get("amount_wan", 0),
                    "high": q.get("high", 0), "low": q.get("low", 0),
                    "open": q.get("open", 0), "last_close": q.get("last_close", 0),
                })
            return result
        except Exception as e:
            logger.error(f"获取大盘指数异常: {e}")
            return []

    indices = fetch_indices()

    return {
        "code": 200,
        "message": "获取成功",
        "data": {
            "indices": indices,
        },
    }
