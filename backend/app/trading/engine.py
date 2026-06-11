"""
模拟交易引擎模块

实现逼真的 A 股模拟交易环境，包含:
- 账户管理（初始资金、总资产、可用资金）
- 下单逻辑（限价单/市价单）
- 撤单逻辑
- 持仓管理（成本计算、盈亏计算）
- T+1 规则（当日买入的股票次日才能卖出）
- 交易历史记录

所有操作基于内存计算，通过 SQLAlchemy 会话持久化到数据库。
"""

import uuid
from datetime import datetime, date
from typing import Any, Dict, List, Optional, Tuple

from loguru import logger

from app.models.database import (
    Account,
    Order,
    OrderSide,
    OrderStatus,
    OrderType,
    Position,
    PositionSide,
    TradeHistory,
)


# ============================================================
# 模拟交易引擎
# ============================================================

class TradingEngine:
    """
    模拟交易引擎

    管理账户资金、订单和持仓的完整生命周期。
    通过 SQLAlchemy AsyncSession 操作数据库。

    使用示例:
        engine = TradingEngine()
        account = await engine.create_account(session, "默认账户", 1000000)
        order = await engine.place_order(session, account.id, {
            "symbol": "600000",
            "side": "buy",
            "order_type": "limit",
            "price": 10.50,
            "quantity": 1000,
        })
    """

    # A 股最小交易单位（1手 = 100股）
    LOT_SIZE = 100

    # 最小佣金（不足5元按5元收取）
    MIN_COMMISSION = 5.0

    # 手续费率
    COMMISSION_RATE = 0.0003  # 万三

    # 卖出印花税率
    STAMP_TAX_RATE = 0.001  # 千一

    def __init__(
        self,
        commission_rate: float = COMMISSION_RATE,
        stamp_tax_rate: float = STAMP_TAX_RATE,
    ):
        """
        初始化交易引擎

        Args:
            commission_rate: 交易手续费率，默认万三
            stamp_tax_rate: 卖出印花税率，默认千一
        """
        self.commission_rate = commission_rate
        self.stamp_tax_rate = stamp_tax_rate

    # ============================================================
    # 账户管理
    # ============================================================

    async def create_account(
        self,
        session,
        name: str,
        initial_capital: float = 1000000.0,
        description: Optional[str] = None,
    ) -> Account:
        """
        创建模拟交易账户

        Args:
            session: SQLAlchemy AsyncSession
            name: 账户名称（唯一）
            initial_capital: 初始资金，默认 100 万
            description: 账户描述

        Returns:
            创建的 Account 对象

        Raises:
            ValueError: 账户名称已存在
        """
        from sqlalchemy import select

        # 检查账户名称是否已存在
        existing = await session.execute(
            select(Account).where(Account.name == name)
        )
        if existing.scalar_one_or_none():
            raise ValueError(f"账户名称 '{name}' 已存在")

        account = Account(
            name=name,
            description=description,
            initial_capital=initial_capital,
            cash=initial_capital,
            frozen_cash=0.0,
            total_assets=initial_capital,
            total_profit=0.0,
            total_profit_rate=0.0,
            is_active=True,
        )
        session.add(account)
        await session.flush()

        logger.info(f"创建账户: {name}, 初始资金: {initial_capital:.2f}")
        return account

    async def get_account(self, session, account_id: int) -> Optional[Account]:
        """
        获取账户信息

        Args:
            session: SQLAlchemy AsyncSession
            account_id: 账户ID

        Returns:
            Account 对象，不存在时返回 None
        """
        from sqlalchemy import select
        from sqlalchemy.orm import selectinload

        result = await session.execute(
            select(Account)
            .options(selectinload(Account.positions))
            .where(Account.id == account_id)
        )
        return result.scalar_one_or_none()

    async def update_account_assets(self, session, account: Account) -> None:
        """
        更新账户总资产

        根据持仓市值 + 可用现金 + 冻结资金重新计算总资产和盈亏。

        Args:
            session: SQLAlchemy AsyncSession
            account: 账户对象
        """
        from sqlalchemy import select

        # 获取所有持仓
        positions_result = await session.execute(
            select(Position).where(Position.account_id == account.id)
        )
        positions = positions_result.scalars().all()

        # 计算持仓总市值
        total_market_value = sum(p.market_value for p in positions)

        # 更新总资产
        account.total_assets = account.cash + account.frozen_cash + total_market_value
        account.total_profit = account.total_assets - account.initial_capital
        account.total_profit_rate = (
            (account.total_profit / account.initial_capital * 100)
            if account.initial_capital > 0 else 0.0
        )

    # ============================================================
    # 下单逻辑
    # ============================================================

    async def place_order(
        self,
        session,
        account_id: int,
        order_data: Dict[str, Any],
    ) -> Order:
        """
        提交订单

        Args:
            session: SQLAlchemy AsyncSession
            account_id: 账户ID
            order_data: 订单数据字典，包含:
                - symbol: 股票代码
                - side: 买卖方向 ("buy" / "sell")
                - order_type: 订单类型 ("limit" / "market")
                - price: 委托价格（限价单必填）
                - quantity: 委托数量（股数，必须为 LOT_SIZE 的整数倍）
                - symbol_name: 股票名称（可选）
                - strategy_id: 关联策略ID（可选）

        Returns:
            创建的 Order 对象

        Raises:
            ValueError: 参数校验失败或资金/持仓不足
        """
        from sqlalchemy import select

        # 获取账户
        account = await self.get_account(session, account_id)
        if not account:
            raise ValueError(f"账户不存在: {account_id}")
        if not account.is_active:
            raise ValueError(f"账户已停用: {account_id}")

        # 解析订单参数
        symbol = order_data.get("symbol", "")
        side_str = order_data.get("side", "")
        order_type_str = order_data.get("order_type", "limit")
        price = order_data.get("price")
        quantity = order_data.get("quantity", 0)
        symbol_name = order_data.get("symbol_name")
        strategy_id = order_data.get("strategy_id")
        source = order_data.get("source", "manual")

        # 参数校验
        if not symbol or len(symbol) != 6 or not symbol.isdigit():
            raise ValueError(f"无效的股票代码: {symbol}")

        if side_str not in ("buy", "sell"):
            raise ValueError(f"无效的买卖方向: {side_str}")
        side = OrderSide.BUY if side_str == "buy" else OrderSide.SELL

        if order_type_str not in ("limit", "market"):
            raise ValueError(f"无效的订单类型: {order_type_str}")
        order_type = OrderType.LIMIT if order_type_str == "limit" else OrderType.MARKET

        if quantity <= 0 or quantity % self.LOT_SIZE != 0:
            raise ValueError(
                f"委托数量必须为 {self.LOT_SIZE} 的正整数倍，当前值: {quantity}"
            )

        if order_type == OrderType.LIMIT:
            if price is None or price <= 0:
                raise ValueError("限价单必须提供大于零的委托价格")
        elif order_type == OrderType.MARKET:
            # 市价单使用0作为标记，实际成交价在撮合时确定
            price = price or 0.0

        # 卖出时校验可卖数量
        if side == OrderSide.SELL:
            position_result = await session.execute(
                select(Position).where(
                    Position.account_id == account_id,
                    Position.symbol == symbol,
                )
            )
            position = position_result.scalar_one_or_none()
            if not position or position.available_quantity < quantity:
                avail = position.available_quantity if position else 0
                raise ValueError(
                    f"可卖数量不足: {symbol}, 可卖={avail}, 委托={quantity}"
                )

        # 买入时校验可用资金
        if side == OrderSide.BUY and price and price > 0:
            required_fund = quantity * price * (1 + self.commission_rate)
            if required_fund > account.cash:
                raise ValueError(
                    f"可用资金不足: 需要 {required_fund:.2f}, 可用 {account.cash:.2f}"
                )

        # 冻结资金或冻结持仓
        if side == OrderSide.BUY and price and price > 0:
            freeze_amount = quantity * price * (1 + self.commission_rate)
            account.cash -= freeze_amount
            account.frozen_cash += freeze_amount
        elif side == OrderSide.SELL:
            # 冻结可卖持仓
            if position:
                position.available_quantity -= quantity

        # 生成订单编号
        order_id_str = f"ORD-{datetime.now().strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:8].upper()}"

        # 创建订单记录
        order = Order(
            account_id=account_id,
            strategy_id=strategy_id,
            order_id=order_id_str,
            symbol=symbol,
            symbol_name=symbol_name,
            side=side,
            order_type=order_type,
            price=price if price and price > 0 else None,
            quantity=quantity,
            filled_quantity=0,
            avg_fill_price=None,
            status=OrderStatus.SUBMITTED,
            source=source,
        )
        session.add(order)
        await session.flush()

        logger.info(
            f"订单提交: {order_id_str}, {side_str} {symbol}, "
            f"数量={quantity}, 价格={price}"
        )

        # 市价单立即撮合
        if order_type == OrderType.MARKET and price and price > 0:
            await self._match_order(session, order, price)

        return order

    async def cancel_order(
        self,
        session,
        order_id: int,
    ) -> Order:
        """
        撤销订单

        只有待执行(PENDING)或已提交(SUBMITTED)状态的订单可以撤销。

        Args:
            session: SQLAlchemy AsyncSession
            order_id: 订单数据库 ID

        Returns:
            更新后的 Order 对象

        Raises:
            ValueError: 订单不存在或状态不允许撤销
        """
        from sqlalchemy import select

        result = await session.execute(
            select(Order).where(Order.id == order_id)
        )
        order = result.scalar_one_or_none()

        if not order:
            raise ValueError(f"订单不存在: {order_id}")

        if order.status not in (OrderStatus.PENDING, OrderStatus.SUBMITTED):
            raise ValueError(
                f"订单状态不允许撤销: {order.status.value}，"
                f"只有 pending/submitted 状态可撤销"
            )

        # 获取账户
        account = await self.get_account(session, order.account_id)
        if not account:
            raise ValueError(f"关联账户不存在: {order.account_id}")

        # 解冻资金或释放冻结持仓
        if order.side == OrderSide.BUY:
            # 解冻买入冻结的资金
            unfreeze_amount = (order.quantity * (order.price or 0)) * (1 + self.commission_rate)
            account.frozen_cash = max(0, account.frozen_cash - unfreeze_amount)
            account.cash += unfreeze_amount
        elif order.side == OrderSide.SELL:
            # 释放冻结的持仓
            position_result = await session.execute(
                select(Position).where(
                    Position.account_id == order.account_id,
                    Position.symbol == order.symbol,
                )
            )
            position = position_result.scalar_one_or_none()
            if position:
                position.available_quantity += order.quantity

        # 更新订单状态
        order.status = OrderStatus.CANCELLED
        await session.flush()

        logger.info(f"订单撤销: {order.order_id}, {order.symbol}")
        return order

    # ============================================================
    # 订单撮合
    # ============================================================

    async def match_pending_orders(
        self,
        session,
        account_id: int,
        current_prices: Dict[str, float],
    ) -> List[Order]:
        """
        批量撮合待成交订单

        根据当前价格批量撮合账户中所有待执行的限价单。

        Args:
            session: SQLAlchemy AsyncSession
            account_id: 账户ID
            current_prices: 当前价格字典 {股票代码: 当前价}

        Returns:
            已成交的订单列表
        """
        from sqlalchemy import select

        # 查询所有待执行的限价单
        result = await session.execute(
            select(Order).where(
                Order.account_id == account_id,
                Order.status.in_([OrderStatus.PENDING, OrderStatus.SUBMITTED]),
                Order.order_type == OrderType.LIMIT,
            )
        )
        pending_orders = result.scalars().all()

        filled_orders = []
        for order in pending_orders:
            current_price = current_prices.get(order.symbol)
            if current_price is None:
                continue

            # 判断是否可以成交
            can_fill = False
            if order.side == OrderSide.BUY and order.price and current_price <= order.price:
                # 买入限价单: 当前价 <= 委托价
                can_fill = True
            elif order.side == OrderSide.SELL and order.price and current_price >= order.price:
                # 卖出限价单: 当前价 >= 委托价
                can_fill = True

            if can_fill:
                await self._match_order(session, order, current_price)
                filled_orders.append(order)

        return filled_orders

    async def _match_order(
        self,
        session,
        order: Order,
        fill_price: float,
    ) -> None:
        """
        撮合单个订单

        以指定价格成交订单，更新订单状态、账户资金和持仓。

        Args:
            session: SQLAlchemy AsyncSession
            order: 订单对象
            fill_price: 成交价格
        """
        # 获取账户
        account = await self.get_account(session, order.account_id)
        if not account:
            logger.error(f"撮合失败: 账户不存在 {order.account_id}")
            order.status = OrderStatus.REJECTED
            return

        quantity = order.quantity
        amount = quantity * fill_price
        commission = max(amount * self.commission_rate, self.MIN_COMMISSION)

        # 买入成交
        if order.side == OrderSide.BUY:
            # 计算实际费用
            total_cost = amount + commission

            # 解冻之前冻结的资金
            if order.price:
                frozen_amount = quantity * order.price * (1 + self.commission_rate)
                account.frozen_cash = max(0, account.frozen_cash - frozen_amount)
                account.cash += frozen_amount  # 先解冻到可用

            # 扣除实际费用
            account.cash -= total_cost

            # 更新或创建持仓
            position = await self._get_or_create_position(session, account.id, order)

            # 加权平均成本法更新持仓
            old_total_cost = position.avg_cost * position.total_quantity
            new_total_cost = old_total_cost + amount
            position.total_quantity += quantity
            position.available_quantity += 0  # T+1: 今日买入不可卖
            position.avg_cost = new_total_cost / position.total_quantity if position.total_quantity > 0 else 0
            position.total_cost = new_total_cost
            position.current_price = fill_price
            position.market_value = position.total_quantity * fill_price
            position.unrealized_pnl = (fill_price - position.avg_cost) * position.total_quantity
            position.unrealized_pnl_rate = (
                (fill_price - position.avg_cost) / position.avg_cost * 100
                if position.avg_cost > 0 else 0.0
            )

            # 记录交易历史
            trade = TradeHistory(
                account_id=account.id,
                order_id=order.id,
                trade_id=f"TRD-{uuid.uuid4().hex[:12].upper()}",
                symbol=order.symbol,
                symbol_name=order.symbol_name,
                side=OrderSide.BUY,
                price=fill_price,
                quantity=quantity,
                amount=amount,
                commission=commission,
                tax=0.0,
                transfer_fee=0.0,
                total_fee=commission,
                realized_pnl=0.0,
                source=order.source,
            )
            session.add(trade)

        # 卖出成交
        elif order.side == OrderSide.SELL:
            # 卖出印花税
            tax = amount * self.stamp_tax_rate
            total_fee = commission + tax
            net_amount = amount - total_fee

            # 解冻之前冻结的持仓（已在 place_order 中减少 available_quantity）

            # 更新持仓
            from sqlalchemy import select as _select
            position_result = await session.execute(
                _select(Position).where(
                    Position.account_id == account.id,
                    Position.symbol == order.symbol,
                )
            )
            position = position_result.scalar_one_or_none()

            realized_pnl = 0.0
            if position:
                realized_pnl = (fill_price - position.avg_cost) * quantity - total_fee
                position.total_quantity -= quantity
                position.total_cost = position.avg_cost * position.total_quantity
                position.current_price = fill_price
                position.market_value = position.total_quantity * fill_price
                position.unrealized_pnl = (fill_price - position.avg_cost) * position.total_quantity
                position.unrealized_pnl_rate = (
                    (fill_price - position.avg_cost) / position.avg_cost * 100
                    if position.avg_cost > 0 else 0.0
                )
                position.realized_pnl += realized_pnl

                # 持仓清零时重置成本
                if position.total_quantity <= 0:
                    position.total_quantity = 0
                    position.available_quantity = 0
                    position.avg_cost = 0.0
                    position.total_cost = 0.0
                    position.market_value = 0.0
                    position.unrealized_pnl = 0.0
                    position.unrealized_pnl_rate = 0.0

            # 增加可用资金
            account.cash += net_amount

            # 记录交易历史
            trade = TradeHistory(
                account_id=account.id,
                order_id=order.id,
                trade_id=f"TRD-{uuid.uuid4().hex[:12].upper()}",
                symbol=order.symbol,
                symbol_name=order.symbol_name,
                side=OrderSide.SELL,
                price=fill_price,
                quantity=quantity,
                amount=amount,
                commission=commission,
                tax=tax,
                transfer_fee=0.0,
                total_fee=total_fee,
                realized_pnl=round(realized_pnl, 2),
                source=order.source,
            )
            session.add(trade)

        # 更新订单状态
        order.filled_quantity = quantity
        order.avg_fill_price = fill_price
        order.status = OrderStatus.FILLED
        order.filled_at = datetime.now()

        # 更新账户总资产
        await self.update_account_assets(session, account)

        logger.info(
            f"订单成交: {order.order_id}, {order.side.value} {order.symbol}, "
            f"价格={fill_price:.2f}, 数量={quantity}, 金额={amount:.2f}"
        )

    async def _get_or_create_position(
        self,
        session,
        account_id: int,
        order: Order,
    ) -> Position:
        """
        获取或创建持仓记录

        如果该账户已持有该股票，返回现有持仓；否则创建新持仓。

        Args:
            session: SQLAlchemy AsyncSession
            account_id: 账户ID
            order: 订单对象

        Returns:
            Position 对象
        """
        from sqlalchemy import select

        result = await session.execute(
            select(Position).where(
                Position.account_id == account_id,
                Position.symbol == order.symbol,
            )
        )
        position = result.scalar_one_or_none()

        if not position:
            position = Position(
                account_id=account_id,
                symbol=order.symbol,
                symbol_name=order.symbol_name,
                side=PositionSide.LONG,
                total_quantity=0,
                available_quantity=0,
                avg_cost=0.0,
                total_cost=0.0,
                current_price=0.0,
                market_value=0.0,
                unrealized_pnl=0.0,
                unrealized_pnl_rate=0.0,
                realized_pnl=0.0,
            )
            session.add(position)
            await session.flush()

        return position

    # ============================================================
    # T+1 规则处理
    # ============================================================

    async def apply_t1_rule(self, session, account_id: int) -> int:
        """
        应用 T+1 规则

        在每个交易日开始时调用，将前一交易日买入的持仓转为可卖状态。
        实现方式: 将 total_quantity 减去 available_quantity 的部分转为可卖。

        Args:
            session: SQLAlchemy AsyncSession
            account_id: 账户ID

        Returns:
            更新的持仓记录数
        """
        from sqlalchemy import select

        result = await session.execute(
            select(Position).where(
                Position.account_id == account_id,
                Position.total_quantity > 0,
            )
        )
        positions = result.scalars().all()

        updated_count = 0
        for pos in positions:
            # 不可卖数量 = 总数量 - 可卖数量
            locked_qty = pos.total_quantity - pos.available_quantity
            if locked_qty > 0:
                # 将锁定的持仓释放为可卖
                pos.available_quantity = pos.total_quantity
                updated_count += 1
                logger.debug(
                    f"T+1 释放: {pos.symbol}, 释放数量={locked_qty}, "
                    f"可卖={pos.available_quantity}"
                )

        return updated_count

    # ============================================================
    # 更新持仓价格
    # ============================================================

    async def update_positions_price(
        self,
        session,
        account_id: int,
        current_prices: Dict[str, float],
    ) -> List[Position]:
        """
        更新持仓的最新价格和盈亏

        Args:
            session: SQLAlchemy AsyncSession
            account_id: 账户ID
            current_prices: 当前价格字典 {股票代码: 当前价}

        Returns:
            更新后的持仓列表
        """
        from sqlalchemy import select

        result = await session.execute(
            select(Position).where(
                Position.account_id == account_id,
                Position.total_quantity > 0,
            )
        )
        positions = result.scalars().all()

        for pos in positions:
            price = current_prices.get(pos.symbol)
            if price is not None:
                pos.current_price = price
                pos.market_value = pos.total_quantity * price
                pos.unrealized_pnl = (price - pos.avg_cost) * pos.total_quantity
                pos.unrealized_pnl_rate = (
                    (price - pos.avg_cost) / pos.avg_cost * 100
                    if pos.avg_cost > 0 else 0.0
                )

        # 更新账户总资产
        account = await self.get_account(session, account_id)
        if account:
            await self.update_account_assets(session, account)

        return positions

    # ============================================================
    # 系统重置
    # ============================================================

    async def reset_account(self, session, account_id: int) -> Dict[str, Any]:
        """
        重置模拟交易账户

        清空所有订单、持仓、交易历史，恢复初始资金。
        不影响策略和自定义指标。

        Args:
            session: SQLAlchemy AsyncSession
            account_id: 账户ID

        Returns:
            重置结果摘要

        Raises:
            ValueError: 账户不存在
        """
        from sqlalchemy import select, delete

        # 获取账户
        account = await self.get_account(session, account_id)
        if not account:
            raise ValueError(f"账户不存在: {account_id}")

        # 统计重置前的数据量
        orders_result = await session.execute(
            select(Order).where(Order.account_id == account_id)
        )
        orders_count = len(orders_result.scalars().all())

        positions_result = await session.execute(
            select(Position).where(Position.account_id == account_id)
        )
        positions_count = len(positions_result.scalars().all())

        trades_result = await session.execute(
            select(TradeHistory).where(TradeHistory.account_id == account_id)
        )
        trades_count = len(trades_result.scalars().all())

        # 删除所有订单
        await session.execute(
            delete(Order).where(Order.account_id == account_id)
        )

        # 删除所有持仓
        await session.execute(
            delete(Position).where(Position.account_id == account_id)
        )

        # 删除所有交易历史
        await session.execute(
            delete(TradeHistory).where(TradeHistory.account_id == account_id)
        )

        # 恢复账户初始状态
        account.cash = account.initial_capital
        account.frozen_cash = 0.0
        account.total_assets = account.initial_capital
        account.total_profit = 0.0
        account.total_profit_rate = 0.0

        await session.flush()

        result = {
            "message": f"账户 '{account.name}' 已重置",
            "reset_items": [
                f"清空 {orders_count} 条订单记录",
                f"清空 {positions_count} 条持仓记录",
                f"清空 {trades_count} 条交易历史",
                f"恢复初始资金: {account.initial_capital:.2f} 元",
            ],
        }

        logger.info(f"账户重置完成: {account.name}, 清空订单={orders_count}, 持仓={positions_count}, 历史={trades_count}")
        return result
