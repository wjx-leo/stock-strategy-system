"""
统一数据管理器模块

整合所有数据源客户端，提供统一的数据访问接口，并实现
数据源容灾降级策略（优先级切换）。

功能概述：
- 整合行情、信号、资金面、研报、新闻、基本面、公告等数据源
- 提供统一的 get_stock_data(code) 单股接口
- 提供统一的 get_market_data(codes) 批量接口
- 实现数据源优先级切换与容灾降级策略

设计原则：
- 行情数据：腾讯优先（速度快），mootdx 降级（稳定）
- 资金面数据：东财数据中心为主
- 基本面数据：mootdx 优先，新浪降级
- 新闻/公告：多源并行，取最先返回的有效数据
"""

import asyncio
from typing import Any, Dict, List, Optional
from loguru import logger

# ---- 导入各数据源模块 ----

# 行情数据源
from app.data.market.tencent_client import get_tencent_client
from app.data.market.mootdx_client import get_mootdx_client

# 信号数据源
from app.data.signal.eastmoney_signal import get_fund_flow
from app.data.signal.ths_signal import get_consensus_eps
from app.data.signal.baidu_signal import get_concept_blocks

# 资金面数据源
from app.data.capital.eastmoney_capital import (
    get_margin_trading,
    get_block_trades,
    get_shareholder_count,
    get_dividend_history,
    get_fund_flow_120d,
)

# 研报数据源
from app.data.research.eastmoney_report import eastmoney_reports

# 新闻数据源
from app.data.news.eastmoney_news import get_stock_news, get_global_news
from app.data.news.cls_news import get_cls_flash

# 基本面数据源
from app.data.fundamental.mootdx_finance import get_mootdx_finance_client
from app.data.fundamental.sina_financial import (
    get_balance_sheet,
    get_income_statement,
    get_cash_flow,
)

# 公告数据源
from app.data.filing.cninfo_filing import search_filings


# ==================== 容灾降级策略 ====================

class DataSourceHealthTracker:
    """
    数据源健康状态追踪器

    追踪每个数据源的可用状态，当请求失败时标记为不可用，
    并在一段时间后自动恢复（熔断器模式）。
    """

    # 熔断恢复时间（秒），默认 60 秒后自动尝试恢复
    RECOVERY_TIMEOUT = 60

    def __init__(self):
        """初始化健康状态追踪器"""
        # 数据源健康状态：source_name -> (is_healthy, last_failure_time)
        self._health: Dict[str, tuple] = {}

    def is_healthy(self, source_name: str) -> bool:
        """
        检查数据源是否健康

        Args:
            source_name: 数据源名称

        Returns:
            True 表示健康可用，False 表示已熔断
        """
        if source_name not in self._health:
            return True

        is_healthy, last_failure = self._health[source_name]
        if is_healthy:
            return True

        # 检查是否已过恢复期
        import time
        if time.time() - last_failure > self.RECOVERY_TIMEOUT:
            # 自动恢复，尝试重新使用该数据源
            logger.info("[容灾] 数据源恢复尝试: {}", source_name)
            self._health[source_name] = (True, 0)
            return True

        return False

    def mark_success(self, source_name: str):
        """
        标记数据源请求成功

        Args:
            source_name: 数据源名称
        """
        self._health[source_name] = (True, 0)

    def mark_failure(self, source_name: str):
        """
        标记数据源请求失败

        Args:
            source_name: 数据源名称
        """
        import time
        self._health[source_name] = (False, time.time())
        logger.warning("[容灾] 数据源标记为不可用: {}", source_name)


# 全局健康状态追踪器实例
_health_tracker = DataSourceHealthTracker()


