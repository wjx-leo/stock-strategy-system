"""
Pydantic 数据模型定义模块

定义系统中所有业务模块的请求/响应数据模型，包括：
- 策略相关: StrategyCreate / StrategyUpdate / StrategyResponse
- 回测相关: BacktestRequest / BacktestResult
- 交易相关: OrderCreate / OrderResponse / Position / Account
- 行情相关: StockQuote / StockFilter / KlineData
- 指标相关: IndicatorCreate / IndicatorResponse
"""

from datetime import datetime, date
from enum import Enum
from typing import Any, Dict, List, Optional, Union

from pydantic import BaseModel, Field, field_validator


# ============================================================
# 枚举类型
# ============================================================

class StrategyStatusEnum(str, Enum):
    """策略状态枚举"""
    DRAFT = "draft"           # 草稿
    ACTIVE = "active"         # 激活
    PAUSED = "paused"         # 暂停
    ARCHIVED = "archived"     # 已归档


class OrderSideEnum(str, Enum):
    """订单方向枚举"""
    BUY = "buy"               # 买入
    SELL = "sell"             # 卖出


class OrderTypeEnum(str, Enum):
    """订单类型枚举"""
    MARKET = "market"         # 市价单
    LIMIT = "limit"           # 限价单


class OrderStatusEnum(str, Enum):
    """订单状态枚举"""
    PENDING = "pending"       # 待执行
    SUBMITTED = "submitted"   # 已提交
    FILLED = "filled"         # 已成交
    PARTIAL = "partial"       # 部分成交
    CANCELLED = "cancelled"   # 已取消
    REJECTED = "rejected"     # 已拒绝


class BacktestStatusEnum(str, Enum):
    """回测状态枚举"""
    PENDING = "pending"       # 等待执行
    RUNNING = "running"       # 执行中
    COMPLETED = "completed"   # 已完成
    FAILED = "failed"         # 执行失败


class KlinePeriodEnum(int, Enum):
    """K线周期枚举，与 mootdx category 参数对齐"""
    MIN_1 = 7       # 1分钟
    MIN_5 = 8       # 5分钟
    MIN_15 = 9      # 15分钟
    MIN_30 = 10     # 30分钟
    MIN_60 = 11     # 60分钟
    DAILY = 4       # 日线
    WEEKLY = 5      # 周线
    MONTHLY = 6     # 月线


# ============================================================
# 通用响应模型
# ============================================================

class ApiResponse(BaseModel):
    """统一 API 响应模型"""
    code: int = Field(default=200, description="响应状态码")
    message: str = Field(default="success", description="响应消息")
    data: Optional[Any] = Field(default=None, description="响应数据")


class PaginatedResponse(BaseModel):
    """分页响应模型"""
    code: int = Field(default=200, description="响应状态码")
    message: str = Field(default="success", description="响应消息")
    data: Optional[List[Any]] = Field(default=None, description="数据列表")
    total: int = Field(default=0, description="总记录数")
    page: int = Field(default=1, description="当前页码")
    page_size: int = Field(default=20, description="每页记录数")


# ============================================================
# 策略相关模型
# ============================================================

class StrategyCreate(BaseModel):
    """策略创建请求模型"""
    name: str = Field(..., min_length=1, max_length=100, description="策略名称")
    description: Optional[str] = Field(default=None, max_length=2000, description="策略描述")
    strategy_type: str = Field(
        default="custom", max_length=50,
        description="策略类型: trend(趋势跟踪)/mean_reversion(均值回归)/momentum(动量)/custom(自定义)"
    )
    code: Optional[str] = Field(default=None, description="策略 Python 代码")
    parameters: Optional[Dict[str, Any]] = Field(default=None, description="策略参数配置")

    @field_validator("name")
    @classmethod
    def validate_name(cls, v: str) -> str:
        """校验策略名称不包含特殊字符"""
        if not v.strip():
            raise ValueError("策略名称不能为空白字符串")
        return v.strip()


