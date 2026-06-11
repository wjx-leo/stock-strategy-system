"""
自选股管理 API

提供自选股的增删改查功能：
- 获取自选股列表（支持分组，含实时行情）
- 添加自选股
- 删除自选股
- 更新自选股信息（备注、分组、排序）
- 检查股票是否在自选中
"""

from typing import Optional
from pydantic import BaseModel, Field
from fastapi import APIRouter, HTTPException, Query, Depends
from loguru import logger
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_session
from app.models.database import Watchlist
from app.data.market.tencent_client import TencentClient

# 创建路由器
router = APIRouter()


# ============================================================
# 请求/响应模型
# ============================================================

class WatchlistAddRequest(BaseModel):
    """添加自选股请求"""
    code: str = Field(..., min_length=6, max_length=10, description="股票代码")
    name: str = Field(..., min_length=1, max_length=50, description="股票名称")
    group_name: str = Field(default="默认分组", max_length=50, description="分组名称")
    remark: Optional[str] = Field(default=None, max_length=200, description="备注")


class WatchlistUpdateRequest(BaseModel):
    """更新自选股请求"""
    group_name: Optional[str] = Field(default=None, max_length=50, description="分组名称")
    remark: Optional[str] = Field(default=None, max_length=200, description="备注")
    sort_order: Optional[int] = Field(default=None, description="排序序号")


# ============================================================
# API 端点
# ============================================================

@router.get("/list", summary="获取自选股列表")
async def get_watchlist(
    group_name: Optional[str] = Query(None, description="按分组筛选"),
    session: AsyncSession = Depends(get_session),
):
    """
    获取自选股列表（含实时行情数据）

    Args:
        group_name: 可选，按分组名称筛选
        session: 数据库会话（依赖注入）

    Returns:
        自选股列表，按 sort_order 排序，包含实时行情
    """
    try:
        # 构建查询
        query = select(Watchlist)
        if group_name:
            query = query.where(Watchlist.group_name == group_name)
        query = query.order_by(Watchlist.sort_order, Watchlist.created_at.desc())

        result = await session.execute(query)
        items = result.scalars().all()

        # 获取实时行情数据
        codes = [item.code for item in items]
        quotes_map = {}
        if codes:
            try:
                tencent = TencentClient()
                quotes = tencent.tencent_quote(codes)
                if quotes:
                    for q in quotes:
                        quotes_map[q.get("code", "")] = q
            except Exception as e:
                logger.warning(f"获取实时行情失败: {e}")

        # 转换为响应格式（含实时行情）
        data = []
        for item in items:
            quote = quotes_map.get(item.code, {})
            data.append({
                "id": item.id,
                "code": item.code,
                "name": item.name,
                "group_name": item.group_name,
                "remark": item.remark,
                "sort_order": item.sort_order,
                "created_at": item.created_at.strftime("%Y-%m-%d %H:%M:%S") if item.created_at else "",
                "updated_at": item.updated_at.strftime("%Y-%m-%d %H:%M:%S") if item.updated_at else "",
                # 实时行情数据
                "price": quote.get("price", 0),
                "change": quote.get("change_amt", 0),
                "change_pct": quote.get("change_pct", 0),
                "volume": quote.get("amount_wan", 0),  # 使用成交额（万元）
                "amount": quote.get("amount_wan", 0),
                "high": quote.get("high", 0),
                "low": quote.get("low", 0),
                "open": quote.get("open", 0),
            })

        return {
            "code": 200,
            "message": "获取成功",
            "data": data,
        }
    except Exception as e:
        logger.error(f"获取自选股列表异常: {e}")
        raise HTTPException(status_code=500, detail=f"获取自选股列表失败: {str(e)}")


@router.get("/groups", summary="获取所有分组名称")
async def get_watchlist_groups(
    session: AsyncSession = Depends(get_session),
):
    """
    获取所有自选股分组名称

    Args:
        session: 数据库会话（依赖注入）

    Returns:
        分组名称列表
    """
    try:
        query = select(Watchlist.group_name).distinct()
        result = await session.execute(query)
        groups = [row[0] for row in result.all()]

        # 确保"默认分组"始终存在
        if "默认分组" not in groups:
            groups.insert(0, "默认分组")

        return {
            "code": 200,
            "message": "获取成功",
            "data": groups,
        }
    except Exception as e:
        logger.error(f"获取自选股分组异常: {e}")
        raise HTTPException(status_code=500, detail=f"获取自选股分组失败: {str(e)}")


