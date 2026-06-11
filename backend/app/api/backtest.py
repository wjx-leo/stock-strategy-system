"""
回测 API 路由模块

提供回测相关接口:
- 执行回测（使用真正的策略引擎）
- 获取回测结果列表
- 获取单个回测结果详情
"""

from datetime import datetime
from typing import Optional, Dict, Any, List

import pandas as pd
from fastapi import APIRouter, HTTPException, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from loguru import logger

from app.core.database import get_session
from app.models.database import (
    Strategy,
    BacktestResult,
)
from app.backtest.engine import BacktestEngine
from app.data.market.mootdx_client import get_mootdx_client

# 创建路由器实例
router = APIRouter()


# ============================================================
# 请求/响应模型
# ============================================================

class BacktestRunRequest(BaseModel):
    """回测执行请求模型"""
    strategy_id: int = Field(..., description="策略ID")
    task_name: str = Field(..., min_length=1, max_length=200, description="回测任务名称")
    start_date: str = Field(..., description="回测开始日期 YYYY-MM-DD")
    end_date: str = Field(..., description="回测结束日期 YYYY-MM-DD")
    symbols: List[str] = Field(..., min_length=1, description="回测标的池(股票代码列表)")
    initial_capital: float = Field(1000000.0, gt=0, description="初始资金")
    commission_rate: float = Field(0.0003, ge=0, description="手续费率")
    slippage: float = Field(0.001, ge=0, description="滑点")
    parameters: Optional[Dict[str, Any]] = Field(None, description="策略参数覆盖")


# ============================================================
# K线数据获取辅助函数
# ============================================================

def _get_kline_dataframe(symbol: str, count: int = 500) -> pd.DataFrame:
    """
    获取K线数据并返回 pandas DataFrame

    通过 mootdx 获取日K线数据。

    Args:
        symbol: 股票代码
        count: K线数量

    Returns:
        包含 datetime/open/high/low/close/volume/amount 列的 DataFrame
    """
    mootdx = get_mootdx_client()
    if not mootdx:
        raise ValueError("mootdx 客户端不可用")

    # category=4 为日线数据，category=9 是15分钟线（回测应使用日线）
    klines = mootdx.get_klines(symbol, category=4, offset=count)
    if not klines:
        raise ValueError(f"无法获取K线数据: {symbol}")

    data = []
    for k in klines:
        data.append({
            "datetime": k.get("datetime", ""),
            "open": k.get("open", 0),
            "high": k.get("high", 0),
            "low": k.get("low", 0),
            "close": k.get("close", 0),
            "volume": k.get("volume", 0),
            "amount": k.get("amount", 0),
        })

    df = pd.DataFrame(data)

    # 将 datetime 列转为索引
    if "datetime" in df.columns:
        df["datetime"] = pd.to_datetime(df["datetime"], errors="coerce")
        df = df.set_index("datetime")

    return df


# ============================================================
# API 路由定义
# ============================================================

