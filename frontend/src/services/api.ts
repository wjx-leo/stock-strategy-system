/**
 * API 请求服务模块
 *
 * 封装 axios 实例，提供统一的请求/响应拦截。
 * 所有业务 API 调用统一从此模块导出。
 */

import axios, { AxiosInstance, AxiosResponse, InternalAxiosRequestConfig } from 'axios';
import type {
  ApiResponse,
  Strategy,
  StrategyRequest,
  StrategyVersion,
  StrategyOptimizeRequest,
  StrategyOptimizeResult,
  BacktestRequest,
  BacktestResult,
  OrderRequest,
  Order,
  Position,
  Account,
  TradeHistory,
  RealtimeQuote,
  KlineData,
  OrderBook,
  StockListItem,
  StockDetail,
  BuiltinIndicator,
  IndicatorCalcRequest,
  IndicatorCalcResult,
  CustomFormulaRequest,
  CustomIndicator,
  CustomIndicatorRequest,
  PaginatedData,
} from '@/types';

/**
 * 创建 axios 实例
 *
 * 配置基础 URL、超时时间、请求头等。
 * 开发环境通过 next.config.js 的 rewrites 代理到后端。
 */
const apiClient: AxiosInstance = axios.create({
  baseURL: '/api/v1',
  timeout: 180000,  // 默认3分钟，策略执行需要较长时间
  headers: {
    'Content-Type': 'application/json',
  },
});

/**
 * 请求拦截器
 *
 * 在每个请求发出前统一处理:
 *   - 注入 JWT 令牌到请求头
 *   - 记录请求日志（开发环境）
 */
apiClient.interceptors.request.use(
  (config: InternalAxiosRequestConfig) => {
    // 从 localStorage 获取令牌（仅客户端）
    if (typeof window !== 'undefined') {
      const token = localStorage.getItem('access_token');
      if (token) {
        config.headers.Authorization = `Bearer ${token}`;
      }
    }
    return config;
  },
  (error) => {
    return Promise.reject(error);
  }
);

/**
 * 响应拦截器
 *
 * 统一处理后端响应:
 *   - 401 未授权：清除令牌并跳转登录
 *   - 其他错误：提取错误消息
 */
apiClient.interceptors.response.use(
  (response: AxiosResponse) => {
    return response;
  },
  (error) => {
    if (error.response?.status === 401) {
      // 令牌过期或无效，清除本地令牌
      if (typeof window !== 'undefined') {
        localStorage.removeItem('access_token');
      }
    }
    return Promise.reject(error);
  }
);

// ============================================================
// 行情数据 API
// ============================================================

/** 行情相关接口 */
export const marketApi = {
  /** 获取单只股票实时行情 */
  getQuote: (code: string) =>
    apiClient.get<ApiResponse<RealtimeQuote>>(`/market/quote/${code}`),

  /** 获取K线数据 */
  getKline: (code: string, category: number = 4, offset: number = 100) =>
    apiClient.get<ApiResponse<KlineData[]>>(`/market/kline/${code}`, {
      params: { category, offset },
    }),

  /** 获取五档盘口 */
  getOrderbook: (code: string) =>
    apiClient.get<ApiResponse<OrderBook>>(`/market/orderbook/${code}`),

  /** 获取股票筛选列表 */
  getStocks: (params: {
    keyword?: string;
    industry?: string;
    concept?: string;
    pe_min?: number;
    pe_max?: number;
    mcap_min?: number;
    mcap_max?: number;
    change_min?: number;
    change_max?: number;
    page?: number;
    page_size?: number;
  }) =>
    apiClient.get<ApiResponse<PaginatedData<StockListItem>>>('/market/stocks', { params }),

  /** 获取行业列表 */
  getIndustries: () =>
    apiClient.get<ApiResponse<string[]>>('/market/industries'),

  /** 获取概念板块列表 */
  getConcepts: () =>
    apiClient.get<ApiResponse<Array<{ code: string; name: string }>>>('/market/concepts'),

  /** 获取个股详情聚合数据 */
  getStockDetail: (code: string) =>
    apiClient.get<ApiResponse<StockDetail>>(`/market/stock/${code}/detail`),

  /** 智能选股 */
  stockSelection: (params: {
    strategy_id?: number | null;
    industries?: string[];
    min_market_cap?: number;
    max_market_cap?: number;
    min_pe?: number;
    max_pe?: number;
    min_pb?: number;
    max_pb?: number;
    min_change_pct?: number;
    max_change_pct?: number;
    min_turnover?: number;
    max_turnover?: number;
  }) =>
    apiClient.post<ApiResponse<{ items: Array<{
      code: string;
      name: string;
      price: number;
      change_pct: number;
      pe_ttm: number;
      pb: number;
      mcap_yi: number;
      turnover_pct: number;
      match_score?: number;
      match_reasons?: string[];
    }> }>>('/market/stock-selection', params),

  /** 获取ETF列表 */
  getEtfs: (params?: {
    keyword?: string;
    page?: number;
    page_size?: number;
  }) =>
    apiClient.get<ApiResponse<{
      items: Array<{
        code: string;
        name: string;
        price: number;
        change_pct: number;
        amount_wan: number;
        turnover_pct: number;
      }>;
      total: number;
      page: number;
      page_size: number;
    }>>('/market/etfs', { params }),

  /** 获取大盘指数行情 */
  getIndices: () =>
    apiClient.get<ApiResponse<Array<{
      code: string;
      name: string;
      price: number;
      change_pct: number;
      change_amt: number;
      volume: number;
      high: number;
      low: number;
      open: number;
      last_close: number;
    }>>>('/market/indices'),

  /** 获取首页聚合数据（大盘指数） */
  getHomepage: () =>
    apiClient.get<ApiResponse<{
      indices: Array<{
        code: string;
        name: string;
        price: number;
        change_pct: number;
        change_amt: number;
        volume: number;
        high: number;
        low: number;
        open: number;
        last_close: number;
      }>;
    }>>('/market/homepage', { timeout: 60000 }),
};

