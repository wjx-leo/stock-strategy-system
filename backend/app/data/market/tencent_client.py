"""
腾讯财经API客户端模块

通过腾讯财经实时行情接口获取股票、指数、ETF的实时行情数据
接口地址：https://qt.gtimg.cn/q=代码

特点：
- 免费无需注册，即插即用
- 毫秒级响应，数据更新及时
- 支持A股、港股、美股、ETF等多种市场
"""

import re
from typing import List, Optional, Dict, Any
from loguru import logger

from ..base import DataSourceBase, cached


# ==================== 字段索引映射 ====================

# 腾讯接口返回字段索引定义（以 ~ 分隔）
# 注意：索引43是振幅%而非PB，PB在索引46
FIELD_INDEX = {
    "name": 1,              # 股票名称
    "code": 2,              # 股票代码
    "price": 3,             # 当前价格
    "last_close": 4,        # 昨收价格
    "open": 5,              # 今开价格
    "volume": 6,            # 成交量（手）
    "outer_vol": 7,         # 外盘
    "inner_vol": 8,         # 内盘
    "change_amt": 31,       # 涨跌额
    "change_pct": 32,       # 涨跌幅（%）
    "high": 33,             # 最高价
    "low": 34,              # 最低价
    "amount_wan": 37,       # 成交额（万元）
    "turnover_pct": 38,     # 换手率（%）
    "pe_ttm": 39,           # 市盈率（TTM）
    "amplitude_pct": 43,    # 振幅（%）- 注意：不是PB
    "mcap_yi": 44,          # 流通市值（亿）
    "float_mcap_yi": 45,    # 总市值（亿）
    "pb": 46,               # 市净率（PB）
    "limit_up": 47,         # 涨停价
    "limit_down": 48,       # 跌停价
}

# PE静态字段索引（需要特殊处理）
PE_STATIC_INDEX = 39  # 与PE_TTM相同，腾讯接口未单独提供静态PE

# 量比字段索引
VOL_RATIO_INDEX = 49  # 量比（部分接口可能不包含）


