"""
数据库模型定义模块

定义系统中所有核心数据表的 SQLAlchemy ORM 模型。
包含以下业务实体:
    - 策略管理: Strategy, StrategyVersion
    - 回测结果: BacktestResult
    - 模拟交易: Order, Position, Account, TradeHistory
    - 自定义指标: CustomIndicator
"""

import enum
from datetime import datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Integer,
    JSON,
    String,
    Text,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


# ============================================================
# 枚举类型定义
# ============================================================

class StrategyStatus(str, enum.Enum):
    """策略状态枚举"""
    DRAFT = "draft"           # 草稿
    ACTIVE = "active"         # 激活
    PAUSED = "paused"         # 暂停
    ARCHIVED = "archived"     # 已归档


class StrategyCategory(str, enum.Enum):
    """策略分类枚举"""
    TRADING = "trading"       # 交易策略
    SELECTION = "selection"   # 选股策略


class OrderSide(str, enum.Enum):
    """订单方向枚举"""
    BUY = "buy"               # 买入
    SELL = "sell"             # 卖出


class OrderType(str, enum.Enum):
    """订单类型枚举"""
    MARKET = "market"         # 市价单
    LIMIT = "limit"           # 限价单
    STOP = "stop"             # 止损单
    STOP_LIMIT = "stop_limit" # 止损限价单


class OrderStatus(str, enum.Enum):
    """订单状态枚举"""
    PENDING = "pending"       # 待执行
    SUBMITTED = "submitted"   # 已提交
    FILLED = "filled"         # 已成交
    PARTIAL = "partial"       # 部分成交
    CANCELLED = "cancelled"   # 已取消
    REJECTED = "rejected"     # 已拒绝


class PositionSide(str, enum.Enum):
    """持仓方向枚举"""
    LONG = "long"             # 多头
    SHORT = "short"           # 空头


# ============================================================
# 策略管理表
# ============================================================

class Strategy(Base):
    """
    策略主表

    存储用户创建的交易策略基本信息。
    每个策略可有多个版本 (StrategyVersion)。
    """
    __tablename__ = "strategies"

    # 主键
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    # 策略名称（唯一）
    name: Mapped[str] = mapped_column(String(100), unique=True, nullable=False, comment="策略名称")

    # 策略描述
    description: Mapped[str | None] = mapped_column(Text, nullable=True, comment="策略描述")

    # 策略类型: 趋势跟踪、均值回归、动量、套利等
    strategy_type: Mapped[str] = mapped_column(String(50), nullable=False, comment="策略类型")

    # 策略分类: trading(交易策略) / selection(选股策略)
    strategy_category: Mapped[str] = mapped_column(
        String(20), nullable=False, default="trading", comment="策略分类"
    )

    # 是否为ETF策略（仅选股策略有效，True=ETF选股，False=A股选股）
    is_etf: Mapped[bool] = mapped_column(Boolean, default=False, comment="是否ETF策略")

    # 策略配置参数 (JSON 格式存储)
    parameters: Mapped[dict | None] = mapped_column(JSON, nullable=True, comment="策略参数配置")

    # 策略代码（Python 脚本）
    code: Mapped[str | None] = mapped_column(Text, nullable=True, comment="策略代码")

    # 策略状态
    status: Mapped[StrategyStatus] = mapped_column(
        Enum(StrategyStatus),
        default=StrategyStatus.DRAFT,
        nullable=False,
        comment="策略状态",
    )

    # 是否为系统内置策略
    is_builtin: Mapped[bool] = mapped_column(Boolean, default=False, comment="是否内置策略")

    # 当前激活版本号
    current_version: Mapped[str] = mapped_column(String(20), default="1.0.0", comment="当前版本号")

    # 时间戳
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), comment="创建时间"
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now(), comment="更新时间"
    )

    # 关联关系
    versions: Mapped[list["StrategyVersion"]] = relationship(
        back_populates="strategy", cascade="all, delete-orphan"
    )
    backtest_results: Mapped[list["BacktestResult"]] = relationship(
        back_populates="strategy", cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:
        return f"<Strategy(id={self.id}, name='{self.name}', status='{self.status}')>"


class StrategyVersion(Base):
    """
    策略版本表

    记录策略的每次修改历史，支持版本回退和对比。
    """
    __tablename__ = "strategy_versions"

    # 主键
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    # 关联策略
    strategy_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("strategies.id", ondelete="CASCADE"), nullable=False, comment="策略ID"
    )

    # 版本号
    version: Mapped[str] = mapped_column(String(20), nullable=False, comment="版本号")

    # 该版本的策略代码
    code: Mapped[str] = mapped_column(Text, nullable=False, comment="策略代码快照")

    # 该版本的参数配置
    parameters: Mapped[dict | None] = mapped_column(JSON, nullable=True, comment="参数配置快照")

    # 变更说明
    change_note: Mapped[str | None] = mapped_column(Text, nullable=True, comment="变更说明")

    # 时间戳
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), comment="创建时间"
    )

    # 关联关系
    strategy: Mapped["Strategy"] = relationship(back_populates="versions")

    def __repr__(self) -> str:
        return f"<StrategyVersion(id={self.id}, strategy_id={self.strategy_id}, version='{self.version}')>"


