"""
模拟交易 API 路由模块

提供模拟交易相关接口:
- 下单/撤单
- 订单列表查询
- 持仓列表查询
- 账户信息查询
- 系统重置(清空所有交易数据)
"""

import uuid
from datetime import datetime
from typing import Optional, Dict, Any, List

from fastapi import APIRouter, HTTPException, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import select, delete
from sqlalchemy.ext.asyncio import AsyncSession
from loguru import logger

from app.core.database import get_session
from app.models.database import (
    Account,
    Order,
    Position,
    TradeHistory,
    OrderSide,
    OrderType,
    OrderStatus,
    PositionSide,
)

from app.data.market.tencent_client import get_tencent_client

# 创建路由器实例
router = APIRouter()

# 默认模拟账户名称
DEFAULT_ACCOUNT_NAME = "默认模拟账户"
DEFAULT_INITIAL_CAPITAL = 1000000.0


# ============================================================
# 请求/响应模型
# ============================================================

class OrderCreateRequest(BaseModel):
    """下单请求模型"""
    symbol: str = Field(..., min_length=6, max_length=6, description="股票代码，如 '600000'")
    side: str = Field(..., description="买卖方向: buy/sell")
    order_type: str = Field("limit", description="订单类型: market/limit")
    price: Optional[float] = Field(None, gt=0, description="委托价格(限价单必填)")
    quantity: int = Field(..., gt=0, description="委托数量(必须为100的整数倍)")
    stop_price: Optional[float] = Field(None, gt=0, description="止损价格")
    take_profit_price: Optional[float] = Field(None, gt=0, description="止盈价格")
    remark: Optional[str] = Field(None, description="备注信息")


# ============================================================
# 辅助函数
# ============================================================

async def _get_or_create_account(session: AsyncSession) -> Account:
    """
    获取或创建默认模拟账户

    如果不存在默认账户则自动创建。
    """
    result = await session.execute(
        select(Account).where(Account.name == DEFAULT_ACCOUNT_NAME)
    )
    account = result.scalar_one_or_none()

    if account is None:
        account = Account(
            name=DEFAULT_ACCOUNT_NAME,
            description="系统默认模拟交易账户",
            initial_capital=DEFAULT_INITIAL_CAPITAL,
            cash=DEFAULT_INITIAL_CAPITAL,
            frozen_cash=0.0,
            total_assets=DEFAULT_INITIAL_CAPITAL,
            total_profit=0.0,
            total_profit_rate=0.0,
            is_active=True,
        )
        session.add(account)
        await session.flush()

    return account


async def _account_to_dict(account: Account, market_value: float = 0.0, session: AsyncSession = None) -> Dict[str, Any]:
    """将账户 ORM 对象转换为字典"""
    # 计算已实现盈亏（从成交历史中汇总）
    realized_pnl_total = 0.0
    if session:
        result = await session.execute(
            select(TradeHistory.realized_pnl).where(TradeHistory.account_id == account.id)
        )
        realized_pnls = result.scalars().all()
        realized_pnl_total = sum(pnl or 0 for pnl in realized_pnls)

    # 计算未实现盈亏（从持仓中汇总）
    unrealized_pnl_total = 0.0
    if session:
        result = await session.execute(
            select(Position.unrealized_pnl).where(Position.account_id == account.id)
        )
        unrealized_pnls = result.scalars().all()
        unrealized_pnl_total = sum(pnl or 0 for pnl in unrealized_pnls)

    total_profit = round(account.cash + market_value - account.initial_capital, 2)

    return {
        "id": account.id,
        "name": account.name,
        "description": account.description,
        "initial_capital": account.initial_capital,
        "cash": round(account.cash, 2),
        "frozen_cash": round(account.frozen_cash, 2),
        "total_assets": round(account.cash + market_value, 2),
        "total_profit": total_profit,
        "total_profit_rate": round(
            (account.cash + market_value - account.initial_capital) / account.initial_capital * 100, 2
        ),
        "market_value": round(market_value, 2),
        "realized_pnl": round(realized_pnl_total, 2),
        "unrealized_pnl": round(unrealized_pnl_total, 2),
        "is_active": account.is_active,
        "created_at": str(account.created_at) if account.created_at else None,
        "updated_at": str(account.updated_at) if account.updated_at else None,
    }


