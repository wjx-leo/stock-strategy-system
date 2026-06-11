"""
回测引擎模块

实现事件驱动的策略回测框架，支持:
- 通过策略信号模拟交易执行
- 计算核心绩效指标: 胜率、收益率、年化收益率、最大回撤、夏普比率、盈亏比
- 生成收益曲线数据（策略曲线 + 基准曲线）
- 记录交易明细

回测参数:
- 股票代码、时间范围、初始资金
- 手续费率、印花税率、滑点
"""

import math
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
from loguru import logger

from app.strategies.engine import StrategyEngine, TradeSignal


# ============================================================
# 数据结构定义
# ============================================================

@dataclass
class BacktestTrade:
    """
    回测交易记录

    记录回测过程中每笔交易的详细信息。
    """
    trade_date: str          # 交易日期
    side: str                # 买卖方向: "buy" / "sell"
    price: float             # 成交价格（含滑点）
    quantity: int            # 成交数量（股数）
    amount: float            # 成交金额
    commission: float        # 佣金
    tax: float               # 印花税
    slippage_cost: float     # 滑点成本
    total_cost: float        # 总交易成本
    pnl: float = 0.0        # 本次盈亏（卖出时计算）
    pnl_rate: float = 0.0   # 本次盈亏比例(%)
    remark: str = ""         # 备注


@dataclass
class DailyEquity:
    """
    每日权益记录

    记录每个交易日的权益数据，用于绘制收益曲线。
    """
    date: str                # 日期
    cash: float              # 可用现金
    position_value: float    # 持仓市值
    total_equity: float      # 总权益
    daily_return: float      # 当日收益率
    cumulative_return: float # 累计收益率
    benchmark_return: float  # 基准累计收益率
    drawdown: float          # 当前回撤幅度


# ============================================================
# 回测引擎
# ============================================================

