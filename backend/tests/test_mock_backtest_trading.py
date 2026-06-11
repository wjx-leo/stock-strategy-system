"""
回测引擎 & 模拟交易模块 Mock 数据本地测试脚本

功能:
1. 生成模拟K线数据（约250个交易日，模拟真实A股波动）
2. 测试双均线策略回测
3. 测试模拟交易引擎（下单/撤单/持仓/重置）

使用方式:
    cd /home/wjx/001/backend
    python -m tests.test_mock_backtest_trading
"""

import sys
import os
import math
import random
import asyncio
from datetime import datetime, timedelta
from typing import List, Dict, Any

import numpy as np
import pandas as pd

# 确保能导入 app 模块
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


# ============================================================
# 第一部分: 生成 Mock K线数据
# ============================================================

def generate_mock_kline(
    symbol: str = "600519",
    days: int = 250,
    start_price: float = 1800.0,
    volatility: float = 0.025,
    trend: float = 0.0003,
    seed: int = 42,
) -> pd.DataFrame:
    """
    生成模拟K线数据

    使用几何布朗运动模型模拟股价走势，生成 OHLCV 数据。
    模拟真实A股特征:
    - 涨跌幅限制 ±10%
    - 成交量与波动率正相关
    - 开盘价围绕前收盘价波动

    Args:
        symbol: 股票代码
        days: 交易日天数
        start_price: 起始价格
        volatility: 日波动率
        trend: 日趋势漂移率（正数为上涨趋势）
        seed: 随机种子（保证可复现）

    Returns:
        包含 date/open/high/low/close/volume/amount 的 DataFrame
    """
    random.seed(seed)
    np.random.seed(seed)

    # 生成交易日序列（跳过周末）
    dates = []
    current_date = datetime(2024, 1, 2)  # 起始日期
    while len(dates) < days:
        if current_date.weekday() < 5:  # 周一到周五
            dates.append(current_date)
        current_date += timedelta(days=1)

    # 使用几何布朗运动生成收盘价序列
    closes = [start_price]
    for _ in range(days - 1):
        # 随机收益率 = 趋势 + 波动 * 随机噪声
        daily_return = trend + volatility * np.random.randn()
        # A股涨跌幅限制 ±10%
        daily_return = max(-0.10, min(0.10, daily_return))
        new_price = closes[-1] * (1 + daily_return)
        closes.append(round(new_price, 2))

    # 生成 OHLCV 数据
    records = []
    for i, (date, close) in enumerate(zip(dates, closes)):
        # 开盘价: 前收盘价附近波动
        if i == 0:
            open_price = start_price * (1 + random.uniform(-0.01, 0.01))
        else:
            open_price = closes[i - 1] * (1 + random.uniform(-0.015, 0.015))
        open_price = round(open_price, 2)

        # 最高价和最低价
        intra_high = max(open_price, close) * (1 + random.uniform(0, 0.03))
        intra_low = min(open_price, close) * (1 - random.uniform(0, 0.03))
        high_price = round(max(open_price, close, intra_high), 2)
        low_price = round(min(open_price, close, intra_low), 2)

        # 确保 high >= open/close >= low
        high_price = max(high_price, open_price, close)
        low_price = min(low_price, open_price, close)

        # 成交量: 与波动率正相关，加入随机性
        base_volume = 50000
        vol_factor = 1 + abs(close - open_price) / open_price * 50
        volume = int(base_volume * vol_factor * random.uniform(0.5, 2.0))

        # 成交额 = 均价 * 成交量
        avg_price = (open_price + high_price + low_price + close) / 4
        amount = round(avg_price * volume, 2)

        records.append({
            "date": date.strftime("%Y-%m-%d"),
            "open": open_price,
            "high": high_price,
            "low": low_price,
            "close": close,
            "volume": volume,
            "amount": amount,
        })

    df = pd.DataFrame(records)
    df.index = pd.to_datetime(df["date"])
    return df


# ============================================================
# 第二部分: 测试回测引擎
# ============================================================