# ============================================================
# 回测结果表
# ============================================================

class BacktestResult(Base):
    """
    回测结果表

    存储策略回测的详细运行结果，包括收益曲线、交易记录等。
    """
    __tablename__ = "backtest_results"

    # 主键
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    # 关联策略
    strategy_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("strategies.id", ondelete="CASCADE"), nullable=False, comment="策略ID"
    )

    # 回测任务名称
    task_name: Mapped[str] = mapped_column(String(200), nullable=False, comment="回测任务名称")

    # 回测时间范围
    start_date: Mapped[str] = mapped_column(String(10), nullable=False, comment="回测开始日期")
    end_date: Mapped[str] = mapped_column(String(10), nullable=False, comment="回测结束日期")

    # 回测标的池 (JSON 数组，如 ["000001", "600000"])
    symbols: Mapped[dict | None] = mapped_column(JSON, nullable=True, comment="回测标的池")

    # 回测使用的策略参数快照
    parameters: Mapped[dict | None] = mapped_column(JSON, nullable=True, comment="策略参数快照")

    # ---- 核心绩效指标 ----
    initial_capital: Mapped[float] = mapped_column(Float, default=1000000.0, comment="初始资金")
    final_capital: Mapped[float | None] = mapped_column(Float, nullable=True, comment="最终资金")
    total_return: Mapped[float | None] = mapped_column(Float, nullable=True, comment="总收益率(%)")
    annual_return: Mapped[float | None] = mapped_column(Float, nullable=True, comment="年化收益率(%)")
    max_drawdown: Mapped[float | None] = mapped_column(Float, nullable=True, comment="最大回撤(%)")
    sharpe_ratio: Mapped[float | None] = mapped_column(Float, nullable=True, comment="夏普比率")
    win_rate: Mapped[float | None] = mapped_column(Float, nullable=True, comment="胜率(%)")
    total_trades: Mapped[int] = mapped_column(Integer, default=0, comment="总交易次数")
    profit_trades: Mapped[int] = mapped_column(Integer, default=0, comment="盈利交易次数")
    loss_trades: Mapped[int] = mapped_column(Integer, default=0, comment="亏损交易次数")
    profit_loss_ratio: Mapped[float | None] = mapped_column(Float, nullable=True, comment="盈亏比")

    # 收益曲线数据 (JSON 数组)
    equity_curve: Mapped[dict | None] = mapped_column(JSON, nullable=True, comment="收益曲线数据")

    # 交易明细数据 (JSON 数组)
    trades: Mapped[list | None] = mapped_column(JSON, nullable=True, comment="交易明细数据")

    # 回测执行状态
    status: Mapped[str] = mapped_column(
        String(20), default="pending", comment="回测状态: pending/running/completed/failed"
    )

    # 错误信息（回测失败时记录）
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True, comment="错误信息")

    # 时间戳
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), comment="创建时间"
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True, comment="完成时间")

    # 关联关系
    strategy: Mapped["Strategy"] = relationship(back_populates="backtest_results")

    def __repr__(self) -> str:
        return f"<BacktestResult(id={self.id}, task_name='{self.task_name}', status='{self.status}')>"


