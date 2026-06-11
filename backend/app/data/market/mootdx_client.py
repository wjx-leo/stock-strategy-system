"""
mootdx TCP 行情客户端模块

基于 mootdx 库实现通达信协议的行情数据接入，支持：
- K线数据获取（日线、周线、月线、分钟线）
- 实时报价获取（46字段完整行情）
- 五档盘口数据
- 逐笔成交数据
"""

import time
from typing import List, Optional, Dict, Any, Union
from datetime import datetime, date
from loguru import logger

from mootdx.quotes import Quotes
from ..base import DataSourceBase, cached


# ==================== K线周期映射 ====================

# mootdx frequency 参数映射
# 0=5分钟, 1=15分钟, 2=30分钟, 3=60分钟, 4=日线, 5=周线, 6=月线, 7=1分钟, 8=1分钟, 9=1分钟
# 用户需求：category: 4=日线,5=周线,6=月线,7=1分钟,8=5分钟,9=15分钟,10=30分钟,11=60分钟
CATEGORY_MAP = {
    4: 9,    # 日线 -> mootdx frequency=9
    5: 5,    # 周线 -> mootdx frequency=5
    6: 6,    # 月线 -> mootdx frequency=6
    7: 8,    # 1分钟 -> mootdx frequency=8
    8: 0,    # 5分钟 -> mootdx frequency=0
    9: 1,    # 15分钟 -> mootdx frequency=1
    10: 2,   # 30分钟 -> mootdx frequency=2
    11: 3,   # 60分钟 -> mootdx frequency=3
}

# K线周期名称映射（用于日志和调试）
CATEGORY_NAME_MAP = {
    4: "日线",
    5: "周线",
    6: "月线",
    7: "1分钟",
    8: "5分钟",
    9: "15分钟",
    10: "30分钟",
    11: "60分钟",
}


