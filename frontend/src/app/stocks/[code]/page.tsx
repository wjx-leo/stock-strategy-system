/**
 * 个股详情页面
 *
 * 展示单只股票的详细信息:
 * - K线图组件（蜡烛图 + 技术指标叠加）
 * - 估值指标面板（PE/PB/市值/换手率）
 * - 技术指标选择和叠加
 * - 买卖信号标记
 * - 研报和新闻列表
 */

'use client';

import { useState, useEffect, useCallback, useRef } from 'react';
import { useParams } from 'next/navigation';
import dynamic from 'next/dynamic';
import { marketApi, indicatorApi, watchlistApi } from '@/services/api';
import type {
  RealtimeQuote,
  KlineData,
  StockDetail,
  OrderBook,
  BuiltinIndicator,
  IndicatorCalcResult,
  TradeSignal,
} from '@/types';
import Loading from '@/components/common/Loading';
import ErrorMessage from '@/components/common/ErrorMessage';

// 动态导入 ECharts 组件，避免 SSR 问题
const KlineChart = dynamic(() => import('@/components/charts/KlineChart'), {
  ssr: false,
  loading: () => <Loading text="正在加载K线图..." />,
});

/**
 * 个股详情页面组件
 */
export default function StockDetailPage() {
  const params = useParams();
  const code = params.code as string;

  // 数据状态
  const [quote, setQuote] = useState<RealtimeQuote | null>(null);
  const [klineData, setKlineData] = useState<KlineData[]>([]);
  const [orderbook, setOrderbook] = useState<OrderBook | null>(null);
  const [detail, setDetail] = useState<StockDetail | null>(null);
  const [builtinIndicators, setBuiltinIndicators] = useState<BuiltinIndicator[]>([]);
  const [overlayData, setOverlayData] = useState<IndicatorCalcResult | null>(null);
  const [separateData, setSeparateData] = useState<IndicatorCalcResult | null>(null);

  // UI 状态
  const [viewMode, setViewMode] = useState<'quote' | 'monitor'>('quote');
  const [klineCategory, setKlineCategory] = useState(4);
  const [selectedOverlay, setSelectedOverlay] = useState('MA');
  const [selectedSeparate, setSelectedSeparate] = useState('');
  const [signals, setSignals] = useState<TradeSignal[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  // 自选股状态
  const [isWatchlisted, setIsWatchlisted] = useState(false);
  const [watchlistLoading, setWatchlistLoading] = useState(false);
  const [showGroupModal, setShowGroupModal] = useState(false);
  const [groups, setGroups] = useState<string[]>(['默认分组']);
  const [selectedGroup, setSelectedGroup] = useState('默认分组');
  const [newGroupName, setNewGroupName] = useState('');

  // 指标自定义参数状态：{ indicatorName: { paramName: value } }
  const [indicatorParams, setIndicatorParams] = useState<Record<string, Record<string, number>>>({});
  // 当前正在编辑参数的指标名称
  const [editingIndicator, setEditingIndicator] = useState<string | null>(null);

  // 盯盘模式数据
  const [timelineData, setTimelineData] = useState<KlineData[]>([]);
  const [timelineMacdData, setTimelineMacdData] = useState<IndicatorCalcResult | null>(null);
  const [monitorRefreshing, setMonitorRefreshing] = useState(false);
  const monitorTimerRef = useRef<ReturnType<typeof setInterval> | null>(null);
  // 分时MACD参数
  const [macdParams, setMacdParams] = useState({ fast_period: 12, slow_period: 26, signal_period: 9 });

  /** 加载股票行情和K线数据 */
  const loadStockData = useCallback(async () => {
    if (!code) return;

    setLoading(true);
    setError(null);

    try {
      // 并行请求行情、K线、盘口、详情数据
      const [quoteRes, klineRes, orderbookRes, detailRes, indicatorsRes] =
        await Promise.allSettled([
          marketApi.getQuote(code),
          marketApi.getKline(code, klineCategory, klineCategory === 7 ? 244 : 200),
          marketApi.getOrderbook(code),
          marketApi.getStockDetail(code),
          indicatorApi.getBuiltin(),
        ]);

      if (quoteRes.status === 'fulfilled') {
        setQuote(quoteRes.value.data.data);
      }

      if (klineRes.status === 'fulfilled') {
        setKlineData(klineRes.value.data.data || []);
      }

      if (orderbookRes.status === 'fulfilled') {
        setOrderbook(orderbookRes.value.data.data);
      }

      if (detailRes.status === 'fulfilled') {
        const detailData = detailRes.value.data.data;
        setDetail(detailData);
        if (detailData.signals) {
          setSignals(detailData.signals);
        }
      }

      if (indicatorsRes.status === 'fulfilled') {
        const indicators = indicatorsRes.value.data.data || [];
        setBuiltinIndicators(indicators);
        // 初始化所有指标的默认参数
        const defaultParams: Record<string, Record<string, number>> = {};
        indicators.forEach((ind) => {
          if (ind.params) {
            const params: Record<string, number> = {};
            Object.entries(ind.params).forEach(([key, meta]) => {
              params[key] = (meta as { default: number }).default;
            });
            defaultParams[ind.name] = params;
          }
        });
        setIndicatorParams(defaultParams);
      }
    } catch (err) {
      setError('加载股票数据失败');
      console.error('加载股票数据失败:', err);
    } finally {
      setLoading(false);
    }
  }, [code, klineCategory]);

  /** 页面加载时获取数据 */
  useEffect(() => {
    loadStockData();
  }, [loadStockData]);

  /** 检查自选状态 */
  useEffect(() => {
    const checkWatchlistStatus = async () => {
      if (!code) return;
      try {
        const res = await watchlistApi.check(code);
        setIsWatchlisted(res.data?.data?.is_watchlisted || false);
      } catch {
        // 忽略错误，默认未自选
      }
    };
    checkWatchlistStatus();
  }, [code]);

  /** 加载分组列表 */
  const loadGroups = useCallback(async () => {
    try {
      const res = await watchlistApi.getGroups();
      if (res.data?.data) {
        setGroups(res.data.data);
      }
    } catch {
      // 忽略错误，使用默认分组
    }
  }, []);

  /** 切换自选状态 */
  const toggleWatchlist = useCallback(async () => {
    if (!code || !quote?.name || watchlistLoading) return;

    if (isWatchlisted) {
      // 取消自选
      setWatchlistLoading(true);
      try {
        await watchlistApi.remove(code);
        setIsWatchlisted(false);
      } catch (err) {
        console.error('取消自选失败:', err);
      } finally {
        setWatchlistLoading(false);
      }
    } else {
      // 添加自选 - 显示分组选择弹窗
      await loadGroups();
      setShowGroupModal(true);
    }
  }, [code, quote?.name, isWatchlisted, watchlistLoading, loadGroups]);

  /** 确认添加自选 */
  const confirmAddWatchlist = useCallback(async () => {
    if (!code || !quote?.name || watchlistLoading) return;

    const groupName = newGroupName.trim() || selectedGroup;
    setWatchlistLoading(true);
    try {
      await watchlistApi.add({ code, name: quote.name, group_name: groupName });
      setIsWatchlisted(true);
      setShowGroupModal(false);
      setNewGroupName('');
    } catch (err) {
      console.error('添加自选失败:', err);
    } finally {
      setWatchlistLoading(false);
    }
  }, [code, quote?.name, selectedGroup, newGroupName, watchlistLoading]);

  /** 获取指标当前参数值 */
  const getIndicatorParams = useCallback((indicatorName: string): Record<string, number> | undefined => {
    return indicatorParams[indicatorName];
  }, [indicatorParams]);

  /** 格式化指标显示标签（含参数），如 "MA(20)"、"MACD(12,26,9)" */
  const formatIndicatorLabel = useCallback((indicator: BuiltinIndicator): string => {
    const params = indicatorParams[indicator.name];
    if (!params || Object.keys(params).length === 0) {
      return indicator.display_name;
    }
    const values = Object.values(params).join(',');
    return `${indicator.display_name}(${values})`;
  }, [indicatorParams]);

  /** 更新指标的单个参数值 */
  const updateIndicatorParam = useCallback((indicatorName: string, paramName: string, value: number) => {
    setIndicatorParams((prev) => ({
      ...prev,
      [indicatorName]: {
        ...prev[indicatorName],
        [paramName]: value,
      },
    }));
  }, []);

  /** 重置指标参数为默认值 */
  const resetIndicatorParams = useCallback((indicator: BuiltinIndicator) => {
    if (!indicator.params) return;
    const defaults: Record<string, number> = {};
    Object.entries(indicator.params).forEach(([key, meta]) => {
      defaults[key] = (meta as { default: number }).default;
    });
    setIndicatorParams((prev) => ({
      ...prev,
      [indicator.name]: defaults,
    }));
  }, []);

  /** 计算叠加指标 (MA/BOLL 等) */
  const calcOverlayIndicator = useCallback(async (indicatorName: string, customParams?: Record<string, number>) => {
    if (!code || !indicatorName) return;

    try {
      const res = await indicatorApi.calculate({
        code,
        indicator_name: indicatorName,
        params: customParams || getIndicatorParams(indicatorName),
        category: klineCategory,
        offset: 200,
      });
      setOverlayData(res.data.data);
      setSelectedOverlay(indicatorName);
    } catch (err) {
      console.error('计算叠加指标失败:', err);
    }
  }, [code, klineCategory, getIndicatorParams]);

  /** 计算独立窗口指标 (MACD/RSI/KDJ 等) */
  const calcSeparateIndicator = useCallback(async (indicatorName: string, customParams?: Record<string, number>) => {
    if (!code) return;

    // 清空独立窗口指标
    if (indicatorName === selectedSeparate && !customParams) {
      setSeparateData(null);
      setSelectedSeparate('');
      return;
    }

    try {
      const res = await indicatorApi.calculate({
        code,
        indicator_name: indicatorName,
        params: customParams || getIndicatorParams(indicatorName),
        category: klineCategory,
        offset: 200,
      });
      setSeparateData(res.data.data);
      setSelectedSeparate(indicatorName);
    } catch (err) {
      console.error('计算独立窗口指标失败:', err);
    }
  }, [code, klineCategory, selectedSeparate, getIndicatorParams]);

  /** 加载盯盘数据：分时K线 + 分时MACD */
  const loadMonitorData = useCallback(async () => {
    if (!code) return;
    setMonitorRefreshing(true);
    try {
      const [klineRes, macdRes] = await Promise.allSettled([
        marketApi.getKline(code, 7, 244),
        indicatorApi.calculate({
          code,
          indicator_name: 'MACD',
          params: macdParams,
          category: 7,
          offset: 500,
        }),
      ]);

      if (klineRes.status === 'fulfilled') {
        const allData: KlineData[] = klineRes.value.data.data || [];
        // 只保留最后一个交易日的数据
        const dates = allData.map((k) => k.datetime.split(' ')[0]);
        const lastDate = dates[dates.length - 1];
        let todayStartIdx = 0;
        for (let i = dates.length - 1; i >= 0; i--) {
          if (dates[i] !== lastDate) {
            todayStartIdx = i + 1;
            break;
          }
        }
        setTimelineData(allData.slice(todayStartIdx));
      }
      if (macdRes.status === 'fulfilled') {
        const macdResult = macdRes.value.data.data;
        // MACD也过滤到当天数据
        if (macdResult?.data && macdResult.data.length > 0) {
          const lastDate = macdResult.data[macdResult.data.length - 1].date?.split(' ')[0] || '';
          let todayStartIdx = 0;
          for (let i = macdResult.data.length - 1; i >= 0; i--) {
            if (!macdResult.data[i].date?.startsWith(lastDate)) {
              todayStartIdx = i + 1;
              break;
            }
          }
          setTimelineMacdData({
            ...macdResult,
            data: macdResult.data.slice(todayStartIdx),
          });
        } else {
          setTimelineMacdData(macdResult);
        }
      }
    } catch (err) {
      console.error('加载盯盘数据失败:', err);
    } finally {
      setMonitorRefreshing(false);
    }
  }, [code, macdParams]);

  /** 进入/退出盯盘模式时，管理自动刷新定时器 */
  useEffect(() => {
    if (viewMode === 'monitor') {
      // 进入盯盘模式：立即加载数据，然后每分钟刷新
      loadMonitorData();
      monitorTimerRef.current = setInterval(() => {
        loadMonitorData();
      }, 60000);
    } else {
      // 退出盯盘模式：清除定时器
      if (monitorTimerRef.current) {
        clearInterval(monitorTimerRef.current);
        monitorTimerRef.current = null;
      }
    }
    return () => {
      if (monitorTimerRef.current) {
        clearInterval(monitorTimerRef.current);
        monitorTimerRef.current = null;
      }
    };
  }, [viewMode, loadMonitorData]);

  /** K线周期变化时，自动重新计算已选中的指标 */
  const prevCategoryRef = useRef(klineCategory);
  useEffect(() => {
    if (prevCategoryRef.current === klineCategory) return;
    prevCategoryRef.current = klineCategory;
    if (selectedOverlay) calcOverlayIndicator(selectedOverlay);
    if (selectedSeparate) calcSeparateIndicator(selectedSeparate);
  }, [klineCategory, selectedOverlay, selectedSeparate, calcOverlayIndicator, calcSeparateIndicator]);

  /** K线周期切换 */
  const CATEGORY_OPTIONS = [
    { value: 4, label: '日K' },
    { value: 5, label: '周K' },
    { value: 6, label: '月K' },
    { value: 8, label: '5分钟' },
    { value: 9, label: '15分钟' },
    { value: 10, label: '30分钟' },
    { value: 11, label: '60分钟' },
  ];

  // 叠加指标参数颜色映射（与 KlineChart OVERLAY_KEY_COLORS 一致）
  // 参数顺序：period1→短期黄, period2→中期蓝, period3→长期红；BOLL: period→中轨黄, std_dev→上轨蓝
  const PARAM_COLOR_MAP: Record<string, string[]> = {
    MA: ['#f59e0b', '#3b82f6', '#ef4444'],
    EMA: ['#f59e0b', '#3b82f6', '#ef4444'],
    BOLL: ['#f59e0b', '#3b82f6'],
  };
  const PARAM_DEFAULT_COLORS = ['#f59e0b', '#3b82f6', '#ef4444', '#8b5cf6', '#06b6d4'];

  // 筛选出叠加型和独立型指标
  const overlayIndicators = builtinIndicators.filter((i) => i.output_type === 'overlay');
  const separateIndicators = builtinIndicators.filter((i) => i.output_type === 'separate');

  if (loading) {
    return <Loading text="正在加载个股详情..." />;
  }

  if (error) {
    return <ErrorMessage message={error} onRetry={loadStockData} />;
  }

  return (
    <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-6">
      {/* 股票标题栏 */}
      {quote && (
        <div className="flex items-center justify-between mb-6">
          <div className="flex items-center space-x-4">
            <h1 className="text-2xl font-bold text-gray-900">{quote.name}</h1>
            <span className="text-lg text-gray-500 font-mono">{code}</span>
            <button
              onClick={() => setViewMode(viewMode === 'monitor' ? 'quote' : 'monitor')}
              className={`ml-4 px-3 py-1 text-sm rounded font-medium transition-colors ${
                viewMode === 'monitor'
                  ? 'bg-red-600 text-white'
                  : 'bg-gray-100 text-gray-600 hover:bg-red-50 hover:text-red-600'
              }`}
            >
              {viewMode === 'monitor' ? '退出盯盘' : '盯盘'}
            </button>
            <button
              onClick={toggleWatchlist}
              disabled={watchlistLoading}
              className={`px-3 py-1 text-sm rounded font-medium transition-colors ${
                isWatchlisted
                  ? 'bg-yellow-500 text-white hover:bg-yellow-600'
                  : 'bg-gray-100 text-gray-600 hover:bg-yellow-50 hover:text-yellow-600'
              } ${watchlistLoading ? 'opacity-50 cursor-not-allowed' : ''}`}
            >
              {watchlistLoading ? '处理中...' : isWatchlisted ? '已自选 ★' : '加自选 ☆'}
            </button>
            {viewMode === 'monitor' && monitorRefreshing && (
              <span className="text-xs text-gray-400 animate-pulse">刷新中...</span>
            )}
          </div>
          <div className="flex items-center space-x-6">
            <div className="text-right">
              <p className={`text-3xl font-bold ${
                quote.change_pct > 0 ? 'text-stock-up' : quote.change_pct < 0 ? 'text-stock-down' : 'text-gray-900'
              }`}>
                {quote.price?.toFixed(2)}
              </p>
              <p className={`text-sm ${
                quote.change_pct > 0 ? 'text-stock-up' : quote.change_pct < 0 ? 'text-stock-down' : 'text-gray-500'
              }`}>
                {quote.change_amt > 0 ? '+' : ''}{quote.change_amt?.toFixed(2)}
                {' '}
                ({quote.change_pct > 0 ? '+' : ''}{quote.change_pct?.toFixed(2)}%)
              </p>
            </div>
          </div>
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-4 gap-6">
        {/* 左侧: K线图和指标 */}
        <div className="lg:col-span-3 space-y-4">
          {/* 盯盘模式: 分时图 + 分时MACD */}
          {viewMode === 'monitor' ? (
            <>
              {/* 分时图 */}
              <div className="card p-4">
                <div className="flex items-center justify-between mb-2">
                  <h3 className="text-sm font-semibold text-gray-700">分时走势</h3>
                  <span className="text-xs text-gray-400">每分钟自动刷新</span>
                </div>
                <KlineChart
                  klineData={timelineData}
                  isTimeline={true}
                  height={400}
                />
              </div>
              {/* 分时MACD */}
              <div className="card p-4">
                <div className="flex items-center justify-between mb-2">
                  <h3 className="text-sm font-semibold text-gray-700">分时 MACD</h3>
                  <div className="flex items-center space-x-2">
                    {[
                      { key: 'fast_period', label: '快线' },
                      { key: 'slow_period', label: '慢线' },
                      { key: 'signal_period', label: '信号' },
                    ].map((p) => (
                      <div key={p.key} className="flex items-center space-x-1">
                        <span className="text-xs text-gray-500">{p.label}</span>
                        <input
                          type="number"
                          min={1}
                          max={100}
                          value={macdParams[p.key as keyof typeof macdParams]}
                          onChange={(e) => {
                            const val = parseInt(e.target.value, 10);
                            if (val > 0) {
                              setMacdParams((prev) => ({ ...prev, [p.key]: val }));
                            }
                          }}
                          className="w-12 px-1 py-0.5 text-xs text-center border border-gray-300 rounded focus:ring-1 focus:ring-primary-500 focus:border-primary-500"
                        />
                      </div>
                    ))}
                  </div>
                </div>
                <KlineChart
                  klineData={timelineData}
                  separateIndicators={timelineMacdData?.data || []}
                  separateName="MACD"
                  separateOnly={true}
                  height={250}
                />
              </div>
            </>
          ) : (
            <>
              {/* K线周期选择 */}
              <div className="card p-4">
            <div className="flex items-center space-x-2 mb-3">
              {/* 周期选择 */}
              {CATEGORY_OPTIONS.map((opt) => (
                <button
                  key={opt.value}
                  onClick={() => setKlineCategory(opt.value)}
                  className={`px-3 py-1 text-sm rounded ${
                    klineCategory === opt.value
                      ? 'bg-primary-600 text-white'
                      : 'bg-gray-100 text-gray-600 hover:bg-gray-200'
                  }`}
                >
                  {opt.label}
                </button>
              ))}
            </div>

            {/* 指标选择 */}
            <div className="space-y-2">
              {/* 叠加指标行 */}
              <div className="flex items-center flex-wrap gap-2">
                <span className="text-xs text-gray-500 mr-1">叠加指标:</span>
                {overlayIndicators.map((ind) => (
                  <button
                    key={ind.name}
                    onClick={() => {
                      calcOverlayIndicator(ind.name);
                      setEditingIndicator(editingIndicator === ind.name ? null : ind.name);
                    }}
                    onDoubleClick={() => setEditingIndicator(editingIndicator === ind.name ? null : ind.name)}
                    className={`px-2 py-0.5 text-xs rounded ${
                      selectedOverlay === ind.name
                        ? 'bg-blue-100 text-blue-700 border border-blue-300'
                        : 'bg-gray-50 text-gray-500 hover:bg-gray-100'
                    }`}
                    title="点击应用，双击编辑参数"
                  >
                    {formatIndicatorLabel(ind)}
                  </button>
                ))}
              </div>

              {/* 独立指标行 */}
              <div className="flex items-center flex-wrap gap-2">
                <span className="text-xs text-gray-500 mr-1">独立指标:</span>
                {separateIndicators.map((ind) => (
                  <button
                    key={ind.name}
                    onClick={() => {
                      calcSeparateIndicator(ind.name);
                      setEditingIndicator(editingIndicator === ind.name ? null : ind.name);
                    }}
                    onDoubleClick={() => setEditingIndicator(editingIndicator === ind.name ? null : ind.name)}
                    className={`px-2 py-0.5 text-xs rounded ${
                      selectedSeparate === ind.name
                        ? 'bg-purple-100 text-purple-700 border border-purple-300'
                        : 'bg-gray-50 text-gray-500 hover:bg-gray-100'
                    }`}
                    title="点击应用，双击编辑参数"
                  >
                    {formatIndicatorLabel(ind)}
                  </button>
                ))}
              </div>

              {/* 参数编辑面板 */}
              {editingIndicator && (() => {
                const indicator = builtinIndicators.find((i) => i.name === editingIndicator);
                if (!indicator || !indicator.params) return null;
                const currentParams = indicatorParams[indicator.name] || {};
                const paramEntries = Object.entries(indicator.params);

                return (
                  <div className="flex items-center flex-wrap gap-3 p-2 bg-gray-50 rounded border border-gray-200">
                    <span className="text-xs font-medium text-gray-600">
                      {indicator.display_name} 参数:
                    </span>
                    {paramEntries.map(([key, meta], paramIdx) => {
                      const paramMeta = meta as { default: number; min: number; max: number; description: string };
                      const isOverlay = indicator.output_type === 'overlay';
                      const palette = PARAM_COLOR_MAP[indicator.name] || PARAM_DEFAULT_COLORS;
                      const dotColor = isOverlay ? palette[paramIdx % palette.length] : null;
                      return (
                        <div key={key} className="flex items-center gap-1">
                          {dotColor && (
                            <span
                              className="inline-block w-2 h-2 rounded-full flex-shrink-0"
                              style={{ backgroundColor: dotColor }}
                            />
                          )}
                          <label className="text-xs text-gray-500" title={paramMeta.description}>
                            {paramMeta.description}:
                          </label>
                          <input
                            type="number"
                            className="w-16 px-1.5 py-0.5 text-xs border border-gray-300 rounded focus:outline-none focus:border-blue-400"
                            value={currentParams[key] ?? paramMeta.default}
                            min={paramMeta.min}
                            max={paramMeta.max}
                            step={paramMeta.default % 1 === 0 ? 1 : 0.1}
                            onChange={(e) => {
                              const val = parseFloat(e.target.value);
                              if (!isNaN(val) && val >= paramMeta.min && val <= paramMeta.max) {
                                updateIndicatorParam(indicator.name, key, val);
                              }
                            }}
                          />
                        </div>
                      );
                    })}
                    <button
                      onClick={() => {
                        // 应用参数并重新计算
                        const params = indicatorParams[indicator.name];
                        if (indicator.output_type === 'overlay') {
                          calcOverlayIndicator(indicator.name, params);
                        } else {
                          calcSeparateIndicator(indicator.name, params);
                        }
                      }}
                      className="px-2 py-0.5 text-xs bg-blue-500 text-white rounded hover:bg-blue-600"
                    >
                      应用
                    </button>
                    <button
                      onClick={() => resetIndicatorParams(indicator)}
                      className="px-2 py-0.5 text-xs bg-gray-300 text-gray-600 rounded hover:bg-gray-400"
                    >
                      重置
                    </button>
                    <button
                      onClick={() => setEditingIndicator(null)}
                      className="px-2 py-0.5 text-xs text-gray-400 hover:text-gray-600"
                    >
                      关闭
                    </button>
                  </div>
                );
              })()}
            </div>
          </div>

          {/* K线图 */}
          <div className="card p-4">
            <KlineChart
              klineData={klineData}
              overlayIndicators={overlayData?.data || []}
              overlayNames={selectedOverlay ? [selectedOverlay] : []}
              separateIndicators={separateData?.data || []}
              separateName={selectedSeparate}
              signals={signals}
              height={selectedSeparate ? 700 : 500}
            />
          </div>
            </>
          )}
        </div>

        {/* 右侧: 盘口和估值信息 */}
        <div className="space-y-4">
          {/* 估值指标面板 */}
          {detail?.valuation && (
            <div className="card p-4">
              <h3 className="text-sm font-semibold text-gray-700 mb-3">估值指标</h3>
              <div className="space-y-3">
                {[
                  { label: 'PE(TTM)', value: detail.valuation.pe_ttm?.toFixed(2) },
                  { label: 'PB', value: detail.valuation.pb?.toFixed(2) },
                  { label: '总市值', value: `${detail.valuation.mcap_yi?.toFixed(2)} 亿` },
                  { label: '换手率', value: `${detail.valuation.turnover_pct?.toFixed(2)}%` },
                ].map((item) => (
                  <div key={item.label} className="flex items-center justify-between">
                    <span className="text-sm text-gray-500">{item.label}</span>
                    <span className="text-sm font-mono font-medium">{item.value ?? '-'}</span>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* 五档盘口 */}
          {orderbook && (
            <div className="card p-4">
              <h3 className="text-sm font-semibold text-gray-700 mb-3">五档盘口</h3>
              <div className="space-y-1.5">
                {/* 卖盘 (从卖五到卖一) */}
                {[5, 4, 3, 2, 1].map((level) => {
                  const askPrice = orderbook[`ask${level}` as keyof OrderBook] as number;
                  const askVol = orderbook[`ask_vol${level}` as keyof OrderBook] as number;
                  return (
                    <div key={`ask-${level}`} className="flex items-center justify-between text-sm">
                      <span className="text-gray-500 w-12">卖{level}</span>
                      <span className="text-stock-down font-mono">{askPrice?.toFixed(2) ?? '-'}</span>
                      <span className="text-gray-600 font-mono">{askVol ?? 0}</span>
                    </div>
                  );
                })}

                {/* 分隔线 */}
                <div className="border-t border-gray-200 my-2" />

                {/* 买盘 (从买一到买五) */}
                {[1, 2, 3, 4, 5].map((level) => {
                  const bidPrice = orderbook[`bid${level}` as keyof OrderBook] as number;
                  const bidVol = orderbook[`bid_vol${level}` as keyof OrderBook] as number;
                  return (
                    <div key={`bid-${level}`} className="flex items-center justify-between text-sm">
                      <span className="text-gray-500 w-12">买{level}</span>
                      <span className="text-stock-up font-mono">{bidPrice?.toFixed(2) ?? '-'}</span>
                      <span className="text-gray-600 font-mono">{bidVol ?? 0}</span>
                    </div>
                  );
                })}
              </div>
            </div>
          )}

          {/* 新闻列表 */}
          {detail?.news && detail.news.length > 0 && (
            <div className="card p-4">
              <h3 className="text-sm font-semibold text-gray-700 mb-3">相关新闻</h3>
              <div className="space-y-3">
                {detail.news.slice(0, 5).map((item, idx) => (
                  <div key={idx} className="border-b border-gray-100 pb-2 last:border-0">
                    <p className="text-sm font-medium text-gray-800 line-clamp-2">{item.title}</p>
                    <p className="text-xs text-gray-400 mt-1">{item.source} - {item.date}</p>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* 研报列表 */}
          {detail?.reports && detail.reports.length > 0 && (
            <div className="card p-4">
              <h3 className="text-sm font-semibold text-gray-700 mb-3">研究报告</h3>
              <div className="space-y-3">
                {detail.reports.slice(0, 5).map((report, idx) => (
                  <div key={idx} className="border-b border-gray-100 pb-2 last:border-0">
                    <p className="text-sm font-medium text-gray-800 line-clamp-2">{report.title}</p>
                    <div className="flex items-center space-x-2 mt-1">
                      <span className="text-xs text-blue-600 bg-blue-50 px-1.5 py-0.5 rounded">
                        {report.rating}
                      </span>
                      <span className="text-xs text-gray-400">{report.author}</span>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      </div>

      {/* 分组选择弹窗 */}
      {showGroupModal && (
        <div className="fixed inset-0 bg-black bg-opacity-50 flex items-center justify-center z-50">
          <div className="bg-white rounded-lg p-6 w-96 max-w-full mx-4">
            <h3 className="text-lg font-semibold text-gray-900 mb-4">选择分组</h3>

            {/* 已有分组列表 */}
            <div className="mb-4">
              <label className="block text-sm text-gray-600 mb-2">选择已有分组：</label>
              <div className="flex flex-wrap gap-2">
                {groups.map(group => (
                  <button
                    key={group}
                    onClick={() => {
                      setSelectedGroup(group);
                      setNewGroupName('');
                    }}
                    className={`px-3 py-1.5 text-sm rounded-lg transition-colors ${
                      selectedGroup === group && !newGroupName
                        ? 'bg-blue-600 text-white'
                        : 'bg-gray-100 text-gray-700 hover:bg-gray-200'
                    }`}
                  >
                    {group}
                  </button>
                ))}
              </div>
            </div>

            {/* 新建分组 */}
            <div className="mb-6">
              <label className="block text-sm text-gray-600 mb-2">或新建分组：</label>
              <input
                type="text"
                value={newGroupName}
                onChange={(e) => {
                  setNewGroupName(e.target.value);
                  if (e.target.value) setSelectedGroup('');
                }}
                placeholder="输入新分组名称"
                className="w-full px-3 py-2 border border-gray-300 rounded-lg text-sm focus:ring-2 focus:ring-blue-500 focus:border-blue-500"
              />
            </div>

            {/* 操作按钮 */}
            <div className="flex justify-end space-x-3">
              <button
                onClick={() => {
                  setShowGroupModal(false);
                  setNewGroupName('');
                }}
                className="px-4 py-2 text-sm text-gray-600 hover:text-gray-800"
              >
                取消
              </button>
              <button
                onClick={confirmAddWatchlist}
                disabled={watchlistLoading}
                className={`px-4 py-2 text-sm bg-blue-600 text-white rounded-lg hover:bg-blue-700 ${
                  watchlistLoading ? 'opacity-50 cursor-not-allowed' : ''
                }`}
              >
                {watchlistLoading ? '添加中...' : '确认添加'}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
