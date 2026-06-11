/**
 * 全局类型定义模块
 *
 * 定义前后端数据交互的核心 TypeScript 类型。
 * 与后端 Pydantic Schema 保持一一对应。
 */

// ============================================================
// 通用类型
// ============================================================

/** API 统一响应格式 */
export interface ApiResponse<T = unknown> {
  code: number;           // 业务状态码
  message: string;        // 响应消息
  data: T;                // 响应数据
}

/** 分页请求参数 */
export interface PaginationParams {
  page: number;           // 当前页码
  pageSize: number;       // 每页条数
}

/** 分页响应数据 */
export interface PaginatedData<T> {
  items: T[];             // 数据列表
  total: number;          // 总条数
  page: number;           // 当前页码
  pageSize: number;       // 每页条数
}

// ============================================================
// 行情数据类型
// ============================================================

/** K线数据点 */
export interface KlineData {
  datetime: string;        // 日期时间
  open: number;            // 开盘价
  high: number;            // 最高价
  low: number;             // 最低价
  close: number;           // 收盘价
  volume: number;          // 成交量
  amount: number;          // 成交额
}

/** 股票基本信息 */
export interface StockInfo {
  symbol: string;          // 证券代码
  name: string;            // 证券名称
  market: string;          // 市场: SH/SZ
  industry: string;        // 所属行业
  list_date: string;       // 上市日期
}

/** 实时行情快照 */
export interface RealtimeQuote {
  name: string;            // 股票名称
  code: string;            // 股票代码
  price: number;           // 当前价格
  last_close: number;      // 昨收价格
  open: number;            // 今开价格
  change_amt: number;      // 涨跌额
  change_pct: number;      // 涨跌幅(%)
  high: number;            // 最高价
  low: number;             // 最低价
  amount_wan: number;      // 成交额(万元)
  turnover_pct: number;    // 换手率(%)
  pe_ttm: number;          // 市盈率(TTM)
  amplitude_pct: number;   // 振幅(%)
  mcap_yi: number;         // 流通市值(亿)
  float_mcap_yi: number;   // 总市值(亿)
  pb: number;              // 市净率(PB)
  limit_up: number;        // 涨停价
  limit_down: number;      // 跌停价
  vol_ratio: number;       // 量比
  pe_static: number;       // 静态市盈率
}

/** 股票筛选列表项 */
export interface StockListItem {
  code: string;            // 股票代码
  name: string;            // 股票名称
  price: number;           // 当前价格
  change_pct: number;      // 涨跌幅(%)
  pe_ttm: number;          // 市盈率(TTM)
  pb: number;              // 市净率
  mcap_yi: number;         // 流通市值(亿)
  total_mcap_yi: number;   // 总市值(亿)
  turnover_pct: number;    // 换手率(%)
  amount_wan: number;      // 成交额(万元)
  industry: string;        // 所属行业
}

/** 五档盘口数据 */
export interface OrderBook {
  code: string;            // 股票代码
  market: number;          // 市场编号
  bid1: number;            // 买一价
  bid_vol1: number;        // 买一量
  bid2: number;            // 买二价
  bid_vol2: number;        // 买二量
  bid3: number;            // 买三价
  bid_vol3: number;        // 买三量
  bid4: number;            // 买四价
  bid_vol4: number;        // 买四量
  bid5: number;            // 买五价
  bid_vol5: number;        // 买五量
  ask1: number;            // 卖一价
  ask_vol1: number;        // 卖一量
  ask2: number;            // 卖二价
  ask_vol2: number;        // 卖二量
  ask3: number;            // 卖三价
  ask_vol3: number;        // 卖三量
  ask4: number;            // 卖四价
  ask_vol4: number;        // 卖四量
  ask5: number;            // 卖五价
  ask_vol5: number;        // 卖五量
}

/** 资金流向数据 */
export interface FundFlow {
  date: string;            // 日期
  main_inflow: number;     // 主力净流入(万)
  retail_inflow: number;   // 散户净流入(万)
  total_inflow: number;    // 总净流入(万)
}

/** 研报信息 */
export interface ResearchReport {
  title: string;           // 研报标题
  author: string;          // 作者/机构
  date: string;            // 发布日期
  rating: string;          // 评级
  summary: string;         // 摘要
}

/** 新闻信息 */
export interface NewsItem {
  title: string;           // 新闻标题
  source: string;          // 来源
  date: string;            // 发布日期
  url: string;             // 链接地址
  summary: string;         // 摘要
}