class StrategyUpdate(BaseModel):
    """策略更新请求模型"""
    name: Optional[str] = Field(default=None, min_length=1, max_length=100, description="策略名称")
    description: Optional[str] = Field(default=None, max_length=2000, description="策略描述")
    strategy_type: Optional[str] = Field(default=None, max_length=50, description="策略类型")
    code: Optional[str] = Field(default=None, description="策略 Python 代码")
    parameters: Optional[Dict[str, Any]] = Field(default=None, description="策略参数配置")
    status: Optional[StrategyStatusEnum] = Field(default=None, description="策略状态")
    change_note: Optional[str] = Field(default=None, max_length=500, description="变更说明")


class StrategyVersionResponse(BaseModel):
    """策略版本响应模型"""
    id: int = Field(description="版本记录ID")
    version: str = Field(description="版本号")
    code: str = Field(description="策略代码快照")
    parameters: Optional[Dict[str, Any]] = Field(default=None, description="参数配置快照")
    change_note: Optional[str] = Field(default=None, description="变更说明")
    created_at: datetime = Field(description="创建时间")

    model_config = {"from_attributes": True}


class StrategyResponse(BaseModel):
    """策略详情响应模型"""
    id: int = Field(description="策略ID")
    name: str = Field(description="策略名称")
    description: Optional[str] = Field(default=None, description="策略描述")
    strategy_type: str = Field(description="策略类型")
    parameters: Optional[Dict[str, Any]] = Field(default=None, description="策略参数配置")
    code: Optional[str] = Field(default=None, description="策略代码")
    status: StrategyStatusEnum = Field(description="策略状态")
    is_builtin: bool = Field(default=False, description="是否内置策略")
    current_version: str = Field(description="当前版本号")
    created_at: datetime = Field(description="创建时间")
    updated_at: datetime = Field(description="更新时间")
    versions: Optional[List[StrategyVersionResponse]] = Field(
        default=None, description="版本历史列表"
    )

    model_config = {"from_attributes": True}


class StrategyListResponse(BaseModel):
    """策略列表响应模型"""
    id: int = Field(description="策略ID")
    name: str = Field(description="策略名称")
    description: Optional[str] = Field(default=None, description="策略描述")
    strategy_type: str = Field(description="策略类型")
    status: StrategyStatusEnum = Field(description="策略状态")
    is_builtin: bool = Field(default=False, description="是否内置策略")
    current_version: str = Field(description="当前版本号")
    created_at: datetime = Field(description="创建时间")
    updated_at: datetime = Field(description="更新时间")

    model_config = {"from_attributes": True}


# ============================================================
# 回测相关模型
# ============================================================

class BacktestRequest(BaseModel):
    """回测执行请求模型"""
    strategy_id: int = Field(..., description="策略ID")
    symbol: str = Field(..., min_length=6, max_length=6, description="股票代码，6位数字")
    start_date: date = Field(..., description="回测开始日期")
    end_date: date = Field(..., description="回测结束日期")
    initial_capital: float = Field(default=1000000.0, gt=0, description="初始资金（元）")
    commission_rate: float = Field(default=0.0003, ge=0, lt=0.01, description="交易手续费率")
    stamp_tax_rate: float = Field(default=0.001, ge=0, lt=0.01, description="卖出印花税率")
    slippage: float = Field(default=0.002, ge=0, lt=0.05, description="滑点比例")
    strategy_params: Optional[Dict[str, Any]] = Field(
        default=None, description="回测使用的策略参数，覆盖策略默认参数"
    )

    @field_validator("symbol")
    @classmethod
    def validate_symbol(cls, v: str) -> str:
        """校验股票代码格式"""
        if not v.isdigit():
            raise ValueError("股票代码必须为纯数字")
        if not v.startswith(("0", "3", "6", "8")):
            raise ValueError("股票代码必须以 0/3/6/8 开头")
        return v

    @field_validator("end_date")
    @classmethod
    def validate_date_range(cls, v: date, info) -> date:
        """校验结束日期必须大于开始日期"""
        start = info.data.get("start_date")
        if start and v <= start:
            raise ValueError("结束日期必须大于开始日期")
        return v