// ============================================================
// 技术指标 API
// ============================================================

/** 技术指标相关接口 */
export const indicatorApi = {
  /** 获取内置指标列表 */
  getBuiltin: () =>
    apiClient.get<ApiResponse<BuiltinIndicator[]>>('/indicators/builtin'),

  /** 计算技术指标 */
  calculate: (data: IndicatorCalcRequest) =>
    apiClient.post<ApiResponse<IndicatorCalcResult>>('/indicators/calculate', data),

  /** 计算自定义公式 */
  calculateCustom: (data: CustomFormulaRequest) =>
    apiClient.post<ApiResponse<unknown>>('/indicators/custom/calculate', data),

  /** 获取自定义指标列表 */
  listCustom: () =>
    apiClient.get<ApiResponse<CustomIndicator[]>>('/indicators/custom'),

  /** 创建自定义指标 */
  createCustom: (data: CustomIndicatorRequest) =>
    apiClient.post<ApiResponse<CustomIndicator>>('/indicators/custom', data),

  /** 更新自定义指标 */
  updateCustom: (id: number, data: Partial<CustomIndicatorRequest>) =>
    apiClient.put<ApiResponse<CustomIndicator>>(`/indicators/custom/${id}`, data),

  /** 删除自定义指标 */
  deleteCustom: (id: number) =>
    apiClient.delete<ApiResponse<unknown>>(`/indicators/custom/${id}`),
};

// ============================================================
// 策略管理 API
// ============================================================

/** 策略相关接口 */
export const strategyApi = {
  /** 获取策略列表 */
  list: (status?: string) =>
    apiClient.get<ApiResponse<Strategy[]>>('/strategies', {
      params: status ? { status } : {},
    }),

  /** 获取策略详情 */
  get: (id: number) =>
    apiClient.get<ApiResponse<Strategy>>(`/strategies/${id}`),

  /** 创建策略 */
  create: (data: StrategyRequest) =>
    apiClient.post<ApiResponse<Strategy>>('/strategies', data),

  /** 更新策略 */
  update: (id: number, data: Partial<StrategyRequest>) =>
    apiClient.put<ApiResponse<Strategy>>(`/strategies/${id}`, data),

  /** 删除策略 */
  delete: (id: number) =>
    apiClient.delete<ApiResponse<unknown>>(`/strategies/${id}`),

  /** 获取策略版本历史 */
  getVersions: (id: number) =>
    apiClient.get<ApiResponse<StrategyVersion[]>>(`/strategies/${id}/versions`),

  /** 策略参数优化 */
  optimize: (id: number, data: StrategyOptimizeRequest) =>
    apiClient.post<ApiResponse<{
      parameter_name: string;
      target_metric: string;
      best_parameter: number;
      best_result: StrategyOptimizeResult;
      results: StrategyOptimizeResult[];
    }>>(`/strategies/${id}/optimize`, data),

  /** 执行选股策略（直接调用后端，绕过Next.js代理超时限制） */
  execute: (id: number, topN?: number) => {
    // 策略执行耗时较长（40-60秒），Next.js代理会30秒超时，因此直接调用后端
    const backendUrl = typeof window !== 'undefined'
      ? `http://${window.location.hostname}:8010/api/v1/strategies/${id}/execute?top_n=${topN || 20}`
      : `http://localhost:8010/api/v1/strategies/${id}/execute?top_n=${topN || 20}`;
    return axios.post<ApiResponse<{
      timestamp?: string;
      universe_size?: number;
      kline_count?: number;
      round1_passed?: number;
      round2_passed?: number;
      round3_passed?: number;
      results?: Array<{
        code: string;
        name: string;
        price: number;
        change_pct: number;
        amount_wan: number;
        score: number;
        r_squared: number;
        volume_ratio: number;
      }>;
      strategy_id?: number;
      strategy_name?: string;
      parameters?: Record<string, unknown>;
      has_code?: boolean;
      error?: string;
    }>>(backendUrl, null, { timeout: 180000 });
  },
};