/** 买卖信号 */
export interface TradeSignal {
  date: string;            // 信号日期
  type: 'buy' | 'sell';   // 信号类型
  price: number;           // 信号价格
  indicator: string;       // 产生信号的指标
  description: string;     // 信号描述
}

/** 个股详情聚合数据 */
export interface StockDetail {
  quote: RealtimeQuote;    // 实时行情
  valuation: {             // 估值指标
    pe_ttm: number;
    pb: number;
    mcap_yi: number;
    turnover_pct: number;
  };
  fund_flow: FundFlow[];   // 资金流向
  reports: ResearchReport[];// 研报列表
  news: NewsItem[];        // 新闻列表
  signals: TradeSignal[];  // 买卖信号
}

// ============================================================
// 策略相关类型
// ============================================================

/** 策略状态枚举 */
export type StrategyStatus = 'draft' | 'active' | 'paused' | 'archived';

/** 策略基本信息 */
export interface Strategy {
  id: number;
  name: string;
  description: string | null;
  strategy_type: string;
  strategy_category: 'trading' | 'selection';
  is_etf: boolean;
  parameters: Record<string, unknown> | null;
  code: string | null;
  status: StrategyStatus;
  is_builtin: boolean;
  current_version: string;
  created_at: string;
  updated_at: string;
}

/** 策略版本 */
export interface StrategyVersion {
  id: number;
  strategy_id: number;
  version: string;
  code: string;
  parameters: Record<string, unknown> | null;
  change_note: string | null;
  created_at: string;
}

/** 策略创建/更新请求 */
export interface StrategyRequest {
  name: string;
  description?: string;
  strategy_type: string;
  strategy_category?: 'trading' | 'selection';
  is_etf?: boolean;
  parameters?: Record<string, unknown>;
  code?: string;
  change_note?: string;
}

/** 策略参数优化请求 */
export interface StrategyOptimizeRequest {
  parameter_name: string;        // 待优化参数名
  min_value: number;             // 最小值
  max_value: number;             // 最大值
  step: number;                  // 步长
  target_metric: string;         // 优化目标指标(sharpe_ratio/total_return/max_drawdown)
  start_date: string;            // 回测开始日期
  end_date: string;              // 回测结束日期
  symbols: string[];             // 回测标的池
  initial_capital: number;       // 初始资金
}

/** 策略参数优化结果项 */
export interface StrategyOptimizeResult {
  parameter_value: number;       // 参数值
  total_return: number;          // 总收益率
  sharpe_ratio: number;          // 夏普比率
  max_drawdown: number;          // 最大回撤
  win_rate: number;              // 胜率
}

// ============================================================
// 回测相关类型
// ============================================================

/** 回测任务状态 */
export type BacktestStatus = 'pending' | 'running' | 'completed' | 'failed';

/** 回测请求参数 */
export interface BacktestRequest {
  strategy_id: number;
  task_name: string;
  start_date: string;       // 格式: YYYY-MM-DD
  end_date: string;         // 格式: YYYY-MM-DD
  symbols: string[];        // 股票代码列表
  initial_capital: number;  // 初始资金
  commission_rate?: number; // 手续费率
  slippage?: number;        // 滑点
  parameters?: Record<string, unknown>;
}

/** 回测结果 */
export interface BacktestResult {
  id: number;
  strategy_id: number;
  task_name: string;
  start_date: string;
  end_date: string;
  symbols: string[] | null;
  parameters: Record<string, unknown> | null;
  initial_capital: number;
  final_capital: number | null;
  total_return: number | null;
  annual_return: number | null;
  max_drawdown: number | null;
  sharpe_ratio: number | null;
  win_rate: number | null;
  total_trades: number;
  profit_trades: number;
  loss_trades: number;
  profit_loss_ratio: number | null;
  equity_curve: EquityCurvePoint[] | null;
  trades: BacktestTradeItem[] | null;
  status: BacktestStatus;
  error_message: string | null;
  created_at: string;
  completed_at: string | null;
}

/** 收益曲线数据点 */
export interface EquityCurvePoint {
  date: string;
  equity: number;
  benchmark?: number;
  drawdown?: number;
}

/** 回测交易明细项 */
export interface BacktestTradeItem {
  date: string;            // 交易日期
  side: 'buy' | 'sell';   // 买卖方向
  price: number;           // 成交价格
  quantity: number;        // 成交数量
  amount: number;          // 成交金额
  commission?: number;     // 佣金
  tax?: number;            // 印花税
  pnl?: number;            // 盈亏金额
  pnl_rate?: number;       // 盈亏比例(%)
  remark?: string;         // 备注
}

// ============================================================
// 模拟交易相关类型
// ============================================================