class BacktestEngine:
    """
    事件驱动回测引擎

    按时间顺序逐日处理 K线数据，根据策略信号执行交易，
    记录每日权益变化，最终计算绩效指标。

    使用示例:
        engine = BacktestEngine(initial_capital=1000000)
        result = engine.run(strategy_code, df, parameters)
    """

    # A 股最小交易单位（1手 = 100股）
    LOT_SIZE = 100

    # 最小佣金（不足5元按5元收取）
    MIN_COMMISSION = 5.0

    def __init__(
        self,
        initial_capital: float = 1000000.0,
        commission_rate: float = 0.0003,
        stamp_tax_rate: float = 0.001,
        slippage: float = 0.002,
        lot_size: int = 100,
    ):
        """
        初始化回测引擎

        Args:
            initial_capital: 初始资金（元），默认 100 万
            commission_rate: 交易手续费率，默认万三
            stamp_tax_rate: 卖出印花税率，默认千一
            slippage: 滑点比例，默认千二
            lot_size: 最小交易单位，默认 100 股
        """
        self.initial_capital = initial_capital
        self.commission_rate = commission_rate
        self.stamp_tax_rate = stamp_tax_rate
        self.slippage = slippage
        self.lot_size = lot_size

        # 策略执行引擎
        self._strategy_engine = StrategyEngine(timeout=120)

        # ---- 回测运行时状态 ----
        self._cash: float = 0.0           # 可用现金
        self._position_qty: int = 0       # 持仓数量（股）
        self._avg_cost: float = 0.0       # 持仓成本价
        self._trades: List[BacktestTrade] = []        # 交易记录
        self._daily_equity: List[DailyEquity] = []    # 每日权益记录

    def run(
        self,
        strategy_code: str,
        df: pd.DataFrame,
        parameters: Optional[Dict[str, Any]] = None,
        symbol: str = "",
    ) -> Dict[str, Any]:
        """
        执行回测

        完整流程:
        1. 执行策略代码，生成交易信号
        2. 按时间顺序处理信号，模拟交易
        3. 记录每日权益变化
        4. 计算绩效指标
        5. 生成收益曲线

        Args:
            strategy_code: 策略 Python 代码
            df: K线数据 DataFrame（必须包含 date/open/high/low/close/volume 列）
            parameters: 策略参数
            symbol: 股票代码（用于记录）

        Returns:
            回测结果字典，包含所有绩效指标和交易明细
        """
        # 重置回测状态
        self._reset()

        # 校验输入数据
        df = self._prepare_data(df)
        if df.empty:
            raise ValueError("K线数据为空，无法执行回测")

        logger.info(
            f"开始回测: symbol={symbol}, "
            f"时间范围={df.index[0]} ~ {df.index[-1]}, "
            f"数据行数={len(df)}, "
            f"初始资金={self.initial_capital:.2f}"
        )

        # 第一步: 执行策略，获取交易信号
        try:
            signals = self._strategy_engine.execute(
                code=strategy_code,
                df=df,
                parameters=parameters or {},
            )
        except Exception as e:
            logger.error(f"策略执行失败: {str(e)}")
            return self._build_error_result(str(e))

        logger.info(f"策略生成 {len(signals)} 个交易信号")

        # 分别统计买入和卖出信号数量，方便调试
        buy_count = sum(1 for s in signals if s.side == "buy")
        sell_count = sum(1 for s in signals if s.side == "sell")
        logger.info(f"买入信号: {buy_count} 个, 卖出信号: {sell_count} 个")

        # 第二步: 按时间顺序处理信号
        signal_map = self._map_signals_to_dates(signals)

        # 记录信号日期匹配情况（用于调试）
        if signal_map:
            sample_signal_dates = sorted(signal_map.keys())[:5]
            sample_df_dates = [str(df.index[i])[:10] for i in range(min(5, len(df)))]
            logger.info(f"信号日期样例: {sample_signal_dates}")
            logger.info(f"数据日期样例: {sample_df_dates}")

        matched_signal_count = 0

        for i in range(len(df)):
            row = df.iloc[i]
            current_date = str(df.index[i])
            close_price = float(row["close"])

            # 处理当日信号（统一取日期部分前10位进行匹配）
            date_key = current_date[:10]
            if date_key in signal_map:
                matched_signal_count += len(signal_map[date_key])
                for sig in signal_map[date_key]:
                    self._process_signal(sig, close_price)

            # 记录当日权益
            position_value = self._position_qty * close_price
            total_equity = self._cash + position_value
            daily_return = 0.0
            if len(self._daily_equity) > 0:
                prev_equity = self._daily_equity[-1].total_equity
                if prev_equity > 0:
                    daily_return = (total_equity - prev_equity) / prev_equity

            cumulative_return = (total_equity - self.initial_capital) / self.initial_capital

            # 计算基准收益率（买入持有策略）
            first_close = float(df.iloc[0]["close"])
            benchmark_return = (close_price - first_close) / first_close if first_close > 0 else 0.0

            # 计算回撤
            peak = max(
                (eq.total_equity for eq in self._daily_equity),
                default=total_equity
            )
            peak = max(peak, total_equity)
            drawdown = (peak - total_equity) / peak if peak > 0 else 0.0

            self._daily_equity.append(DailyEquity(
                date=current_date,
                cash=self._cash,
                position_value=position_value,
                total_equity=total_equity,
                daily_return=daily_return,
                cumulative_return=cumulative_return,
                benchmark_return=benchmark_return,
                drawdown=drawdown,
            ))

        # 第三步: 计算绩效指标
        logger.info(f"信号匹配完成: 共匹配 {matched_signal_count} 个信号")

        # 记录交易统计
        buy_trades_count = len([t for t in self._trades if t.side == "buy"])
        sell_trades_count = len([t for t in self._trades if t.side == "sell"])
        logger.info(f"实际成交: 买入 {buy_trades_count} 笔, 卖出 {sell_trades_count} 笔")

        result = self._calculate_metrics(symbol, df, parameters)
        logger.info(
            f"回测完成: 总收益率={result['total_return']:.2f}%, "
            f"夏普比率={result['sharpe_ratio']:.2f}, "
            f"最大回撤={result['max_drawdown']:.2f}%"
        )

        return result

    def _reset(self) -> None:
        """重置回测运行时状态"""
        self._cash = self.initial_capital
        self._position_qty = 0
        self._avg_cost = 0.0
        self._trades = []
        self._daily_equity = []

    def _prepare_data(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        预处理 K线数据

        确保列名统一为小写，数值类型正确。

        Args:
            df: 原始 K线数据

        Returns:
            处理后的 DataFrame
        """
        # 列名统一转小写
        df = df.copy()
        df.columns = [col.lower() for col in df.columns]

        # 确保必要列存在
        required = ["open", "high", "low", "close", "volume"]
        for col in required:
            if col not in df.columns:
                raise ValueError(f"K线数据缺少必要列: {col}")

        # 确保数值类型
        for col in ["open", "high", "low", "close"]:
            df[col] = pd.to_numeric(df[col], errors="coerce")
        df["volume"] = pd.to_numeric(df["volume"], errors="coerce").fillna(0).astype(int)

        # 去除无效行
        df = df.dropna(subset=["close"])
        df = df[df["close"] > 0]

        return df

    def _map_signals_to_dates(self, signals: List[TradeSignal]) -> Dict[str, List[TradeSignal]]:
        """
        将信号列表按日期分组映射

        Args:
            signals: 交易信号列表

        Returns:
            日期 -> 信号列表 的映射
        """
        signal_map: Dict[str, List[TradeSignal]] = {}
        for sig in signals:
            date_key = sig.date[:10]  # 取日期部分
            if date_key not in signal_map:
                signal_map[date_key] = []
            signal_map[date_key].append(sig)
        return signal_map

    def _process_signal(self, signal: TradeSignal, current_price: float) -> None:
        """
        处理单个交易信号

        根据信号方向执行买入或卖出操作。

        Args:
            signal: 交易信号
            current_price: 当前收盘价（用于市价成交）
        """
        if signal.side == "buy":
            self._execute_buy(signal, current_price)
        elif signal.side == "sell":
            self._execute_sell(signal, current_price)
        else:
            logger.warning(f"未知信号方向: {signal.side}，忽略")

    def _execute_buy(self, signal: TradeSignal, current_price: float) -> None:
        """
        执行买入操作

        - 以收盘价 + 滑点作为成交价
        - 计算可买入的最大手数（受可用资金限制）
        - 扣除交易费用
        - 更新持仓

        Args:
            signal: 买入信号
            current_price: 当前收盘价
        """
        # 成交价 = 收盘价 * (1 + 滑点)
        fill_price = current_price * (1 + self.slippage)

        # 计算可买入的最大数量（考虑手续费）
        # 可用资金 = 现金 / (成交价 * (1 + 手续费率))
        max_affordable = int(self._cash / (fill_price * (1 + self.commission_rate)))
        # 对齐到整手
        max_lots = max_affordable // self.lot_size

        if max_lots <= 0:
            logger.debug(f"资金不足，无法买入: 可用={self._cash:.2f}, 价格={fill_price:.2f}")
            return

        # 确定买入数量
        if signal.quantity > 0:
            # 信号指定了数量，取不超过可用资金的量
            buy_qty = min(signal.quantity, max_lots * self.lot_size)
        else:
            # 信号未指定数量，默认全仓买入
            buy_qty = max_lots * self.lot_size

        if buy_qty <= 0:
            return

        # 计算费用
        amount = buy_qty * fill_price
        commission = max(amount * self.commission_rate, self.MIN_COMMISSION)
        # 买入无印花税
        tax = 0.0
        slippage_cost = buy_qty * current_price * self.slippage
        total_cost = amount + commission

        # 检查资金是否足够
        if total_cost > self._cash:
            # 减少数量直到资金足够
            while total_cost > self._cash and buy_qty > self.lot_size:
                buy_qty -= self.lot_size
                amount = buy_qty * fill_price
                commission = max(amount * self.commission_rate, self.MIN_COMMISSION)
                total_cost = amount + commission

            if buy_qty < self.lot_size:
                logger.debug("资金不足，无法完成买入")
                return

        # 更新持仓（加权平均成本法）
        if self._position_qty > 0:
            total_value = self._avg_cost * self._position_qty + fill_price * buy_qty
            self._position_qty += buy_qty
            self._avg_cost = total_value / self._position_qty
        else:
            self._position_qty = buy_qty
            self._avg_cost = fill_price

        # 扣除资金
        self._cash -= total_cost

        # 记录交易
        trade = BacktestTrade(
            trade_date=signal.date,
            side="buy",
            price=round(fill_price, 4),
            quantity=buy_qty,
            amount=round(amount, 2),
            commission=round(commission, 2),
            tax=0.0,
            slippage_cost=round(slippage_cost, 2),
            total_cost=round(total_cost, 2),
            remark=signal.reason,
        )
        self._trades.append(trade)

        logger.debug(
            f"买入成交: {signal.date}, 价格={fill_price:.2f}, "
            f"数量={buy_qty}, 金额={amount:.2f}, 手续费={commission:.2f}"
        )

    def _execute_sell(self, signal: TradeSignal, current_price: float) -> None:
        """
        执行卖出操作

        - 以收盘价 - 滑点作为成交价
        - 计算可卖出数量（受持仓限制）
        - 扣除交易费用（佣金 + 印花税）
        - 更新持仓和盈亏

        Args:
            signal: 卖出信号
            current_price: 当前收盘价
        """
        if self._position_qty <= 0:
            logger.debug("无持仓，无法卖出")
            return

        # 成交价 = 收盘价 * (1 - 滑点)
        fill_price = current_price * (1 - self.slippage)

        # 确定卖出数量
        if signal.quantity > 0:
            sell_qty = min(signal.quantity, self._position_qty)
        else:
            # 信号未指定数量，默认全部卖出
            sell_qty = self._position_qty

        # 对齐到整手
        sell_qty = (sell_qty // self.lot_size) * self.lot_size
        if sell_qty <= 0:
            logger.debug("可卖数量不足一手，无法卖出")
            return

        # 计算费用
        amount = sell_qty * fill_price
        commission = max(amount * self.commission_rate, self.MIN_COMMISSION)
        # 卖出收取印花税
        tax = amount * self.stamp_tax_rate
        slippage_cost = sell_qty * current_price * self.slippage
        total_cost = commission + tax
        net_amount = amount - total_cost

        # 计算盈亏
        pnl = (fill_price - self._avg_cost) * sell_qty - commission - tax
        pnl_rate = ((fill_price - self._avg_cost) / self._avg_cost * 100) if self._avg_cost > 0 else 0.0

        # 更新持仓
        self._position_qty -= sell_qty

        # 增加资金
        self._cash += net_amount

        # 记录交易
        trade = BacktestTrade(
            trade_date=signal.date,
            side="sell",
            price=round(fill_price, 4),
            quantity=sell_qty,
            amount=round(amount, 2),
            commission=round(commission, 2),
            tax=round(tax, 2),
            slippage_cost=round(slippage_cost, 2),
            total_cost=round(total_cost, 2),
            pnl=round(pnl, 2),
            pnl_rate=round(pnl_rate, 2),
            remark=signal.reason,
        )
        self._trades.append(trade)

        logger.debug(
            f"卖出成交: {signal.date}, 价格={fill_price:.2f}, "
            f"数量={sell_qty}, 金额={amount:.2f}, 盈亏={pnl:.2f}"
        )

    def _calculate_metrics(
        self,
        symbol: str,
        df: pd.DataFrame,
        parameters: Optional[Dict[str, Any]],
    ) -> Dict[str, Any]:
        """
        计算回测绩效指标

        Args:
            symbol: 股票代码
            df: K线数据
            parameters: 策略参数

        Returns:
            包含所有绩效指标的结果字典
        """
        if not self._daily_equity:
            return self._build_error_result("回测期间无权益数据")

        # 基本数据
        final_equity = self._daily_equity[-1].total_equity
        total_return = (final_equity - self.initial_capital) / self.initial_capital * 100

        # 交易统计
        buy_trades = [t for t in self._trades if t.side == "buy"]
        sell_trades = [t for t in self._trades if t.side == "sell"]
        total_trades = len(sell_trades)  # 以卖出次数作为交易次数

        profit_trades = len([t for t in sell_trades if t.pnl > 0])
        loss_trades = len([t for t in sell_trades if t.pnl < 0])
        win_rate = (profit_trades / total_trades * 100) if total_trades > 0 else 0.0

        # 平均盈亏和盈亏比
        profits = [t.pnl for t in sell_trades if t.pnl > 0]
        losses = [t.pnl for t in sell_trades if t.pnl < 0]
        avg_profit = np.mean(profits) if profits else 0.0
        avg_loss = abs(np.mean(losses)) if losses else 0.0
        profit_loss_ratio = (avg_profit / avg_loss) if avg_loss > 0 else 0.0

        # 年化收益率
        trading_days = len(self._daily_equity)
        if trading_days > 1:
            annual_return = ((1 + total_return / 100) ** (252 / trading_days) - 1) * 100
        else:
            annual_return = 0.0

        # 最大回撤
        max_drawdown = max((eq.drawdown for eq in self._daily_equity), default=0.0) * 100

        # 夏普比率（假设无风险利率为年化 3%）
        risk_free_rate = 0.03
        daily_returns = [eq.daily_return for eq in self._daily_equity]
        if len(daily_returns) > 1:
            returns_array = np.array(daily_returns)
            avg_return = np.mean(returns_array)
            std_return = np.std(returns_array, ddof=1)
            if std_return > 0:
                sharpe_ratio = (avg_return * 252 - risk_free_rate) / (std_return * math.sqrt(252))
            else:
                sharpe_ratio = 0.0
        else:
            sharpe_ratio = 0.0

        # 总手续费
        total_commission = sum(t.commission for t in self._trades)
        total_tax = sum(t.tax for t in self._trades)

        # 构建收益曲线数据
        equity_curve = {
            "dates": [eq.date for eq in self._daily_equity],
            "strategy_equity": [round(eq.total_equity, 2) for eq in self._daily_equity],
            "benchmark_equity": [
                round(self.initial_capital * (1 + eq.benchmark_return), 2)
                for eq in self._daily_equity
            ],
            "strategy_return": [round(eq.cumulative_return * 100, 4) for eq in self._daily_equity],
            "benchmark_return": [round(eq.benchmark_return * 100, 4) for eq in self._daily_equity],
            "drawdown": [round(eq.drawdown * 100, 4) for eq in self._daily_equity],
        }

        # 交易明细
        trade_records = []
        for t in self._trades:
            trade_records.append({
                "trade_date": t.trade_date,
                "side": t.side,
                "price": t.price,
                "quantity": t.quantity,
                "amount": t.amount,
                "commission": t.commission,
                "tax": t.tax,
                "pnl": t.pnl,
                "pnl_rate": t.pnl_rate,
                "remark": t.remark,
            })

        return {
            "symbol": symbol,
            "start_date": str(df.index[0]),
            "end_date": str(df.index[-1]),
            "initial_capital": self.initial_capital,
            "final_capital": round(final_equity, 2),
            "total_return": round(total_return, 4),
            "annual_return": round(annual_return, 4),
            "max_drawdown": round(max_drawdown, 4),
            "sharpe_ratio": round(sharpe_ratio, 4),
            "win_rate": round(win_rate, 4),
            "total_trades": total_trades,
            "profit_trades": profit_trades,
            "loss_trades": loss_trades,
            "profit_loss_ratio": round(profit_loss_ratio, 4),
            "avg_profit": round(avg_profit, 2),
            "avg_loss": round(avg_loss, 2),
            "total_commission": round(total_commission, 2),
            "total_tax": round(total_tax, 2),
            "trading_days": trading_days,
            "equity_curve": equity_curve,
            "trade_records": trade_records,
            "parameters": parameters,
            "status": "completed",
            "error_message": None,
        }

    def _build_error_result(self, error_message: str) -> Dict[str, Any]:
        """
        构建错误结果

        Args:
            error_message: 错误描述

        Returns:
            包含错误信息的结果字典
        """
        return {
            "symbol": "",
            "start_date": "",
            "end_date": "",
            "initial_capital": self.initial_capital,
            "final_capital": self.initial_capital,
            "total_return": 0.0,
            "annual_return": 0.0,
            "max_drawdown": 0.0,
            "sharpe_ratio": 0.0,
            "win_rate": 0.0,
            "total_trades": 0,
            "profit_trades": 0,
            "loss_trades": 0,
            "profit_loss_ratio": 0.0,
            "avg_profit": 0.0,
            "avg_loss": 0.0,
            "total_commission": 0.0,
            "total_tax": 0.0,
            "trading_days": 0,
            "equity_curve": {
                "dates": [],
                "strategy_equity": [],
                "benchmark_equity": [],
                "strategy_return": [],
                "benchmark_return": [],
                "drawdown": [],
            },
            "trade_records": [],
            "parameters": None,
            "status": "failed",
            "error_message": error_message,
        }