class TradeRecord(BaseModel):
    """交易记录明细模型"""
    trade_date: str = Field(description="交易日期")
    side: OrderSideEnum = Field(description="买卖方向")
    symbol: str = Field(description="股票代码")
    price: float = Field(description="成交价格")
    quantity: int = Field(description="成交数量")
    amount: float = Field(description="成交金额")
    commission: float = Field(description="手续费")
    pnl: float = Field(default=0.0, description="本次盈亏")
    pnl_rate: float = Field(default=0.0, description="本次盈亏比例(%)")
    remark: Optional[str] = Field(default=None, description="备注")


class BacktestResultResponse(BaseModel):
    """回测结果响应模型"""
    id: int = Field(description="回测记录ID")
    strategy_id: int = Field(description="策略ID")
    task_name: str = Field(description="回测任务名称")
    start_date: str = Field(description="回测开始日期")
    end_date: str = Field(description="回测结束日期")
    symbols: Optional[List[str]] = Field(default=None, description="回测标的池")
    parameters: Optional[Dict[str, Any]] = Field(default=None, description="策略参数快照")

    # 核心绩效指标
    initial_capital: float = Field(description="初始资金")
    final_capital: Optional[float] = Field(default=None, description="最终资金")
    total_return: Optional[float] = Field(default=None, description="总收益率(%)")
    annual_return: Optional[float] = Field(default=None, description="年化收益率(%)")
    max_drawdown: Optional[float] = Field(default=None, description="最大回撤(%)")
    sharpe_ratio: Optional[float] = Field(default=None, description="夏普比率")
    win_rate: Optional[float] = Field(default=None, description="胜率(%)")
    total_trades: int = Field(default=0, description="总交易次数")
    profit_trades: int = Field(default=0, description="盈利交易次数")
    loss_trades: int = Field(default=0, description="亏损交易次数")
    profit_loss_ratio: Optional[float] = Field(default=None, description="盈亏比")

    # 收益曲线和交易明细
    equity_curve: Optional[Dict[str, List]] = Field(
        default=None, description="收益曲线数据 {dates:[], strategy_equity:[], benchmark_equity:[]}"
    )
    trade_records: Optional[List[TradeRecord]] = Field(
        default=None, description="交易明细列表"
    )

    status: BacktestStatusEnum = Field(description="回测状态")
    error_message: Optional[str] = Field(default=None, description="错误信息")
    created_at: datetime = Field(description="创建时间")
    completed_at: Optional[datetime] = Field(default=None, description="完成时间")

    model_config = {"from_attributes": True}


# ============================================================
# 交易相关模型
# ============================================================

class OrderCreate(BaseModel):
    """下单请求模型"""
    symbol: str = Field(..., min_length=6, max_length=6, description="股票代码")
    symbol_name: Optional[str] = Field(default=None, max_length=50, description="股票名称")
    side: OrderSideEnum = Field(..., description="买卖方向: buy/sell")
    order_type: OrderTypeEnum = Field(default=OrderTypeEnum.LIMIT, description="订单类型: market/limit")
    price: Optional[float] = Field(default=None, gt=0, description="委托价格（限价单必填）")
    quantity: int = Field(..., gt=0, description="委托数量（手数，1手=100股）")
    strategy_id: Optional[int] = Field(default=None, description="关联策略ID（手动下单可不填）")

    @field_validator("symbol")
    @classmethod
    def validate_symbol(cls, v: str) -> str:
        """校验股票代码格式"""
        if not v.isdigit():
            raise ValueError("股票代码必须为纯数字")
        return v

    @field_validator("price")
    @classmethod
    def validate_price(cls, v: Optional[float], info) -> Optional[float]:
        """限价单必须提供价格"""
        order_type = info.data.get("order_type")
        if order_type == OrderTypeEnum.LIMIT and v is None:
            raise ValueError("限价单必须提供委托价格")
        return v