def _order_to_dict(order: Order) -> Dict[str, Any]:
    """将订单 ORM 对象转换为字典"""
    return {
        "id": order.id,
        "account_id": order.account_id,
        "strategy_id": order.strategy_id,
        "order_id": order.order_id,
        "symbol": order.symbol,
        "symbol_name": order.symbol_name,
        "side": order.side.value if order.side else None,
        "order_type": order.order_type.value if order.order_type else None,
        "price": order.price,
        "quantity": order.quantity,
        "filled_quantity": order.filled_quantity,
        "avg_fill_price": order.avg_fill_price,
        "stop_price": order.stop_price,
        "take_profit_price": order.take_profit_price,
        "status": order.status.value if order.status else None,
        "source": order.source,
        "remark": order.remark,
        "created_at": str(order.created_at) if order.created_at else None,
        "updated_at": str(order.updated_at) if order.updated_at else None,
        "filled_at": str(order.filled_at) if order.filled_at else None,
    }


def _position_to_dict(position: Position) -> Dict[str, Any]:
    """将持仓 ORM 对象转换为字典"""
    return {
        "id": position.id,
        "account_id": position.account_id,
        "symbol": position.symbol,
        "symbol_name": position.symbol_name,
        "side": position.side.value if position.side else None,
        "total_quantity": position.total_quantity,
        "available_quantity": position.available_quantity,
        "avg_cost": round(position.avg_cost, 4),
        "total_cost": round(position.total_cost, 2),
        "current_price": round(position.current_price, 2),
        "market_value": round(position.market_value, 2),
        "unrealized_pnl": round(position.unrealized_pnl, 2),
        "unrealized_pnl_rate": round(position.unrealized_pnl_rate, 2),
        "realized_pnl": round(position.realized_pnl, 2),
        "created_at": str(position.created_at) if position.created_at else None,
        "updated_at": str(position.updated_at) if position.updated_at else None,
    }


async def _update_account_assets(session: AsyncSession, account: Account) -> float:
    """
    更新账户总资产和持仓市值

    获取所有持仓的最新价格，重新计算持仓市值和账户总资产。

    Returns:
        总持仓市值
    """
    # 查询所有持仓
    result = await session.execute(
        select(Position).where(Position.account_id == account.id)
    )
    positions = result.scalars().all()

    total_market_value = 0.0

    if positions:
        # 获取最新行情价格
        symbols = [p.symbol for p in positions]
        try:
            client = get_tencent_client()
            quotes = client.tencent_quote(symbols)
            quote_map = {}
            if quotes:
                for q in quotes:
                    quote_map[q.get("code", "")] = q
        except Exception as e:
            logger.warning(f"获取持仓最新价格失败: {e}")
            quote_map = {}

        # 更新每个持仓的市值
        for pos in positions:
            quote = quote_map.get(pos.symbol, {})
            current_price = quote.get("price", pos.current_price)

            if current_price > 0:
                pos.current_price = current_price
                pos.market_value = current_price * pos.total_quantity
                pos.unrealized_pnl = pos.market_value - pos.total_cost
                pos.unrealized_pnl_rate = (
                    (pos.unrealized_pnl / pos.total_cost * 100) if pos.total_cost > 0 else 0
                )

            total_market_value += pos.market_value

    # 更新账户总资产
    account.total_assets = account.cash + total_market_value

    return total_market_value


# ============================================================
# API 路由定义
# ============================================================