async def _execute_with_fallback(
    primary_func,
    fallback_func,
    source_name_primary: str,
    source_name_fallback: str,
    *args,
    **kwargs,
) -> Any:
    """
    执行带容灾降级的数据获取

    优先使用主数据源，失败时自动切换到备用数据源。
    使用熔断器模式追踪数据源健康状态。

    Args:
        primary_func: 主数据源函数
        fallback_func: 备用数据源函数
        source_name_primary: 主数据源名称
        source_name_fallback: 备用数据源名称
        *args: 传递给数据源函数的位置参数
        **kwargs: 传递给数据源函数的关键字参数

    Returns:
        数据获取结果
    """
    # 尝试主数据源（如果健康）
    if _health_tracker.is_healthy(source_name_primary):
        try:
            if asyncio.iscoroutinefunction(primary_func):
                result = await primary_func(*args, **kwargs)
            else:
                result = primary_func(*args, **kwargs)

            # 检查结果是否有效
            if result is not None and result != [] and result != {}:
                _health_tracker.mark_success(source_name_primary)
                return result
            else:
                logger.debug(
                    "[容灾] 主数据源返回空: {}", source_name_primary,
                )
        except Exception as e:
            logger.warning(
                "[容灾] 主数据源异常: {}, error={}",
                source_name_primary, e,
            )
            _health_tracker.mark_failure(source_name_primary)
    else:
        logger.debug("[容灾] 主数据源已熔断: {}", source_name_primary)

    # 降级到备用数据源
    if _health_tracker.is_healthy(source_name_fallback):
        try:
            logger.info("[容灾] 切换到备用数据源: {}", source_name_fallback)

            if asyncio.iscoroutinefunction(fallback_func):
                result = await fallback_func(*args, **kwargs)
            else:
                result = fallback_func(*args, **kwargs)

            if result is not None and result != [] and result != {}:
                _health_tracker.mark_success(source_name_fallback)
                return result
            else:
                logger.debug(
                    "[容灾] 备用数据源返回空: {}", source_name_fallback,
                )
        except Exception as e:
            logger.warning(
                "[容灾] 备用数据源异常: {}, error={}",
                source_name_fallback, e,
            )
            _health_tracker.mark_failure(source_name_fallback)
    else:
        logger.warning("[容灾] 备用数据源也已熔断: {}", source_name_fallback)

    # 所有数据源均失败
    logger.error("[容灾] 所有数据源均不可用: primary={}, fallback={}",
                 source_name_primary, source_name_fallback)
    return None


# ==================== 统一数据管理器 ====================

