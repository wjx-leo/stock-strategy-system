"""
策略管理 API 路由模块

提供策略相关接口:
- 策略的增删改查 (CRUD)
- 策略版本历史查询
- 策略参数优化
"""

from typing import Optional, Dict, Any, List

from fastapi import APIRouter, HTTPException, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from loguru import logger

from app.core.database import get_session
from app.models.database import (
    Strategy,
    StrategyVersion,
    StrategyStatus,
)

# 创建路由器实例
router = APIRouter()


# ============================================================
# 请求/响应模型
# ============================================================

class StrategyCreateRequest(BaseModel):
    """策略创建请求模型"""
    name: str = Field(..., min_length=1, max_length=100, description="策略名称")
    description: Optional[str] = Field(None, description="策略描述")
    strategy_type: str = Field(..., description="策略类型: trend/mean_reversion/momentum/arbitrage")
    strategy_category: Optional[str] = Field("trading", description="策略分类: trading/selection")
    is_etf: Optional[bool] = Field(False, description="是否ETF策略（仅选股策略有效）")
    parameters: Optional[Dict[str, Any]] = Field(None, description="策略参数配置")
    code: Optional[str] = Field(None, description="策略代码(Python脚本)")
    change_note: Optional[str] = Field(None, description="创建说明")


class StrategyUpdateRequest(BaseModel):
    """策略更新请求模型"""
    name: Optional[str] = Field(None, max_length=100, description="策略名称")
    description: Optional[str] = Field(None, description="策略描述")
    strategy_type: Optional[str] = Field(None, description="策略类型")
    is_etf: Optional[bool] = Field(None, description="是否ETF策略")
    parameters: Optional[Dict[str, Any]] = Field(None, description="策略参数配置")
    code: Optional[str] = Field(None, description="策略代码")
    status: Optional[str] = Field(None, description="策略状态")
    change_note: Optional[str] = Field(None, description="变更说明")


class StrategyOptimizeRequest(BaseModel):
    """策略参数优化请求模型"""
    parameter_name: str = Field(..., description="待优化参数名")
    min_value: float = Field(..., description="参数最小值")
    max_value: float = Field(..., description="参数最大值")
    step: float = Field(..., gt=0, description="参数步长")
    target_metric: str = Field("sharpe_ratio", description="优化目标指标: sharpe_ratio/total_return/max_drawdown")
    start_date: str = Field(..., description="回测开始日期 YYYY-MM-DD")
    end_date: str = Field(..., description="回测结束日期 YYYY-MM-DD")
    symbols: List[str] = Field(..., description="回测标的池")
    initial_capital: float = Field(1000000.0, description="初始资金")


# ============================================================
# 辅助函数
# ============================================================

def _strategy_to_dict(strategy: Strategy) -> Dict[str, Any]:
    """将策略 ORM 对象转换为字典（完整版，含 code 和 parameters）"""
    return {
        "id": strategy.id,
        "name": strategy.name,
        "description": strategy.description,
        "strategy_type": strategy.strategy_type,
        "strategy_category": strategy.strategy_category,
        "is_etf": strategy.is_etf,
        "parameters": strategy.parameters,
        "code": strategy.code,
        "status": strategy.status.value if strategy.status else "draft",
        "is_builtin": strategy.is_builtin,
        "current_version": strategy.current_version,
        "created_at": str(strategy.created_at) if strategy.created_at else None,
        "updated_at": str(strategy.updated_at) if strategy.updated_at else None,
    }


def _strategy_to_list_dict(strategy: Strategy) -> Dict[str, Any]:
    """将策略 ORM 对象转换为轻量字典（列表用，不含 code 和 parameters，减少响应体积）"""
    return {
        "id": strategy.id,
        "name": strategy.name,
        "description": strategy.description,
        "strategy_type": strategy.strategy_type,
        "strategy_category": strategy.strategy_category,
        "is_etf": strategy.is_etf,
        "status": strategy.status.value if strategy.status else "draft",
        "is_builtin": strategy.is_builtin,
        "current_version": strategy.current_version,
        "created_at": str(strategy.created_at) if strategy.created_at else None,
        "updated_at": str(strategy.updated_at) if strategy.updated_at else None,
    }


def _version_to_dict(version: StrategyVersion) -> Dict[str, Any]:
    """将策略版本 ORM 对象转换为字典"""
    return {
        "id": version.id,
        "strategy_id": version.strategy_id,
        "version": version.version,
        "code": version.code,
        "parameters": version.parameters,
        "change_note": version.change_note,
        "created_at": str(version.created_at) if version.created_at else None,
    }