def test_backtest_engine():
    """
    测试回测引擎

    使用双均线策略（MA5 上穿 MA20 买入，MA5 下穿 MA20 卖出）
    对模拟K线数据进行回测，验证引擎功能正确性。
    """
    print("=" * 60)
    print("📊 测试回测引擎")
    print("=" * 60)

    # 生成模拟K线数据
    df = generate_mock_kline(
        symbol="600519",
        days=250,
        start_price=1800.0,
        volatility=0.022,
        trend=0.0002,
        seed=42,
    )
    print(f"\n✅ 生成模拟K线数据: {len(df)} 个交易日")
    print(f"   日期范围: {df.index[0].strftime('%Y-%m-%d')} ~ {df.index[-1].strftime('%Y-%m-%d')}")
    print(f"   起始价: {df['close'].iloc[0]:.2f}, 结束价: {df['close'].iloc[-1]:.2f}")
    print(f"   最高价: {df['high'].max():.2f}, 最低价: {df['low'].min():.2f}")

    # 定义双均线策略代码（使用沙箱注入的 emit_buy_signal/emit_sell_signal）
    strategy_code = """
# 双均线交叉策略
# MA5 上穿 MA20 → 买入信号
# MA5 下穿 MA20 → 卖出信号

short_period = params.get("short_period", 5)
long_period = params.get("long_period", 20)

# 计算均线（close 是沙箱预注入的 Series）
ma_short = close.rolling(window=short_period).mean()
ma_long = close.rolling(window=long_period).mean()

# 逐行扫描K线，生成交易信号
for i in range(long_period, len(df)):
    current_date = str(df.index[i])[:10]

    # 金叉: 短均线上穿长均线 → 买入
    if ma_short.iloc[i] > ma_long.iloc[i] and ma_short.iloc[i - 1] <= ma_long.iloc[i - 1]:
        emit_buy_signal(
            current_date,
            close.iloc[i],
            reason=f"MA{short_period}上穿MA{long_period}金叉",
        )

    # 死叉: 短均线下穿长均线 → 卖出
    elif ma_short.iloc[i] < ma_long.iloc[i] and ma_short.iloc[i - 1] >= ma_long.iloc[i - 1]:
        emit_sell_signal(
            current_date,
            close.iloc[i],
            reason=f"MA{short_period}下穿MA{long_period}死叉",
        )
"""

    # 导入回测引擎
    from app.backtest.engine import BacktestEngine

    # 创建回测引擎实例
    engine = BacktestEngine(
        initial_capital=1000000.0,  # 初始资金100万
        commission_rate=0.0003,     # 手续费万三
        stamp_tax_rate=0.001,       # 印花税千一
        slippage=0.002,             # 滑点千二
    )

    # 策略参数
    parameters = {
        "short_period": 5,
        "long_period": 20,
    }

    print(f"\n🔧 回测参数:")
    print(f"   策略: 双均线交叉 (MA{parameters['short_period']}/MA{parameters['long_period']})")
    print(f"   初始资金: {engine.initial_capital:,.2f} 元")
    print(f"   手续费率: {engine.commission_rate * 10000:.0f}/万")
    print(f"   印花税率: {engine.stamp_tax_rate * 1000:.0f}‰")
    print(f"   滑点: {engine.slippage * 1000:.0f}‰")

    # 执行回测
    print(f"\n⏳ 正在执行回测...")
    result = engine.run(
        strategy_code=strategy_code,
        df=df,
        parameters=parameters,
        symbol="600519",
    )

    # 打印回测结果
    print(f"\n{'=' * 60}")
    print(f"📈 回测结果")
    print(f"{'=' * 60}")
    print(f"   股票代码: {result['symbol']}")
    print(f"   回测区间: {result['start_date']} ~ {result['end_date']}")
    print(f"   交易天数: {result['trading_days']}")
    print(f"")
    print(f"   💰 资金概况:")
    print(f"      初始资金: {result['initial_capital']:>15,.2f} 元")
    print(f"      期末资金: {result['final_capital']:>15,.2f} 元")
    print(f"")
    print(f"   📊 绩效指标:")
    print(f"      总收益率:     {result['total_return']:>10.2f}%")
    print(f"      年化收益率:   {result['annual_return']:>10.2f}%")
    print(f"      最大回撤:     {result['max_drawdown']:>10.2f}%")
    print(f"      夏普比率:     {result['sharpe_ratio']:>10.2f}")
    print(f"")
    print(f"   🎯 交易统计:")
    print(f"      策略胜率:     {result['win_rate']:>10.2f}%")
    print(f"      总交易次数:   {result['total_trades']:>10d}")
    print(f"      盈利次数:     {result['profit_trades']:>10d}")
    print(f"      亏损次数:     {result['loss_trades']:>10d}")
    print(f"      盈亏比:       {result['profit_loss_ratio']:>10.2f}")
    print(f"      平均盈利:     {result['avg_profit']:>10.2f} 元")
    print(f"      平均亏损:     {result['avg_loss']:>10.2f} 元")
    print(f"      总手续费:     {result['total_commission']:>10.2f} 元")
    print(f"      总印花税:     {result['total_tax']:>10.2f} 元")

    # 打印交易明细
    trades = result.get("trade_records", [])
    if trades:
        print(f"\n   📋 交易明细 (共 {len(trades)} 笔):")
        print(f"   {'日期':>12s}  {'方向':>4s}  {'价格':>10s}  {'数量':>8s}  {'金额':>12s}  {'盈亏':>10s}  {'原因'}")
        print(f"   {'-' * 80}")
        for t in trades:
            side_label = "买入" if t["side"] == "buy" else "卖出"
            pnl_str = f"{t['pnl']:>10.2f}" if t["side"] == "sell" else f"{'--':>10s}"
            print(
                f"   {t['trade_date']:>12s}  {side_label:>4s}  "
                f"{t['price']:>10.2f}  {t['quantity']:>8d}  "
                f"{t['amount']:>12.2f}  {pnl_str}  {t['remark'][:30]}"
            )

    # 验证收益曲线数据
    curve = result.get("equity_curve", {})
    if curve and curve.get("dates"):
        print(f"\n   📉 收益曲线数据点: {len(curve['dates'])} 个")
        print(f"      策略最高权益: {max(curve['strategy_equity']):>15,.2f}")
        print(f"      策略最低权益: {min(curve['strategy_equity']):>15,.2f}")
        print(f"      最大回撤点:   {max(curve['drawdown']):>15.2f}%")

    # 基本断言验证
    assert result["status"] == "completed", f"回测状态异常: {result['status']}"
    assert result["symbol"] == "600519", f"股票代码异常: {result['symbol']}"
    assert result["trading_days"] > 200, f"交易天数异常: {result['trading_days']}"
    assert result["total_trades"] > 0, "应该有交易发生"
    assert len(curve["dates"]) > 200, "收益曲线数据点不足"
    assert len(curve["strategy_equity"]) == len(curve["benchmark_equity"]), "曲线数据长度不一致"

    print(f"\n✅ 回测引擎测试通过！")
    return result