# ============================================================
# 模拟交易相关表
# ============================================================

class Account(Base):
    """
    模拟交易账户表

    管理模拟交易的资金账户，支持多账户。
    """
    __tablename__ = "accounts"

    # 主键
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    # 账户名称
    name: Mapped[str] = mapped_column(String(100), unique=True, nullable=False, comment="账户名称")

    # 账户描述
    description: Mapped[str | None] = mapped_column(Text, nullable=True, comment="账户描述")

    # ---- 资金信息 ----
    initial_capital: Mapped[float] = mapped_column(Float, default=1000000.0, comment="初始资金")
    cash: Mapped[float] = mapped_column(Float, default=1000000.0, comment="可用现金")
    frozen_cash: Mapped[float] = mapped_column(Float, default=0.0, comment="冻结资金")
    total_assets: Mapped[float] = mapped_column(Float, default=1000000.0, comment="总资产")
    total_profit: Mapped[float] = mapped_column(Float, default=0.0, comment="累计盈亏")
    total_profit_rate: Mapped[float] = mapped_column(Float, default=0.0, comment="累计收益率(%)")

    # 账户状态
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, comment="是否激活")

    # 时间戳
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), comment="创建时间"
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now(), comment="更新时间"
    )

    # 关联关系
    orders: Mapped[list["Order"]] = relationship(back_populates="account", cascade="all, delete-orphan")
    positions: Mapped[list["Position"]] = relationship(back_populates="account", cascade="all, delete-orphan")
    trade_history: Mapped[list["TradeHistory"]] = relationship(
        back_populates="account", cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:
        return f"<Account(id={self.id}, name='{self.name}', cash={self.cash:.2f})>"


class Order(Base):
    """
    订单表

    记录模拟交易中产生的所有订单。
    """
    __tablename__ = "orders"

    # 主键
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    # 关联账户
    account_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False, comment="账户ID"
    )

    # 关联策略（可选，手动下单时为空）
    strategy_id: Mapped[int | None] = mapped_column(Integer, nullable=True, comment="关联策略ID")

    # ---- 订单基本信息 ----
    order_id: Mapped[str] = mapped_column(String(50), unique=True, nullable=False, comment="订单编号")
    symbol: Mapped[str] = mapped_column(String(20), nullable=False, comment="证券代码")
    symbol_name: Mapped[str | None] = mapped_column(String(50), nullable=True, comment="证券名称")

    # 订单方向与类型
    side: Mapped[OrderSide] = mapped_column(Enum(OrderSide), nullable=False, comment="买卖方向")
    order_type: Mapped[OrderType] = mapped_column(
        Enum(OrderType), default=OrderType.LIMIT, nullable=False, comment="订单类型"
    )

    # ---- 价格与数量 ----
    price: Mapped[float | None] = mapped_column(Float, nullable=True, comment="委托价格")
    quantity: Mapped[int] = mapped_column(Integer, nullable=False, comment="委托数量")
    filled_quantity: Mapped[int] = mapped_column(Integer, default=0, comment="已成交数量")
    avg_fill_price: Mapped[float | None] = mapped_column(Float, nullable=True, comment="成交均价")

    # 止损止盈价格
    stop_price: Mapped[float | None] = mapped_column(Float, nullable=True, comment="止损/止盈触发价")
    take_profit_price: Mapped[float | None] = mapped_column(Float, nullable=True, comment="止盈价格")

    # 订单状态
    status: Mapped[OrderStatus] = mapped_column(
        Enum(OrderStatus), default=OrderStatus.PENDING, nullable=False, comment="订单状态"
    )

    # 下单来源标记
    source: Mapped[str] = mapped_column(String(20), default="manual", comment="下单来源: manual/strategy")

    # 备注信息
    remark: Mapped[str | None] = mapped_column(Text, nullable=True, comment="备注")

    # 时间戳
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), comment="下单时间"
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now(), comment="更新时间"
    )
    filled_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True, comment="成交时间")

    # 关联关系
    account: Mapped["Account"] = relationship(back_populates="orders")

    def __repr__(self) -> str:
        return f"<Order(id={self.id}, order_id='{self.order_id}', symbol='{self.symbol}', status='{self.status}')>"