@router.post("/order", summary="下单")
async def place_order(
    request: OrderCreateRequest,
    session: AsyncSession = Depends(get_session),
):
    """
    模拟下单接口

    提交买入或卖出委托订单。
    对于限价单，系统会立即模拟成交(简化处理)。

    Args:
        request: 下单请求参数
        session: 数据库会话
    """
    try:
        # 参数校验
        if request.side not in ("buy", "sell"):
            raise HTTPException(status_code=400, detail="无效的买卖方向，必须为 buy 或 sell")

        if request.order_type not in ("market", "limit", "stop", "stop_limit"):
            raise HTTPException(status_code=400, detail="无效的订单类型")

        if request.order_type == "limit" and request.price is None:
            raise HTTPException(status_code=400, detail="限价单必须指定委托价格")

        if request.quantity % 100 != 0:
            raise HTTPException(status_code=400, detail="委托数量必须为100的整数倍")

        # 获取或创建默认账户
        account = await _get_or_create_account(session)

        # 获取股票最新价格
        client = get_tencent_client()
        quote = client.get_single_quote(request.symbol)

        if quote is None:
            raise HTTPException(
                status_code=404,
                detail=f"未找到股票 {request.symbol} 的行情数据，无法下单"
            )

        stock_name = quote.get("name", "")
        latest_price = quote.get("price", 0)

        # 判断限价单是否可以立即成交
        can_fill_now = False
        if request.order_type == "market":
            # 市价单立即成交，加0.1%滑点
            fill_price = latest_price * (1 + 0.001)
            can_fill_now = True
        elif request.order_type == "limit":
            # 限价单：检查价格条件
            if request.side == "buy":
                # 买入限价：当前价 ≤ 委托价 → 可成交
                can_fill_now = latest_price <= request.price
            else:
                # 卖出限价：当前价 ≥ 委托价 → 可成交
                can_fill_now = latest_price >= request.price
            fill_price = request.price if can_fill_now else request.price
        else:
            fill_price = request.price or latest_price
            can_fill_now = True

        fill_price = round(fill_price, 2)

        # 计算委托金额
        order_amount = fill_price * request.quantity

        # 买入时检查资金是否充足
        if request.side == "buy":
            commission = order_amount * 0.0003  # 佣金万三
            total_cost = order_amount + commission
            if account.cash < total_cost:
                raise HTTPException(
                    status_code=400,
                    detail=f"可用资金不足。需要 {total_cost:.2f} 元，可用 {account.cash:.2f} 元"
                )
        else:
            # 卖出时检查持仓是否充足
            pos_result = await session.execute(
                select(Position).where(
                    Position.account_id == account.id,
                    Position.symbol == request.symbol,
                )
            )
            position = pos_result.scalar_one_or_none()

            if position is None or position.available_quantity < request.quantity:
                available = position.available_quantity if position else 0
                raise HTTPException(
                    status_code=400,
                    detail=f"可卖数量不足。需要 {request.quantity} 股，可卖 {available} 股"
                )

        # 计算手续费
        commission = round(order_amount * 0.0003, 2)  # 佣金万三
        tax = round(order_amount * 0.001, 2) if request.side == "sell" else 0.0  # 印花税(卖出千一)
        transfer_fee = round(order_amount * 0.00001, 2)  # 过户费十万分之一
        total_fee = round(commission + tax + transfer_fee, 2)

        # 生成订单编号
        order_id_str = f"SIM{datetime.now().strftime('%Y%m%d%H%M%S')}{uuid.uuid4().hex[:6].upper()}"

        # 根据是否立即成交设置订单状态
        if can_fill_now:
            order_status = OrderStatus.FILLED
            filled_quantity = request.quantity
            filled_at = datetime.now()
        else:
            order_status = OrderStatus.PENDING
            filled_quantity = 0
            filled_at = None

        # 创建订单记录
        order = Order(
            account_id=account.id,
            order_id=order_id_str,
            symbol=request.symbol,
            symbol_name=stock_name,
            side=OrderSide(request.side),
            order_type=OrderType(request.order_type),
            price=request.price,
            quantity=request.quantity,
            filled_quantity=filled_quantity,
            avg_fill_price=fill_price if can_fill_now else None,
            stop_price=request.stop_price,
            take_profit_price=request.take_profit_price,
            status=order_status,
            source="manual",
            remark=request.remark,
            filled_at=filled_at,
        )
        session.add(order)
        await session.flush()

        # 如果是挂单（未立即成交），冻结资金或持仓后返回
        if not can_fill_now:
            if request.side == "buy":
                # 买入挂单：冻结资金
                account.cash -= order_amount
                account.frozen_cash += order_amount
            # 卖出挂单不需要冻结（持仓已检查）
            await session.flush()
            return {
                "code": 200,
                "message": f"限价单已挂单，等待价格达到 {fill_price}",
                "data": _order_to_dict(order),
            }

        # 立即成交：创建成交记录
        trade_id_str = f"T{datetime.now().strftime('%Y%m%d%H%M%S')}{uuid.uuid4().hex[:6].upper()}"
        trade = TradeHistory(
            account_id=account.id,
            order_id=order.id,
            trade_id=trade_id_str,
            symbol=request.symbol,
            symbol_name=stock_name,
            side=OrderSide(request.side),
            price=fill_price,
            quantity=request.quantity,
            amount=order_amount,
            commission=commission,
            tax=tax,
            transfer_fee=transfer_fee,
            total_fee=total_fee,
            realized_pnl=0.0,
            source="manual",
        )
        session.add(trade)

        # 更新持仓
        if request.side == "buy":
            # 买入: 扣减资金，增加持仓
            account.cash -= (order_amount + total_fee)
            account.frozen_cash = 0.0

            # 查找已有持仓
            pos_result = await session.execute(
                select(Position).where(
                    Position.account_id == account.id,
                    Position.symbol == request.symbol,
                )
            )
            existing_pos = pos_result.scalar_one_or_none()

            if existing_pos:
                # 更新持仓均价和数量（含交易费用）
                total_cost_old = existing_pos.total_cost
                total_quantity_new = existing_pos.total_quantity + request.quantity
                existing_pos.avg_cost = (total_cost_old + order_amount + total_fee) / total_quantity_new
                existing_pos.total_quantity = total_quantity_new
                existing_pos.available_quantity = total_quantity_new  # A股T+1, 简化处理
                existing_pos.total_cost = existing_pos.avg_cost * total_quantity_new
                existing_pos.current_price = fill_price
                existing_pos.market_value = fill_price * total_quantity_new
                existing_pos.unrealized_pnl = existing_pos.market_value - existing_pos.total_cost
                existing_pos.unrealized_pnl_rate = (
                    (existing_pos.unrealized_pnl / existing_pos.total_cost * 100)
                    if existing_pos.total_cost > 0 else 0
                )
            else:
                # 创建新持仓（含交易费用）
                new_pos = Position(
                    account_id=account.id,
                    symbol=request.symbol,
                    symbol_name=stock_name,
                    side=PositionSide.LONG,
                    total_quantity=request.quantity,
                    available_quantity=request.quantity,
                    avg_cost=fill_price + total_fee / request.quantity,
                    total_cost=order_amount + total_fee,
                    current_price=fill_price,
                    market_value=order_amount,
                    unrealized_pnl=-(total_fee),  # 买入即扣费，显示为负
                    unrealized_pnl_rate=round(-(total_fee) / (order_amount + total_fee) * 100, 2),
                    realized_pnl=0.0,
                )
                session.add(new_pos)

        else:
            # 卖出: 增加资金，减少持仓
            account.cash += (order_amount - total_fee)

            # 更新持仓
            pos_result = await session.execute(
                select(Position).where(
                    Position.account_id == account.id,
                    Position.symbol == request.symbol,
                )
            )
            existing_pos = pos_result.scalar_one_or_none()

            if existing_pos:
                # 计算已实现盈亏
                realized_pnl = (fill_price - existing_pos.avg_cost) * request.quantity - total_fee
                trade.realized_pnl = round(realized_pnl, 2)

                existing_pos.total_quantity -= request.quantity
                existing_pos.available_quantity -= request.quantity
                existing_pos.realized_pnl += realized_pnl

                if existing_pos.total_quantity <= 0:
                    # 清仓，删除持仓记录
                    await session.delete(existing_pos)
                else:
                    existing_pos.total_cost = existing_pos.avg_cost * existing_pos.total_quantity
                    existing_pos.market_value = fill_price * existing_pos.total_quantity
                    existing_pos.unrealized_pnl = existing_pos.market_value - existing_pos.total_cost
                    existing_pos.unrealized_pnl_rate = (
                        (existing_pos.unrealized_pnl / existing_pos.total_cost * 100)
                        if existing_pos.total_cost > 0 else 0
                    )

        await session.flush()

        return {
            "code": 200,
            "message": "下单成功",
            "data": _order_to_dict(order),
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"下单异常: {e}")
        raise HTTPException(status_code=500, detail=f"下单失败: {str(e)}")


