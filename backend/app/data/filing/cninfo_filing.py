"""
巨潮公告数据接入模块

封装巨潮资讯网（cninfo.com.cn）公告检索接口，提供上市公司
公告查询功能。巨潮资讯网是中国证监会指定的信息披露网站，
涵盖 A 股所有上市公司的公告原文。

数据来源：
- http://www.cninfo.com.cn/new/hisAnnouncement/query

stock 参数格式说明：
- 格式为 "证券代码,组织ID"
- 沪市示例："600519,gssh0600519"
- 深市示例："000001,gssz0000001"
- 组织 ID 规则：gssh + 6位代码（沪市）, gssz + 6位代码（深市）
"""

import re
from typing import Any, Dict, List, Optional

import httpx
from loguru import logger

# ---- 常量定义 ----
# 巨潮资讯网公告检索接口地址
_CNINFO_QUERY_URL = "http://www.cninfo.com.cn/new/hisAnnouncement/query"
# 通用 User-Agent，模拟 macOS Chrome 浏览器
_USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/125.0.0.0 Safari/537.36"
)
# 请求超时时间（秒）
_REQUEST_TIMEOUT = 20.0


def _get_headers() -> Dict[str, str]:
    """
    构造巨潮资讯网接口专用请求头

    Returns:
        包含 User-Agent、Referer、Content-Type 的请求头字典
    """
    return {
        "User-Agent": _USER_AGENT,
        "Referer": "http://www.cninfo.com.cn/new/disclosure",
        "Accept": "application/json, text/javascript, */*; q=0.01",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
        "X-Requested-With": "XMLHttpRequest",
        "Origin": "http://www.cninfo.com.cn",
    }


def _build_org_id(code: str) -> str:
    """
    根据股票代码构建巨潮组织 ID

    巨潮资讯网使用 "gssh/gssz" + 6位代码 格式的组织 ID：
    - 沪市（6 开头）: gssh + 6位代码，如 gssh0600519
    - 深市（0/3 开头）: gssz + 6位代码，如 gssz0000001
    - 北交所（8 开头）: gsbj + 6位代码

    Args:
        code: 6 位股票代码，如 "600519"

    Returns:
        巨潮组织 ID 字符串，如 "gssh0600519"
    """
    if not code or len(code) != 6:
        return ""

    # 判断市场并构建组织 ID
    if code.startswith("6"):
        # 沪市主板 / 科创板
        return f"gssh0{code}"
    elif code.startswith("0"):
        # 深市主板
        return f"gssz00{code}"
    elif code.startswith("3"):
        # 创业板
        return f"gssz0{code}"
    elif code.startswith("8"):
        # 北交所
        return f"gsbj0{code}"
    else:
        # 无法识别的代码，使用通用格式
        logger.warning("[巨潮公告] 无法自动识别市场: code={}", code)
        return f"gssz00{code}"


def _build_stock_param(code: str) -> str:
    """
    构建巨潮公告检索的 stock 参数

    stock 参数格式为 "证券代码,组织ID"

    Args:
        code: 股票代码，如 "600519"

    Returns:
        stock 参数字符串，如 "600519,gssh0600519"
    """
    org_id = _build_org_id(code)
    return f"{code},{org_id}"