class Position(Base):
    """
    持仓表

    记录当前持有的证券仓位信息。
    """
    __tablename__ = "positions"

    # 主键
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    # 关联账户
    account_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False, comment="账户ID"
    )

    # ---- 持仓信息 ----
    symbol: Mapped[str] = mapped_column(String(20), nullable=False, comment="证券代码")
    symbol_name: Mapped[str | None] = mapped_column(String(50), nullable=True, comment="证券名称")
    side: Mapped[PositionSide] = mapped_column(
        Enum(PositionSide), default=PositionSide.LONG, nullable=False, comment="持仓方向"
    )

    # ---- 数量与成本 ----
    total_quantity: Mapped[int] = mapped_column(Integer, default=0, comment="持仓总量")
    available_quantity: Mapped[int] = mapped_column(Integer, default=0, comment="可卖数量")
    avg_cost: Mapped[float] = mapped_column(Float, default=0.0, comment="持仓成本价")
    total_cost: Mapped[float] = mapped_column(Float, default=0.0, comment="持仓总成本")

    # ---- 盈亏信息 ----
    current_price: Mapped[float] = mapped_column(Float, default=0.0, comment="最新价格")
    market_value: Mapped[float] = mapped_column(Float, default=0.0, comment="持仓市值")
    unrealized_pnl: Mapped[float] = mapped_column(Float, default=0.0, comment="未实现盈亏")
    unrealized_pnl_rate: Mapped[float] = mapped_column(Float, default=0.0, comment="未实现盈亏比例(%)")
    realized_pnl: Mapped[float] = mapped_column(Float, default=0.0, comment="已实现盈亏")

    # 时间戳
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), comment="建仓时间"
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now(), comment="更新时间"
    )

    # 关联关系
    account: Mapped["Account"] = relationship(back_populates="positions")

    def __repr__(self) -> str:
        return f"<Position(id={self.id}, symbol='{self.symbol}', quantity={self.total_quantity})>"


