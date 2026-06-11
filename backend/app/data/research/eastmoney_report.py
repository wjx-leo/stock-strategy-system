"""
东财研报 API 数据接入模块

封装东方财富研报中心公开接口，提供：
- 个股研报列表查询（支持分页）
- 研报 PDF 文件下载

接口地址：https://reportapi.eastmoney.com/report/list
PDF模板：https://pdf.dfcfw.com/pdf/H3_{info_code}_1.pdf
"""

import os
from typing import Any, Dict, List, Optional

import httpx
from loguru import logger

# ---- 常量定义 ----
# 东财研报列表接口基础地址
_REPORT_LIST_URL = "https://reportapi.eastmoney.com/report/list"
# 东财研报 PDF 下载基础地址（模板中 {info_code} 需替换为实际研报编码）
_PDF_BASE_URL = "https://pdf.dfcfw.com/pdf/H3_{info_code}_1.pdf"
# 通用 User-Agent，模拟 macOS Chrome 浏览器
_USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/125.0.0.0 Safari/537.36"
)
# 请求超时时间（秒）
_REQUEST_TIMEOUT = 20.0
# PDF 下载超时时间（秒），PDF 文件较大，适当延长
_PDF_DOWNLOAD_TIMEOUT = 60.0


def _get_headers() -> Dict[str, str]:
    """
    构造东财研报接口专用请求头

    Returns:
        包含 User-Agent、Referer、Accept 的请求头字典
    """
    return {
        "User-Agent": _USER_AGENT,
        "Referer": "https://data.eastmoney.com/",
        "Accept": "application/json, text/plain, */*",
    }


def _get_pdf_headers() -> Dict[str, str]:
    """
    构造 PDF 下载专用请求头

    Returns:
        包含 User-Agent、Referer 的请求头字典
    """
    return {
        "User-Agent": _USER_AGENT,
        "Referer": "https://data.eastmoney.com/",
        "Accept": "application/pdf,*/*",
    }


async def eastmoney_reports(
    code: str,
    max_pages: int = 5,
) -> List[Dict[str, Any]]:
    """
    获取指定个股的研报列表

    通过东财研报中心 API 查询指定股票的券商研报，支持多页翻页获取。

    Args:
        code: 股票代码，如 "600519"
        max_pages: 最大翻页数，默认 5 页（每页约 20 条）

    Returns:
        研报列表，每项包含：
        - info_code: 研报唯一编码（用于拼接 PDF 下载地址）
        - title: 研报标题
        - stock_code: 股票代码
        - stock_name: 股票名称
        - org_name: 发布机构（券商名称）
        - author: 作者（研究员姓名）
        - publish_date: 发布日期
        - rating: 评级（如 "买入"、"增持"）
        - target_price: 目标价（如有）
        - summary: 摘要内容
        - industry: 所属行业
        查询失败时返回空列表
    """
    if not code:
        logger.warning("[东财研报] 股票代码为空")
        return []

    all_reports: List[Dict[str, Any]] = []

    try:
        async with httpx.AsyncClient(timeout=_REQUEST_TIMEOUT) as client:
            # 逐页请求研报数据
            for page_num in range(1, max_pages + 1):
                # 构建请求参数
                # industryCode 为空表示不限行业，pageSize=20 为默认分页大小
                params = {
                    "industryCode": "*",
                    "pageSize": 20,
                    "industry": "*",
                    "rating": "*",
                    "ratingChange": "*",
                    "beginTime": "",
                    "endTime": "",
                    "pageNo": page_num,
                    "fields": "",
                    "qType": 0,
                    "orgCode": "",
                    "code": code,
                    "rcode": "",
                    "p": page_num,
                    "pageNum": page_num,
                }

                logger.debug(
                    "[东财研报] 请求研报列表: code={}, page={}/{}",
                    code, page_num, max_pages,
                )

                resp = await client.get(
                    _REPORT_LIST_URL,
                    params=params,
                    headers=_get_headers(),
                )
                resp.raise_for_status()
                body = resp.json()

                # 校验响应状态
                if body.get("status_code") != 0 and body.get("code") != 0:
                    # 东财 API 返回非零状态码表示查询失败
                    if "data" not in body:
                        logger.warning(
                            "[东财研报] 接口返回异常: {}",
                            body.get("message", body.get("msg", "未知错误")),
                        )
                        break

                # 提取数据列表（兼容多种返回结构）
                data_obj = body.get("data", body.get("result", {}))
                if isinstance(data_obj, dict):
                    report_list = data_obj.get("data", data_obj.get("list", []))
                elif isinstance(data_obj, list):
                    report_list = data_obj
                else:
                    report_list = []

                # 如果当前页无数据，说明已到达末页，终止翻页
                if not report_list:
                    logger.debug("[东财研报] 第 {} 页无数据，停止翻页", page_num)
                    break

                # 解析每条研报记录
                for item in report_list:
                    if not isinstance(item, dict):
                        continue

                    report = {
                        "info_code": str(item.get("infoCode", item.get("info_code", ""))),
                        "title": item.get("title", ""),
                        "stock_code": item.get("stockCode", item.get("code", code)),
                        "stock_name": item.get("stockName", item.get("name", "")),
                        "org_name": item.get("orgSName", item.get("org_name", item.get("orgName", ""))),
                        "author": item.get("researcher", item.get("author", "")),
                        "publish_date": item.get("publishDate", item.get("date", "")),
                        "rating": item.get("emRatingName", item.get("rating", "")),
                        "target_price": item.get("predictThisYearPe", item.get("target_price", "")),
                        "summary": item.get("content", item.get("summary", "")),
                        "industry": item.get("industryName", item.get("industry", "")),
                    }
                    all_reports.append(report)

                logger.debug(
                    "[东财研报] 第 {} 页获取 {} 条研报",
                    page_num, len(report_list),
                )

        logger.info(
            "[东财研报] 共获取 {} 条研报: code={}",
            len(all_reports), code,
        )
        return all_reports

    except httpx.TimeoutException:
        logger.error("[东财研报] 研报列表请求超时: code={}", code)
        return all_reports
    except httpx.HTTPStatusError as exc:
        logger.error(
            "[东财研报] 研报列表 HTTP 错误: code={}, status={}",
            code, exc.response.status_code,
        )
        return all_reports
    except Exception as exc:
        logger.error("[东财研报] 研报列表异常: code={}, error={}", code, exc)
        return all_reports