async def search_filings(
    code: str,
    keyword: str = "",
    page_num: int = 1,
    page_size: int = 30,
    announcement_type: str = "",
    start_date: str = "",
    end_date: str = "",
) -> List[Dict[str, Any]]:
    """
    检索上市公司公告

    通过巨潮资讯网公告检索接口查询指定股票的公告列表，
    支持关键词过滤、时间范围筛选等功能。

    Args:
        code: 股票代码，如 "600519"
        keyword: 公告关键词，如 "年报"、"季报"、"分红" 等，
                 为空时返回所有公告
        page_num: 页码，从 1 开始，默认 1
        page_size: 每页条数，默认 30
        announcement_type: 公告类型编码，常用值：
                          - "": 全部类型
                          - "category_ndbg_szsh": 年报
                          - "category_sjdbg_szsh": 季报
                          - "category_yjdbg_szsh": 业绩报告
        start_date: 起始日期，格式 "YYYY-MM-DD"
        end_date: 截止日期，格式 "YYYY-MM-DD"

    Returns:
        公告列表，按发布日期降序排列，每项包含：
        - announcement_id: 公告唯一 ID
        - title: 公告标题（含高亮关键词标签）
        - clean_title: 公告标题（纯文本）
        - publish_time: 发布日期（时间戳，毫秒）
        - publish_date: 发布日期（可读格式）
        - stock_code: 股票代码
        - stock_name: 股票名称
        - announcement_type: 公告类型
        - pdf_url: PDF 下载地址
        查询失败时返回空列表
    """
    if not code:
        logger.warning("[巨潮公告] 公告检索：股票代码为空")
        return []

    # 构建 stock 参数
    stock_param = _build_stock_param(code)

    # 构建 POST 表单参数
    # V3.2 更新：column 改为空字符串（巨潮接口参数格式变更）
    form_data = {
        "stock": stock_param,
        "tabName": "fulltext",
        "pageSize": page_size,
        "pageNum": page_num,
        "column": "",
        "category": announcement_type if announcement_type else "",
        "plate": "",
        "seDate": _build_date_range(start_date, end_date),
        "searchkey": keyword if keyword else "",
        "secid": "",
        "sortName": "",
        "sortType": "",
        "isHLtitle": "true",
    }

    try:
        async with httpx.AsyncClient(timeout=_REQUEST_TIMEOUT) as client:
            logger.debug(
                "[巨潮公告] 公告检索: code={}, keyword={}, page={}",
                code, keyword, page_num,
            )

            resp = await client.post(
                _CNINFO_QUERY_URL,
                data=form_data,
                headers=_get_headers(),
            )
            resp.raise_for_status()
            body = resp.json()

        # 校验响应结构
        if not body.get("announcements"):
            # 巨潮接口在无数据时返回 {"announcements": null, "hasMore": false, ...}
            logger.debug(
                "[巨潮公告] 无公告数据: code={}, keyword={}",
                code, keyword,
            )
            return []

        announcements = body["announcements"]
        if announcements is None:
            return []

        # 解析公告列表
        result = []
        for item in announcements:
            if not isinstance(item, dict):
                continue

            # 提取公告标题（去除 HTML 高亮标签）
            raw_title = item.get("announcementTitle", "")
            clean_title = re.sub(r"<[^>]+>", "", raw_title)

            # 构建 PDF 下载地址
            adjunct_url = item.get("adjunctUrl", "")
            pdf_url = ""
            if adjunct_url:
                # adjunctUrl 格式如 "20240115/xxx.pdf"
                pdf_url = f"http://static.cninfo.com.cn/{adjunct_url}"

            # 发布时间戳（毫秒）转换为日期字符串
            pub_timestamp = item.get("announcementTime", 0)
            pub_date = _timestamp_ms_to_date(pub_timestamp)

            result.append({
                "announcement_id": item.get("announcementId", ""),
                "title": raw_title,
                "clean_title": clean_title,
                "publish_time": pub_timestamp,
                "publish_date": pub_date,
                "stock_code": item.get("secCode", code),
                "stock_name": item.get("secName", ""),
                "announcement_type": item.get("announcementType", ""),
                "pdf_url": pdf_url,
            })

        logger.info(
            "[巨潮公告] 公告检索成功: code={}, keyword={}, 共{}条",
            code, keyword, len(result),
        )
        return result

    except httpx.TimeoutException:
        logger.error("[巨潮公告] 公告检索请求超时: code={}", code)
        return []
    except httpx.HTTPStatusError as exc:
        logger.error(
            "[巨潮公告] 公告检索 HTTP 错误: code={}, status={}",
            code, exc.response.status_code,
        )
        return []
    except Exception as exc:
        logger.error("[巨潮公告] 公告检索异常: code={}, error={}", code, exc)
        return []


def _build_date_range(start_date: str, end_date: str) -> str:
    """
    构建巨潮接口的日期范围参数

    Args:
        start_date: 起始日期，格式 "YYYY-MM-DD"
        end_date: 截止日期，格式 "YYYY-MM-DD"

    Returns:
        日期范围字符串，格式 "起始日期~截止日期"；
        两个日期都为空时返回空字符串
    """
    if not start_date and not end_date:
        return ""
    return f"{start_date}~{end_date}"


def _timestamp_ms_to_date(ts_ms: int) -> str:
    """
    将毫秒级时间戳转换为可读日期字符串

    Args:
        ts_ms: 毫秒级 Unix 时间戳

    Returns:
        格式化的日期字符串，如 "2024-01-15"
    """
    if not ts_ms or ts_ms <= 0:
        return ""
    try:
        import datetime

        # 转换为秒级时间戳
        ts_sec = ts_ms / 1000.0
        dt = datetime.datetime.fromtimestamp(
            ts_sec,
            tz=datetime.timezone(datetime.timedelta(hours=8)),
        )
        return dt.strftime("%Y-%m-%d")
    except (ValueError, OSError):
        return ""