class DataManager:
    """
    统一数据管理器

    整合所有数据源客户端，提供统一的数据访问接口。
    实现数据源容灾降级策略，确保服务高可用。

    使用方式：
        manager = DataManager()
        data = await manager.get_stock_data("600519")
        batch_data = await manager.get_market_data(["600519", "000001"])
    """

    def __init__(self):
        """初始化数据管理器"""
        logger.info("[数据管理器] 初始化中...")

    # ---- 行情数据 ----

    async def get_realtime_quote(self, code: str) -> Optional[Dict[str, Any]]:
        """
        获取单只股票实时行情

        容灾策略：腾讯优先，mootdx 降级

        Args:
            code: 股票代码，如 "600519"

        Returns:
            行情数据字典，包含价格、涨跌幅、成交量等
        """
        # 腾讯行情（同步方法，需要包装）
        def tencent_quote():
            client = get_tencent_client()
            return client.get_single_quote(code)

        # mootdx 行情（同步方法）
        def mootdx_quote():
            client = get_mootdx_client()
            quotes = client.get_quotes([code])
            return quotes[0] if quotes else None

        return await _execute_with_fallback(
            primary_func=tencent_quote,
            fallback_func=mootdx_quote,
            source_name_primary="tencent",
            source_name_fallback="mootdx",
        )

    async def get_batch_quotes(self, codes: List[str]) -> List[Dict[str, Any]]:
        """
        批量获取多只股票实时行情

        容灾策略：腾讯优先，mootdx 降级

        Args:
            codes: 股票代码列表，如 ["600519", "000001"]

        Returns:
            行情数据列表
        """
        if not codes:
            return []

        # 腾讯批量行情
        def tencent_batch():
            client = get_tencent_client()
            return client.tencent_quote(codes)

        # mootdx 批量行情
        def mootdx_batch():
            client = get_mootdx_client()
            return client.get_quotes(codes)

        result = await _execute_with_fallback(
            primary_func=tencent_batch,
            fallback_func=mootdx_batch,
            source_name_primary="tencent",
            source_name_fallback="mootdx",
        )
        return result if result else []

    # ---- 资金面数据 ----

    async def get_fund_data(self, code: str) -> Dict[str, Any]:
        """
        获取个股资金面综合数据

        并行请求多个资金面数据源，汇总返回。

        Args:
            code: 股票代码，如 "600519"

        Returns:
            资金面数据字典，包含：
            - fund_flow: 实时资金流向
            - fund_flow_120d: 120日资金流向
            - margin_trading: 融资融券数据
        """
        results: Dict[str, Any] = {}

        # 并行获取多个资金面数据
        tasks = [
            self._safe_call(get_fund_flow, code),
            self._safe_call(get_fund_flow_120d, code),
            self._safe_call(get_margin_trading, code),
        ]

        fund_flow, fund_flow_120d, margin = await asyncio.gather(
            *tasks, return_exceptions=True
        )

        results["fund_flow"] = fund_flow if not isinstance(fund_flow, Exception) else {}
        results["fund_flow_120d"] = fund_flow_120d if not isinstance(fund_flow_120d, Exception) else []
        results["margin_trading"] = margin if not isinstance(margin, Exception) else []

        return results

    # ---- 基本面数据 ----

    async def get_financial_statements(self, code: str) -> Dict[str, Any]:
        """
        获取个股财务报表数据

        容灾策略：mootdx 季报快照优先，新浪财报三表补充

        Args:
            code: 股票代码，如 "600519"

        Returns:
            财务数据字典，包含：
            - quarterly_snapshot: mootdx 季报快照
            - balance_sheet: 资产负债表
            - income_statement: 利润表
            - cash_flow: 现金流量表
        """
        results: Dict[str, Any] = {}

        # 获取 mootdx 季报快照（同步方法）
        def mootdx_snapshot():
            client = get_mootdx_finance_client()
            return client.get_quarterly_snapshot(code)

        # 并行获取各报表
        tasks = [
            asyncio.to_thread(mootdx_snapshot),
            self._safe_call(get_balance_sheet, code),
            self._safe_call(get_income_statement, code),
            self._safe_call(get_cash_flow, code),
        ]

        snapshot, balance, income, cash = await asyncio.gather(
            *tasks, return_exceptions=True
        )

        results["quarterly_snapshot"] = snapshot if not isinstance(snapshot, Exception) else {}
        results["balance_sheet"] = balance if not isinstance(balance, Exception) else []
        results["income_statement"] = income if not isinstance(income, Exception) else []
        results["cash_flow"] = cash if not isinstance(cash, Exception) else []

        return results

    # ---- 研报数据 ----

    async def get_research_data(self, code: str, max_pages: int = 3) -> List[Dict[str, Any]]:
        """
        获取个股研报列表

        Args:
            code: 股票代码，如 "600519"
            max_pages: 最大翻页数

        Returns:
            研报列表
        """
        result = await self._safe_call(eastmoney_reports, code, max_pages)
        return result if result else []

    # ---- 新闻数据 ----

    async def get_news_data(self, code: str = "") -> Dict[str, Any]:
        """
        获取新闻数据

        如果指定 code 则获取个股新闻，否则获取全球资讯。

        Args:
            code: 股票代码，为空时返回全球资讯

        Returns:
            新闻数据字典，包含：
            - stock_news: 个股新闻（仅当 code 不为空）
            - global_news: 全球资讯
        """
        results: Dict[str, Any] = {}

        if code:
            # 获取个股新闻
            stock_news = await self._safe_call(get_stock_news, code)
            results["stock_news"] = stock_news if stock_news else []

        # 获取全球资讯
        global_news = await self._safe_call(get_global_news)
        results["global_news"] = global_news if global_news else []

        return results

    # ---- 信号数据 ----

    async def get_signal_data(self, code: str) -> Dict[str, Any]:
        """
        获取个股信号数据

        包含一致预期 EPS 和概念板块归属。

        Args:
            code: 股票代码，如 "600519"

        Returns:
            信号数据字典，包含：
            - consensus_eps: 一致预期 EPS
            - concept_blocks: 概念板块归属
        """
        results: Dict[str, Any] = {}

        tasks = [
            self._safe_call(get_consensus_eps, code),
            self._safe_call(get_concept_blocks, code),
        ]

        eps, blocks = await asyncio.gather(*tasks, return_exceptions=True)

        results["consensus_eps"] = eps if not isinstance(eps, Exception) else {}
        results["concept_blocks"] = blocks if not isinstance(blocks, Exception) else {}

        return results

    # ---- 公告数据 ----

    async def get_filing_data(
        self, code: str, keyword: str = "", page_size: int = 20
    ) -> List[Dict[str, Any]]:
        """
        获取个股公告列表

        Args:
            code: 股票代码，如 "600519"
            keyword: 公告关键词
            page_size: 返回条数

        Returns:
            公告列表
        """
        result = await self._safe_call(
            search_filings, code, keyword, 1, page_size
        )
        return result if result else []

    # ---- 统一聚合接口 ----

    async def get_stock_data(self, code: str) -> Dict[str, Any]:
        """
        获取个股综合数据（统一入口）

        并行获取指定股票的行情、资金面、信号、基本面等数据，
        聚合为统一格式返回。适合股票详情页等需要全面数据的场景。

        Args:
            code: 股票代码，如 "600519"

        Returns:
            综合数据字典，包含：
            - code: 股票代码
            - realtime: 实时行情
            - fund: 资金面数据
            - signal: 信号数据
            - financial: 基本面数据
            获取失败时返回空字典
        """
        if not code:
            logger.warning("[数据管理器] get_stock_data: 股票代码为空")
            return {}

        logger.info("[数据管理器] 获取综合数据: code={}", code)

        # 并行获取各类数据
        tasks = {
            "realtime": self.get_realtime_quote(code),
            "fund": self.get_fund_data(code),
            "signal": self.get_signal_data(code),
            "financial": self.get_financial_statements(code),
        }

        results: Dict[str, Any] = {"code": code}

        # 等待所有任务完成，任一失败不影响其他
        task_results = await asyncio.gather(
            *tasks.values(), return_exceptions=True
        )

        for key, result in zip(tasks.keys(), task_results):
            if isinstance(result, Exception):
                logger.warning(
                    "[数据管理器] {}数据获取异常: code={}, error={}",
                    key, code, result,
                )
                results[key] = {} if key != "financial" else {}
            else:
                results[key] = result if result is not None else {}

        return results

    async def get_market_data(self, codes: List[str]) -> List[Dict[str, Any]]:
        """
        批量获取多只股票市场数据（统一入口）

        并行获取多只股票的实时行情和资金面数据。
        适合股票列表页、自选股等需要批量数据的场景。

        Args:
            codes: 股票代码列表，如 ["600519", "000001", "300750"]

        Returns:
            股票数据列表，每项包含：
            - code: 股票代码
            - realtime: 实时行情
            - fund_flow: 资金流向
        """
        if not codes:
            logger.warning("[数据管理器] get_market_data: 股票代码列表为空")
            return []

        logger.info("[数据管理器] 批量获取市场数据: {}只股票", len(codes))

        # 先批量获取行情数据（一次请求获取所有股票）
        batch_quotes = await self.get_batch_quotes(codes)

        # 构建行情字典（按代码索引）
        quote_map: Dict[str, Dict] = {}
        if batch_quotes:
            for quote in batch_quotes:
                quote_code = quote.get("code", "")
                if quote_code:
                    quote_map[quote_code] = quote

        # 并行获取每只股票的资金流向
        fund_flow_tasks = [
            self._safe_call(get_fund_flow, code) for code in codes
        ]
        fund_flows = await asyncio.gather(*fund_flow_tasks, return_exceptions=True)

        # 组装结果
        result = []
        for idx, code in enumerate(codes):
            stock_data: Dict[str, Any] = {
                "code": code,
                "realtime": quote_map.get(code, {}),
                "fund_flow": {},
            }

            # 获取资金流向
            fund_flow = fund_flows[idx]
            if not isinstance(fund_flow, Exception) and fund_flow:
                stock_data["fund_flow"] = fund_flow

            result.append(stock_data)

        logger.info("[数据管理器] 批量数据获取完成: {}只股票", len(result))
        return result

    # ---- 辅助方法 ----

    @staticmethod
    async def _safe_call(func, *args, **kwargs) -> Any:
        """
        安全调用异步/同步函数，异常时返回 None

        Args:
            func: 待调用的函数
            *args: 位置参数
            **kwargs: 关键字参数

        Returns:
            函数返回值，异常时返回 None
        """
        try:
            if asyncio.iscoroutinefunction(func):
                return await func(*args, **kwargs)
            else:
                return func(*args, **kwargs)
        except Exception as e:
            logger.error(
                "[数据管理器] 安全调用异常: func={}, error={}",
                func.__name__ if hasattr(func, "__name__") else str(func),
                e,
            )
            return None


# ==================== 全局单例 ====================

# 全局数据管理器实例
_data_manager: Optional[DataManager] = None


def get_data_manager() -> DataManager:
    """
    获取数据管理器单例

    使用单例模式确保全局只有一个数据管理器实例，
    统一管理所有数据源的生命周期和健康状态。

    Returns:
        DataManager 实例
    """
    global _data_manager

    if _data_manager is None:
        _data_manager = DataManager()
        logger.info("[数据管理器] 全局单例已创建")

    return _data_manager