@router.delete("/order/{order_id}", summary="撤单")
async def cancel_order(
    order_id: int,
    session: AsyncSession = Depends(get_session),
):
    """
    撤销订单

    仅支持撤销待执行或已提交状态的订单。

    Args:
        order_id: 订单数据库ID
        session: 数据库会话
    """
    try:
        result = await session.execute(
            select(Order).where(Order.id == order_id)
        )
        order = result.scalar_one_or_none()

        if order is None:
            raise HTTPException(status_code=404, detail=f"未找到订单 ID={order_id}")

        # 仅允许撤销待执行/已提交的订单
        if order.status not in (OrderStatus.PENDING, OrderStatus.SUBMITTED):
            raise HTTPException(
                status_code=400,
                detail=f"订单状态为 {order.status.value}，无法撤销"
            )

        # 更新订单状态
        order.status = OrderStatus.CANCELLED

        # 解冻资金
        account_result = await session.execute(
            select(Account).where(Account.id == order.account_id)
        )
        account = account_result.scalar_one_or_none()
        if account and order.price:
            frozen_amount = order.price * order.quantity
            account.frozen_cash = max(0, account.frozen_cash - frozen_amount)

        await session.flush()

        return {
            "code": 200,
            "message": "撤单成功",
            "data": _order_to_dict(order),
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"撤单异常: order_id={order_id}, error={e}")
        raise HTTPException(status_code=500, detail=f"撤单失败: {str(e)}")


