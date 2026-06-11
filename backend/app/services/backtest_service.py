"""
回测业务服务模块

实现回测的执行和结果管理:
- 回测执行（调用回测引擎）
- 回测结果存储到数据库
- 回测历史查询

通过 SQLAlchemy AsyncSession 操作数据库。
"""

from datetime import datetime
from typing import Any, Dict, List, Optional

from sqlalchemy import select, func
from loguru import logger

from app.models.database import BacktestResult, Strategy
from app.schemas.schemas import BacktestRequest
from app.backtest.engine import BacktestEngine
from app.services.stock_service import StockService


class BacktestService:
    """
    回测业务服务

    管理回测任务的执行、结果存储和历史查询。
    """

    def __init__(self):
        """初始化回测服务"""
        self._stock_service = StockService()

    async def run_backtest(
        self,
        session,
        request: BacktestRequest,
    ) -> BacktestResult:
        """
        执行回测并存储结果

        Args:
            session: SQLAlchemy AsyncSession
            request: 回测请求参数

        Returns:
            回测结果 BacktestResult 对象

        Raises:
            ValueError: 策略不存在、数据获取失败等
        """
        # 获取策略
        strategy_result = await session.execute(
            select(Strategy).where(Strategy.id == request.strategy_id)
        )
        strategy = strategy_result.scalar_one_or_none()
        if not strategy:
            raise ValueError(f"策略不存在: {request.strategy_id}")
        if not strategy.code:
            raise ValueError(f"策略代码为空: {strategy.name}")

        # 创建回测记录（初始状态为 pending）
        backtest = BacktestResult(
            strategy_id=request.strategy_id,
            task_name=f"{strategy.name}_{request.symbol}_{request.start_date}_{request.end_date}",
            start_date=str(request.start_date),
            end_date=str(request.end_date),
            symbols=[request.symbol],
            parameters=request.strategy_params or strategy.parameters,
            initial_capital=request.initial_capital,
            status="running",
        )
        session.add(backtest)
        await session.flush()

        logger.info(
            f"开始回测: id={backtest.id}, strategy={strategy.name}, "
            f"symbol={request.symbol}, "
            f"period={request.start_date} ~ {request.end_date}"
        )

        try:
            # 获取K线数据（通过 mootdx 获取尽可能多的数据）
            df = self._stock_service.get_kline_dataframe(
                request.symbol, category=4, count=500
            )
            if df is None or df.empty:
                raise ValueError(f"无法获取K线数据: {request.symbol}")

            # 按日期筛选
            df.index = df.index.strftime("%Y-%m-%d") if hasattr(df.index, "strftime") else df.index
            start_str = str(request.start_date)
            end_str = str(request.end_date)
            mask = (df.index >= start_str) & (df.index <= end_str)
            df_filtered = df[mask]

            if df_filtered.empty:
                raise ValueError(
                    f"指定日期范围内无K线数据: {request.start_date} ~ {request.end_date}"
                )

            # 创建回测引擎
            engine = BacktestEngine(
                initial_capital=request.initial_capital,
                commission_rate=request.commission_rate,
                stamp_tax_rate=request.stamp_tax_rate,
                slippage=request.slippage,
            )

            # 执行回测
            result = engine.run(
                strategy_code=strategy.code,
                df=df_filtered,
                parameters=request.strategy_params or strategy.parameters,
                symbol=request.symbol,
            )

            # 更新回测记录
            backtest.final_capital = result.get("final_capital", request.initial_capital)
            backtest.total_return = result.get("total_return", 0)
            backtest.annual_return = result.get("annual_return", 0)
            backtest.max_drawdown = result.get("max_drawdown", 0)
            backtest.sharpe_ratio = result.get("sharpe_ratio", 0)
            backtest.win_rate = result.get("win_rate", 0)
            backtest.total_trades = result.get("total_trades", 0)
            backtest.profit_trades = result.get("profit_trades", 0)
            backtest.loss_trades = result.get("loss_trades", 0)
            backtest.profit_loss_ratio = result.get("profit_loss_ratio", 0)
            backtest.equity_curve = result.get("equity_curve")
            backtest.status = result.get("status", "completed")
            backtest.error_message = result.get("error_message")
            backtest.completed_at = datetime.now()

            await session.flush()

            logger.info(
                f"回测完成: id={backtest.id}, "
                f"收益={backtest.total_return:.2f}%, "
                f"夏普={backtest.sharpe_ratio:.2f}"
            )

        except Exception as e:
            # 回测失败
            backtest.status = "failed"
            backtest.error_message = str(e)
            backtest.completed_at = datetime.now()
            await session.flush()
            logger.error(f"回测失败: id={backtest.id}, 错误: {str(e)}")

        return backtest

    async def get_backtest_result(
        self,
        session,
        backtest_id: int,
    ) -> Optional[BacktestResult]:
        """
        获取回测结果详情

        Args:
            session: SQLAlchemy AsyncSession
            backtest_id: 回测记录ID

        Returns:
            BacktestResult 对象
        """
        result = await session.execute(
            select(BacktestResult).where(BacktestResult.id == backtest_id)
        )
        return result.scalar_one_or_none()

    async def list_backtest_results(
        self,
        session,
        strategy_id: Optional[int] = None,
        status: Optional[str] = None,
        page: int = 1,
        page_size: int = 20,
    ) -> Dict[str, Any]:
        """
        查询回测历史列表

        Args:
            session: SQLAlchemy AsyncSession
            strategy_id: 筛选策略ID
            status: 筛选回测状态
            page: 页码
            page_size: 每页记录数

        Returns:
            包含列表和分页信息的字典
        """
        query = select(BacktestResult)
        count_query = select(func.count(BacktestResult.id))

        # 应用筛选
        if strategy_id is not None:
            query = query.where(BacktestResult.strategy_id == strategy_id)
            count_query = count_query.where(BacktestResult.strategy_id == strategy_id)
        if status:
            query = query.where(BacktestResult.status == status)
            count_query = count_query.where(BacktestResult.status == status)

        # 总数
        total_result = await session.execute(count_query)
        total = total_result.scalar() or 0

        # 分页查询
        query = query.order_by(BacktestResult.created_at.desc())
        query = query.offset((page - 1) * page_size).limit(page_size)
        result = await session.execute(query)
        backtests = result.scalars().all()

        return {
            "backtests": backtests,
            "total": total,
            "page": page,
            "page_size": page_size,
        }

    async def delete_backtest_result(
        self,
        session,
        backtest_id: int,
    ) -> bool:
        """
        删除回测结果

        Args:
            session: SQLAlchemy AsyncSession
            backtest_id: 回测记录ID

        Returns:
            是否删除成功
        """
        result = await session.execute(
            select(BacktestResult).where(BacktestResult.id == backtest_id)
        )
        backtest = result.scalar_one_or_none()
        if not backtest:
            raise ValueError(f"回测记录不存在: {backtest_id}")

        await session.delete(backtest)
        await session.flush()

        logger.info(f"删除回测记录: id={backtest_id}")
        return True

    async def compare_backtests(
        self,
        session,
        backtest_ids: List[int],
    ) -> List[Dict[str, Any]]:
        """
        对比多个回测结果

        Args:
            session: SQLAlchemy AsyncSession
            backtest_ids: 回测记录ID列表

        Returns:
            回测结果摘要列表
        """
        results = []
        for bid in backtest_ids:
            backtest = await self.get_backtest_result(session, bid)
            if backtest:
                results.append({
                    "id": backtest.id,
                    "task_name": backtest.task_name,
                    "strategy_id": backtest.strategy_id,
                    "symbol": backtest.symbols[0] if backtest.symbols else "",
                    "total_return": backtest.total_return,
                    "annual_return": backtest.annual_return,
                    "max_drawdown": backtest.max_drawdown,
                    "sharpe_ratio": backtest.sharpe_ratio,
                    "win_rate": backtest.win_rate,
                    "total_trades": backtest.total_trades,
                    "profit_loss_ratio": backtest.profit_loss_ratio,
                    "status": backtest.status,
                })

        return results