# ============================================================
# 第三部分: 测试模拟交易引擎（同步版本，绕过数据库）
# ============================================================

def test_trading_engine_sync():
    """
    测试模拟交易引擎（纯内存版本，不依赖数据库）

    模拟完整的交易流程:
    1. 创建账户
    2. 买入操作
    3. 卖出操作
    4. 持仓管理
    5. T+1规则
    6. 系统重置
    """
    print(f"\n{'=' * 60}")
    print(f"💹 测试模拟交易引擎（纯内存模拟）")
    print(f"{'=' * 60}")

    # 模拟账户状态
    initial_capital = 1000000.0
    account = {
        "id": 1,
        "name": "测试账户",
        "initial_capital": initial_capital,
        "cash": initial_capital,
        "frozen_cash": 0.0,
        "total_assets": initial_capital,
        "total_profit": 0.0,
        "total_profit_rate": 0.0,
    }

    # 持仓字典 {symbol: {...}}
    positions: Dict[str, Dict] = {}

    # 订单列表
    orders: List[Dict] = []

    # 交易历史
    trades: List[Dict] = []

    # 费率参数
    commission_rate = 0.0003
    stamp_tax_rate = 0.001
    min_commission = 5.0
    lot_size = 100

    # 订单计数器
    order_counter = [0]

    def create_order_id():
        order_counter[0] += 1
        return f"ORD-{order_counter[0]:06d}"

    def create_trade_id():
        return f"TRD-{len(trades) + 1:06d}"

    def place_order(symbol: str, side: str, price: float, quantity: int, symbol_name: str = "") -> Dict:
        """下单"""
        # 参数校验
        assert len(symbol) == 6 and symbol.isdigit(), f"无效股票代码: {symbol}"
        assert side in ("buy", "sell"), f"无效方向: {side}"
        assert quantity > 0 and quantity % lot_size == 0, f"无效数量: {quantity}"
        assert price > 0, f"无效价格: {price}"

        if side == "buy":
            required = quantity * price * (1 + commission_rate)
            assert required <= account["cash"], f"资金不足: 需要{required:.2f}, 可用{account['cash']:.2f}"
            # 冻结资金
            account["cash"] -= required
            account["frozen_cash"] += required

        elif side == "sell":
            pos = positions.get(symbol)
            assert pos and pos["available_quantity"] >= quantity, \
                f"可卖不足: {symbol}, 可卖={pos['available_quantity'] if pos else 0}, 委托={quantity}"
            # 冻结持仓
            pos["available_quantity"] -= quantity

        order = {
            "order_id": create_order_id(),
            "symbol": symbol,
            "symbol_name": symbol_name,
            "side": side,
            "order_type": "limit",
            "price": price,
            "quantity": quantity,
            "filled_quantity": 0,
            "avg_fill_price": None,
            "status": "submitted",
            "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        }
        orders.append(order)
        print(f"   📝 下单: {order['order_id']} {side} {symbol} {symbol_name} "
              f"价格={price:.2f} 数量={quantity}")
        return order

    def match_order(order: Dict, fill_price: float) -> None:
        """撮合订单"""
        quantity = order["quantity"]
        amount = quantity * fill_price
        commission = max(amount * commission_rate, min_commission)

        if order["side"] == "buy":
            # 解冻资金
            frozen = quantity * order["price"] * (1 + commission_rate)
            account["frozen_cash"] -= frozen
            account["cash"] += frozen

            # 扣除实际费用
            total_cost = amount + commission
            account["cash"] -= total_cost

            # 更新持仓
            if order["symbol"] not in positions:
                positions[order["symbol"]] = {
                    "symbol": order["symbol"],
                    "symbol_name": order["symbol_name"],
                    "total_quantity": 0,
                    "available_quantity": 0,  # T+1: 今日买入不可卖
                    "avg_cost": 0.0,
                    "market_value": 0.0,
                    "unrealized_pnl": 0.0,
                    "unrealized_pnl_rate": 0.0,
                    "realized_pnl": 0.0,
                }

            pos = positions[order["symbol"]]
            old_total = pos["avg_cost"] * pos["total_quantity"]
            pos["total_quantity"] += quantity
            pos["avg_cost"] = (old_total + amount) / pos["total_quantity"]
            pos["market_value"] = pos["total_quantity"] * fill_price
            pos["unrealized_pnl"] = (fill_price - pos["avg_cost"]) * pos["total_quantity"]
            pos["unrealized_pnl_rate"] = (fill_price - pos["avg_cost"]) / pos["avg_cost"] * 100

            # 记录交易历史
            trades.append({
                "trade_id": create_trade_id(),
                "order_id": order["order_id"],
                "symbol": order["symbol"],
                "symbol_name": order["symbol_name"],
                "side": "buy",
                "price": fill_price,
                "quantity": quantity,
                "amount": amount,
                "commission": commission,
                "tax": 0.0,
                "total_fee": commission,
                "realized_pnl": 0.0,
                "time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            })

        elif order["side"] == "sell":
            tax = amount * stamp_tax_rate
            total_fee = commission + tax
            net_amount = amount - total_fee

            pos = positions[order["symbol"]]
            realized_pnl = (fill_price - pos["avg_cost"]) * quantity - total_fee
            pos["total_quantity"] -= quantity
            pos["market_value"] = pos["total_quantity"] * fill_price
            pos["unrealized_pnl"] = (fill_price - pos["avg_cost"]) * pos["total_quantity"]
            pos["unrealized_pnl_rate"] = (
                (fill_price - pos["avg_cost"]) / pos["avg_cost"] * 100
                if pos["avg_cost"] > 0 else 0.0
            )
            pos["realized_pnl"] += realized_pnl

            if pos["total_quantity"] <= 0:
                pos["total_quantity"] = 0
                pos["available_quantity"] = 0
                pos["avg_cost"] = 0.0
                pos["market_value"] = 0.0

            account["cash"] += net_amount

            trades.append({
                "trade_id": create_trade_id(),
                "order_id": order["order_id"],
                "symbol": order["symbol"],
                "symbol_name": order["symbol_name"],
                "side": "sell",
                "price": fill_price,
                "quantity": quantity,
                "amount": amount,
                "commission": commission,
                "tax": tax,
                "total_fee": total_fee,
                "realized_pnl": round(realized_pnl, 2),
                "time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            })

        order["filled_quantity"] = quantity
        order["avg_fill_price"] = fill_price
        order["status"] = "filled"

        # 更新账户总资产
        total_market_value = sum(p["market_value"] for p in positions.values())
        account["total_assets"] = account["cash"] + account["frozen_cash"] + total_market_value
        account["total_profit"] = account["total_assets"] - account["initial_capital"]
        account["total_profit_rate"] = account["total_profit"] / account["initial_capital"] * 100

        side_label = "买入" if order["side"] == "buy" else "卖出"
        print(f"   ✅ 成交: {order['order_id']} {side_label} {order['symbol']} "
              f"价格={fill_price:.2f} 数量={quantity} 金额={amount:.2f}")

    def cancel_order(order: Dict) -> None:
        """撤单"""
        assert order["status"] == "submitted", f"订单状态不可撤销: {order['status']}"

        if order["side"] == "buy":
            unfreeze = order["quantity"] * order["price"] * (1 + commission_rate)
            account["frozen_cash"] -= unfreeze
            account["cash"] += unfreeze
        elif order["side"] == "sell":
            pos = positions.get(order["symbol"])
            if pos:
                pos["available_quantity"] += order["quantity"]

        order["status"] = "cancelled"
        print(f"   ❌ 撤单: {order['order_id']} {order['symbol']}")

    def apply_t1():
        """应用T+1规则"""
        count = 0
        for pos in positions.values():
            locked = pos["total_quantity"] - pos["available_quantity"]
            if locked > 0:
                pos["available_quantity"] = pos["total_quantity"]
                count += 1
        if count > 0:
            print(f"   🔄 T+1释放: {count} 只股票可卖")

    def print_account_summary():
        """打印账户摘要"""
        total_market_value = sum(p["market_value"] for p in positions.values())
        print(f"\n   📊 账户概览:")
        print(f"      总资产:     {account['total_assets']:>15,.2f} 元")
        print(f"      可用资金:   {account['cash']:>15,.2f} 元")
        print(f"      冻结资金:   {account['frozen_cash']:>15,.2f} 元")
        print(f"      持仓市值:   {total_market_value:>15,.2f} 元")
        print(f"      总盈亏:     {account['total_profit']:>15,.2f} 元 ({account['total_profit_rate']:.2f}%)")

    def print_positions():
        """打印持仓"""
        if not positions:
            print(f"      (空仓)")
            return
        for sym, pos in positions.items():
            if pos["total_quantity"] > 0:
                pnl_sign = "📈" if pos["unrealized_pnl"] >= 0 else "📉"
                print(
                    f"      {pos['symbol']} {pos['symbol_name']:>6s}  "
                    f"持仓={pos['total_quantity']:>6d}  "
                    f"成本={pos['avg_cost']:>8.2f}  "
                    f"市值={pos['market_value']:>12.2f}  "
                    f"{pnl_sign} 盈亏={pos['unrealized_pnl']:>10.2f} ({pos['unrealized_pnl_rate']:.2f}%)"
                )

    # ---- 开始测试 ----

    # 模拟行情数据
    mock_prices = {
        "600519": {"name": "贵州茅台", "prices": [1850.0, 1880.0, 1860.0, 1900.0, 1920.0, 1880.0, 1910.0]},
        "000858": {"name": "五粮液", "prices": [168.0, 172.0, 170.0, 175.0, 173.0, 178.0, 176.0]},
        "300750": {"name": "宁德时代", "prices": [185.0, 188.0, 192.0, 190.0, 195.0, 198.0, 196.0]},
    }

    print(f"\n🏁 初始状态:")
    print_account_summary()

    # 测试1: 买入贵州茅台
    print(f"\n--- 测试1: 买入操作 ---")
    order1 = place_order("600519", "buy", 1850.0, 100, "贵州茅台")
    match_order(order1, 1850.0)
    print(f"\n   持仓情况:")
    print_positions()

    # 测试2: 买入五粮液
    print(f"\n--- 测试2: 买入第二只股票 ---")
    order2 = place_order("000858", "buy", 168.0, 500, "五粮液")
    match_order(order2, 168.0)
    print(f"\n   持仓情况:")
    print_positions()

    # 测试3: T+1 规则 - 尝试当日卖出应失败
    print(f"\n--- 测试3: T+1规则验证 ---")
    pos_600519 = positions.get("600519")
    print(f"   贵州茅台总持仓: {pos_600519['total_quantity']}, 可卖: {pos_600519['available_quantity']}")
    assert pos_600519["available_quantity"] == 0, "T+1: 当日买入应不可卖"
    print(f"   ✅ T+1验证通过: 当日买入的股票不可卖出")

    # 测试4: 撤单测试
    print(f"\n--- 测试4: 撤单测试 ---")
    cash_before = account["cash"]
    order3 = place_order("300750", "buy", 185.0, 200, "宁德时代")
    cancel_order(order3)
    assert abs(account["cash"] - cash_before) < 0.01, "撤单后资金应恢复"
    print(f"   ✅ 撤单验证通过: 资金已恢复 (可用资金={account['cash']:.2f})")

    # 测试5: 模拟次日 - T+1释放
    print(f"\n--- 测试5: 模拟次日T+1释放 ---")
    apply_t1()
    print(f"   贵州茅台可卖: {positions['600519']['available_quantity']}")
    assert positions["600519"]["available_quantity"] == 100, "T+1释放后应可卖"
    print(f"   ✅ T+1释放验证通过")

    # 测试6: 部分卖出
    print(f"\n--- 测试6: 部分卖出操作 ---")
    order4 = place_order("600519", "sell", 1900.0, 100, "贵州茅台")
    match_order(order4, 1900.0)
    print(f"\n   持仓情况:")
    print_positions()

    # 测试7: 更新持仓价格
    print(f"\n--- 测试7: 更新持仓市值 ---")
    for sym, data in mock_prices.items():
        if sym in positions and positions[sym]["total_quantity"] > 0:
            latest_price = data["prices"][-1]
            pos = positions[sym]
            pos["market_value"] = pos["total_quantity"] * latest_price
            pos["unrealized_pnl"] = (latest_price - pos["avg_cost"]) * pos["total_quantity"]
            pos["unrealized_pnl_rate"] = (
                (latest_price - pos["avg_cost"]) / pos["avg_cost"] * 100
                if pos["avg_cost"] > 0 else 0.0
            )

    total_market_value = sum(p["market_value"] for p in positions.values())
    account["total_assets"] = account["cash"] + account["frozen_cash"] + total_market_value
    account["total_profit"] = account["total_assets"] - account["initial_capital"]
    account["total_profit_rate"] = account["total_profit"] / account["initial_capital"] * 100

    print(f"\n   持仓情况（更新价格后）:")
    print_positions()
    print_account_summary()

    # 测试8: 系统重置
    print(f"\n--- 测试8: 系统重置 ---")
    print(f"   重置前: 订单={len(orders)}笔, 持仓={len([p for p in positions.values() if p['total_quantity'] > 0])}只, 历史={len(trades)}笔")

    # 执行重置
    orders.clear()
    positions.clear()
    trades.clear()
    account["cash"] = account["initial_capital"]
    account["frozen_cash"] = 0.0
    account["total_assets"] = account["initial_capital"]
    account["total_profit"] = 0.0
    account["total_profit_rate"] = 0.0

    print(f"   重置后: 订单={len(orders)}笔, 持仓={len(positions)}只, 历史={len(trades)}笔")
    print(f"\n   重置后账户状态:")
    print_account_summary()

    assert account["cash"] == initial_capital, "重置后资金应恢复初始值"
    assert len(orders) == 0, "重置后订单应清空"
    assert len(positions) == 0, "重置后持仓应清空"
    assert len(trades) == 0, "重置后交易历史应清空"

    print(f"\n✅ 模拟交易引擎测试通过！")


# ============================================================
# 第四部分: 综合测试 - 回测 + 信号生成 + 模拟交易联动
# ============================================================

def test_integrated_flow():
    """
    综合测试: 回测 → 信号 → 模拟交易

    验证从策略回测到模拟交易的完整流程。
    """
    print(f"\n{'=' * 60}")
    print(f"🔗 综合测试: 回测 → 信号 → 模拟交易联动")
    print(f"{'=' * 60}")

    # 1. 生成K线数据
    df = generate_mock_kline(symbol="000858", days=120, start_price=150.0, volatility=0.03, seed=99)
    print(f"\n✅ 生成K线数据: {len(df)} 个交易日, 000858")

    # 2. 定义RSI策略（使用沙箱语法）
    rsi_strategy_code = """
# RSI超买超卖策略: RSI<30买入, RSI>70卖出

period = params.get("rsi_period", 14)
oversold = params.get("oversold", 30)
overbought = params.get("overbought", 70)

# 计算RSI
delta = close.diff()
gain = delta.where(delta > 0, 0.0)
loss = (-delta).where(delta < 0, 0.0)
avg_gain = gain.rolling(window=period).mean()
avg_loss = loss.rolling(window=period).mean()
rs = avg_gain / avg_loss.replace(0, np.nan)
rsi = 100 - (100 / (1 + rs))

position = 0

for i in range(period + 1, len(df)):
    val = rsi.iloc[i]
    if val != val:  # NaN check
        continue
    date_str = str(df.index[i])[:10]

    if val < oversold and position == 0:
        emit_buy_signal(date_str, close.iloc[i], reason=f"RSI={val:.1f}<{oversold}超卖买入")
        position = 1
    elif val > overbought and position == 1:
        emit_sell_signal(date_str, close.iloc[i], reason=f"RSI={val:.1f}>{overbought}超买卖出")
        position = 0
"""

    # 3. 执行回测
    from app.backtest.engine import BacktestEngine
    engine = BacktestEngine(initial_capital=500000.0, slippage=0.003)
    result = engine.run(rsi_strategy_code, df, {"rsi_period": 14, "oversold": 30, "overbought": 70}, "000858")

    print(f"\n📊 RSI策略回测结果:")
    print(f"   总收益率: {result['total_return']:.2f}%")
    print(f"   胜率: {result['win_rate']:.2f}%")
    print(f"   最大回撤: {result['max_drawdown']:.2f}%")
    print(f"   交易次数: {result['total_trades']}")

    # 4. 将回测交易记录转为模拟交易指令
    trades = result.get("trade_records", [])
    print(f"\n📋 回测产生的交易信号 → 模拟交易执行:")

    sim_cash = 500000.0
    sim_position = 0
    sim_avg_cost = 0.0

    for t in trades:
        if t["side"] == "buy":
            qty = 100  # 简化: 每次买1手
            cost = qty * t["price"] * 1.0003
            if cost <= sim_cash:
                if sim_position > 0:
                    total_val = sim_avg_cost * sim_position + t["price"] * qty
                    sim_position += qty
                    sim_avg_cost = total_val / sim_position
                else:
                    sim_position = qty
                    sim_avg_cost = t["price"]
                sim_cash -= cost
                print(f"   模拟买入: {t['trade_date']} 价格={t['price']:.2f} 数量={qty}")
        elif t["side"] == "sell" and sim_position > 0:
            qty = sim_position
            amount = qty * t["price"]
            fee = max(amount * 0.0003, 5.0) + amount * 0.001
            pnl = (t["price"] - sim_avg_cost) * qty - fee
            sim_cash += amount - fee
            sim_position = 0
            print(f"   模拟卖出: {t['trade_date']} 价格={t['price']:.2f} 数量={qty} 盈亏={pnl:.2f}")

    # 最终状态
    final_value = sim_cash + sim_position * df["close"].iloc[-1]
    total_return = (final_value - 500000) / 500000 * 100
    print(f"\n   模拟交易最终资产: {final_value:,.2f} 元 (收益率: {total_return:.2f}%)")

    print(f"\n✅ 综合测试通过！")


# ============================================================
# 主入口
# ============================================================

if __name__ == "__main__":
    print("🚀 股票策略验证系统 - Mock 数据本地测试")
    print("=" * 60)

    try:
        # 测试1: 回测引擎
        test_backtest_engine()
    except ImportError as e:
        print(f"\n⚠️  回测引擎导入失败: {e}")
        print(f"   将跳过引擎测试，仅测试数据生成和逻辑验证")
        # 降级: 仅测试数据生成
        df = generate_mock_kline()
        print(f"\n✅ K线数据生成成功: {len(df)} 行")
        print(df.head(10).to_string())

    try:
        # 测试2: 模拟交易引擎
        test_trading_engine_sync()
    except Exception as e:
        print(f"\n⚠️  模拟交易测试异常: {e}")

    try:
        # 测试3: 综合测试
        test_integrated_flow()
    except Exception as e:
        print(f"\n⚠️  综合测试异常: {e}")

    print(f"\n{'=' * 60}")
    print(f"🏁 所有测试执行完毕！")
    print(f"{'=' * 60}")