async def _check_pending_orders(session: AsyncSession, account: Account):
    """
    检查并执行待成交的限价单

    遍历所有 PENDING 状态的订单，检查当前价格是否满足成交条件：
    - 买入限价：当前价 ≤ 委托价 → 成交
    - 卖出限价：当前价 ≥ 委托价 → 成交
    """
    result = await session.execute(
        select(Order).where(
            Order.account_id == account.id,
            Order.status == OrderStatus.PENDING,
        )
    )
    pending_orders = result.scalars().all()

    if not pending_orders:
        return

    # 获取所有相关股票的最新价格
    symbols = list(set(o.symbol for o in pending_orders))
    client = get_tencent_client()
    quote_map = {}
    try:
        for symbol in symbols:
            quote = client.get_single_quote(symbol)
            if quote:
                quote_map[symbol] = quote
    except Exception as e:
        logger.warning(f"获取挂单股票行情失败: {e}")
        return

    for order in pending_orders:
        quote = quote_map.get(order.symbol)
        if not quote:
            continue

        latest_price = quote.get("price", 0)
        if latest_price <= 0:
            continue

        # 判断是否满足成交条件
        should_fill = False
        if order.side == OrderSide.BUY and latest_price <= order.price:
            should_fill = True
        elif order.side == OrderSide.SELL and latest_price >= order.price:
            should_fill = True

        if should_fill:
            fill_price = order.price
            order_amount = fill_price * order.quantity

            # 计算手续费
            commission = round(order_amount * 0.0003, 2)
            tax = round(order_amount * 0.001, 2) if order.side == OrderSide.SELL else 0.0
            transfer_fee = round(order_amount * 0.00001, 2)
            total_fee = round(commission + tax + transfer_fee, 2)

            # 更新订单状态
            order.status = OrderStatus.FILLED
            order.filled_quantity = order.quantity
            order.avg_fill_price = fill_price
            order.filled_at = datetime.now()

            # 创建成交记录
            trade_id_str = f"T{datetime.now().strftime('%Y%m%d%H%M%S')}{uuid.uuid4().hex[:6].upper()}"
            trade = TradeHistory(
                account_id=account.id,
                order_id=order.id,
                trade_id=trade_id_str,
                symbol=order.symbol,
                symbol_name=order.symbol_name,
                side=order.side,
                price=fill_price,
                quantity=order.quantity,
                amount=order_amount,
                commission=commission,
                tax=tax,
                transfer_fee=transfer_fee,
                total_fee=total_fee,
                realized_pnl=0.0,
                source="auto",
            )
            session.add(trade)

            if order.side == OrderSide.BUY:
                # 买入成交：解冻资金并扣除
                account.frozen_cash = max(0, account.frozen_cash - order_amount)
                account.cash -= total_fee  # 扣除手续费

                # 更新持仓
                pos_result = await session.execute(
                    select(Position).where(
                        Position.account_id == account.id,
                        Position.symbol == order.symbol,
                    )
                )
                existing_pos = pos_result.scalar_one_or_none()

                if existing_pos:
                    total_cost_old = existing_pos.total_cost
                    total_quantity_new = existing_pos.total_quantity + order.quantity
                    existing_pos.avg_cost = (total_cost_old + order_amount + total_fee) / total_quantity_new
                    existing_pos.total_quantity = total_quantity_new
                    existing_pos.available_quantity = total_quantity_new
                    existing_pos.total_cost = existing_pos.avg_cost * total_quantity_new
                    existing_pos.current_price = fill_price
                    existing_pos.market_value = fill_price * total_quantity_new
                    existing_pos.unrealized_pnl = existing_pos.market_value - existing_pos.total_cost
                    existing_pos.unrealized_pnl_rate = (
                        (existing_pos.unrealized_pnl / existing_pos.total_cost * 100)
                        if existing_pos.total_cost > 0 else 0
                    )
                else:
                    new_pos = Position(
                        account_id=account.id,
                        symbol=order.symbol,
                        symbol_name=order.symbol_name,
                        side=PositionSide.LONG,
                        total_quantity=order.quantity,
                        available_quantity=order.quantity,
                        avg_cost=fill_price + total_fee / order.quantity,
                        total_cost=order_amount + total_fee,
                        current_price=fill_price,
                        market_value=order_amount,
                        unrealized_pnl=-(total_fee),
                        unrealized_pnl_rate=round(-(total_fee) / (order_amount + total_fee) * 100, 2),
                        realized_pnl=0.0,
                    )
                    session.add(new_pos)
            else:
                # 卖出成交
                account.cash += (order_amount - total_fee)

                pos_result = await session.execute(
                    select(Position).where(
                        Position.account_id == account.id,
                        Position.symbol == order.symbol,
                    )
                )
                existing_pos = pos_result.scalar_one_or_none()

                if existing_pos:
                    realized_pnl = (fill_price - existing_pos.avg_cost) * order.quantity - total_fee
                    trade.realized_pnl = round(realized_pnl, 2)

                    existing_pos.total_quantity -= order.quantity
                    existing_pos.available_quantity -= order.quantity
                    existing_pos.realized_pnl += realized_pnl

                    if existing_pos.total_quantity <= 0:
                        await session.delete(existing_pos)
                    else:
                        existing_pos.total_cost = existing_pos.avg_cost * existing_pos.total_quantity
                        existing_pos.market_value = fill_price * existing_pos.total_quantity
                        existing_pos.unrealized_pnl = existing_pos.market_value - existing_pos.total_cost
                        existing_pos.unrealized_pnl_rate = (
                            (existing_pos.unrealized_pnl / existing_pos.total_cost * 100)
                            if existing_pos.total_cost > 0 else 0
                        )

            logger.info(f"限价单自动成交: {order.symbol} {order.side.value} {order.quantity}股 @ {fill_price}")

    await session.flush()


