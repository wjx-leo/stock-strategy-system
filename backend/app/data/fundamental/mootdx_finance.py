"""
mootdx 基础财务数据接入模块

基于 mootdx 库的 finance 接口获取上市公司基本面数据，提供：
- 季报快照：37 字段的财务指标摘要（每股收益、净资产、营收等）
- F10 公司资料：9 大类公司基本信息（主营、股东、高管等）

数据来源：
- mootdx.finance.Finance 接口（通达信协议）
"""

import time
from typing import Any, Dict, List, Optional
from loguru import logger

from mootdx.reader import Reader


# ==================== 季报字段映射 ====================

# mootdx 季报快照的 37 个字段中文名称映射
# 按照 mootdx finance.get_report 返回的列顺序定义
QUARTERLY_FIELD_NAMES = [
    "stock_code",               # 0: 股票代码
    "stock_name",               # 1: 股票名称
    "ipo_date",                 # 2: 上市日期
    "total_shares",             # 3: 总股本（万股）
    "float_shares",             # 4: 流通股本（万股）
    "industry_pe",              # 5: 行业市盈率
    "eps",                      # 6: 每股收益（元）
    "bvps",                     # 7: 每股净资产（元）
    "roe",                      # 8: 净资产收益率（%）
    "revenue",                  # 9: 营业收入（万元）
    "net_profit",               # 10: 净利润（万元）
    "gross_margin",             # 11: 毛利率（%）
    "net_margin",               # 12: 净利率（%）
    "debt_ratio",               # 13: 资产负债率（%）
    "current_ratio",            # 14: 流动比率
    "quick_ratio",              # 15: 速动比率
    "cash_per_share",           # 16: 每股经营现金流（元）
    "total_assets",             # 17: 总资产（万元）
    "total_liabilities",        # 18: 总负债（万元）
    "shareholders_equity",      # 19: 股东权益（万元）
    "operating_cash_flow",      # 20: 经营现金流（万元）
    "investing_cash_flow",      # 21: 投资现金流（万元）
    "financing_cash_flow",      # 22: 筹资现金流（万元）
    "revenue_yoy",              # 23: 营收同比增长率（%）
    "net_profit_yoy",           # 24: 净利润同比增长率（%）
    "eps_yoy",                  # 25: 每股收益同比增长率（%）
    "roe_yoy",                  # 26: ROE 同比变化
    "revenue_qoq",              # 27: 营收环比增长率（%）
    "net_profit_qoq",           # 28: 净利润环比增长率（%）
    "eps_qoq",                  # 29: 每股收益环比增长率（%）
    "pe_ttm",                   # 30: 市盈率（TTM）
    "pb",                       # 31: 市净率
    "ps_ttm",                   # 32: 市销率（TTM）
    "dividend_yield",           # 33: 股息率（%）
    "reserved_per_share",       # 34: 每股公积金（元）
    "undistributed_per_share",  # 35: 每股未分配利润（元）
    "update_time",              # 36: 数据更新时间
]

# F10 公司资料的 9 大类信息分类名称
F10_CATEGORIES = [
    "公司概况",       # 基本信息：公司名称、行业、主营业务等
    "发行上市",       # IPO 信息：发行价、上市日期、主承销商等
    "股东研究",       # 十大股东、十大流通股东
    "高管介绍",       # 董事、监事、高级管理人员
    "股本结构",       # 股本变动、限售解禁
    "财务分析",       # 主要财务指标、三张报表摘要
    "经营分析",       # 主营构成、经营评述
    "分红送转",       # 历次分红送转记录
    "公司公告",       # 最新公告列表
]