class OrderResponse(BaseModel):
    """订单响应模型"""
    id: int = Field(description="订单记录ID")
    order_id: str = Field(description="订单编号")
    account_id: int = Field(description="账户ID")
    symbol: str = Field(description="股票代码")
    symbol_name: Optional[str] = Field(default=None, description="股票名称")
    side: OrderSideEnum = Field(description="买卖方向")
    order_type: OrderTypeEnum = Field(description="订单类型")
    price: Optional[float] = Field(default=None, description="委托价格")
    quantity: int = Field(description="委托数量")
    filled_quantity: int = Field(default=0, description="已成交数量")
    avg_fill_price: Optional[float] = Field(default=None, description="成交均价")
    status: OrderStatusEnum = Field(description="订单状态")
    source: str = Field(default="manual", description="下单来源")
    remark: Optional[str] = Field(default=None, description="备注")
    created_at: datetime = Field(description="下单时间")
    updated_at: datetime = Field(description="更新时间")
    filled_at: Optional[datetime] = Field(default=None, description="成交时间")

    model_config = {"from_attributes": True}


class PositionResponse(BaseModel):
    """持仓响应模型"""
    id: int = Field(description="持仓记录ID")
    account_id: int = Field(description="账户ID")
    symbol: str = Field(description="股票代码")
    symbol_name: Optional[str] = Field(default=None, description="股票名称")
    side: str = Field(description="持仓方向")
    total_quantity: int = Field(description="持仓总量")
    available_quantity: int = Field(description="可卖数量")
    avg_cost: float = Field(description="持仓成本价")
    total_cost: float = Field(description="持仓总成本")
    current_price: float = Field(description="最新价格")
    market_value: float = Field(description="持仓市值")
    unrealized_pnl: float = Field(description="未实现盈亏")
    unrealized_pnl_rate: float = Field(description="未实现盈亏比例(%)")
    realized_pnl: float = Field(description="已实现盈亏")
    created_at: datetime = Field(description="建仓时间")
    updated_at: datetime = Field(description="更新时间")

    model_config = {"from_attributes": True}


class AccountResponse(BaseModel):
    """账户响应模型"""
    id: int = Field(description="账户ID")
    name: str = Field(description="账户名称")
    description: Optional[str] = Field(default=None, description="账户描述")
    initial_capital: float = Field(description="初始资金")
    cash: float = Field(description="可用现金")
    frozen_cash: float = Field(description="冻结资金")
    total_assets: float = Field(description="总资产")
    total_profit: float = Field(description="累计盈亏")
    total_profit_rate: float = Field(description="累计收益率(%)")
    is_active: bool = Field(description="是否激活")
    positions: Optional[List[PositionResponse]] = Field(default=None, description="持仓列表")
    created_at: datetime = Field(description="创建时间")
    updated_at: datetime = Field(description="更新时间")

    model_config = {"from_attributes": True}


class TradeHistoryResponse(BaseModel):
    """成交历史响应模型"""
    id: int = Field(description="成交记录ID")
    trade_id: str = Field(description="成交编号")
    account_id: int = Field(description="账户ID")
    symbol: str = Field(description="股票代码")
    symbol_name: Optional[str] = Field(default=None, description="股票名称")
    side: OrderSideEnum = Field(description="买卖方向")
    price: float = Field(description="成交价格")
    quantity: int = Field(description="成交数量")
    amount: float = Field(description="成交金额")
    commission: float = Field(description="佣金")
    tax: float = Field(description="印花税")
    total_fee: float = Field(description="总手续费")
    realized_pnl: float = Field(description="已实现盈亏")
    source: str = Field(description="成交来源")
    traded_at: datetime = Field(description="成交时间")

    model_config = {"from_attributes": True}


class SystemResetResponse(BaseModel):
    """系统重置响应模型"""
    message: str = Field(description="重置结果消息")
    reset_items: List[str] = Field(description="已重置的项目列表")


# ============================================================
# 行情相关模型
# ============================================================