@router.get("/orders", summary="获取订单列表")
async def list_orders(
    status: Optional[str] = Query(None, description="按订单状态筛选"),
    limit: int = Query(50, description="返回数量限制", ge=1, le=200),
    session: AsyncSession = Depends(get_session),
):
    """
    获取订单列表

    按下单时间降序返回订单记录。自动检查挂单是否满足成交条件。
    """
    try:
        # 获取默认账户
        account = await _get_or_create_account(session)

        # 自动检查并执行待成交的限价单
        await _check_pending_orders(session, account)

        stmt = (
            select(Order)
            .where(Order.account_id == account.id)
            .order_by(Order.created_at.desc())
            .limit(limit)
        )

        if status:
            try:
                status_enum = OrderStatus(status)
                stmt = stmt.where(Order.status == status_enum)
            except ValueError:
                raise HTTPException(status_code=400, detail=f"无效的订单状态: {status}")

        result = await session.execute(stmt)
        orders = result.scalars().all()

        items = [_order_to_dict(o) for o in orders]

        return {
            "code": 200,
            "message": "获取成功",
            "data": items,
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"获取订单列表异常: {e}")
        raise HTTPException(status_code=500, detail=f"获取订单列表失败: {str(e)}")


@router.get("/positions", summary="获取持仓列表")
async def list_positions(
    session: AsyncSession = Depends(get_session),
):
    """
    获取当前持仓列表

    返回所有持仓的详细信息，包含最新市值和盈亏数据。自动检查挂单是否满足成交条件。
    """
    try:
        # 获取默认账户
        account = await _get_or_create_account(session)

        # 自动检查并执行待成交的限价单
        await _check_pending_orders(session, account)

        # 更新持仓市值
        await _update_account_assets(session, account)
        await session.flush()

        # 查询持仓列表
        result = await session.execute(
            select(Position)
            .where(Position.account_id == account.id)
            .order_by(Position.market_value.desc())
        )
        positions = result.scalars().all()

        items = [_position_to_dict(p) for p in positions]

        return {
            "code": 200,
            "message": "获取成功",
            "data": items,
        }

    except Exception as e:
        logger.error(f"获取持仓列表异常: {e}")
        raise HTTPException(status_code=500, detail=f"获取持仓列表失败: {str(e)}")