/** 订单方向 */
export type OrderSide = 'buy' | 'sell';

/** 订单类型 */
export type OrderType = 'market' | 'limit' | 'stop' | 'stop_limit';

/** 订单状态 */
export type OrderStatus = 'pending' | 'submitted' | 'filled' | 'partial' | 'cancelled' | 'rejected';

/** 交易账户 */
export interface Account {
  id: number;
  name: string;
  description: string | null;
  initial_capital: number;
  cash: number;
  frozen_cash: number;
  total_assets: number;
  total_profit: number;
  total_profit_rate: number;
  market_value: number;
  realized_pnl: number;      // 已实现盈亏
  unrealized_pnl: number;    // 未实现盈亏
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

/** 订单信息 */
export interface Order {
  id: number;
  account_id: number;
  strategy_id: number | null;
  order_id: string;
  symbol: string;
  symbol_name: string | null;
  side: OrderSide;
  order_type: OrderType;
  price: number | null;
  quantity: number;
  filled_quantity: number;
  avg_fill_price: number | null;
  stop_price: number | null;
  take_profit_price: number | null;
  status: OrderStatus;
  source: string;
  remark: string | null;
  created_at: string;
  updated_at: string;
  filled_at: string | null;
}

/** 下单请求 */
export interface OrderRequest {
  symbol: string;
  side: OrderSide;
  order_type: OrderType;
  price?: number;
  quantity: number;
  stop_price?: number;
  take_profit_price?: number;
  remark?: string;
}

/** 持仓信息 */
export interface Position {
  id: number;
  account_id: number;
  symbol: string;
  symbol_name: string | null;
  side: 'long' | 'short';
  total_quantity: number;
  available_quantity: number;
  avg_cost: number;
  total_cost: number;
  current_price: number;
  market_value: number;
  unrealized_pnl: number;
  unrealized_pnl_rate: number;
  realized_pnl: number;
  created_at: string;
  updated_at: string;
}

/** 成交记录 */
export interface TradeHistory {
  id: number;
  account_id: number;
  order_id: number | null;
  trade_id: string;
  symbol: string;
  symbol_name: string | null;
  side: OrderSide;
  price: number;
  quantity: number;
  amount: number;
  commission: number;
  tax: number;
  transfer_fee: number;
  total_fee: number;
  realized_pnl: number;
  source: string;
  traded_at: string;
}

// ============================================================
// 技术指标类型
// ============================================================

/** 内置指标信息 */
export interface BuiltinIndicator {
  name: string;            // 指标名称(英文)
  display_name: string;    // 指标显示名称(中文)
  category: string;        // 指标分类
  description: string;     // 指标描述
  params: Record<string, { // 默认参数
    default: number;
    min?: number;
    max?: number;
    description: string;
  }>;
  output_type: 'overlay' | 'separate';
}

/** 指标计算请求 */
export interface IndicatorCalcRequest {
  code: string;            // 股票代码
  indicator_name: string;  // 指标名称
  params?: Record<string, number>; // 参数
  category?: number;       // K线周期
  offset?: number;         // K线数量
}

/** 指标计算结果数据点 */
export interface IndicatorDataPoint {
  date: string;            // 日期
  values: Record<string, number>; // 指标值
}

/** 指标计算结果 */
export interface IndicatorCalcResult {
  indicator_name: string;  // 指标名称
  params: Record<string, number>; // 使用的参数
  data: IndicatorDataPoint[]; // 指标数据
}

/** 自定义公式计算请求 */
export interface CustomFormulaRequest {
  code: string;            // 股票代码
  formula: string;         // 自定义公式
  params?: Record<string, number>; // 参数
  category?: number;       // K线周期
  offset?: number;         // K线数量
}

/** 自定义指标 */
export interface CustomIndicator {
  id: number;
  name: string;
  display_name: string;
  category: string;
  description: string | null;
  formula: string;
  default_parameters: Record<string, unknown> | null;
  output_type: 'overlay' | 'separate';
  line_config: LineConfig[] | null;
  is_active: boolean;
  is_builtin: boolean;
  created_at: string;
  updated_at: string;
}

/** 自定义指标创建/更新请求 */
export interface CustomIndicatorRequest {
  name: string;
  display_name: string;
  category?: string;
  description?: string;
  formula: string;
  default_parameters?: Record<string, unknown>;
  output_type?: 'overlay' | 'separate';
  line_config?: LineConfig[];
}

/** 指标线条配置 */
export interface LineConfig {
  name: string;            // 线条名称
  color: string;           // 线条颜色
  width: number;           // 线条宽度
  type: 'solid' | 'dashed' | 'dotted';
}
