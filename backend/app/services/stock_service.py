"""
股票业务服务模块

整合数据层获取股票数据，实现:
- 股票筛选逻辑
- 个股详情聚合
- K线数据获取和转换
- 实时行情获取

数据来源优先级:
1. mootdx (TCP) - K线和实时报价
2. 腾讯财经 (HTTP) - 估值指标
"""

from typing import Any, Dict, List, Optional

import pandas as pd
from loguru import logger

from app.data.market.mootdx_client import get_mootdx_client
from app.data.market.tencent_client import get_tencent_client
from app.schemas.schemas import (
    KlineData,
    StockDetail,
    StockFilter,
    StockQuote,
)


class StockService:
    """
    股票业务服务

    聚合多个数据源，提供统一的股票数据查询接口。
    """

    def __init__(self):
        """初始化股票服务"""
        self._mootdx = None
        self._tencent = None

    def _get_mootdx(self):
        """延迟初始化 mootdx 客户端"""
        if self._mootdx is None:
            try:
                self._mootdx = get_mootdx_client()
            except Exception as e:
                logger.error(f"初始化 mootdx 客户端失败: {str(e)}")
        return self._mootdx

    def _get_tencent(self):
        """延迟初始化腾讯客户端"""
        if self._tencent is None:
            try:
                self._tencent = get_tencent_client()
            except Exception as e:
                logger.error(f"初始化腾讯客户端失败: {str(e)}")
        return self._tencent

    # ============================================================
    # 实时行情
    # ============================================================

    def get_stock_quote(self, symbol: str) -> Optional[StockQuote]:
        """
        获取单只股票的实时行情

        优先使用腾讯财经数据源获取完整估值指标。

        Args:
            symbol: 股票代码，如 "600000"

        Returns:
            StockQuote 对象，获取失败返回 None
        """
        try:
            tencent = self._get_tencent()
            if tencent:
                quote_data = tencent.get_single_quote(symbol)
                if quote_data:
                    return StockQuote(
                        code=quote_data.get("code", symbol),
                        name=quote_data.get("name", ""),
                        price=quote_data.get("price", 0),
                        last_close=quote_data.get("last_close", 0),
                        open=quote_data.get("open", 0),
                        high=quote_data.get("high", 0),
                        low=quote_data.get("low", 0),
                        change_amt=quote_data.get("change_amt", 0),
                        change_pct=quote_data.get("change_pct", 0),
                        volume=0,  # 腾讯接口的成交量格式不同
                        amount=quote_data.get("amount_wan", 0),
                        turnover_pct=quote_data.get("turnover_pct"),
                        pe_ttm=quote_data.get("pe_ttm"),
                        pb=quote_data.get("pb"),
                        total_market_cap=quote_data.get("float_mcap_yi"),
                        float_market_cap=quote_data.get("mcap_yi"),
                        limit_up=quote_data.get("limit_up"),
                        limit_down=quote_data.get("limit_down"),
                    )

            # 降级到 mootdx
            mootdx = self._get_mootdx()
            if mootdx:
                quotes = mootdx.get_quotes([symbol])
                if quotes and len(quotes) > 0:
                    q = quotes[0]
                    return StockQuote(
                        code=symbol,
                        price=q.get("price", 0),
                        last_close=q.get("last_close", 0),
                        open=q.get("open", 0),
                        high=q.get("high", 0),
                        low=q.get("low", 0),
                        volume=q.get("vol", 0),
                        amount=q.get("amount", 0),
                    )

            logger.warning(f"所有数据源均获取不到行情: {symbol}")
            return None

        except Exception as e:
            logger.error(f"获取股票行情异常: {symbol}, 错误: {str(e)}")
            return None

    def get_stock_quotes(self, symbols: List[str]) -> List[StockQuote]:
        """
        批量获取实时行情

        Args:
            symbols: 股票代码列表

        Returns:
            StockQuote 列表
        """
        results = []
        try:
            tencent = self._get_tencent()
            if tencent:
                quotes_data = tencent.tencent_quote(symbols)
                if quotes_data:
                    for q in quotes_data:
                        results.append(StockQuote(
                            code=q.get("code", ""),
                            name=q.get("name", ""),
                            price=q.get("price", 0),
                            last_close=q.get("last_close", 0),
                            open=q.get("open", 0),
                            high=q.get("high", 0),
                            low=q.get("low", 0),
                            change_amt=q.get("change_amt", 0),
                            change_pct=q.get("change_pct", 0),
                            amount=q.get("amount_wan", 0),
                            turnover_pct=q.get("turnover_pct"),
                            pe_ttm=q.get("pe_ttm"),
                            pb=q.get("pb"),
                            total_market_cap=q.get("float_mcap_yi"),
                            float_market_cap=q.get("mcap_yi"),
                            limit_up=q.get("limit_up"),
                            limit_down=q.get("limit_down"),
                        ))
        except Exception as e:
            logger.error(f"批量获取行情异常: {str(e)}")

        return results

    # ============================================================
    # K线数据
    # ============================================================

    def get_kline_data(
        self,
        symbol: str,
        category: int = 4,
        count: int = 100,
    ) -> Optional[List[KlineData]]:
        """
        获取K线数据

        Args:
            symbol: 股票代码
            category: K线周期 (4=日线, 5=周线, 6=月线)
            count: K线数量

        Returns:
            KlineData 列表，获取失败返回 None
        """
        try:
            mootdx = self._get_mootdx()
            if not mootdx:
                logger.error("mootdx 客户端不可用")
                return None

            klines = mootdx.get_klines(symbol, category=category, offset=count)
            if not klines:
                return None

            result = []
            for k in klines:
                result.append(KlineData(
                    datetime=k.get("datetime", ""),
                    open=k.get("open", 0),
                    high=k.get("high", 0),
                    low=k.get("low", 0),
                    close=k.get("close", 0),
                    volume=k.get("volume", 0),
                    amount=k.get("amount", 0),
                ))

            return result

        except Exception as e:
            logger.error(f"获取K线数据异常: {symbol}, 错误: {str(e)}")
            return None

    def get_kline_dataframe(
        self,
        symbol: str,
        category: int = 4,
        count: int = 200,
    ) -> Optional[pd.DataFrame]:
        """
        获取K线数据并返回 pandas DataFrame

        用于指标计算和回测。

        Args:
            symbol: 股票代码
            category: K线周期
            count: K线数量

        Returns:
            包含 datetime/open/high/low/close/volume/amount 列的 DataFrame
        """
        klines = self.get_kline_data(symbol, category=category, count=count)
        if not klines:
            return None

        data = [k.model_dump() for k in klines]
        df = pd.DataFrame(data)

        # 将 datetime 列转为索引
        if "datetime" in df.columns:
            df["datetime"] = pd.to_datetime(df["datetime"], errors="coerce")
            df = df.set_index("datetime")

        return df

    # ============================================================
    # 五档盘口
    # ============================================================

    def get_orderbook(self, symbol: str) -> Optional[Dict[str, Any]]:
        """
        获取五档盘口数据

        Args:
            symbol: 股票代码

        Returns:
            五档盘口字典
        """
        try:
            mootdx = self._get_mootdx()
            if mootdx:
                return mootdx.get_orderbook(symbol)
        except Exception as e:
            logger.error(f"获取盘口数据异常: {symbol}, 错误: {str(e)}")
        return None

    # ============================================================
    # 股票筛选
    # ============================================================

    def filter_stocks(self, filter_params: StockFilter) -> Dict[str, Any]:
        """
        多维度股票筛选

        基于腾讯行情数据进行筛选，支持 PE/PB/市值/涨跌幅/换手率等维度。

        Args:
            filter_params: 筛选条件

        Returns:
            筛选结果字典，包含 stocks 列表和分页信息
        """
        # 常见 A 股代码池（实际应从数据源获取全量列表）
        # 这里使用沪深300成分股的子集作为示例
        sample_symbols = [
            "000001", "000002", "000063", "000100", "000157",
            "000333", "000568", "000651", "000725", "000776",
            "000858", "000895", "000938", "002001", "002007",
            "002027", "002049", "002120", "002142", "002230",
            "002271", "002304", "002352", "002415", "002460",
            "002475", "002594", "002714", "002812", "002916",
            "300003", "300015", "300059", "300122", "300124",
            "300142", "300750", "300760", "600000", "600009",
            "600016", "600019", "600028", "600030", "600031",
            "600036", "600048", "600050", "600061", "600085",
            "600104", "600111", "600115", "600132", "600150",
            "600176", "600183", "600196", "600276", "600309",
            "600340", "600352", "600406", "600436", "600438",
            "600519", "600547", "600570", "600585", "600588",
            "600600", "600660", "600690", "600703", "600745",
            "600809", "600837", "600886", "600893", "600900",
            "601006", "601009", "601012", "601018", "601021",
            "601066", "601088", "601100", "601111", "601138",
            "601166", "601169", "601186", "601211", "601225",
            "601229", "601236", "601238", "601288", "601318",
            "601328", "601336", "601360", "601390", "601398",
            "601600", "601601", "601618", "601628", "601633",
            "601668", "601669", "601688", "601698", "601766",
            "601788", "601800", "601818", "601838", "601857",
            "601877", "601881", "601888", "601899", "601901",
            "601919", "601939", "601985", "601988", "601989",
            "601998", "603019", "603160", "603259", "603288",
            "603501", "603799", "603833", "603899", "603986",
        ]

        try:
            # 批量获取行情
            quotes = self.get_stock_quotes(sample_symbols)
            if not quotes:
                return {"stocks": [], "total": 0, "page": 1, "page_size": 20}

            # 应用筛选条件
            filtered = []
            for q in quotes:
                if not self._match_filter(q, filter_params):
                    continue
                filtered.append(q.model_dump())

            # 分页
            total = len(filtered)
            start = (filter_params.page - 1) * filter_params.page_size
            end = start + filter_params.page_size
            page_data = filtered[start:end]

            return {
                "stocks": page_data,
                "total": total,
                "page": filter_params.page,
                "page_size": filter_params.page_size,
            }

        except Exception as e:
            logger.error(f"股票筛选异常: {str(e)}")
            return {"stocks": [], "total": 0, "page": 1, "page_size": 20}

    def _match_filter(self, quote: StockQuote, filter_params: StockFilter) -> bool:
        """
        判断单条行情是否满足筛选条件

        Args:
            quote: 行情数据
            filter_params: 筛选条件

        Returns:
            是否满足条件
        """
        # PE 筛选
        if filter_params.pe_min is not None and quote.pe_ttm is not None:
            if quote.pe_ttm < filter_params.pe_min:
                return False
        if filter_params.pe_max is not None and quote.pe_ttm is not None:
            if quote.pe_ttm > filter_params.pe_max:
                return False

        # PB 筛选
        if filter_params.pb_min is not None and quote.pb is not None:
            if quote.pb < filter_params.pb_min:
                return False
        if filter_params.pb_max is not None and quote.pb is not None:
            if quote.pb > filter_params.pb_max:
                return False

        # 市值筛选
        if filter_params.market_cap_min is not None and quote.total_market_cap is not None:
            if quote.total_market_cap < filter_params.market_cap_min:
                return False
        if filter_params.market_cap_max is not None and quote.total_market_cap is not None:
            if quote.total_market_cap > filter_params.market_cap_max:
                return False

        # 涨跌幅筛选
        if filter_params.change_pct_min is not None:
            if quote.change_pct < filter_params.change_pct_min:
                return False
        if filter_params.change_pct_max is not None:
            if quote.change_pct > filter_params.change_pct_max:
                return False

        # 换手率筛选
        if filter_params.turnover_min is not None and quote.turnover_pct is not None:
            if quote.turnover_pct < filter_params.turnover_min:
                return False
        if filter_params.turnover_max is not None and quote.turnover_pct is not None:
            if quote.turnover_pct > filter_params.turnover_max:
                return False

        return True

    # ============================================================
    # 个股详情聚合
    # ============================================================

    def get_stock_detail(
        self,
        symbol: str,
        kline_category: int = 4,
        kline_count: int = 100,
    ) -> StockDetail:
        """
        获取个股详情（聚合多数据源）

        Args:
            symbol: 股票代码
            kline_category: K线周期
            kline_count: K线数量

        Returns:
            StockDetail 对象，包含行情/K线/盘口等信息
        """
        # 获取实时行情
        quote = self.get_stock_quote(symbol)

        # 获取K线数据
        klines = self.get_kline_data(symbol, category=kline_category, count=kline_count)

        # 获取五档盘口
        orderbook = self.get_orderbook(symbol)

        return StockDetail(
            quote=quote,
            klines=klines,
            orderbook=orderbook,
            signals=None,
            news=None,
        )
