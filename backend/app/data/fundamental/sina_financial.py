"""
新浪财报三表数据接入模块

封装新浪财经接口，直连 quotes.sina.cn，提供上市公司
三大财务报表数据：
- 资产负债表（Balance Sheet）
- 利润表（Income Statement）
- 现金流量表（Cash Flow Statement）

数据来源：
- https://quotes.sina.cn/cn/go.php/
"""

from typing import Any, Dict, List

import httpx
from loguru import logger

# ---- 常量定义 ----
# 新浪财经财报接口基础地址
_SINA_FINANCE_BASE_URL = "https://quotes.sina.cn/cn/go.php"
# 资产负债表接口路径
_BALANCE_SHEET_PATH = "/FD_FinanceSummary/field/1999999/stockid/{code}.phtml"
# 利润表接口路径
_INCOME_STATEMENT_PATH = "/FD_FinanceSummary/field/1999998/stockid/{code}.phtml"
# 现金流量表接口路径
_CASH_FLOW_PATH = "/FD_FinanceSummary/field/1999997/stockid/{code}.phtml"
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
    构造新浪财经接口专用请求头

    Returns:
        包含 User-Agent、Referer、Accept 的请求头字典
    """
    return {
        "User-Agent": _USER_AGENT,
        "Referer": "https://finance.sina.com.cn/",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
    }


def _parse_html_table(html: str) -> List[Dict[str, Any]]:
    """
    解析新浪财经财报 HTML 页面中的表格数据

    新浪财经财报页面以 HTML 表格形式呈现财务数据，
    本函数使用简单的字符串解析方式提取表格行列数据，
    避免引入 BeautifulSoup 等额外依赖。

    Args:
        html: 原始 HTML 文本

    Returns:
        解析后的财务数据列表，每项为一个字典，
        键为表头字段名，值为对应数值
    """
    if not html:
        return []

    try:
        # 查找主数据表格（通常在 <table> 标签内）
        table_start = html.find("<table")
        table_end = html.find("</table>")

        if table_start == -1 or table_end == -1:
            logger.warning("[新浪财报] 未找到数据表格")
            return []

        table_html = html[table_start:table_end + 8]

        # 提取所有行
        rows = []
        current_pos = 0
        while True:
            tr_start = table_html.find("<tr", current_pos)
            if tr_start == -1:
                break
            tr_end = table_html.find("</tr>", tr_start)
            if tr_end == -1:
                break
            row_html = table_html[tr_start:tr_end + 5]
            rows.append(row_html)
            current_pos = tr_end + 5

        if len(rows) < 2:
            logger.warning("[新浪财报] 表格行数不足（需要至少表头+1行数据）")
            return []

        # 提取表头（第一行）
        header_row = rows[0]
        headers = _extract_cells(header_row)

        if not headers:
            logger.warning("[新浪财报] 表头为空")
            return []

        # 提取数据行（从第二行开始）
        result = []
        for row_html in rows[1:]:
            cells = _extract_cells(row_html)
            if not cells:
                continue

            # 将单元格数据与表头对齐
            row_dict: Dict[str, Any] = {}
            for idx, header in enumerate(headers):
                if idx < len(cells):
                    row_dict[header] = cells[idx]
                else:
                    row_dict[header] = ""

            # 只保留有实际数据的行
            if any(v and v.strip() for v in row_dict.values()):
                result.append(row_dict)

        return result

    except Exception as e:
        logger.error("[新浪财报] HTML 解析异常: {}", e)
        return []


def _extract_cells(row_html: str) -> List[str]:
    """
    从 HTML 行中提取单元格内容

    Args:
        row_html: 包含 <td> 或 <th> 标签的 HTML 行

    Returns:
        单元格内容列表
    """
    cells = []
    current_pos = 0

    while True:
        # 查找 <td> 或 <th> 标签
        td_start = row_html.find("<td", current_pos)
        th_start = row_html.find("<th", current_pos)

        # 选择最近的标签
        if td_start == -1 and th_start == -1:
            break
        elif td_start == -1:
            cell_start = th_start
        elif th_start == -1:
            cell_start = td_start
        else:
            cell_start = min(td_start, th_start)

        # 查找 > 符号（标签结束）
        tag_end = row_html.find(">", cell_start)
        if tag_end == -1:
            break

        # 查找闭合标签
        close_td = row_html.find("</td>", tag_end)
        close_th = row_html.find("</th>", tag_end)

        if close_td == -1 and close_th == -1:
            cell_end = len(row_html)
        elif close_td == -1:
            cell_end = close_th
        elif close_th == -1:
            cell_end = close_td
        else:
            cell_end = min(close_td, close_th)

        # 提取单元格内容并清理 HTML 标签
        cell_content = row_html[tag_end + 1:cell_end]
        cell_content = _strip_html_tags(cell_content).strip()

        cells.append(cell_content)
        current_pos = cell_end + 5

    return cells


def _strip_html_tags(html: str) -> str:
    """
    去除 HTML 标签，保留纯文本

    Args:
        html: 包含 HTML 标签的文本

    Returns:
        去除标签后的纯文本
    """
    import re
    # 替换 <br> 为换行
    text = html.replace("<br/>", "\n").replace("<br>", "\n")
    # 去除所有 HTML 标签
    text = re.sub(r"<[^>]+>", "", text)
    # 去除多余空白
    text = text.replace("&nbsp;", " ").replace("&amp;", "&")
    text = text.replace("&lt;", "<").replace("&gt;", ">")
    text = text.replace("&quot;", '"')
    return text


async def _fetch_financial_data(
    code: str,
    path_template: str,
    table_name: str,
) -> List[Dict[str, Any]]:
    """
    从新浪财经获取财务报表数据（内部辅助函数）

    Args:
        code: 股票代码，如 "600519"
        path_template: 接口路径模板（包含 {code} 占位符）
        table_name: 报表名称（用于日志）

    Returns:
        解析后的财务数据列表
    """
    if not code:
        logger.warning("[新浪财报] {}查询：股票代码为空", table_name)
        return []

    url = f"{_SINA_FINANCE_BASE_URL}{path_template.format(code=code)}"

    try:
        async with httpx.AsyncClient(timeout=_REQUEST_TIMEOUT) as client:
            logger.debug("[新浪财报] 请求{}: code={}", table_name, code)

            resp = await client.get(url, headers=_get_headers())
            resp.raise_for_status()

            # 新浪财经页面可能是 GBK 编码
            content = resp.content
            # 尝试多种编码解码
            html_text = None
            for encoding in ("utf-8", "gbk", "gb2312", "gb18030"):
                try:
                    html_text = content.decode(encoding)
                    break
                except (UnicodeDecodeError, LookupError):
                    continue

            if html_text is None:
                logger.error("[新浪财报] {}解码失败: code={}", table_name, code)
                return []

        # 解析 HTML 表格
        records = _parse_html_table(html_text)

        logger.info(
            "[新浪财报] {}获取成功: code={}, 共{}条",
            table_name, code, len(records),
        )
        return records

    except httpx.TimeoutException:
        logger.error("[新浪财报] {}请求超时: code={}", table_name, code)
        return []
    except httpx.HTTPStatusError as exc:
        logger.error(
            "[新浪财报] {}HTTP错误: code={}, status={}",
            table_name, code, exc.response.status_code,
        )
        return []
    except Exception as exc:
        logger.error("[新浪财报] {}异常: code={}, error={}", table_name, code, exc)
        return []


async def get_balance_sheet(code: str) -> List[Dict[str, Any]]:
    """
    获取上市公司资产负债表

    通过新浪财经接口获取指定股票的资产负债表数据，
    包含资产、负债、所有者权益等主要科目。

    Args:
        code: 股票代码，如 "600519"

    Returns:
        资产负债表数据列表，每项为一个报告期的数据字典，
        包含资产、负债、所有者权益等科目（字段名取决于
        新浪原始数据，通常包含中文列名）
        获取失败时返回空列表
    """
    return await _fetch_financial_data(
        code=code,
        path_template=_BALANCE_SHEET_PATH,
        table_name="资产负债表",
    )


async def get_income_statement(code: str) -> List[Dict[str, Any]]:
    """
    获取上市公司利润表

    通过新浪财经接口获取指定股票的利润表数据，
    包含营业收入、营业成本、营业利润、净利润等主要科目。

    Args:
        code: 股票代码，如 "600519"

    Returns:
        利润表数据列表，每项为一个报告期的数据字典，
        包含营业收入、成本、利润等科目
        获取失败时返回空列表
    """
    return await _fetch_financial_data(
        code=code,
        path_template=_INCOME_STATEMENT_PATH,
        table_name="利润表",
    )


async def get_cash_flow(code: str) -> List[Dict[str, Any]]:
    """
    获取上市公司现金流量表

    通过新浪财经接口获取指定股票的现金流量表数据，
    包含经营活动、投资活动、筹资活动产生的现金流量。

    Args:
        code: 股票代码，如 "600519"

    Returns:
        现金流量表数据列表，每项为一个报告期的数据字典，
        包含经营、投资、筹资活动现金流等科目
        获取失败时返回空列表
    """
    return await _fetch_financial_data(
        code=code,
        path_template=_CASH_FLOW_PATH,
        table_name="现金流量表",
    )