@router.post("/run", summary="执行回测")
async def run_backtest(
    request: BacktestRunRequest,
    session: AsyncSession = Depends(get_session),
):
    """
    执行策略回测

    根据策略配置和回测参数，运行历史数据回测，
    计算策略的各项绩效指标并存储结果。

    Args:
        request: 回测执行参数
        session: 数据库会话
    """
    try:
        # 检查策略是否存在
        strategy_result = await session.execute(
            select(Strategy).where(Strategy.id == request.strategy_id)
        )
        strategy = strategy_result.scalar_one_or_none()

        if strategy is None:
            raise HTTPException(
                status_code=404,
                detail=f"未找到策略 ID={request.strategy_id}"
            )

        # 日期格式校验
        try:
            start = datetime.strptime(request.start_date, "%Y-%m-%d")
            end = datetime.strptime(request.end_date, "%Y-%m-%d")
            if start >= end:
                raise HTTPException(
                    status_code=400,
                    detail="开始日期必须早于结束日期"
                )
        except ValueError:
            raise HTTPException(
                status_code=400,
                detail="日期格式错误，请使用 YYYY-MM-DD 格式"
            )

        # 创建回测记录(状态: running)
        backtest_record = BacktestResult(
            strategy_id=request.strategy_id,
            task_name=request.task_name,
            start_date=request.start_date,
            end_date=request.end_date,
            symbols=request.symbols,
            parameters=request.parameters or strategy.parameters,
            initial_capital=request.initial_capital,
            status="running",
        )
        session.add(backtest_record)
        await session.flush()

        # 执行真实回测
        result_data = {}
        formatted_trades = []
        try:
            # 获取K线数据
            symbol = request.symbols[0] if request.symbols else ""
            df = _get_kline_dataframe(symbol, count=500)
            if df is None or df.empty:
                raise ValueError(f"无法获取K线数据: {symbol}")

            # 按日期筛选
            df.index = df.index.strftime("%Y-%m-%d") if hasattr(df.index, "strftime") else df.index
            start_str = str(request.start_date)
            end_str = str(request.end_date)
            mask = (df.index >= start_str) & (df.index <= end_str)
            df_filtered = df[mask]

            if df_filtered.empty:
                raise ValueError(f"指定日期范围内无K线数据: {request.start_date} ~ {request.end_date}")

            # 创建回测引擎并执行
            engine = BacktestEngine(
                initial_capital=request.initial_capital,
                commission_rate=request.commission_rate,
                stamp_tax_rate=0.001,
                slippage=request.slippage,
            )

            result_data = engine.run(
                strategy_code=strategy.code,
                df=df_filtered,
                parameters=request.parameters or strategy.parameters or {},
                symbol=symbol,
            )

            if result_data.get("status") == "failed":
                raise ValueError(result_data.get("error_message", "策略执行失败"))

            # 构建交易明细（将字段名映射为前端格式）
            raw_trades = result_data.get("trade_records", [])
            formatted_trades = []
            for t in raw_trades:
                formatted_trades.append({
                    "date": t.get("trade_date", ""),
                    "side": t.get("side", ""),
                    "price": t.get("price", 0),
                    "quantity": t.get("quantity", 0),
                    "amount": t.get("amount", 0),
                    "commission": t.get("commission", 0),
                    "tax": t.get("tax", 0),
                    "pnl": t.get("pnl", 0),
                    "pnl_rate": t.get("pnl_rate", 0),
                    "remark": t.get("remark", ""),
                })

            # 更新回测记录
            backtest_record.final_capital = result_data["final_capital"]
            backtest_record.total_return = round(result_data["total_return"], 2)
            backtest_record.annual_return = round(result_data["annual_return"], 2)
            backtest_record.max_drawdown = round(result_data["max_drawdown"], 2)
            backtest_record.sharpe_ratio = round(result_data["sharpe_ratio"], 4)
            backtest_record.win_rate = round(result_data["win_rate"], 2)
            backtest_record.total_trades = result_data["total_trades"]
            backtest_record.profit_trades = result_data["profit_trades"]
            backtest_record.loss_trades = result_data["loss_trades"]
            backtest_record.profit_loss_ratio = round(result_data["profit_loss_ratio"], 2)
            backtest_record.equity_curve = result_data.get("equity_curve", {})
            backtest_record.trades = formatted_trades
            backtest_record.status = "completed"
            backtest_record.completed_at = datetime.now()

        except Exception as calc_error:
            # 回测计算失败
            backtest_record.status = "failed"
            backtest_record.error_message = str(calc_error)
            logger.error(f"回测计算失败: {calc_error}")

        await session.flush()

        # 构建返回数据（兼容前端格式）
        equity_curve_data = result_data.get("equity_curve", {})

        # 将引擎的 equity_curve 格式转换为前端需要的格式
        ec_dates = equity_curve_data.get("dates", [])
        ec_equity = equity_curve_data.get("strategy_equity", [])
        ec_benchmark = equity_curve_data.get("benchmark_equity", [])
        ec_drawdown = equity_curve_data.get("drawdown", [])

        formatted_curve = []
        for idx in range(len(ec_dates)):
            formatted_curve.append({
                "date": ec_dates[idx] if idx < len(ec_dates) else "",
                "equity": ec_equity[idx] if idx < len(ec_equity) else 0,
                "benchmark": ec_benchmark[idx] if idx < len(ec_benchmark) else 0,
                "drawdown": ec_drawdown[idx] if idx < len(ec_drawdown) else 0,
            })

        response_data = {
            "id": backtest_record.id,
            "task_name": backtest_record.task_name,
            "status": backtest_record.status,
            "symbols": backtest_record.symbols,
            "initial_capital": backtest_record.initial_capital,
            "final_capital": backtest_record.final_capital,
            "total_return": backtest_record.total_return,
            "annual_return": backtest_record.annual_return,
            "max_drawdown": backtest_record.max_drawdown,
            "sharpe_ratio": backtest_record.sharpe_ratio,
            "win_rate": backtest_record.win_rate,
            "total_trades": backtest_record.total_trades,
            "profit_trades": backtest_record.profit_trades,
            "loss_trades": backtest_record.loss_trades,
            "profit_loss_ratio": backtest_record.profit_loss_ratio,
            "equity_curve": formatted_curve,
            "trades": formatted_trades,
            "error_message": backtest_record.error_message,
        }

        return {
            "code": 200,
            "message": "回测完成" if backtest_record.status == "completed" else "回测失败",
            "data": response_data,
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"执行回测异常: {e}")
        raise HTTPException(status_code=500, detail=f"执行回测失败: {str(e)}")


