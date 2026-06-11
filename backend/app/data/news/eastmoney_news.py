"""
东财新闻数据接入模块

封装东方财富新闻接口，提供：
- 个股新闻：通过 search-api-web 接口获取指定股票的相关新闻
- 全球资讯：通过 np-weblist 接口获取财经资讯流

V3.2 更新：全球资讯接口统一使用 em_get() 限流防封

数据来源：
- 个股新闻：https://search-api-web.eastmoney.com/search/jsonp
- 全球资讯：https://np-weblist.eastmoney.com/
"""

import uuid
from typing import Any, Dict, List

import httpx
from loguru import logger

from app.data.signal.eastmoney_signal import em_get

# ---- 常量定义 ----
# 东财搜索接口基础地址（个股新闻）
_SEARCH_API_URL = "https://search-api-web.eastmoney.com/search/jsonp"
# 东财资讯流接口基础地址（全球资讯）
_WEBLIST_API_URL = "https://np-weblist.eastmoney.com/"
# 通用 User-Agent，模拟 macOS Chrome 浏览器
_USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/125.0.0.0 Safari/537.36"
)
# 请求超时时间（秒）
_REQUEST_TIMEOUT = 15.0


def _get_headers() -> Dict[str, str]:
    """
    构造东财新闻接口专用请求头

    Returns:
        包含 User-Agent、Referer、Accept 的请求头字典
    """
    return {
        "User-Agent": _USER_AGENT,
        "Referer": "https://www.eastmoney.com/",
        "Accept": "*/*",
    }


def _generate_trace_id() -> str:
    """
    生成请求追踪 ID（UUID4 格式）

    东财 np-weblist 接口要求 req_trace 参数为 UUID 格式，
    用于请求链路追踪和防重复提交。

    Returns:
        UUID4 格式的追踪 ID 字符串
    """
    return str(uuid.uuid4())


async def get_stock_news(
    code: str,
    page_size: int = 20,
) -> List[Dict[str, Any]]:
    """
    获取个股相关新闻列表

    通过东财 search-api-web 接口查询指定股票的相关新闻资讯，
    按发布时间降序排列。

    Args:
        code: 股票代码，如 "600519"
        page_size: 返回条数，默认 20

    Returns:
        个股新闻列表，每项包含：
        - title: 新闻标题
        - content: 新闻摘要/正文
        - publish_time: 发布时间
        - source: 来源（如 "东方财富网"）
        - url: 新闻链接地址
        - code: 股票代码
        查询失败时返回空列表
    """
    if not code:
        logger.warning("[东财新闻] 个股新闻查询：股票代码为空")
        return []

    # 构建搜索参数
    # cb 为 JSONP 回调函数名，实际返回 JSON 格式数据
    params = {
        "cb": "",
        "param": f'{{"uid":"","keyword":"{code}","type":["cmsArticleWebOld"],"client":"web","clientType":"web","clientVersion":"curr","param":{{"cmsArticleWebOld":{{"searchScope":"default","sort":"default","pageIndex":1,"pageSize":{page_size},"preTag":"<em>","postTag":"</em>"}}}}}}',
    }

    try:
        async with httpx.AsyncClient(timeout=_REQUEST_TIMEOUT) as client:
            logger.debug("[东财新闻] 请求个股新闻: code={}", code)

            resp = await client.get(
                _SEARCH_API_URL,
                params=params,
                headers=_get_headers(),
            )
            resp.raise_for_status()
            # 去除 JSONP 包裹，提取纯 JSON
            text = resp.text.strip()
            # 如果返回的是 JSONP 格式 (callback({...}))，提取内部 JSON
            if text.startswith("(") and text.endswith(")"):
                text = text[1:-1]
            elif "(" in text and text.endswith(")"):
                # 去除 callback 函数名
                text = text[text.index("(") + 1 : -1]

            body = httpx.Response(
                status_code=200,
                headers={"content-type": "application/json"},
                content=text.encode(),
            ).json()

        # 解析响应数据
        result_list = body.get("result", [])
        if not result_list:
            # 尝试备用数据结构
            result_list = body.get("data", {}).get("cmsArticleWebOld", [])

        # 如果 result_list 是 dict 格式，取其内容
        if isinstance(result_list, dict):
            result_list = result_list.get("cmsArticleWebOld", result_list.get("list", []))

        news_list = []
        for item in result_list:
            if not isinstance(item, dict):
                continue

            # 提取新闻标题（去除高亮标签）
            title = item.get("title", "")
            title = title.replace("<em>", "").replace("</em>", "")

            # 提取新闻正文（去除 HTML 标签）
            content = item.get("content", item.get("summary", ""))
            if content:
                content = content.replace("<em>", "").replace("</em>", "")
                content = content.replace("<p>", "").replace("</p>", "")

            news_list.append({
                "title": title,
                "content": content,
                "publish_time": item.get("date", item.get("showTime", "")),
                "source": item.get("mediaName", item.get("source", "")),
                "url": item.get("url", ""),
                "code": code,
            })

        logger.info(
            "[东财新闻] 个股新闻获取成功: code={}, 共{}条",
            code, len(news_list),
        )
        return news_list

    except httpx.TimeoutException:
        logger.error("[东财新闻] 个股新闻请求超时: code={}", code)
        return []
    except httpx.HTTPStatusError as exc:
        logger.error(
            "[东财新闻] 个股新闻 HTTP 错误: code={}, status={}",
            code, exc.response.status_code,
        )
        return []
    except Exception as exc:
        logger.error("[东财新闻] 个股新闻异常: code={}, error={}", code, exc)
        return []