def _increment_version(version_str: str) -> str:
    """
    自增版本号

    将 "1.0.0" 格式的版本号最后一位 +1
    """
    parts = version_str.split(".")
    if len(parts) == 3:
        try:
            parts[2] = str(int(parts[2]) + 1)
        except ValueError:
            parts[2] = "1"
    else:
        parts = ["1", "0", "1"]
    return ".".join(parts)


# ============================================================
# API 路由定义
# ============================================================

@router.get("", summary="获取策略列表")
async def list_strategies(
    status: Optional[str] = Query(None, description="按状态筛选"),
    strategy_category: Optional[str] = Query(None, description="按分类筛选: trading/selection"),
    session: AsyncSession = Depends(get_session),
):
    """
    获取所有策略列表

    支持按状态筛选（draft/active/paused/archived）和分类筛选（trading/selection）。
    """
    try:
        # 构建查询语句
        stmt = select(Strategy).order_by(Strategy.updated_at.desc())

        # 按状态筛选
        if status:
            try:
                status_enum = StrategyStatus(status)
                stmt = stmt.where(Strategy.status == status_enum)
            except ValueError:
                raise HTTPException(
                    status_code=400,
                    detail=f"无效的状态值: {status}，有效值: draft/active/paused/archived"
                )

        # 按分类筛选
        if strategy_category:
            stmt = stmt.where(Strategy.strategy_category == strategy_category)

        result = await session.execute(stmt)
        strategies = result.scalars().all()

        # 转换为轻量字典列表（不含 code/parameters，减少传输体积）
        items = [_strategy_to_list_dict(s) for s in strategies]

        return {
            "code": 200,
            "message": "获取成功",
            "data": items,
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"获取策略列表异常: {e}")
        raise HTTPException(status_code=500, detail=f"获取策略列表失败: {str(e)}")


@router.get("/{strategy_id}", summary="获取策略详情")
async def get_strategy(
    strategy_id: int,
    session: AsyncSession = Depends(get_session),
):
    """
    获取指定策略的详细信息

    Args:
        strategy_id: 策略ID
    """
    try:
        result = await session.execute(
            select(Strategy).where(Strategy.id == strategy_id)
        )
        strategy = result.scalar_one_or_none()

        if strategy is None:
            raise HTTPException(status_code=404, detail=f"未找到策略 ID={strategy_id}")

        return {
            "code": 200,
            "message": "获取成功",
            "data": _strategy_to_dict(strategy),
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"获取策略详情异常: strategy_id={strategy_id}, error={e}")
        raise HTTPException(status_code=500, detail=f"获取策略详情失败: {str(e)}")


@router.post("", summary="创建策略")
async def create_strategy(
    request: StrategyCreateRequest,
    session: AsyncSession = Depends(get_session),
):
    """
    创建新策略

    同时创建策略的第一条版本记录。
    """
    try:
        # 检查策略名称是否重复
        existing = await session.execute(
            select(Strategy).where(Strategy.name == request.name)
        )
        if existing.scalar_one_or_none():
            raise HTTPException(
                status_code=400,
                detail=f"策略名称 '{request.name}' 已存在"
            )

        # 创建策略
        strategy = Strategy(
            name=request.name,
            description=request.description,
            strategy_type=request.strategy_type,
            strategy_category=request.strategy_category or "trading",
            is_etf=request.is_etf or False,
            parameters=request.parameters,
            code=request.code,
            status=StrategyStatus.DRAFT,
            is_builtin=False,
            current_version="1.0.0",
        )
        session.add(strategy)
        await session.flush()  # 获取自增ID

        # 创建初始版本记录
        version = StrategyVersion(
            strategy_id=strategy.id,
            version="1.0.0",
            code=request.code or "",
            parameters=request.parameters,
            change_note=request.change_note or "初始版本",
        )
        session.add(version)
        await session.flush()

        return {
            "code": 200,
            "message": "创建成功",
            "data": _strategy_to_dict(strategy),
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"创建策略异常: {e}")
        raise HTTPException(status_code=500, detail=f"创建策略失败: {str(e)}")