class TencentClient(DataSourceBase):
    """
    腾讯财经API客户端
    
    通过腾讯财经接口获取实时行情数据，支持个股、指数、ETF
    """
    
    # 腾讯财经行情接口基础URL
    BASE_URL = "https://qt.gtimg.cn/q="
    
    def __init__(self):
        """初始化腾讯财经客户端"""
        super().__init__()
        # 设置特定的请求头，模拟浏览器访问
        self._session.headers.update({
            "Referer": "https://gu.qq.com/",
        })
    
    def connect(self):
        """
        建立连接（HTTP接口无需持久连接）
        
        腾讯财经是HTTP接口，无需预先建立连接
        """
        logger.info("腾讯财经API客户端就绪（HTTP接口无需持久连接）")
    
    def disconnect(self):
        """
        断开连接（HTTP接口无需持久连接）
        """
        if self._session:
            self._session.close()
            logger.info("腾讯财经API客户端会话已关闭")
    
    def _parse_quote_line(self, line: str) -> Optional[Dict[str, Any]]:
        """
        解析单行行情数据
        
        Args:
            line: 腾讯接口返回的单行数据，格式如 v_sz000001="51~平安银行~000001~..."
            
        Returns:
            解析后的行情字典，解析失败返回 None
        """
        try:
            # 提取引号内的数据部分
            match = re.search(r'="(.+)"', line)
            if not match:
                logger.warning(f"无法解析数据行: {line[:50]}...")
                return None
            
            data_str = match.group(1)
            fields = data_str.split("~")
            
            # 检查字段数量是否足够
            if len(fields) < 45:
                logger.warning(f"字段数量不足: {len(fields)}，期望至少45个")
                return None
            
            def safe_float(index: int, default: float = 0.0) -> float:
                """安全转换浮点数"""
                try:
                    value = fields[index].strip()
                    return float(value) if value else default
                except (IndexError, ValueError):
                    return default
            
            def safe_str(index: int, default: str = "") -> str:
                """安全转换字符串"""
                try:
                    return fields[index].strip() if fields[index].strip() else default
                except IndexError:
                    return default
            
            # 构建标准化的行情数据
            quote = {
                "name": safe_str(FIELD_INDEX["name"]),
                "code": safe_str(FIELD_INDEX["code"]),
                "price": safe_float(FIELD_INDEX["price"]),
                "last_close": safe_float(FIELD_INDEX["last_close"]),
                "open": safe_float(FIELD_INDEX["open"]),
                "change_amt": safe_float(FIELD_INDEX["change_amt"]),
                "change_pct": safe_float(FIELD_INDEX["change_pct"]),
                "high": safe_float(FIELD_INDEX["high"]),
                "low": safe_float(FIELD_INDEX["low"]),
                "amount_wan": safe_float(FIELD_INDEX["amount_wan"]),
                "turnover_pct": safe_float(FIELD_INDEX["turnover_pct"]),
                "pe_ttm": safe_float(FIELD_INDEX["pe_ttm"]),
                # 重要：索引43是振幅%而非PB
                "amplitude_pct": safe_float(FIELD_INDEX["amplitude_pct"]),
                "mcap_yi": safe_float(FIELD_INDEX["mcap_yi"]),
                "float_mcap_yi": safe_float(FIELD_INDEX["float_mcap_yi"]),
                # 重要：PB在索引46
                "pb": safe_float(FIELD_INDEX["pb"]),
                "limit_up": safe_float(FIELD_INDEX["limit_up"]),
                "limit_down": safe_float(FIELD_INDEX["limit_down"]),
                # 量比（可能不在标准字段中，默认为0）
                "vol_ratio": safe_float(VOL_RATIO_INDEX, 0.0),
                # 静态PE（腾讯接口未单独提供，使用TTM代替）
                "pe_static": safe_float(PE_STATIC_INDEX),
            }
            
            return quote
            
        except Exception as e:
            logger.error(f"解析行情数据异常: {str(e)}")
            return None
    
    @cached(ttl=5, key_prefix="tencent")
    def tencent_quote(self, codes: List[str]) -> Optional[List[Dict[str, Any]]]:
        """
        批量获取实时行情
        
        Args:
            codes: 股票代码列表，格式为6位数字代码（如 ["600000", "000001", "300001"]）
                  会自动转换为带市场前缀的格式（如 "sh600000", "sz000001"）
                  
        Returns:
            行情数据列表，每个元素包含以下字段：
            {
                "name": "平安银行",           # 股票名称
                "code": "000001",             # 股票代码
                "price": 10.65,               # 当前价格
                "last_close": 10.50,          # 昨收价格
                "open": 10.55,                # 今开价格
                "change_amt": 0.15,           # 涨跌额
                "change_pct": 1.43,           # 涨跌幅（%）
                "high": 10.80,                # 最高价
                "low": 10.30,                 # 最低价
                "amount_wan": 13050.0,        # 成交额（万元）
                "turnover_pct": 1.2,          # 换手率（%）
                "pe_ttm": 8.5,                # 市盈率（TTM）
                "amplitude_pct": 4.76,        # 振幅（%）
                "mcap_yi": 2500.0,            # 流通市值（亿）
                "float_mcap_yi": 3000.0,      # 总市值（亿）
                "pb": 0.65,                   # 市净率（PB）
                "limit_up": 11.55,            # 涨停价
                "limit_down": 9.45,           # 跌停价
                "vol_ratio": 1.5,             # 量比
                "pe_static": 8.5              # 静态市盈率
            }
            获取失败时返回 None
        """
        if not codes:
            logger.warning("股票代码列表为空")
            return []
        
        try:
            # 将纯代码转换为带市场前缀的格式
            prefixed_codes = []
            for code in codes:
                # 如果已经带前缀，则直接使用
                if code.startswith(("sh", "sz", "bj")):
                    prefixed_codes.append(code)
                else:
                    # 自动添加市场前缀
                    prefix = self.get_prefix(code)
                    prefixed_codes.append(f"{prefix}{code}")
            
            # 构建请求URL
            query_str = ",".join(prefixed_codes)
            url = f"{self.BASE_URL}{query_str}"
            
            logger.info(f"批量获取腾讯行情: {len(codes)} 只股票")
            
            # 发送请求
            response = self.get(url, timeout=10)
            
            # 腾讯接口返回GBK编码，需要手动解码
            response.encoding = "gbk"
            text = response.text
            
            # 按行分割数据（每行一只股票）
            lines = text.strip().split(";")
            
            # 解析每行数据
            quotes = []
            for line in lines:
                line = line.strip()
                if not line:
                    continue
                
                quote = self._parse_quote_line(line)
                if quote:
                    # 将代码还原为纯数字格式
                    code = quote.get("code", "")
                    if code.startswith(("sh", "sz", "bj")):
                        quote["code"] = code[2:]
                    quotes.append(quote)
            
            logger.info(f"成功获取 {len(quotes)} 条腾讯行情数据")
            return quotes
            
        except Exception as e:
            logger.error(f"获取腾讯行情失败: {str(e)}")
            return None
    
    @cached(ttl=5, key_prefix="tencent")
    def get_single_quote(self, code: str) -> Optional[Dict[str, Any]]:
        """
        获取单只股票的实时行情
        
        Args:
            code: 股票代码，如 "600000"
            
        Returns:
            行情数据字典，获取失败返回 None
        """
        quotes = self.tencent_quote([code])
        if quotes and len(quotes) > 0:
            return quotes[0]
        return None
    
    def get_index_quote(self, code: str) -> Optional[Dict[str, Any]]:
        """
        获取指数行情
        
        Args:
            code: 指数代码，如 "000001"（上证指数）、"399001"（深证成指）
            
        Returns:
            指数行情数据字典，获取失败返回 None
        """
        # 指数代码规则与个股相同，按首字符判断市场
        return self.get_single_quote(code)
    
    def get_etf_quote(self, code: str) -> Optional[Dict[str, Any]]:
        """
        获取ETF行情
        
        Args:
            code: ETF代码，如 "510300"（沪深300ETF）
            
        Returns:
            ETF行情数据字典，获取失败返回 None
        """
        # ETF代码规则与个股相同，按首字符判断市场
        return self.get_single_quote(code)


# ==================== 单例客户端实例 ====================

# 全局腾讯财经客户端实例
_tencent_client: Optional[TencentClient] = None


def get_tencent_client() -> TencentClient:
    """
    获取腾讯财经客户端单例
    
    Returns:
        TencentClient 实例
    """
    global _tencent_client
    
    if _tencent_client is None:
        _tencent_client = TencentClient()
        _tencent_client.connect()
    
    return _tencent_client