class StockQuote(BaseModel):
    """股票实时行情模型"""
    code: str = Field(description="股票代码")
    name: Optional[str] = Field(default=None, description="股票名称")
    price: float = Field(default=0.0, description="当前价格")
    last_close: float = Field(default=0.0, description="昨收价格")
    open: float = Field(default=0.0, description="今开价格")
    high: float = Field(default=0.0, description="最高价")
    low: float = Field(default=0.0, description="最低价")
    change_amt: float = Field(default=0.0, description="涨跌额")
    change_pct: float = Field(default=0.0, description="涨跌幅(%)")
    volume: int = Field(default=0, description="成交量（手）")
    amount: float = Field(default=0.0, description="成交额（万元）")
    turnover_pct: Optional[float] = Field(default=None, description="换手率(%)")
    pe_ttm: Optional[float] = Field(default=None, description="市盈率(TTM)")
    pb: Optional[float] = Field(default=None, description="市净率(PB)")
    total_market_cap: Optional[float] = Field(default=None, description="总市值（亿）")
    float_market_cap: Optional[float] = Field(default=None, description="流通市值（亿）")
    limit_up: Optional[float] = Field(default=None, description="涨停价")
    limit_down: Optional[float] = Field(default=None, description="跌停价")


class StockFilter(BaseModel):
    """股票筛选条件模型"""
    industry: Optional[str] = Field(default=None, description="行业分类")
    pe_min: Optional[float] = Field(default=None, ge=0, description="PE下限")
    pe_max: Optional[float] = Field(default=None, ge=0, description="PE上限")
    pb_min: Optional[float] = Field(default=None, ge=0, description="PB下限")
    pb_max: Optional[float] = Field(default=None, ge=0, description="PB上限")
    market_cap_min: Optional[float] = Field(default=None, ge=0, description="总市值下限（亿）")
    market_cap_max: Optional[float] = Field(default=None, ge=0, description="总市值上限（亿）")
    change_pct_min: Optional[float] = Field(default=None, description="涨跌幅下限(%)")
    change_pct_max: Optional[float] = Field(default=None, description="涨跌幅上限(%)")
    turnover_min: Optional[float] = Field(default=None, ge=0, description="换手率下限(%)")
    turnover_max: Optional[float] = Field(default=None, ge=0, description="换手率上限(%)")
    page: int = Field(default=1, ge=1, description="页码")
    page_size: int = Field(default=20, ge=1, le=100, description="每页记录数")


class KlineData(BaseModel):
    """单根K线数据模型"""
    datetime: str = Field(description="时间戳")
    open: float = Field(description="开盘价")
    high: float = Field(description="最高价")
    low: float = Field(description="最低价")
    close: float = Field(description="收盘价")
    volume: int = Field(description="成交量")
    amount: float = Field(default=0.0, description="成交额")


class KlineRequest(BaseModel):
    """K线数据请求模型"""
    symbol: str = Field(..., min_length=6, max_length=6, description="股票代码")
    period: KlinePeriodEnum = Field(default=KlinePeriodEnum.DAILY, description="K线周期")
    count: int = Field(default=100, ge=1, le=500, description="K线数量")

    @field_validator("symbol")
    @classmethod
    def validate_symbol(cls, v: str) -> str:
        """校验股票代码格式"""
        if not v.isdigit():
            raise ValueError("股票代码必须为纯数字")
        return v


class StockDetail(BaseModel):
    """个股详情聚合模型"""
    quote: Optional[StockQuote] = Field(default=None, description="实时行情")
    klines: Optional[List[KlineData]] = Field(default=None, description="K线数据列表")
    orderbook: Optional[Dict[str, Any]] = Field(default=None, description="五档盘口")
    signals: Optional[Dict[str, Any]] = Field(default=None, description="信号数据")
    news: Optional[List[Dict[str, Any]]] = Field(default=None, description="相关新闻")


# ============================================================
# 指标相关模型
# ============================================================