class MootdxClient(DataSourceBase):
    """
    mootdx TCP 行情客户端
    
    通过通达信协议获取实时行情数据，支持K线、报价、盘口、逐笔成交
    默认连接端口 7709
    """
    
    # 通达信默认服务器端口
    DEFAULT_PORT = 7709
    
    def __init__(self):
        """
        初始化 mootdx 客户端
        
        创建 Quotes 实例，但不立即连接，等待 connect() 调用
        """
        super().__init__()
        self._client: Optional[Quotes] = None
        self._connected = False
    
    def connect(self):
        """
        建立与通达信服务器的 TCP 连接
        
        使用 mootdx 的 Quotes.factory 创建标准市场客户端
        启用心跳机制保持连接活跃
        """
        try:
            logger.info("正在连接通达信行情服务器...")
            
            # 创建 mootdx Quotes 客户端
            # market='std' 表示标准市场（股票）
            # multithread=True 启用多线程支持
            # heartbeat=True 启用心跳机制，保持连接
            self._client = Quotes.factory(
                market='std',
                multithread=True,
                heartbeat=True
            )
            
            self._connected = True
            logger.info("通达信行情服务器连接成功")
            
        except Exception as e:
            logger.error(f"连接通达信服务器失败: {str(e)}")
            self._connected = False
            raise
    
    def disconnect(self):
        """
        断开与通达信服务器的连接
        
        清理客户端资源
        """
        if self._client is not None:
            try:
                # mootdx 的 Quotes 对象没有显式的 close 方法
                # 设置为 None 让 GC 回收
                self._client = None
                self._connected = False
                logger.info("已断开通达信服务器连接")
            except Exception as e:
                logger.warning(f"断开连接时发生异常: {str(e)}")
    
    def _ensure_connected(self):
        """
        确保客户端已连接
        
        如果未连接，自动尝试建立连接
        """
        if not self._connected or self._client is None:
            self.connect()
    
    @cached(ttl=60, key_prefix="mootdx")
    def get_klines(
        self,
        symbol: str,
        category: int = 4,
        offset: int = 100
    ) -> Optional[List[Dict[str, Any]]]:
        """
        获取K线数据
        
        Args:
            symbol: 股票代码，如 "600000"
            category: K线周期类型
                - 4=日线, 5=周线, 6=月线
                - 7=1分钟, 8=5分钟, 9=15分钟, 10=30分钟, 11=60分钟
            offset: 获取的K线数量，默认 100
            
        Returns:
            K线数据列表，每个元素为字典格式：
            [
                {
                    "datetime": "2024-01-15 00:00:00",
                    "open": 10.50,
                    "high": 10.80,
                    "low": 10.30,
                    "close": 10.65,
                    "volume": 1234567,
                    "amount": 130500000.0
                },
                ...
            ]
            获取失败时返回 None
        """
        self._ensure_connected()
        
        # 验证周期类型
        if category not in CATEGORY_MAP:
            logger.error(f"无效的K线周期类型: {category}，有效值: {list(CATEGORY_MAP.keys())}")
            return None
        
        try:
            # 获取市场编号和 mootdx 频率
            market = self.get_market(symbol)
            frequency = CATEGORY_MAP[category]
            category_name = CATEGORY_NAME_MAP.get(category, "未知")
            
            logger.info(f"获取K线数据: {symbol}, 周期={category_name}, 数量={offset}")
            
            # 根据市场类型调用不同的方法
            if market == 1:
                # 上海市场使用 bars 方法
                df = self._client.bars(
                    symbol=symbol,
                    frequency=frequency,
                    offset=offset
                )
            else:
                # 深圳市场也使用 bars 方法
                df = self._client.bars(
                    symbol=symbol,
                    frequency=frequency,
                    offset=offset
                )
            
            # 检查返回数据是否有效
            if df is None or df.empty:
                logger.warning(f"获取K线数据为空: {symbol}")
                return None
            
            # 转换为标准格式的字典列表
            klines = []
            for idx, row in df.iterrows():
                kline = {
                    "datetime": str(idx) if idx else "",
                    "open": float(row.get("open", 0)),
                    "high": float(row.get("high", 0)),
                    "low": float(row.get("low", 0)),
                    "close": float(row.get("close", 0)),
                    "volume": int(row.get("vol", 0)),
                    "amount": float(row.get("amount", 0))
                }
                klines.append(kline)
            
            logger.info(f"成功获取 {len(klines)} 条K线数据: {symbol}")
            return klines
            
        except Exception as e:
            logger.error(f"获取K线数据失败: {symbol}, 错误: {str(e)}")
            return None
    
    @cached(ttl=10, key_prefix="mootdx")
    def get_quotes(self, symbols: List[str]) -> Optional[List[Dict[str, Any]]]:
        """
        批量获取实时报价（46字段）
        
        Args:
            symbols: 股票代码列表，如 ["600000", "000001", "300001"]
            
        Returns:
            报价数据列表，每个元素包含 46 个字段的字典：
            [
                {
                    "code": "600000",
                    "market": 1,
                    "active1": 0,
                    "price": 10.65,
                    "last_close": 10.50,
                    "open": 10.55,
                    "high": 10.80,
                    "low": 10.30,
                    "reversed_bytes0": 0,
                    "reversed_bytes1": 0,
                    "vol": 1234567,
                    "cur_vol": 500,
                    "amount": 130500000.0,
                    "s_vol": 600000,
                    "b_vol": 634567,
                    "reversed_bytes2": 0,
                    "reversed_bytes3": 0,
                    "bid1": 10.64,
                    "ask1": 10.66,
                    "bid_vol1": 100,
                    "ask_vol1": 200,
                    "bid2": 10.63,
                    "ask2": 10.67,
                    "bid_vol2": 150,
                    "ask_vol2": 250,
                    "bid3": 10.62,
                    "ask3": 10.68,
                    "bid_vol3": 200,
                    "ask_vol3": 300,
                    "bid4": 10.61,
                    "ask4": 10.69,
                    "bid_vol4": 250,
                    "ask_vol4": 350,
                    "bid5": 10.60,
                    "ask5": 10.70,
                    "bid_vol5": 300,
                    "ask_vol5": 400,
                    "reversed_bytes4": 0,
                    "reversed_bytes5": 0,
                    "reversed_bytes6": 0,
                    "reversed_bytes7": 0,
                    "reversed_bytes8": 0,
                    "reversed_bytes9": 0,
                    "reversed_bytes10": 0,
                    "reversed_bytes11": 0,
                    "active2": 0
                },
                ...
            ]
            获取失败时返回 None
        """
        self._ensure_connected()
        
        if not symbols:
            logger.warning("股票代码列表为空")
            return []
        
        try:
            logger.info(f"批量获取实时报价: {len(symbols)} 只股票")
            
            # mootdx 的 quotes 方法接受代码列表
            df = self._client.quotes(symbol=symbols)
            
            # 检查返回数据是否有效
            if df is None or df.empty:
                logger.warning("获取报价数据为空")
                return None
            
            # 转换为标准格式的字典列表
            quotes = []
            for idx, row in df.iterrows():
                quote = {
                    "code": str(row.get("code", "")),
                    "market": int(row.get("market", 0)),
                    "active1": int(row.get("active1", 0)),
                    "price": float(row.get("price", 0)),
                    "last_close": float(row.get("last_close", 0)),
                    "open": float(row.get("open", 0)),
                    "high": float(row.get("high", 0)),
                    "low": float(row.get("low", 0)),
                    "reversed_bytes0": int(row.get("reversed_bytes0", 0)),
                    "reversed_bytes1": int(row.get("reversed_bytes1", 0)),
                    "vol": int(row.get("vol", 0)),
                    "cur_vol": int(row.get("cur_vol", 0)),
                    "amount": float(row.get("amount", 0)),
                    "s_vol": int(row.get("s_vol", 0)),
                    "b_vol": int(row.get("b_vol", 0)),
                    "reversed_bytes2": int(row.get("reversed_bytes2", 0)),
                    "reversed_bytes3": int(row.get("reversed_bytes3", 0)),
                    "bid1": float(row.get("bid1", 0)),
                    "ask1": float(row.get("ask1", 0)),
                    "bid_vol1": int(row.get("bid_vol1", 0)),
                    "ask_vol1": int(row.get("ask_vol1", 0)),
                    "bid2": float(row.get("bid2", 0)),
                    "ask2": float(row.get("ask2", 0)),
                    "bid_vol2": int(row.get("bid_vol2", 0)),
                    "ask_vol2": int(row.get("ask_vol2", 0)),
                    "bid3": float(row.get("bid3", 0)),
                    "ask3": float(row.get("ask3", 0)),
                    "bid_vol3": int(row.get("bid_vol3", 0)),
                    "ask_vol3": int(row.get("ask_vol3", 0)),
                    "bid4": float(row.get("bid4", 0)),
                    "ask4": float(row.get("ask4", 0)),
                    "bid_vol4": int(row.get("bid_vol4", 0)),
                    "ask_vol4": int(row.get("ask_vol4", 0)),
                    "bid5": float(row.get("bid5", 0)),
                    "ask5": float(row.get("ask5", 0)),
                    "bid_vol5": int(row.get("bid_vol5", 0)),
                    "ask_vol5": int(row.get("ask_vol5", 0)),
                    "reversed_bytes4": int(row.get("reversed_bytes4", 0)),
                    "reversed_bytes5": int(row.get("reversed_bytes5", 0)),
                    "reversed_bytes6": int(row.get("reversed_bytes6", 0)),
                    "reversed_bytes7": int(row.get("reversed_bytes7", 0)),
                    "reversed_bytes8": int(row.get("reversed_bytes8", 0)),
                    "reversed_bytes9": int(row.get("reversed_bytes9", 0)),
                    "reversed_bytes10": int(row.get("reversed_bytes10", 0)),
                    "reversed_bytes11": int(row.get("reversed_bytes11", 0)),
                    "active2": int(row.get("active2", 0))
                }
                quotes.append(quote)
            
            logger.info(f"成功获取 {len(quotes)} 条报价数据")
            return quotes
            
        except Exception as e:
            logger.error(f"获取报价数据失败: {str(e)}")
            return None
    
    @cached(ttl=5, key_prefix="mootdx")
    def get_orderbook(self, symbol: str) -> Optional[Dict[str, Any]]:
        """
        获取五档盘口数据
        
        Args:
            symbol: 股票代码，如 "600000"
            
        Returns:
            五档盘口数据字典：
            {
                "code": "600000",
                "market": 1,
                "bid1": 10.64,      # 买一价
                "bid_vol1": 100,    # 买一量
                "bid2": 10.63,      # 买二价
                "bid_vol2": 150,    # 买二量
                "bid3": 10.62,      # 买三价
                "bid_vol3": 200,    # 买三量
                "bid4": 10.61,      # 买四价
                "bid_vol4": 250,    # 买四量
                "bid5": 10.60,      # 买五价
                "bid_vol5": 300,    # 买五量
                "ask1": 10.66,      # 卖一价
                "ask_vol1": 200,    # 卖一量
                "ask2": 10.67,      # 卖二价
                "ask_vol2": 250,    # 卖二量
                "ask3": 10.68,      # 卖三价
                "ask_vol3": 300,    # 卖三量
                "ask4": 10.69,      # 卖四价
                "ask_vol4": 350,    # 卖四量
                "ask5": 10.70,      # 卖五价
                "ask_vol5": 400     # 卖五量
            }
            获取失败时返回 None
        """
        self._ensure_connected()
        
        try:
            logger.info(f"获取五档盘口: {symbol}")
            
            # 使用 quotes 方法获取包含盘口的数据
            df = self._client.quotes(symbol=[symbol])
            
            if df is None or df.empty:
                logger.warning(f"获取盘口数据为空: {symbol}")
                return None
            
            # 提取第一行数据
            row = df.iloc[0]
            
            # 构建盘口数据
            orderbook = {
                "code": str(row.get("code", "")),
                "market": int(row.get("market", 0)),
                # 五档买盘
                "bid1": float(row.get("bid1", 0)),
                "bid_vol1": int(row.get("bid_vol1", 0)),
                "bid2": float(row.get("bid2", 0)),
                "bid_vol2": int(row.get("bid_vol2", 0)),
                "bid3": float(row.get("bid3", 0)),
                "bid_vol3": int(row.get("bid_vol3", 0)),
                "bid4": float(row.get("bid4", 0)),
                "bid_vol4": int(row.get("bid_vol4", 0)),
                "bid5": float(row.get("bid5", 0)),
                "bid_vol5": int(row.get("bid_vol5", 0)),
                # 五档卖盘
                "ask1": float(row.get("ask1", 0)),
                "ask_vol1": int(row.get("ask_vol1", 0)),
                "ask2": float(row.get("ask2", 0)),
                "ask_vol2": int(row.get("ask_vol2", 0)),
                "ask3": float(row.get("ask3", 0)),
                "ask_vol3": int(row.get("ask_vol3", 0)),
                "ask4": float(row.get("ask4", 0)),
                "ask_vol4": int(row.get("ask_vol4", 0)),
                "ask5": float(row.get("ask5", 0)),
                "ask_vol5": int(row.get("ask_vol5", 0))
            }
            
            logger.info(f"成功获取五档盘口: {symbol}")
            return orderbook
            
        except Exception as e:
            logger.error(f"获取五档盘口失败: {symbol}, 错误: {str(e)}")
            return None
    
    @cached(ttl=30, key_prefix="mootdx")
    def get_transactions(
        self,
        symbol: str,
        trade_date: Optional[Union[str, date, datetime]] = None
    ) -> Optional[List[Dict[str, Any]]]:
        """
        获取逐笔成交数据
        
        Args:
            symbol: 股票代码，如 "600000"
            trade_date: 交易日期，格式为 "YYYY-MM-DD" 或 date/datetime 对象
                       默认为当天
                
        Returns:
            逐笔成交数据列表：
            [
                {
                    "time": "09:30:01",
                    "price": 10.65,
                    "vol": 100,
                    "num": 1,
                    "buyorsell": 0,  # 0=买入, 1=卖出
                    "amount": 10650.0
                },
                ...
            ]
            获取失败时返回 None
        """
        self._ensure_connected()
        
        try:
            # 处理日期参数
            if trade_date is None:
                # 默认使用当天日期
                date_str = datetime.now().strftime("%Y-%m-%d")
            elif isinstance(trade_date, str):
                date_str = trade_date
            elif isinstance(trade_date, (date, datetime)):
                date_str = trade_date.strftime("%Y-%m-%d")
            else:
                logger.error(f"无效的日期类型: {type(trade_date)}")
                return None
            
            logger.info(f"获取逐笔成交: {symbol}, 日期={date_str}")
            
            # mootdx 的 transaction 方法需要市场和代码
            market = self.get_market(symbol)
            
            # 调用 transaction 方法获取逐笔成交
            df = self._client.transaction(
                symbol=symbol,
                start=0,
                offset=2000  # 获取最近 2000 条逐笔数据
            )
            
            if df is None or df.empty:
                logger.warning(f"获取逐笔成交数据为空: {symbol}")
                return None
            
            # 转换为标准格式
            transactions = []
            for idx, row in df.iterrows():
                transaction = {
                    "time": str(row.get("time", "")),
                    "price": float(row.get("price", 0)),
                    "vol": int(row.get("vol", 0)),
                    "num": int(row.get("num", 0)),
                    "buyorsell": int(row.get("buyorsell", 0)),
                    "amount": float(row.get("amount", 0))
                }
                transactions.append(transaction)
            
            logger.info(f"成功获取 {len(transactions)} 条逐笔成交数据: {symbol}")
            return transactions
            
        except Exception as e:
            logger.error(f"获取逐笔成交失败: {symbol}, 错误: {str(e)}")
            return None


# ==================== 单例客户端实例 ====================

# 全局 mootdx 客户端实例，避免重复创建连接
_mootdx_client: Optional[MootdxClient] = None


def get_mootdx_client() -> MootdxClient:
    """
    获取 mootdx 客户端单例
    
    使用单例模式避免重复创建连接，提高性能
    
    Returns:
        MootdxClient 实例
    """
    global _mootdx_client
    
    if _mootdx_client is None:
        _mootdx_client = MootdxClient()
        _mootdx_client.connect()
    
    return _mootdx_client
