"""
公告数据接入模块

提供巨潮资讯网公告检索功能。
"""

from app.data.filing.cninfo_filing import search_filings

__all__ = [
    "search_filings",
]