class TradeHistory(Base):
    """
    成交历史表

    记录所有已完成的成交明细。
    """
    __tablename__ = "trade_history"

    # 主键
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    # 关联账户
    account_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False, comment="账户ID"
    )

    # 关联订单
    order_id: Mapped[int | None] = mapped_column(Integer, nullable=True, comment="关联订单ID")

    # ---- 成交信息 ----
    trade_id: Mapped[str] = mapped_column(String(50), unique=True, nullable=False, comment="成交编号")
    symbol: Mapped[str] = mapped_column(String(20), nullable=False, comment="证券代码")
    symbol_name: Mapped[str | None] = mapped_column(String(50), nullable=True, comment="证券名称")

    # 买卖方向
    side: Mapped[OrderSide] = mapped_column(Enum(OrderSide), nullable=False, comment="买卖方向")

    # 成交价格与数量
    price: Mapped[float] = mapped_column(Float, nullable=False, comment="成交价格")
    quantity: Mapped[int] = mapped_column(Integer, nullable=False, comment="成交数量")
    amount: Mapped[float] = mapped_column(Float, nullable=False, comment="成交金额")

    # 手续费（佣金 + 印花税 + 过户费）
    commission: Mapped[float] = mapped_column(Float, default=0.0, comment="佣金")
    tax: Mapped[float] = mapped_column(Float, default=0.0, comment="印花税")
    transfer_fee: Mapped[float] = mapped_column(Float, default=0.0, comment="过户费")
    total_fee: Mapped[float] = mapped_column(Float, default=0.0, comment="总手续费")

    # 本次成交盈亏
    realized_pnl: Mapped[float] = mapped_column(Float, default=0.0, comment="已实现盈亏")

    # 成交来源
    source: Mapped[str] = mapped_column(String(20), default="manual", comment="成交来源: manual/strategy")

    # 时间戳
    traded_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), comment="成交时间"
    )

    # 关联关系
    account: Mapped["Account"] = relationship(back_populates="trade_history")

    def __repr__(self) -> str:
        return f"<TradeHistory(id={self.id}, trade_id='{self.trade_id}', symbol='{self.symbol}')>"


# ============================================================
# 自定义技术指标表
# ============================================================

class CustomIndicator(Base):
    """
    自定义技术指标表

    存储用户自定义的技术指标公式和配置。
    """
    __tablename__ = "custom_indicators"

    # 主键
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    # 指标名称（唯一）
    name: Mapped[str] = mapped_column(String(100), unique=True, nullable=False, comment="指标名称")

    # 指标显示名称
    display_name: Mapped[str] = mapped_column(String(100), nullable=False, comment="指标显示名称")

    # 指标分类: 趋势、摆动、成交量、自定义
    category: Mapped[str] = mapped_column(String(50), default="custom", comment="指标分类")

    # 指标描述
    description: Mapped[str | None] = mapped_column(Text, nullable=True, comment="指标描述")

    # 指标计算公式/代码
    formula: Mapped[str] = mapped_column(Text, nullable=False, comment="指标计算公式")

    # 默认参数 (JSON 格式)
    default_parameters: Mapped[dict | None] = mapped_column(JSON, nullable=True, comment="默认参数")

    # 指标输出类型: overlay(叠加在K线上) / separate(独立窗口)
    output_type: Mapped[str] = mapped_column(String(20), default="overlay", comment="输出类型")

    # 输出线配置 (JSON 数组，描述每条线的颜色、宽度等)
    line_config: Mapped[dict | None] = mapped_column(JSON, nullable=True, comment="线条配置")

    # 是否启用
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, comment="是否启用")

    # 是否为系统内置指标
    is_builtin: Mapped[bool] = mapped_column(Boolean, default=False, comment="是否内置指标")

    # 时间戳
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), comment="创建时间"
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now(), comment="更新时间"
    )

    def __repr__(self) -> str:
        return f"<CustomIndicator(id={self.id}, name='{self.name}')>"


# ============================================================
# 自选股表
# ============================================================

class Watchlist(Base):
    """
    自选股表

    存储用户添加的自选股票，支持分组管理。
    """
    __tablename__ = "watchlist"

    # 主键
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    # 股票代码
    code: Mapped[str] = mapped_column(String(10), nullable=False, comment="股票代码")

    # 股票名称
    name: Mapped[str] = mapped_column(String(50), nullable=False, comment="股票名称")

    # 分组名称（默认为"默认分组"）
    group_name: Mapped[str] = mapped_column(String(50), default="默认分组", comment="分组名称")

    # 备注
    remark: Mapped[str | None] = mapped_column(Text, nullable=True, comment="备注")

    # 排序序号
    sort_order: Mapped[int] = mapped_column(Integer, default=0, comment="排序序号")

    # 时间戳
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), comment="创建时间"
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now(), comment="更新时间"
    )

    def __repr__(self) -> str:
        return f"<Watchlist(id={self.id}, code='{self.code}', name='{self.name}')>"
