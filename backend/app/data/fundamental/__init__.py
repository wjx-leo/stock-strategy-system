"""
基本面数据接入模块

提供 mootdx 季报快照、F10 公司资料、新浪财报三表等基本面数据。
"""

from app.data.fundamental.mootdx_finance import (
    get_mootdx_finance_client,
    MootdxFinanceClient,
)
from app.data.fundamental.sina_financial import (
    get_balance_sheet,
    get_income_statement,
    get_cash_flow,
)

__all__ = [
    "get_mootdx_finance_client",
    "MootdxFinanceClient",
    "get_balance_sheet",
    "get_income_statement",
    "get_cash_flow",
]