class IndicatorCreate(BaseModel):
    """自定义指标创建请求模型"""
    name: str = Field(..., min_length=1, max_length=100, description="指标名称（英文标识）")
    display_name: str = Field(..., min_length=1, max_length=100, description="指标显示名称")
    category: str = Field(default="custom", max_length=50, description="指标分类: trend/swing/volume/custom")
    description: Optional[str] = Field(default=None, max_length=500, description="指标描述")
    formula: str = Field(..., min_length=1, description="指标计算公式")
    default_parameters: Optional[Dict[str, Any]] = Field(
        default=None, description="默认参数，如 {\"period\": 20}"
    )
    output_type: str = Field(
        default="overlay", description="输出类型: overlay(叠加K线)/separate(独立窗口)"
    )
    line_config: Optional[List[Dict[str, Any]]] = Field(
        default=None,
        description="线条配置，如 [{\"name\":\"MA5\",\"color\":\"#ff0000\",\"width\":1}]"
    )

    @field_validator("name")
    @classmethod
    def validate_name(cls, v: str) -> str:
        """校验指标名称只包含字母数字和下划线"""
        import re
        if not re.match(r"^[a-zA-Z_][a-zA-Z0-9_]*$", v.strip()):
            raise ValueError("指标名称只能包含字母、数字和下划线，且必须以字母或下划线开头")
        return v.strip()

    @field_validator("output_type")
    @classmethod
    def validate_output_type(cls, v: str) -> str:
        """校验输出类型"""
        if v not in ("overlay", "separate"):
            raise ValueError("输出类型只能为 overlay 或 separate")
        return v


class IndicatorUpdate(BaseModel):
    """自定义指标更新请求模型"""
    display_name: Optional[str] = Field(default=None, max_length=100, description="指标显示名称")
    category: Optional[str] = Field(default=None, max_length=50, description="指标分类")
    description: Optional[str] = Field(default=None, max_length=500, description="指标描述")
    formula: Optional[str] = Field(default=None, description="指标计算公式")
    default_parameters: Optional[Dict[str, Any]] = Field(default=None, description="默认参数")
    output_type: Optional[str] = Field(default=None, description="输出类型")
    line_config: Optional[List[Dict[str, Any]]] = Field(default=None, description="线条配置")
    is_active: Optional[bool] = Field(default=None, description="是否启用")


class IndicatorResponse(BaseModel):
    """自定义指标响应模型"""
    id: int = Field(description="指标ID")
    name: str = Field(description="指标名称")
    display_name: str = Field(description="指标显示名称")
    category: str = Field(description="指标分类")
    description: Optional[str] = Field(default=None, description="指标描述")
    formula: str = Field(description="指标计算公式")
    default_parameters: Optional[Dict[str, Any]] = Field(default=None, description="默认参数")
    output_type: str = Field(description="输出类型")
    line_config: Optional[List[Dict[str, Any]]] = Field(default=None, description="线条配置")
    is_active: bool = Field(description="是否启用")
    is_builtin: bool = Field(description="是否内置指标")
    created_at: datetime = Field(description="创建时间")
    updated_at: datetime = Field(description="更新时间")

    model_config = {"from_attributes": True}


class IndicatorCalcRequest(BaseModel):
    """指标计算请求模型"""
    indicator_name: str = Field(..., description="指标名称或内置指标名（MA/EMA/MACD/RSI等）")
    symbol: str = Field(..., min_length=6, max_length=6, description="股票代码")
    period: KlinePeriodEnum = Field(default=KlinePeriodEnum.DAILY, description="K线周期")
    count: int = Field(default=200, ge=1, le=1000, description="K线数量")
    parameters: Optional[Dict[str, Any]] = Field(default=None, description="计算参数")


class IndicatorCalcResponse(BaseModel):
    """指标计算结果响应模型"""
    indicator_name: str = Field(description="指标名称")
    symbol: str = Field(description="股票代码")
    parameters: Dict[str, Any] = Field(description="计算使用的参数")
    columns: List[str] = Field(description="输出列名列表")
    data: List[Dict[str, Any]] = Field(description="计算结果数据")
    dates: List[str] = Field(description="日期列表")