// ============================================================
// 回测引擎 API
// ============================================================

/** 回测相关接口 */
export const backtestApi = {
  /** 执行回测 */
  run: (data: BacktestRequest) =>
    apiClient.post<ApiResponse<BacktestResult>>('/backtest/run', data),

  /** 获取回测结果列表 */
  listResults: (params?: { strategy_id?: number; status?: string }) =>
    apiClient.get<ApiResponse<BacktestResult[]>>('/backtest/results', { params }),

  /** 获取单个回测结果详情 */
  getResult: (id: number) =>
    apiClient.get<ApiResponse<BacktestResult>>(`/backtest/results/${id}`),
};

// ============================================================
// 模拟交易 API
// ============================================================

/** 交易相关接口 */
export const tradingApi = {
  /** 获取账户信息 */
  getAccount: () =>
    apiClient.get<ApiResponse<Account>>('/trading/account'),

  /** 下单 */
  placeOrder: (data: OrderRequest) =>
    apiClient.post<ApiResponse<Order>>('/trading/order', data),

  /** 撤单 */
  cancelOrder: (orderId: number) =>
    apiClient.delete<ApiResponse<Order>>(`/trading/order/${orderId}`),

  /** 获取订单列表 */
  listOrders: (params?: { status?: string; limit?: number }) =>
    apiClient.get<ApiResponse<Order[]>>('/trading/orders', { params }),

  /** 获取持仓列表 */
  listPositions: () =>
    apiClient.get<ApiResponse<Position[]>>('/trading/positions'),

  /** 获取成交历史 */
  getTradeHistory: (limit?: number) =>
    apiClient.get<ApiResponse<TradeHistory[]>>('/trading/history', {
      params: limit ? { limit } : {},
    }),

  /** 系统重置 */
  reset: () =>
    apiClient.post<ApiResponse<Account>>('/trading/reset'),
};

// ============================================================
// 自选股 API
// ============================================================

/** 自选股相关接口 */
export const watchlistApi = {
  /** 获取自选股列表（含实时行情） */
  list: (group_name?: string) =>
    apiClient.get<ApiResponse<Array<{
      id: number;
      code: string;
      name: string;
      group_name: string;
      remark: string | null;
      sort_order: number;
      created_at: string;
      updated_at: string;
      // 实时行情数据
      price: number;
      change: number;
      change_pct: number;
      volume: number;
      amount: number;
      high: number;
      low: number;
      open: number;
    }>>>('/watchlist/list', { params: group_name ? { group_name } : {} }),

  /** 获取所有分组名称 */
  getGroups: () =>
    apiClient.get<ApiResponse<string[]>>('/watchlist/groups'),

  /** 检查股票是否在自选中 */
  check: (code: string) =>
    apiClient.get<ApiResponse<{
      is_watchlisted: boolean;
      item: {
        id: number;
        code: string;
        name: string;
        group_name: string;
        remark: string | null;
      } | null;
    }>>(`/watchlist/check/${code}`),

  /** 添加自选股 */
  add: (data: { code: string; name: string; group_name?: string; remark?: string }) =>
    apiClient.post<ApiResponse<{
      id: number;
      code: string;
      name: string;
      group_name: string;
    }>>('/watchlist/add', data),

  /** 删除自选股 */
  remove: (code: string) =>
    apiClient.delete<ApiResponse<null>>(`/watchlist/remove/${code}`),

  /** 更新自选股信息 */
  update: (code: string, data: { group_name?: string; remark?: string; sort_order?: number }) =>
    apiClient.put<ApiResponse<{
      code: string;
      name: string;
      group_name: string;
      remark: string | null;
      sort_order: number;
    }>>(`/watchlist/update/${code}`, data),
};

/** 导出 axios 实例供特殊场景使用 */
export default apiClient;