async def get_global_news(
    page_size: int = 30,
) -> List[Dict[str, Any]]:
    """
    获取全球财经资讯流

    通过东财 np-weblist 接口获取最新财经资讯，包含宏观经济、
    行业动态、公司公告等综合资讯。每次请求需携带 req_trace
    参数（UUID 格式）用于防重复提交。

    Args:
        page_size: 返回条数，默认 30

    Returns:
        全球资讯列表，每项包含：
        - title: 资讯标题
        - summary: 资讯摘要
        - publish_time: 发布时间
        - source: 来源
        - url: 资讯链接地址
        - art_code: 资讯唯一编码
        - image_url: 缩略图地址（如有）
        查询失败时返回空列表
    """
    # 生成唯一的请求追踪 ID
    trace_id = _generate_trace_id()

    # 构建请求参数
    # req_trace: UUID 格式追踪 ID
    # fetch: 需要获取的字段列表
    # column: 资讯栏目（stock=股票, finance=财经）
    # pageSize: 每页条数
    params = {
        "req_trace": trace_id,
        "fields": "title,summary,showTime,mediaName,url,code,image",
        "column": "stock",
        "source": "web",
        "client": "web",
        "clientVersion": "curr",
        "pageSize": page_size,
        "pageIndex": 0,
    }

    try:
        logger.debug(
            "[东财新闻] 请求全球资讯: trace_id={}", trace_id,
        )

        resp = await em_get(_WEBLIST_API_URL, params=params)
        body = resp.json()

        # 解析响应数据
        data_list = body.get("data", body.get("list", []))
        if not data_list:
            # 尝试从嵌套结构中提取
            data_list = body.get("result", {}).get("data", [])

        if not data_list:
            logger.warning("[东财新闻] 全球资讯返回为空: trace_id={}", trace_id)
            return []

        news_list = []
        for item in data_list:
            if not isinstance(item, dict):
                continue

            news_list.append({
                "title": item.get("title", ""),
                "summary": item.get("summary", item.get("digest", "")),
                "publish_time": item.get("showTime", item.get("date", "")),
                "source": item.get("mediaName", item.get("source", "")),
                "url": item.get("url", ""),
                "art_code": item.get("code", item.get("art_code", "")),
                "image_url": item.get("image", item.get("img", "")),
            })

        logger.info(
            "[东财新闻] 全球资讯获取成功: trace_id={}, 共{}条",
            trace_id, len(news_list),
        )
        return news_list

    except httpx.TimeoutException:
        logger.error("[东财新闻] 全球资讯请求超时: trace_id={}", trace_id)
        return []
    except httpx.HTTPStatusError as exc:
        logger.error(
            "[东财新闻] 全球资讯 HTTP 错误: trace_id={}, status={}",
            trace_id, exc.response.status_code,
        )
        return []
    except Exception as exc:
        logger.error("[东财新闻] 全球资讯异常: trace_id={}, error={}", trace_id, exc)
        return []
