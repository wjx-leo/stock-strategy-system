"""
研报数据接入模块

提供东财研报列表、研报 PDF 下载、同花顺一致预期 EPS 等研报数据。
"""

from app.data.research.eastmoney_report import eastmoney_reports, download_pdf
from app.data.research.ths_consensus import get_consensus_eps

__all__ = [
    "eastmoney_reports",
    "download_pdf",
    "get_consensus_eps",
]