@router.get("/results", summary="获取回测结果列表")
async def list_backtest_results(
    strategy_id: Optional[int] = Query(None, description="按策略ID筛选"),
    status: Optional[str] = Query(None, description="按状态筛选"),
    session: AsyncSession = Depends(get_session),
):
    """
    获取回测结果列表

    支持按策略ID和回测状态筛选。
    """
    try:
        stmt = select(BacktestResult).order_by(BacktestResult.created_at.desc())

        if strategy_id is not None:
            stmt = stmt.where(BacktestResult.strategy_id == strategy_id)

        if status:
            stmt = stmt.where(BacktestResult.status == status)

        result = await session.execute(stmt)
        records = result.scalars().all()

        # 转换为字典列表(不含大数据字段 equity_curve 和 trades)
        items = []
        for record in records:
            items.append({
                "id": record.id,
                "strategy_id": record.strategy_id,
                "task_name": record.task_name,
                "start_date": record.start_date,
                "end_date": record.end_date,
                "symbols": record.symbols,
                "initial_capital": record.initial_capital,
                "final_capital": record.final_capital,
                "total_return": record.total_return,
                "annual_return": record.annual_return,
                "max_drawdown": record.max_drawdown,
                "sharpe_ratio": record.sharpe_ratio,
                "win_rate": record.win_rate,
                "total_trades": record.total_trades,
                "profit_trades": record.profit_trades,
                "loss_trades": record.loss_trades,
                "profit_loss_ratio": record.profit_loss_ratio,
                "status": record.status,
                "error_message": record.error_message,
                "created_at": str(record.created_at) if record.created_at else None,
                "completed_at": str(record.completed_at) if record.completed_at else None,
            })

        return {
            "code": 200,
            "message": "获取成功",
            "data": items,
        }

    except Exception as e:
        logger.error(f"获取回测结果列表异常: {e}")
        raise HTTPException(status_code=500, detail=f"获取回测结果列表失败: {str(e)}")


@router.get("/results/{result_id}", summary="获取单个回测结果详情")
async def get_backtest_result(
    result_id: int,
    session: AsyncSession = Depends(get_session),
):
    """
    获取单个回测结果的完整详情

    包含收益曲线数据和交易明细。

    Args:
        result_id: 回测结果ID
    """
    try:
        result = await session.execute(
            select(BacktestResult).where(BacktestResult.id == result_id)
        )
        record = result.scalar_one_or_none()

        if record is None:
            raise HTTPException(status_code=404, detail=f"未找到回测结果 ID={result_id}")

        # 将数据库中存储的 equity_curve 字典格式转换为前端需要的数组格式
        raw_ec = record.equity_curve or {}
        if isinstance(raw_ec, dict) and "dates" in raw_ec:
            ec_dates = raw_ec.get("dates", [])
            ec_equity = raw_ec.get("strategy_equity", [])
            ec_benchmark = raw_ec.get("benchmark_equity", [])
            ec_drawdown = raw_ec.get("drawdown", [])
            formatted_curve = []
            for idx in range(len(ec_dates)):
                formatted_curve.append({
                    "date": ec_dates[idx] if idx < len(ec_dates) else "",
                    "equity": ec_equity[idx] if idx < len(ec_equity) else 0,
                    "benchmark": ec_benchmark[idx] if idx < len(ec_benchmark) else 0,
                    "drawdown": ec_drawdown[idx] if idx < len(ec_drawdown) else 0,
                })
        elif isinstance(raw_ec, list):
            formatted_curve = raw_ec
        else:
            formatted_curve = []

        return {
            "code": 200,
            "message": "获取成功",
            "data": {
                "id": record.id,
                "strategy_id": record.strategy_id,
                "task_name": record.task_name,
                "start_date": record.start_date,
                "end_date": record.end_date,
                "symbols": record.symbols,
                "parameters": record.parameters,
                "initial_capital": record.initial_capital,
                "final_capital": record.final_capital,
                "total_return": record.total_return,
                "annual_return": record.annual_return,
                "max_drawdown": record.max_drawdown,
                "sharpe_ratio": record.sharpe_ratio,
                "win_rate": record.win_rate,
                "total_trades": record.total_trades,
                "profit_trades": record.profit_trades,
                "loss_trades": record.loss_trades,
                "profit_loss_ratio": record.profit_loss_ratio,
                "equity_curve": formatted_curve,
                "trades": record.trades or [],
                "status": record.status,
                "error_message": record.error_message,
                "created_at": str(record.created_at) if record.created_at else None,
                "completed_at": str(record.completed_at) if record.completed_at else None,
            },
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"获取回测结果详情异常: result_id={result_id}, error={e}")
        raise HTTPException(status_code=500, detail=f"获取回测结果详情失败: {str(e)}")