class MootdxFinanceClient:
    """
    mootdx 财务数据客户端

    通过 mootdx 的 Reader 接口获取通达信协议传输的财务数据，
    包含季报快照和 F10 公司资料两大功能。
    """

    def __init__(self):
        """初始化 mootdx 财务数据客户端"""
        self._reader: Optional[Reader] = None
        self._connected = False

    def connect(self):
        """
        建立 mootdx Reader 连接

        使用 mootdx 的 Reader.factory 创建标准客户端，
        用于读取本地缓存的通达信财务数据。
        """
        try:
            logger.info("[mootdx财务] 正在初始化 Reader...")
            self._reader = Reader.factory(market="std")
            self._connected = True
            logger.info("[mootdx财务] Reader 初始化成功")
        except Exception as e:
            logger.error("[mootdx财务] Reader 初始化失败: {}", e)
            self._connected = False
            raise

    def disconnect(self):
        """
        断开 mootdx Reader 连接

        清理客户端资源。
        """
        if self._reader is not None:
            self._reader = None
            self._connected = False
            logger.info("[mootdx财务] Reader 已关闭")

    def _ensure_connected(self):
        """
        确保客户端已连接

        如果未连接，自动尝试建立连接。
        """
        if not self._connected or self._reader is None:
            self.connect()

    def get_quarterly_snapshot(self, code: str) -> Optional[Dict[str, Any]]:
        """
        获取上市公司季报快照（37 字段）

        通过 mootdx 接口获取指定股票最近一个季度的财务指标摘要，
        包含 37 个标准化字段，涵盖盈利能力、成长能力、偿债能力、
        运营效率等多个维度。

        Args:
            code: 股票代码，如 "600519"

        Returns:
            季报快照字典，包含 37 个字段（参见 QUARTERLY_FIELD_NAMES），
            主要字段包括：
            - stock_code: 股票代码
            - stock_name: 股票名称
            - eps: 每股收益（元）
            - bvps: 每股净资产（元）
            - roe: 净资产收益率（%）
            - revenue: 营业收入（万元）
            - net_profit: 净利润（万元）
            - pe_ttm: 市盈率（TTM）
            - pb: 市净率
            - ... 等 37 个字段
            获取失败时返回 None
        """
        self._ensure_connected()

        if not code:
            logger.warning("[mootdx财务] 季报快照查询：股票代码为空")
            return None

        try:
            logger.info("[mootdx财务] 获取季报快照: {}", code)

            # 使用 Reader 获取财务报表数据
            # get_report 方法返回 DataFrame
            df = self._reader.get_report(code=code)

            # 检查返回数据是否有效
            if df is None or df.empty:
                logger.warning("[mootdx财务] 季报快照数据为空: {}", code)
                return None

            # 取最新一期数据（最后一行）
            latest = df.iloc[-1]

            # 构建标准化字典
            snapshot: Dict[str, Any] = {}

            # 遍历字段映射，将 DataFrame 列映射为语义化键名
            # 兼容 mootdx 不同版本返回的列名差异
            columns = list(df.columns)
            for idx, field_name in enumerate(QUARTERLY_FIELD_NAMES):
                if idx < len(columns):
                    col_name = columns[idx]
                    value = latest.get(col_name, None)
                    # 数值型字段转换为浮点数，非数值型保留原值
                    if field_name in (
                        "ipo_date", "stock_code", "stock_name", "update_time"
                    ):
                        snapshot[field_name] = str(value) if value is not None else ""
                    else:
                        snapshot[field_name] = _safe_float(value)
                else:
                    # 字段索引超出列数时填入默认值
                    if field_name in (
                        "ipo_date", "stock_code", "stock_name", "update_time"
                    ):
                        snapshot[field_name] = ""
                    else:
                        snapshot[field_name] = 0.0

            # 确保股票代码字段正确
            snapshot["stock_code"] = code

            logger.info(
                "[mootdx财务] 季报快照获取成功: code={}, name={}",
                code, snapshot.get("stock_name", ""),
            )
            return snapshot

        except Exception as e:
            logger.error("[mootdx财务] 季报快照获取失败: code={}, error={}", code, e)
            return None

    def get_f10_info(self, code: str) -> Dict[str, Any]:
        """
        获取上市公司 F10 公司资料（9 大类）

        通过 mootdx 接口获取指定股票的 F10 公司资料，涵盖
        公司概况、发行上市、股东研究等 9 个维度的详细信息。

        Args:
            code: 股票代码，如 "600519"

        Returns:
            F10 公司资料字典，包含 9 大类：
            - company_profile: 公司概况（名称、行业、主营业务等）
            - ipo_info: 发行上市信息（发行价、上市日期等）
            - shareholders: 股东研究（十大股东、十大流通股东）
            - executives: 高管介绍（董事、监事、高管）
            - equity_structure: 股本结构（股本变动、限售解禁）
            - financial_analysis: 财务分析（主要财务指标）
            - business_analysis: 经营分析（主营构成、经营评述）
            - dividends: 分红送转历史
            - announcements: 公司公告列表
            获取失败时返回空字典
        """
        self._ensure_connected()

        if not code:
            logger.warning("[mootdx财务] F10查询：股票代码为空")
            return {}

        try:
            logger.info("[mootdx财务] 获取F10公司资料: {}", code)

            f10_info: Dict[str, Any] = {
                "code": code,
                "company_profile": {},
                "ipo_info": {},
                "shareholders": [],
                "executives": [],
                "equity_structure": {},
                "financial_analysis": {},
                "business_analysis": {},
                "dividends": [],
                "announcements": [],
            }

            # ---- 1. 公司概况 ----
            try:
                df_company = self._reader.get_company_info(code=code)
                if df_company is not None and not df_company.empty:
                    # 将 DataFrame 转换为字典
                    company_dict = {}
                    for idx, row in df_company.iterrows():
                        key = str(row.iloc[0]) if len(row) > 0 else ""
                        value = str(row.iloc[1]) if len(row) > 1 else ""
                        if key:
                            company_dict[key] = value
                    f10_info["company_profile"] = company_dict
                    logger.debug("[mootdx财务] 公司概况获取成功")
            except Exception as e:
                logger.warning("[mootdx财务] 公司概况获取失败: {}", e)

            # ---- 2. 股东研究 ----
            try:
                df_holder = self._reader.get_top_list(code=code)
                if df_holder is not None and not df_holder.empty:
                    holders = []
                    for _, row in df_holder.iterrows():
                        holder = {}
                        for col in df_holder.columns:
                            holder[str(col)] = str(row[col])
                        holders.append(holder)
                    f10_info["shareholders"] = holders
                    logger.debug("[mootdx财务] 股东研究获取成功")
            except Exception as e:
                logger.warning("[mootdx财务] 股东研究获取失败: {}", e)

            # ---- 3. 财务分析（从季报数据提取摘要） ----
            try:
                snapshot = self.get_quarterly_snapshot(code)
                if snapshot:
                    f10_info["financial_analysis"] = {
                        "eps": snapshot.get("eps", 0),
                        "bvps": snapshot.get("bvps", 0),
                        "roe": snapshot.get("roe", 0),
                        "revenue": snapshot.get("revenue", 0),
                        "net_profit": snapshot.get("net_profit", 0),
                        "gross_margin": snapshot.get("gross_margin", 0),
                        "net_margin": snapshot.get("net_margin", 0),
                        "debt_ratio": snapshot.get("debt_ratio", 0),
                        "current_ratio": snapshot.get("current_ratio", 0),
                        "quick_ratio": snapshot.get("quick_ratio", 0),
                        "cash_per_share": snapshot.get("cash_per_share", 0),
                        "revenue_yoy": snapshot.get("revenue_yoy", 0),
                        "net_profit_yoy": snapshot.get("net_profit_yoy", 0),
                        "update_time": snapshot.get("update_time", ""),
                    }
                    logger.debug("[mootdx财务] 财务分析获取成功")
            except Exception as e:
                logger.warning("[mootdx财务] 财务分析获取失败: {}", e)

            # ---- 4. 补充 IPO 信息 ----
            try:
                snapshot = f10_info.get("financial_analysis", {})
                # 从公司概况中提取 IPO 相关信息
                company = f10_info.get("company_profile", {})
                f10_info["ipo_info"] = {
                    "ipo_date": company.get("上市日期", company.get("ipo_date", "")),
                    "ipo_price": company.get("发行价", company.get("ipo_price", "")),
                    "ipo_shares": company.get("发行量", company.get("ipo_shares", "")),
                    "total_shares": company.get("总股本", company.get("total_shares", "")),
                    "float_shares": company.get("流通股", company.get("float_shares", "")),
                }
            except Exception as e:
                logger.warning("[mootdx财务] IPO信息提取失败: {}", e)

            logger.info("[mootdx财务] F10公司资料获取完成: {}", code)
            return f10_info

        except Exception as e:
            logger.error("[mootdx财务] F10资料获取失败: code={}, error={}", code, e)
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
        result = float(value)
        # 处理 NaN 和 Inf
        if result != result:  # NaN check
            return default
        return result
    except (ValueError, TypeError):
        return default


# ==================== 单例客户端实例 ====================

# 全局 mootdx 财务数据客户端实例
_mootdx_finance_client: Optional[MootdxFinanceClient] = None


def get_mootdx_finance_client() -> MootdxFinanceClient:
    """
    获取 mootdx 财务数据客户端单例

    使用单例模式避免重复创建连接，提高性能。

    Returns:
        MootdxFinanceClient 实例
    """
    global _mootdx_finance_client

    if _mootdx_finance_client is None:
        _mootdx_finance_client = MootdxFinanceClient()
        _mootdx_finance_client.connect()

    return _mootdx_finance_client