@router.get("/account", summary="获取账户信息")
async def get_account_info(
    session: AsyncSession = Depends(get_session),
):
    """
    获取模拟交易账户信息

    包含总资产、可用资金、持仓市值、总盈亏等。自动检查挂单是否满足成交条件。
    """
    try:
        # 获取默认账户
        account = await _get_or_create_account(session)

        # 自动检查并执行待成交的限价单
        await _check_pending_orders(session, account)

        # 更新持仓市值
        market_value = await _update_account_assets(session, account)
        await session.flush()

        return {
            "code": 200,
            "message": "获取成功",
            "data": await _account_to_dict(account, market_value, session),
        }

    except Exception as e:
        logger.error(f"获取账户信息异常: {e}")
        raise HTTPException(status_code=500, detail=f"获取账户信息失败: {str(e)}")


@router.get("/history", summary="获取成交历史")
async def get_trade_history(
    limit: int = Query(50, description="返回数量限制", ge=1, le=200),
    session: AsyncSession = Depends(get_session),
):
    """
    获取成交历史记录

    按成交时间降序返回。
    """
    try:
        account = await _get_or_create_account(session)

        result = await session.execute(
            select(TradeHistory)
            .where(TradeHistory.account_id == account.id)
            .order_by(TradeHistory.traded_at.desc())
            .limit(limit)
        )
        trades = result.scalars().all()

        items = []
        for trade in trades:
            items.append({
                "id": trade.id,
                "account_id": trade.account_id,
                "order_id": trade.order_id,
                "trade_id": trade.trade_id,
                "symbol": trade.symbol,
                "symbol_name": trade.symbol_name,
                "side": trade.side.value if trade.side else None,
                "price": trade.price,
                "quantity": trade.quantity,
                "amount": trade.amount,
                "commission": trade.commission,
                "tax": trade.tax,
                "transfer_fee": trade.transfer_fee,
                "total_fee": trade.total_fee,
                "realized_pnl": trade.realized_pnl,
                "source": trade.source,
                "traded_at": str(trade.traded_at) if trade.traded_at else None,
            })

        return {
            "code": 200,
            "message": "获取成功",
            "data": items,
        }

    except Exception as e:
        logger.error(f"获取成交历史异常: {e}")
        raise HTTPException(status_code=500, detail=f"获取成交历史失败: {str(e)}")


@router.post("/reset", summary="系统重置")
async def reset_trading_system(
    session: AsyncSession = Depends(get_session),
):
    """
    重置模拟交易系统

    清空所有订单、持仓、成交记录，重置账户资金至初始值。
    此操作不可逆！
    """
    try:
        # 获取默认账户
        account = await _get_or_create_account(session)
        account_id = account.id

        # 删除成交记录
        await session.execute(
            delete(TradeHistory).where(TradeHistory.account_id == account_id)
        )

        # 删除订单记录
        await session.execute(
            delete(Order).where(Order.account_id == account_id)
        )

        # 删除持仓记录
        await session.execute(
            delete(Position).where(Position.account_id == account_id)
        )

        # 重置账户资金
        account.cash = account.initial_capital
        account.frozen_cash = 0.0
        account.total_assets = account.initial_capital
        account.total_profit = 0.0
        account.total_profit_rate = 0.0

        await session.flush()

        return {
            "code": 200,
            "message": "重置成功",
            "data": await _account_to_dict(account, 0.0, session),
        }

    except Exception as e:
        logger.error(f"系统重置异常: {e}")
        raise HTTPException(status_code=500, detail=f"系统重置失败: {str(e)}")
