"""
策略业务服务模块

实现策略的完整生命周期管理:
- 策略 CRUD 操作
- 策略版本管理（每次修改自动创建版本快照）
- 策略参数优化

通过 SQLAlchemy AsyncSession 操作数据库。
"""

from datetime import datetime
from typing import Any, Dict, List, Optional

from sqlalchemy import select, func
from sqlalchemy.orm import selectinload
from loguru import logger

from app.models.database import Strategy, StrategyVersion, StrategyStatus
from app.schemas.schemas import StrategyCreate, StrategyUpdate


class StrategyService:
    """
    策略业务服务

    管理策略的创建、查询、更新、删除和版本控制。
    """

    # ============================================================
    # 策略 CRUD
    # ============================================================

    async def create_strategy(
        self,
        session,
        data: StrategyCreate,
    ) -> Strategy:
        """
        创建新策略

        Args:
            session: SQLAlchemy AsyncSession
            data: 策略创建请求数据

        Returns:
            创建的 Strategy 对象

        Raises:
            ValueError: 策略名称已存在
        """
        # 检查名称唯一性
        existing = await session.execute(
            select(Strategy).where(Strategy.name == data.name)
        )
        if existing.scalar_one_or_none():
            raise ValueError(f"策略名称 '{data.name}' 已存在")

        # 创建策略记录
        strategy = Strategy(
            name=data.name,
            description=data.description,
            strategy_type=data.strategy_type,
            code=data.code,
            parameters=data.parameters,
            status=StrategyStatus.DRAFT,
            is_builtin=False,
            current_version="1.0.0",
        )
        session.add(strategy)
        await session.flush()

        # 创建初始版本快照
        if data.code:
            version = StrategyVersion(
                strategy_id=strategy.id,
                version="1.0.0",
                code=data.code,
                parameters=data.parameters,
                change_note="初始版本",
            )
            session.add(version)
            await session.flush()

        logger.info(f"创建策略: id={strategy.id}, name={strategy.name}")
        return strategy

    async def get_strategy(
        self,
        session,
        strategy_id: int,
        include_versions: bool = False,
    ) -> Optional[Strategy]:
        """
        获取策略详情

        Args:
            session: SQLAlchemy AsyncSession
            strategy_id: 策略ID
            include_versions: 是否包含版本历史

        Returns:
            Strategy 对象，不存在时返回 None
        """
        query = select(Strategy).where(Strategy.id == strategy_id)
        if include_versions:
            query = query.options(selectinload(Strategy.versions))

        result = await session.execute(query)
        return result.scalar_one_or_none()

    async def list_strategies(
        self,
        session,
        status: Optional[str] = None,
        strategy_type: Optional[str] = None,
        page: int = 1,
        page_size: int = 20,
    ) -> Dict[str, Any]:
        """
        查询策略列表

        Args:
            session: SQLAlchemy AsyncSession
            status: 筛选状态
            strategy_type: 筛选策略类型
            page: 页码
            page_size: 每页记录数

        Returns:
            包含列表和分页信息的字典
        """
        query = select(Strategy)
        count_query = select(func.count(Strategy.id))

        # 应用筛选条件
        if status:
            query = query.where(Strategy.status == status)
            count_query = count_query.where(Strategy.status == status)
        if strategy_type:
            query = query.where(Strategy.strategy_type == strategy_type)
            count_query = count_query.where(Strategy.strategy_type == strategy_type)

        # 总数
        total_result = await session.execute(count_query)
        total = total_result.scalar() or 0

        # 分页查询
        query = query.order_by(Strategy.updated_at.desc())
        query = query.offset((page - 1) * page_size).limit(page_size)
        result = await session.execute(query)
        strategies = result.scalars().all()

        return {
            "strategies": strategies,
            "total": total,
            "page": page,
            "page_size": page_size,
        }

    async def update_strategy(
        self,
        session,
        strategy_id: int,
        data: StrategyUpdate,
    ) -> Optional[Strategy]:
        """
        更新策略

        如果更新了 code 或 parameters，自动创建新版本快照。

        Args:
            session: SQLAlchemy AsyncSession
            strategy_id: 策略ID
            data: 更新请求数据

        Returns:
            更新后的 Strategy 对象

        Raises:
            ValueError: 策略不存在或名称冲突
        """
        strategy = await self.get_strategy(session, strategy_id, include_versions=True)
        if not strategy:
            raise ValueError(f"策略不存在: {strategy_id}")

        # 更新名称（检查唯一性）
        if data.name is not None and data.name != strategy.name:
            existing = await session.execute(
                select(Strategy).where(Strategy.name == data.name, Strategy.id != strategy_id)
            )
            if existing.scalar_one_or_none():
                raise ValueError(f"策略名称 '{data.name}' 已被使用")
            strategy.name = data.name

        # 更新其他字段
        if data.description is not None:
            strategy.description = data.description
        if data.strategy_type is not None:
            strategy.strategy_type = data.strategy_type
        if data.status is not None:
            strategy.status = data.status

        # 代码或参数变更时创建新版本
        code_changed = data.code is not None and data.code != strategy.code
        params_changed = data.parameters is not None and data.parameters != strategy.parameters

        if code_changed or params_changed:
            # 递增版本号
            new_version = self._increment_version(strategy.current_version)
            strategy.current_version = new_version

            # 更新代码和参数
            if data.code is not None:
                strategy.code = data.code
            if data.parameters is not None:
                strategy.parameters = data.parameters

            # 创建版本快照
            version = StrategyVersion(
                strategy_id=strategy.id,
                version=new_version,
                code=strategy.code or "",
                parameters=strategy.parameters,
                change_note=data.change_note,
            )
            session.add(version)

            logger.info(f"策略版本更新: id={strategy_id}, version={new_version}")

        strategy.updated_at = datetime.now()
        await session.flush()

        logger.info(f"更新策略: id={strategy_id}")
        return strategy

    async def delete_strategy(
        self,
        session,
        strategy_id: int,
    ) -> bool:
        """
        删除策略（级联删除所有版本和回测结果）

        Args:
            session: SQLAlchemy AsyncSession
            strategy_id: 策略ID

        Returns:
            是否删除成功

        Raises:
            ValueError: 策略不存在或为内置策略
        """
        strategy = await self.get_strategy(session, strategy_id)
        if not strategy:
            raise ValueError(f"策略不存在: {strategy_id}")
        if strategy.is_builtin:
            raise ValueError("不能删除内置策略")

        await session.delete(strategy)
        await session.flush()

        logger.info(f"删除策略: id={strategy_id}, name={strategy.name}")
        return True

    # ============================================================
    # 版本管理
    # ============================================================

    async def get_strategy_versions(
        self,
        session,
        strategy_id: int,
    ) -> List[StrategyVersion]:
        """
        获取策略的所有版本历史

        Args:
            session: SQLAlchemy AsyncSession
            strategy_id: 策略ID

        Returns:
            StrategyVersion 列表（按版本号倒序）
        """
        result = await session.execute(
            select(StrategyVersion)
            .where(StrategyVersion.strategy_id == strategy_id)
            .order_by(StrategyVersion.created_at.desc())
        )
        return list(result.scalars().all())

    async def get_version_detail(
        self,
        session,
        version_id: int,
    ) -> Optional[StrategyVersion]:
        """
        获取指定版本的详情

        Args:
            session: SQLAlchemy AsyncSession
            version_id: 版本记录ID

        Returns:
            StrategyVersion 对象
        """
        result = await session.execute(
            select(StrategyVersion).where(StrategyVersion.id == version_id)
        )
        return result.scalar_one_or_none()

    async def rollback_to_version(
        self,
        session,
        strategy_id: int,
        version_id: int,
    ) -> Optional[Strategy]:
        """
        回退到指定版本

        Args:
            session: SQLAlchemy AsyncSession
            strategy_id: 策略ID
            version_id: 要回退到的版本ID

        Returns:
            更新后的 Strategy 对象
        """
        strategy = await self.get_strategy(session, strategy_id)
        if not strategy:
            raise ValueError(f"策略不存在: {strategy_id}")

        version = await self.get_version_detail(session, version_id)
        if not version or version.strategy_id != strategy_id:
            raise ValueError(f"版本不存在或不属于该策略: {version_id}")

        # 恢复代码和参数
        strategy.code = version.code
        strategy.parameters = version.parameters

        # 创建新版本记录（标记为回退操作）
        new_version = self._increment_version(strategy.current_version)
        strategy.current_version = new_version

        rollback_version = StrategyVersion(
            strategy_id=strategy.id,
            version=new_version,
            code=version.code,
            parameters=version.parameters,
            change_note=f"回退到版本 {version.version}",
        )
        session.add(rollback_version)

        strategy.updated_at = datetime.now()
        await session.flush()

        logger.info(f"策略回退: id={strategy_id}, 回退到版本 {version.version}, 新版本 {new_version}")
        return strategy

    # ============================================================
    # 策略参数优化
    # ============================================================

    async def optimize_strategy(
        self,
        session,
        strategy_id: int,
        symbol: str,
        start_date: str,
        end_date: str,
        param_ranges: List[Dict[str, Any]],
        target: str = "sharpe_ratio",
    ) -> Dict[str, Any]:
        """
        策略参数优化

        使用网格搜索遍历参数空间，找到最优参数组合。

        Args:
            session: SQLAlchemy AsyncSession
            strategy_id: 策略ID
            symbol: 回测股票代码
            start_date: 回测开始日期
            end_date: 回测结束日期
            param_ranges: 参数范围列表，每项包含 name/start/end/step/type
            target: 优化目标 (total_return/annual_return/sharpe_ratio/max_drawdown/win_rate)

        Returns:
            优化报告字典
        """
        from app.strategies.optimizer import (
            StrategyOptimizer,
            ParamRange,
            OptimizeTarget,
        )
        from app.services.stock_service import StockService

        # 获取策略
        strategy = await self.get_strategy(session, strategy_id)
        if not strategy:
            raise ValueError(f"策略不存在: {strategy_id}")
        if not strategy.code:
            raise ValueError("策略代码为空，无法优化")

        # 获取K线数据
        stock_service = StockService()
        df = stock_service.get_kline_dataframe(symbol, category=4, count=500)
        if df is None or df.empty:
            raise ValueError(f"无法获取K线数据: {symbol}")

        # 构建参数范围
        ranges = []
        for pr in param_ranges:
            ranges.append(ParamRange(
                name=pr["name"],
                start=pr["start"],
                end=pr["end"],
                step=pr["step"],
                param_type=pr.get("type", "float"),
            ))

        # 构建回测函数
        optimizer = StrategyOptimizer()
        backtest_func = optimizer.build_backtest_func(
            strategy_code=strategy.code,
            df=df,
        )

        # 执行优化
        optimize_target = OptimizeTarget(target)
        report = optimizer.grid_search(
            param_ranges=ranges,
            backtest_func=backtest_func,
            target=optimize_target,
            top_n=10,
        )

        # 构建返回结果
        best_params = report.best_result.parameters if report.best_result else None
        return {
            "strategy_id": strategy_id,
            "symbol": symbol,
            "start_date": start_date,
            "end_date": end_date,
            "target": target,
            "total_combinations": report.total_combinations,
            "completed_combinations": report.completed_combinations,
            "failed_combinations": report.failed_combinations,
            "elapsed_seconds": round(report.elapsed_seconds, 2),
            "best_parameters": best_params,
            "best_result": {
                "total_return": report.best_result.total_return,
                "annual_return": report.best_result.annual_return,
                "sharpe_ratio": report.best_result.sharpe_ratio,
                "max_drawdown": report.best_result.max_drawdown,
                "win_rate": report.best_result.win_rate,
                "total_trades": report.best_result.total_trades,
            } if report.best_result else None,
            "top_results": [
                {
                    "parameters": r.parameters,
                    "total_return": r.total_return,
                    "sharpe_ratio": r.sharpe_ratio,
                    "max_drawdown": r.max_drawdown,
                    "win_rate": r.win_rate,
                    "total_trades": r.total_trades,
                }
                for r in report.all_results
            ],
        }

    # ============================================================
    # 工具方法
    # ============================================================

    @staticmethod
    def _increment_version(version_str: str) -> str:
        """
        递增版本号

        规则: 小版本号 +1，如 "1.0.0" -> "1.0.1"，"1.0.9" -> "1.0.10"

        Args:
            version_str: 当前版本号字符串

        Returns:
            新版本号字符串
        """
        parts = version_str.split(".")
        if len(parts) == 3:
            try:
                patch = int(parts[2]) + 1
                return f"{parts[0]}.{parts[1]}.{patch}"
            except ValueError:
                pass
        return f"{version_str}.1"