@router.put("/{strategy_id}", summary="更新策略")
async def update_strategy(
    strategy_id: int,
    request: StrategyUpdateRequest,
    session: AsyncSession = Depends(get_session),
):
    """
    更新策略信息

    更新策略后自动创建新版本记录。
    """
    try:
        # 查询策略（预加载关系，避免异步懒加载问题）
        result = await session.execute(
            select(Strategy)
            .options(selectinload(Strategy.versions))
            .where(Strategy.id == strategy_id)
        )
        strategy = result.scalar_one_or_none()

        if strategy is None:
            raise HTTPException(status_code=404, detail=f"未找到策略 ID={strategy_id}")

        if strategy.is_builtin:
            raise HTTPException(status_code=400, detail="不允许修改内置策略")

        # 检查名称重复(如果修改了名称)
        if request.name and request.name != strategy.name:
            existing = await session.execute(
                select(Strategy).where(Strategy.name == request.name)
            )
            if existing.scalar_one_or_none():
                raise HTTPException(
                    status_code=400,
                    detail=f"策略名称 '{request.name}' 已存在"
                )

        # 更新字段(仅更新非None的字段)
        update_data = request.model_dump(exclude_unset=True, exclude_none=True)
        change_note = update_data.pop("change_note", None)

        # 处理状态枚举转换
        if "status" in update_data:
            try:
                update_data["status"] = StrategyStatus(update_data["status"])
            except ValueError:
                raise HTTPException(
                    status_code=400,
                    detail=f"无效的状态值: {update_data['status']}"
                )

        for key, value in update_data.items():
            setattr(strategy, key, value)

        # 如果代码有变更，创建新版本
        if request.code is not None and request.code != strategy.code:
            new_version_str = _increment_version(strategy.current_version)
            strategy.current_version = new_version_str

            version = StrategyVersion(
                strategy_id=strategy.id,
                version=new_version_str,
                code=request.code,
                parameters=request.parameters or strategy.parameters,
                change_note=change_note or f"更新至版本 {new_version_str}",
            )
            session.add(version)

        await session.flush()
        await session.refresh(strategy)

        return {
            "code": 200,
            "message": "更新成功",
            "data": _strategy_to_dict(strategy),
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"更新策略异常: strategy_id={strategy_id}, error={e}")
        raise HTTPException(status_code=500, detail=f"更新策略失败: {str(e)}")


@router.delete("/{strategy_id}", summary="删除策略")
async def delete_strategy(
    strategy_id: int,
    session: AsyncSession = Depends(get_session),
):
    """
    删除指定策略及其所有版本记录

    级联删除策略关联的版本和回测结果。
    """
    try:
        # 查询策略
        result = await session.execute(
            select(Strategy).where(Strategy.id == strategy_id)
        )
        strategy = result.scalar_one_or_none()

        if strategy is None:
            raise HTTPException(status_code=404, detail=f"未找到策略 ID={strategy_id}")

        if strategy.is_builtin:
            raise HTTPException(status_code=400, detail="不允许删除内置策略")

        # 删除策略(级联删除关联的版本和回测结果)
        await session.delete(strategy)
        await session.flush()

        return {
            "code": 200,
            "message": "删除成功",
            "data": {"id": strategy_id},
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"删除策略异常: strategy_id={strategy_id}, error={e}")
        raise HTTPException(status_code=500, detail=f"删除策略失败: {str(e)}")


@router.get("/{strategy_id}/versions", summary="获取策略版本历史")
async def get_strategy_versions(
    strategy_id: int,
    session: AsyncSession = Depends(get_session),
):
    """
    获取指定策略的所有版本历史记录

    按版本号降序排列，最新版本排在最前。
    """
    try:
        # 先检查策略是否存在
        strategy_result = await session.execute(
            select(Strategy).where(Strategy.id == strategy_id)
        )
        strategy = strategy_result.scalar_one_or_none()

        if strategy is None:
            raise HTTPException(status_code=404, detail=f"未找到策略 ID={strategy_id}")

        # 查询版本列表
        stmt = (
            select(StrategyVersion)
            .where(StrategyVersion.strategy_id == strategy_id)
            .order_by(StrategyVersion.created_at.desc())
        )
        result = await session.execute(stmt)
        versions = result.scalars().all()

        items = [_version_to_dict(v) for v in versions]

        return {
            "code": 200,
            "message": "获取成功",
            "data": items,
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"获取策略版本历史异常: strategy_id={strategy_id}, error={e}")
        raise HTTPException(status_code=500, detail=f"获取策略版本历史失败: {str(e)}")


