"""
新闻数据接入模块

提供东财个股新闻、全球资讯、财联社电报等新闻数据。
"""

from app.data.news.eastmoney_news import get_stock_news, get_global_news
from app.data.news.cls_news import get_cls_flash

__all__ = [
    "get_stock_news",
    "get_global_news",
    "get_cls_flash",
]
