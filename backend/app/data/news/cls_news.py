"""
财联社快讯数据接入模块（已弃用）

⚠️ V3.2 弃用通知：
cls.cn 旧 API 已全面 404（网站迁移到 Next.js 架构），
本模块保留但不再可用。请使用东财全球资讯 get_global_news() 替代。

原数据来源：
- https://www.cls.cn/api/sw
"""

import time
from typing import Any, Dict, List

import httpx
from loguru import logger

# ---- 常量定义 ----
# 财联社 API 基础地址
_CLS_API_URL = "https://www.cls.cn/api/sw"
# 财联社电报接口路径
_TELEGRAPH_PATH = "/api/sw/telegraph/list"
# 通用 User-Agent，模拟 macOS Chrome 浏览器
_USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/125.0.0.0 Safari/537.36"
)
# 请求超时时间（秒）
_REQUEST_TIMEOUT = 10.0


def _get_headers() -> Dict[str, str]:
    """
    构造财联社接口专用请求头

    Returns:
        包含 User-Agent、Referer、Accept 的请求头字典
    """
    return {
        "User-Agent": _USER_AGENT,
        "Referer": "https://www.cls.cn/",
        "Accept": "application/json, text/plain, */*",
        "Origin": "https://www.cls.cn",
    }


async def get_cls_flash(
    page_size: int = 50,
    last_time: int = 0,
) -> List[Dict[str, Any]]:
    """
    获取财联社分钟级电报（快讯）- 已弃用

    ⚠️ V3.2 弃用：cls.cn 旧 API 已全面 404，此函数直接返回空列表。
    请使用 eastmoney_news.get_global_news() 替代。

    Args:
        page_size: 返回条数（已忽略）
        last_time: 上次拉取时间戳（已忽略）

    Returns:
        空列表（接口已弃用）
    """
    logger.warning(
        "[财联社] ⚠️ 快讯接口已弃用（cls.cn API 404），"
        "请使用 get_global_news() 替代"
    )
    return []


def _timestamp_to_str(ts: int) -> str:
    """
    将 Unix 时间戳转换为可读时间字符串

    Args:
        ts: Unix 时间戳（秒）

    Returns:
        格式化的时间字符串，如 "2024-01-15 14:30:00"
    """
    if not ts or ts <= 0:
        return ""
    try:
        # 使用本地时区转换（东八区）
        import datetime

        dt = datetime.datetime.fromtimestamp(ts, tz=datetime.timezone(datetime.timedelta(hours=8)))
        return dt.strftime("%Y-%m-%d %H:%M:%S")
    except (ValueError, OSError):
        return str(ts)