async def download_pdf(
    record: Dict[str, Any],
    target_dir: str = "./reports",
) -> Optional[str]:
    """
    下载研报 PDF 文件

    根据研报记录中的 info_code 拼接 PDF 下载地址，将 PDF 文件
    保存到本地指定目录。

    Args:
        record: 研报记录字典，必须包含 "info_code" 字段
        target_dir: PDF 保存目录，默认 "./reports"

    Returns:
        下载成功时返回 PDF 文件的本地绝对路径，失败时返回 None
    """
    info_code = record.get("info_code", "")
    if not info_code:
        logger.error("[东财研报] 研报记录缺少 info_code 字段，无法下载")
        return None

    # 拼接 PDF 下载地址
    pdf_url = _PDF_BASE_URL.format(info_code=info_code)

    # 确保目标目录存在
    os.makedirs(target_dir, exist_ok=True)

    # 构建本地文件路径：使用 info_code 作为文件名，避免中文路径问题
    stock_code = record.get("stock_code", "unknown")
    title = record.get("title", "untitled")
    # 清理标题中的非法文件名字符
    safe_title = "".join(
        c for c in title if c.isalnum() or c in ("-", "_", " ", ".")
    ).strip()
    if not safe_title:
        safe_title = info_code
    filename = f"{stock_code}_{safe_title}_{info_code}.pdf"
    file_path = os.path.join(target_dir, filename)

    try:
        async with httpx.AsyncClient(timeout=_PDF_DOWNLOAD_TIMEOUT) as client:
            logger.info(
                "[东财研报] 开始下载PDF: info_code={}, url={}",
                info_code, pdf_url,
            )

            resp = await client.get(pdf_url, headers=_get_pdf_headers())
            resp.raise_for_status()

            # 校验响应内容类型是否为 PDF
            content_type = resp.headers.get("content-type", "")
            if "pdf" not in content_type.lower() and "octet-stream" not in content_type.lower():
                logger.warning(
                    "[东财研报] 响应内容类型非PDF: content_type={}, info_code={}",
                    content_type, info_code,
                )

            # 校验响应内容长度（PDF 文件通常至少有几 KB）
            content_length = len(resp.content)
            if content_length < 1024:
                logger.warning(
                    "[东财研报] PDF 文件过小（{}字节），可能无效: info_code={}",
                    content_length, info_code,
                )

            # 写入本地文件
            with open(file_path, "wb") as f:
                f.write(resp.content)

            logger.info(
                "[东财研报] PDF 下载完成: {} ({}字节)",
                file_path, content_length,
            )
            return os.path.abspath(file_path)

    except httpx.TimeoutException:
        logger.error("[东财研报] PDF 下载超时: info_code={}", info_code)
        return None
    except httpx.HTTPStatusError as exc:
        logger.error(
            "[东财研报] PDF 下载 HTTP 错误: info_code={}, status={}",
            info_code, exc.response.status_code,
        )
        return None
    except IOError as exc:
        logger.error(
            "[东财研报] PDF 写入文件失败: path={}, error={}",
            file_path, exc,
        )
        return None
    except Exception as exc:
        logger.error(
            "[东财研报] PDF 下载异常: info_code={}, error={}",
            info_code, exc,
        )
        return None