@router.post("/{strategy_id}/optimize", summary="策略参数优化")
async def optimize_strategy(
    strategy_id: int,
    request: StrategyOptimizeRequest,
    session: AsyncSession = Depends(get_session),
):
    """
    策略参数优化接口

    对指定策略的某个参数进行网格搜索优化，
    在给定范围内按步长遍历参数值，分别运行回测，
    返回每个参数值对应的绩效指标。

    说明: 当前为演示版本，返回模拟的优化结果。
    实际生产环境需要接入回测引擎进行真实回测计算。

    Args:
        strategy_id: 策略ID
        request: 优化参数配置
    """
    try:
        # 检查策略是否存在
        result = await session.execute(
            select(Strategy).where(Strategy.id == strategy_id)
        )
        strategy = result.scalar_one_or_none()

        if strategy is None:
            raise HTTPException(status_code=404, detail=f"未找到策略 ID={strategy_id}")

        # 生成参数值序列
        param_values = []
        current = request.min_value
        while current <= request.max_value:
            param_values.append(round(current, 6))
            current += request.step

        if not param_values:
            raise HTTPException(
                status_code=400,
                detail="参数范围和步长无法生成有效的参数值序列"
            )

        # 模拟优化结果(实际应接入回测引擎)
        import random
        random.seed(42)  # 确保结果可重现

        optimize_results = []
        for param_val in param_values:
            # 生成模拟绩效指标
            base_return = 10 + random.uniform(-5, 15)
            optimize_results.append({
                "parameter_value": param_val,
                "total_return": round(base_return + random.uniform(-3, 3), 2),
                "sharpe_ratio": round(0.5 + random.uniform(0, 2.0), 4),
                "max_drawdown": round(random.uniform(5, 25), 2),
                "win_rate": round(40 + random.uniform(0, 20), 2),
            })

        # 找到最优参数
        target = request.target_metric
        if target == "sharpe_ratio":
            best = max(optimize_results, key=lambda x: x["sharpe_ratio"])
        elif target == "total_return":
            best = max(optimize_results, key=lambda x: x["total_return"])
        elif target == "max_drawdown":
            best = min(optimize_results, key=lambda x: x["max_drawdown"])
        else:
            best = optimize_results[0]

        return {
            "code": 200,
            "message": "优化完成",
            "data": {
                "parameter_name": request.parameter_name,
                "target_metric": target,
                "best_parameter": best["parameter_value"],
                "best_result": best,
                "results": optimize_results,
            },
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"策略参数优化异常: strategy_id={strategy_id}, error={e}")
        raise HTTPException(status_code=500, detail=f"策略参数优化失败: {str(e)}")


@router.post("/{strategy_id}/execute", summary="执行选股策略")
async def execute_strategy(
    strategy_id: int,
    top_n: int = Query(20, description="返回结果数量", ge=1, le=100),
    session: AsyncSession = Depends(get_session),
):
    """
    执行选股策略代码，返回选股结果

    对于有Python代码的策略，直接执行代码获取选股结果；
    对于只有parameters的策略，返回参数信息供前端使用。
    """
    try:
        result = await session.execute(
            select(Strategy).where(Strategy.id == strategy_id)
        )
        strategy = result.scalar_one_or_none()

        if strategy is None:
            raise HTTPException(status_code=404, detail=f"未找到策略 ID={strategy_id}")

        # 如果策略有代码，执行代码
        if strategy.code and strategy.is_etf:
            exec_result = await _execute_etf_strategy(strategy.code, top_n)
            return {
                "code": 200,
                "message": "策略执行成功",
                "data": exec_result,
            }
        elif strategy.parameters:
            # 对于只有参数的策略，返回参数供前端使用
            return {
                "code": 200,
                "message": "获取策略参数成功",
                "data": {
                    "strategy_id": strategy.id,
                    "strategy_name": strategy.name,
                    "parameters": strategy.parameters,
                    "has_code": bool(strategy.code),
                },
            }
        else:
            return {
                "code": 200,
                "message": "策略无筛选条件",
                "data": {
                    "strategy_id": strategy.id,
                    "strategy_name": strategy.name,
                    "parameters": {},
                    "has_code": False,
                },
            }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"执行策略异常: strategy_id={strategy_id}, error={e}")
        raise HTTPException(status_code=500, detail=f"执行策略失败: {str(e)}")


async def _execute_etf_strategy(code: str, top_n: int = 20) -> dict:
    """
    执行ETF选股策略代码

    Args:
        code: 策略Python代码
        top_n: 返回结果数量

    Returns:
        策略执行结果
    """
    import importlib
    import importlib.util
    import tempfile
    import os
    import sys

    try:
        # 确保项目根目录在sys.path中
        project_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        if project_root not in sys.path:
            sys.path.insert(0, project_root)

        # 将策略代码写入临时文件
        with tempfile.NamedTemporaryFile(mode='w', suffix='.py', delete=False, dir='/tmp') as f:
            f.write(code)
            temp_path = f.name

        try:
            # 动态导入模块
            module_name = os.path.basename(temp_path).replace('.py', '')
            spec = importlib.util.spec_from_file_location(module_name, temp_path)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)

            # 执行策略主函数
            if hasattr(module, 'run_etf_dual_pool_radar'):
                result = await module.run_etf_dual_pool_radar(top_n=top_n)
            else:
                result = {"error": "策略代码中未找到执行入口函数"}
        finally:
            # 清理临时文件
            if os.path.exists(temp_path):
                os.unlink(temp_path)

        return result

    except Exception as e:
        logger.error(f"执行ETF策略代码异常: {e}", exc_info=True)
        return {"error": f"策略执行失败: {str(e)}"}
