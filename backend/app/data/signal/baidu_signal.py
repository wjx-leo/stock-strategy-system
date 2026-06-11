"""
百度股市通信号层数据接入模块

封装百度股市通公开接口，提供个股概念板块三维归属（行业/概念/地域）等数据。
"""

from typing import Any, Dict, List, Optional

import httpx
from loguru import logger

# ---- 常量定义 ----
# 百度股市通 API 基础地址
_BAIDU_STOCK_BASE_URL = "https://gushitong.baidu.com/opendata"
# 通用 User-Agent
_USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/125.0.0.0 Safari/537.36"
)
# 请求超时时间（秒）
_REQUEST_TIMEOUT = 15.0


def _get_headers() -> Dict[str, str]:
    """
    构造通用请求头

    Returns:
        包含 User-Agent 和 Referer 的请求头字典
    """
    return {
        "User-Agent": _USER_AGENT,
        "Referer": "https://gushitong.baidu.com/",
        "Accept": "application/json, text/plain, */*",
    }


def _normalize_stock_code(code: str) -> str:
    """
    标准化股票代码为百度股市通所需的市场前缀格式

    百度股市通使用 "市场_代码" 格式：
    - 沪市: sh_600519
    - 深市: sz_000001
    - 创业板: sz_300750
    - 科创板: sh_688001

    Args:
        code: 原始股票代码，如 "600519" 或 "sh_600519"

    Returns:
        带市场前缀的股票代码，如 "sh_600519"
    """
    # 如果已经包含市场前缀，直接返回
    if code.startswith(("sh_", "sz_")):
        return code

    # 根据代码首位推断市场
    # 沪市主板: 6 开头, 科创板: 688 开头
    # 深市主板: 0 开头, 创业板: 3 开头
    if code.startswith(("6", "688")):
        return f"sh_{code}"
    else:
        return f"sz_{code}"


async def get_concept_blocks(code: str) -> Dict[str, Any]:
    """
    获取个股概念板块三维归属

    通过百度股市通接口查询指定股票所属的行业板块、概念板块、
    地域板块三个维度的归属信息。

    Args:
        code: 股票代码，如 "600519" 或 "sh_600519"

    Returns:
        概念板块归属字典，包含：
        - code: 股票代码（标准化后）
        - name: 股票名称
        - industry_blocks: 行业板块列表，每项包含 name/code
        - concept_blocks: 概念板块列表，每项包含 name/code
        - region_blocks: 地域板块列表，每项包含 name/code
        查询失败时返回空字典
    """
    # 标准化股票代码
    stock_code = _normalize_stock_code(code)

    # 百度股市通个股行情接口，包含板块归属信息
    url = f"{_BAIDU_STOCK_BASE_URL}/baiduapp/stock/info"
    params = {
        "code": stock_code,
        "market": "ab",
        "group": "concept_block",
    }

    try:
        async with httpx.AsyncClient(timeout=_REQUEST_TIMEOUT) as client:
            resp = await client.get(url, params=params, headers=_get_headers())
            resp.raise_for_status()
            body = resp.json()

        # 校验响应结构
        ResultCode = body.get("ResultCode", -1)
        if ResultCode != 0:
            logger.warning(
                "[百度股市通] 概念板块查询失败: code={}, msg={}",
                code, body.get("ResultMsg", "未知错误"),
            )
            return {}

        # 提取数据主体
        data = body.get("Result", {})
        if not data:
            logger.warning("[百度股市通] 概念板块数据为空: code={}", code)
            return {}

        # 提取股票名称
        stock_name = data.get("name", data.get("stock_name", ""))

        # 解析行业板块归属
        industry_blocks = []
        industry_data = data.get("industry_block", data.get("industry", []))
        if isinstance(industry_data, list):
            for item in industry_data:
                if isinstance(item, dict):
                    industry_blocks.append({
                        "name": item.get("name", ""),
                        "code": item.get("code", ""),
                    })
                elif isinstance(item, str):
                    industry_blocks.append({"name": item, "code": ""})

        # 解析概念板块归属
        concept_blocks = []
        concept_data = data.get("concept_block", data.get("concept", []))
        if isinstance(concept_data, list):
            for item in concept_data:
                if isinstance(item, dict):
                    concept_blocks.append({
                        "name": item.get("name", ""),
                        "code": item.get("code", ""),
                    })
                elif isinstance(item, str):
                    concept_blocks.append({"name": item, "code": ""})

        # 解析地域板块归属
        region_blocks = []
        region_data = data.get("region_block", data.get("region", data.get("area", [])))
        if isinstance(region_data, list):
            for item in region_data:
                if isinstance(item, dict):
                    region_blocks.append({
                        "name": item.get("name", ""),
                        "code": item.get("code", ""),
                    })
                elif isinstance(item, str):
                    region_blocks.append({"name": item, "code": ""})

        # 尝试备用接口：如果上述字段为空，从其他嵌套结构中提取
        if not industry_blocks and not concept_blocks and not region_blocks:
            # 百度股市通可能将板块信息放在 block_list 中
            block_list = data.get("block_list", data.get("blocks", []))
            for block in block_list:
                if not isinstance(block, dict):
                    continue
                block_type = block.get("type", block.get("block_type", ""))
                block_info = {
                    "name": block.get("name", ""),
                    "code": block.get("code", ""),
                }
                # 根据板块类型分类
                if block_type in ("industry", "行业"):
                    industry_blocks.append(block_info)
                elif block_type in ("concept", "概念"):
                    concept_blocks.append(block_info)
                elif block_type in ("region", "地域", "area"):
                    region_blocks.append(block_info)
                else:
                    # 无法明确分类的归入概念板块
                    concept_blocks.append(block_info)

        return {
            "code": stock_code,
            "name": stock_name,
            "industry_blocks": industry_blocks,
            "concept_blocks": concept_blocks,
            "region_blocks": region_blocks,
        }

    except httpx.TimeoutException:
        logger.error("[百度股市通] 概念板块请求超时: code={}", code)
        return {}
    except Exception as exc:
        logger.error("[百度股市通] 概念板块异常: code={}, error={}", code, exc)
        return {}
