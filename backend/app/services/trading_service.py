"""
交易业务服务模块

实现模拟交易的业务层接口:
- 下单/撤单
- 持仓查询
- 账户查询
- 交易历史查询
- 系统重置

整合 TradingEngine 和数据库操作。
"""

from typing import Any, Dict, List, Optional

from sqlalchemy import select
from sqlalchemy.orm import selectinload
from loguru import logger

from app.models.database import (
    Account,
    Order,
    OrderStatus,
    Position,
    TradeHistory,
)
from app.trading.engine import TradingEngine
from app.services.stock_service import StockService


class TradingService:
    """
    交易业务服务

    提供模拟交易的完整业务接口，整合 TradingEngine 和 StockService。
    """

    # 默认账户名称
    DEFAULT_ACCOUNT_NAME = "默认模拟账户"

    def __init__(self):
        """初始化交易服务"""
        self._engine = TradingEngine()
        self._stock_service = StockService()

    # ============================================================
    # 账户管理
    # ============================================================

    async def get_or_create_default_account(
        self,
        session,
        initial_capital: float = 1000000.0,
    ) -> Account:
        """
        获取默认账户（不存在时自动创建）

        Args:
            session: SQLAlchemy AsyncSession
            initial_capital: 初始资金

        Returns:
            Account 对象
        """
        result = await session.execute(
            select(Account)
            .options(selectinload(Account.positions))
            .where(Account.name == self.DEFAULT_ACCOUNT_NAME)
        )
        account = result.scalar_one_or_none()

        if not account:
            account = await self._engine.create_account(
                session,
                name=self.DEFAULT_ACCOUNT_NAME,
                initial_capital=initial_capital,
                description="系统默认模拟交易账户",
            )

        return account

    async def get_account(self, session, account_id: int) -> Optional[Dict[str, Any]]:
        """
        获取账户信息（含持仓列表）

        Args:
            session: SQLAlchemy AsyncSession
            account_id: 账户ID

        Returns:
            账户信息字典
        """
        account = await self._engine.get_account(session, account_id)
        if not account:
            return None

        # 更新持仓的最新价格
        positions_data = []
        if account.positions:
            # 尝试获取最新价格
            symbols = [p.symbol for p in account.positions if p.total_quantity > 0]
            if symbols:
                try:
                    quotes = self._stock_service.get_stock_quotes(symbols)
                    price_map = {q.code: q.price for q in quotes if q.price > 0}
                    if price_map:
                        await self._engine.update_positions_price(session, account_id, price_map)
                except Exception as e:
                    logger.warning(f"更新持仓价格失败: {str(e)}")

            # 重新获取更新后的持仓
            account = await self._engine.get_account(session, account_id)

        return {
            "id": account.id,
            "name": account.name,
            "description": account.description,
            "initial_capital": account.initial_capital,
            "cash": round(account.cash, 2),
            "frozen_cash": round(account.frozen_cash, 2),
            "total_assets": round(account.total_assets, 2),
            "total_profit": round(account.total_profit, 2),
            "total_profit_rate": round(account.total_profit_rate, 2),
            "is_active": account.is_active,
            "positions": [
                {
                    "id": p.id,
                    "symbol": p.symbol,
                    "symbol_name": p.symbol_name,
                    "total_quantity": p.total_quantity,
                    "available_quantity": p.available_quantity,
                    "avg_cost": round(p.avg_cost, 4),
                    "total_cost": round(p.total_cost, 2),
                    "current_price": round(p.current_price, 2),
                    "market_value": round(p.market_value, 2),
                    "unrealized_pnl": round(p.unrealized_pnl, 2),
                    "unrealized_pnl_rate": round(p.unrealized_pnl_rate, 2),
                    "realized_pnl": round(p.realized_pnl, 2),
                }
                for p in (account.positions or [])
                if p.total_quantity > 0
            ],
            "created_at": str(account.created_at),
            "updated_at": str(account.updated_at),
        }

    # ============================================================
    # 下单/撤单
    # ============================================================

    async def place_order(
        self,
        session,
        account_id: int,
        order_data: Dict[str, Any],
    ) -> Dict[str, Any]:
        """
        提交订单

        Args:
            session: SQLAlchemy AsyncSession
            account_id: 账户ID
            order_data: 订单数据

        Returns:
            订单信息字典

        Raises:
            ValueError: 参数错误或资金/持仓不足
        """
        order = await self._engine.place_order(session, account_id, order_data)

        return {
            "id": order.id,
            "order_id": order.order_id,
            "symbol": order.symbol,
            "symbol_name": order.symbol_name,
            "side": order.side.value,
            "order_type": order.order_type.value,
            "price": order.price,
            "quantity": order.quantity,
            "filled_quantity": order.filled_quantity,
            "avg_fill_price": order.avg_fill_price,
            "status": order.status.value,
            "source": order.source,
            "created_at": str(order.created_at),
        }

    async def cancel_order(
        self,
        session,
        order_id: int,
    ) -> Dict[str, Any]:
        """
        撤销订单

        Args:
            session: SQLAlchemy AsyncSession
            order_id: 订单数据库ID

        Returns:
            更新后的订单信息字典
        """
        order = await self._engine.cancel_order(session, order_id)

        return {
            "id": order.id,
            "order_id": order.order_id,
            "symbol": order.symbol,
            "side": order.side.value,
            "status": order.status.value,
            "message": "订单撤销成功",
        }

    # ============================================================
    # 订单查询
    # ============================================================

    async def list_orders(
        self,
        session,
        account_id: int,
        status: Optional[str] = None,
        page: int = 1,
        page_size: int = 20,
    ) -> Dict[str, Any]:
        """
        查询订单列表

        Args:
            session: SQLAlchemy AsyncSession
            account_id: 账户ID
            status: 筛选订单状态
            page: 页码
            page_size: 每页记录数

        Returns:
            包含列表和分页信息的字典
        """
        query = select(Order).where(Order.account_id == account_id)

        # 总数
        from sqlalchemy import func as sa_func
        count_q = select(sa_func.count(Order.id)).where(Order.account_id == account_id)
        if status:
            query = query.where(Order.status == status)
            count_q = count_q.where(Order.status == status)
        total_result = await session.execute(count_q)
        total = total_result.scalar() or 0

        # 分页
        query = query.order_by(Order.created_at.desc())
        query = query.offset((page - 1) * page_size).limit(page_size)
        result = await session.execute(query)
        orders = result.scalars().all()

        return {
            "orders": [
                {
                    "id": o.id,
                    "order_id": o.order_id,
                    "symbol": o.symbol,
                    "symbol_name": o.symbol_name,
                    "side": o.side.value,
                    "order_type": o.order_type.value,
                    "price": o.price,
                    "quantity": o.quantity,
                    "filled_quantity": o.filled_quantity,
                    "avg_fill_price": o.avg_fill_price,
                    "status": o.status.value,
                    "source": o.source,
                    "created_at": str(o.created_at),
                    "filled_at": str(o.filled_at) if o.filled_at else None,
                }
                for o in orders
            ],
            "total": total,
            "page": page,
            "page_size": page_size,
        }

    # ============================================================
    # 持仓查询
    # ============================================================

    async def get_positions(
        self,
        session,
        account_id: int,
    ) -> List[Dict[str, Any]]:
        """
        查询持仓列表

        自动更新持仓的最新价格和盈亏。

        Args:
            session: SQLAlchemy AsyncSession
            account_id: 账户ID

        Returns:
            持仓信息列表
        """
        result = await session.execute(
            select(Position).where(
                Position.account_id == account_id,
                Position.total_quantity > 0,
            )
        )
        positions = result.scalars().all()

        # 尝试更新最新价格
        symbols = [p.symbol for p in positions]
        if symbols:
            try:
                quotes = self._stock_service.get_stock_quotes(symbols)
                price_map = {q.code: q.price for q in quotes if q.price > 0}
                if price_map:
                    await self._engine.update_positions_price(session, account_id, price_map)
                    # 重新获取
                    result = await session.execute(
                        select(Position).where(
                            Position.account_id == account_id,
                            Position.total_quantity > 0,
                        )
                    )
                    positions = result.scalars().all()
            except Exception as e:
                logger.warning(f"更新持仓价格失败: {str(e)}")

        return [
            {
                "id": p.id,
                "symbol": p.symbol,
                "symbol_name": p.symbol_name,
                "total_quantity": p.total_quantity,
                "available_quantity": p.available_quantity,
                "avg_cost": round(p.avg_cost, 4),
                "total_cost": round(p.total_cost, 2),
                "current_price": round(p.current_price, 2),
                "market_value": round(p.market_value, 2),
                "unrealized_pnl": round(p.unrealized_pnl, 2),
                "unrealized_pnl_rate": round(p.unrealized_pnl_rate, 2),
                "realized_pnl": round(p.realized_pnl, 2),
            }
            for p in positions
        ]

    # ============================================================
    # 交易历史
    # ============================================================

    async def get_trade_history(
        self,
        session,
        account_id: int,
        page: int = 1,
        page_size: int = 50,
    ) -> Dict[str, Any]:
        """
        查询成交历史

        Args:
            session: SQLAlchemy AsyncSession
            account_id: 账户ID
            page: 页码
            page_size: 每页记录数

        Returns:
            包含列表和分页信息的字典
        """
        from sqlalchemy import func as sa_func

        # 总数
        count_q = select(sa_func.count(TradeHistory.id)).where(
            TradeHistory.account_id == account_id
        )
        total_result = await session.execute(count_q)
        total = total_result.scalar() or 0

        # 分页查询
        query = (
            select(TradeHistory)
            .where(TradeHistory.account_id == account_id)
            .order_by(TradeHistory.traded_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        result = await session.execute(query)
        trades = result.scalars().all()

        return {
            "trades": [
                {
                    "id": t.id,
                    "trade_id": t.trade_id,
                    "symbol": t.symbol,
                    "symbol_name": t.symbol_name,
                    "side": t.side.value,
                    "price": round(t.price, 4),
                    "quantity": t.quantity,
                    "amount": round(t.amount, 2),
                    "commission": round(t.commission, 2),
                    "tax": round(t.tax, 2),
                    "total_fee": round(t.total_fee, 2),
                    "realized_pnl": round(t.realized_pnl, 2),
                    "source": t.source,
                    "traded_at": str(t.traded_at),
                }
                for t in trades
            ],
            "total": total,
            "page": page,
            "page_size": page_size,
        }

    # ============================================================
    # 撮合待成交订单
    # ============================================================

    async def match_pending_orders(
        self,
        session,
        account_id: int,
    ) -> List[Dict[str, Any]]:
        """
        撮合账户中所有待成交订单

        获取当前行情后，对所有待执行的限价单进行撮合。

        Args:
            session: SQLAlchemy AsyncSession
            account_id: 账户ID

        Returns:
            已成交的订单信息列表
        """
        # 获取待执行订单中的股票代码
        result = await session.execute(
            select(Order.symbol).where(
                Order.account_id == account_id,
                Order.status.in_([OrderStatus.PENDING, OrderStatus.SUBMITTED]),
            ).distinct()
        )
        symbols = [row[0] for row in result.all()]

        if not symbols:
            return []

        # 获取当前价格
        quotes = self._stock_service.get_stock_quotes(symbols)
        price_map = {q.code: q.price for q in quotes if q.price > 0}

        if not price_map:
            logger.warning("无法获取当前行情，撮合跳过")
            return []

        # 撮合
        filled_orders = await self._engine.match_pending_orders(
            session, account_id, price_map
        )

        return [
            {
                "id": o.id,
                "order_id": o.order_id,
                "symbol": o.symbol,
                "side": o.side.value,
                "price": o.avg_fill_price,
                "quantity": o.filled_quantity,
                "status": o.status.value,
            }
            for o in filled_orders
        ]

    # ============================================================
    # T+1 规则
    # ============================================================

    async def apply_t1_rule(self, session, account_id: int) -> int:
        """
        应用 T+1 规则（每日开盘前调用）

        Args:
            session: SQLAlchemy AsyncSession
            account_id: 账户ID

        Returns:
            更新的持仓记录数
        """
        return await self._engine.apply_t1_rule(session, account_id)

    # ============================================================
    # 系统重置
    # ============================================================

    async def reset_system(self, session) -> Dict[str, Any]:
        """
        系统重置

        清空默认账户的所有交易数据，恢复初始状态。

        Args:
            session: SQLAlchemy AsyncSession

        Returns:
            重置结果摘要
        """
        account = await self.get_or_create_default_account(session)
        return await self._engine.reset_account(session, account.id)