@router.get("/check/{code}", summary="检查股票是否在自选中")
async def check_watchlist(
    code: str,
    session: AsyncSession = Depends(get_session),
):
    """
    检查指定股票是否已添加到自选

    Args:
        code: 股票代码
        session: 数据库会话（依赖注入）

    Returns:
        is_watchlisted: 是否在自选中
        item: 如果在自选中，返回自选股信息
    """
    try:
        query = select(Watchlist).where(Watchlist.code == code)
        result = await session.execute(query)
        item = result.scalar_one_or_none()

        if item:
            return {
                "code": 200,
                "message": "查询成功",
                "data": {
                    "is_watchlisted": True,
                    "item": {
                        "id": item.id,
                        "code": item.code,
                        "name": item.name,
                        "group_name": item.group_name,
                        "remark": item.remark,
                    },
                },
            }
        else:
            return {
                "code": 200,
                "message": "查询成功",
                "data": {
                    "is_watchlisted": False,
                    "item": None,
                },
            }
    except Exception as e:
        logger.error(f"检查自选股异常: {e}")
        raise HTTPException(status_code=500, detail=f"检查自选股失败: {str(e)}")


@router.post("/add", summary="添加自选股")
async def add_watchlist(
    request: WatchlistAddRequest,
    session: AsyncSession = Depends(get_session),
):
    """
    添加股票到自选

    Args:
        request: 包含股票代码、名称、分组、备注
        session: 数据库会话（依赖注入）

    Returns:
        添加结果
    """
    try:
        # 检查是否已存在
        query = select(Watchlist).where(Watchlist.code == request.code)
        result = await session.execute(query)
        existing = result.scalar_one_or_none()

        if existing:
            raise HTTPException(status_code=400, detail=f"股票 {request.code} 已在自选中")

        # 获取当前最大排序号
        max_query = select(Watchlist.sort_order).order_by(Watchlist.sort_order.desc()).limit(1)
        max_result = await session.execute(max_query)
        max_order = max_result.scalar_one_or_none() or 0

        # 创建新记录
        new_item = Watchlist(
            code=request.code,
            name=request.name,
            group_name=request.group_name or "默认分组",
            remark=request.remark,
            sort_order=max_order + 1,
        )
        session.add(new_item)
        await session.flush()
        await session.refresh(new_item)

        logger.info(f"添加自选股成功: {request.code} {request.name}")

        return {
            "code": 200,
            "message": "添加成功",
            "data": {
                "id": new_item.id,
                "code": new_item.code,
                "name": new_item.name,
                "group_name": new_item.group_name,
            },
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"添加自选股异常: {e}")
        raise HTTPException(status_code=500, detail=f"添加自选股失败: {str(e)}")


@router.delete("/remove/{code}", summary="删除自选股")
async def remove_watchlist(
    code: str,
    session: AsyncSession = Depends(get_session),
):
    """
    从自选中删除股票

    Args:
        code: 股票代码
        session: 数据库会话（依赖注入）

    Returns:
        删除结果
    """
    try:
        # 查找并删除
        query = select(Watchlist).where(Watchlist.code == code)
        result = await session.execute(query)
        item = result.scalar_one_or_none()

        if not item:
            raise HTTPException(status_code=404, detail=f"股票 {code} 不在自选中")

        await session.delete(item)
        await session.flush()

        logger.info(f"删除自选股成功: {code}")

        return {
            "code": 200,
            "message": "删除成功",
            "data": None,
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"删除自选股异常: {e}")
        raise HTTPException(status_code=500, detail=f"删除自选股失败: {str(e)}")


@router.put("/update/{code}", summary="更新自选股信息")
async def update_watchlist(
    code: str,
    request: WatchlistUpdateRequest,
    session: AsyncSession = Depends(get_session),
):
    """
    更新自选股信息（分组、备注、排序）

    Args:
        code: 股票代码
        request: 更新内容
        session: 数据库会话（依赖注入）

    Returns:
        更新结果
    """
    try:
        # 查找记录
        query = select(Watchlist).where(Watchlist.code == code)
        result = await session.execute(query)
        item = result.scalar_one_or_none()

        if not item:
            raise HTTPException(status_code=404, detail=f"股票 {code} 不在自选中")

        # 更新字段
        if request.group_name is not None:
            item.group_name = request.group_name
        if request.remark is not None:
            item.remark = request.remark
        if request.sort_order is not None:
            item.sort_order = request.sort_order

        await session.flush()

        logger.info(f"更新自选股成功: {code}")

        return {
            "code": 200,
            "message": "更新成功",
            "data": {
                "code": item.code,
                "name": item.name,
                "group_name": item.group_name,
                "remark": item.remark,
                "sort_order": item.sort_order,
            },
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"更新自选股异常: {e}")
        raise HTTPException(status_code=500, detail=f"更新自选股失败: {str(e)}")
