/**
 * 选股页面
 *
 * 提供选股功能:
 * - A股选股：选择A股选股策略，配置筛选条件，执行选股并展示结果
 * - ETF选股：选择ETF选股策略，配置筛选条件，执行ETF筛选并展示结果
 */

'use client';

import { useState, useEffect, useCallback } from 'react';
import { strategyApi, marketApi } from '@/services/api';
import type { Strategy } from '@/types';
import Loading from '@/components/common/Loading';
import ErrorMessage from '@/components/common/ErrorMessage';

/** 选股策略类型中文映射 */
const SELECTION_TYPE_MAP: Record<string, string> = {
  technical: '技术面选股',
  fundamental: '基本面选股',
  value: '价值选股',
  growth: '成长选股',
  momentum: '动量选股',
  custom: '自定义',
};

/** A股选股结果接口 */
interface StockResult {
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
}

/** ETF选股结果接口 */
interface EtfResult {
  code: string;
  name: string;
  price: number;
  change_pct: number;
  amount_wan: number;
  turnover_pct?: number;  // 策略执行结果可能不包含此字段
  score?: number;         // 策略执行结果的综合评分
  r_squared?: number;     // 策略执行结果的趋势强度
  volume_ratio?: number;  // 策略执行结果的量能比
}

/** A股筛选条件接口 */
interface StockFilterParams {
  strategy_id: number | null;
  industries: string[];
  min_market_cap: number;
  max_market_cap: number;
  min_pe: number;
  max_pe: number;
  min_pb: number;
  max_pb: number;
  min_change_pct: number;
  max_change_pct: number;
  min_turnover: number;
  max_turnover: number;
}

/** ETF筛选条件接口 */
interface EtfFilterParams {
  strategy_id: number | null;
  keyword: string;
  min_change_pct: number;
  max_change_pct: number;
  min_turnover: number;
  max_turnover: number;
}

/** Tab类型 */
type TabType = 'stock' | 'etf';

/** 行业列表 */
const INDUSTRY_LIST = [
  '半导体', '消费电子', '计算机', '通信', '医药生物',
  '食品饮料', '银行', '保险', '证券', '房地产',
  '汽车', '家电', '电力设备', '机械设备', '化工',
  '有色金属', '钢铁', '建筑材料', '交通运输', '传媒',
];

/**
 * 选股页面组件
 */
export default function StockSelectionPage() {
  // 当前Tab
  const [activeTab, setActiveTab] = useState<TabType>('stock');

  // ========== 策略列表 ==========
  const [stockStrategies, setStockStrategies] = useState<Strategy[]>([]);
  const [etfStrategies, setEtfStrategies] = useState<Strategy[]>([]);
  const [loadingStrategies, setLoadingStrategies] = useState(false);

  // ========== A股选股状态 ==========
  const [stockFilters, setStockFilters] = useState<StockFilterParams>({
    strategy_id: null,
    industries: [],
    min_market_cap: 0,
    max_market_cap: 0,
    min_pe: 0,
    max_pe: 0,
    min_pb: 0,
    max_pb: 0,
    min_change_pct: 0,
    max_change_pct: 0,
    min_turnover: 0,
    max_turnover: 0,
  });
  const [stockResults, setStockResults] = useState<StockResult[]>([]);
  const [stockLoading, setStockLoading] = useState(false);
  const [stockError, setStockError] = useState<string | null>(null);
  const [stockSearched, setStockSearched] = useState(false);

  // ========== ETF选股状态 ==========
  const [etfFilters, setEtfFilters] = useState<EtfFilterParams>({
    strategy_id: null,
    keyword: '',
    min_change_pct: 0,
    max_change_pct: 0,
    min_turnover: 0,
    max_turnover: 0,
  });
  const [etfResults, setEtfResults] = useState<EtfResult[]>([]);
  const [etfTotal, setEtfTotal] = useState(0);
  const [etfPage, setEtfPage] = useState(1);
  const [etfLoading, setEtfLoading] = useState(false);
  const [etfError, setEtfError] = useState<string | null>(null);
  const [etfSearched, setEtfSearched] = useState(false);
  const etfPageSize = 50;

  /**
   * 加载选股策略列表（按is_etf分别加载）
   */
  const loadStrategies = useCallback(async () => {
    setLoadingStrategies(true);
    try {
      const response = await strategyApi.list();
      const data = response.data;
      if (data && data.code === 200 && data.data) {
        const allSelection = (data.data || []).filter(
          (s: Strategy) => s.strategy_category === 'selection'
        );
        // A股选股策略: is_etf === false
        setStockStrategies(allSelection.filter((s: Strategy) => !s.is_etf));
        // ETF选股策略: is_etf === true
        setEtfStrategies(allSelection.filter((s: Strategy) => s.is_etf));
      }
    } catch (err) {
      console.error('加载选股策略失败:', err);
    } finally {
      setLoadingStrategies(false);
    }
  }, []);

  useEffect(() => {
    loadStrategies();
  }, [loadStrategies]);

  // ========== A股选股 ==========

  const updateStockFilter = (key: keyof StockFilterParams, value: unknown) => {
    setStockFilters(prev => ({ ...prev, [key]: value }));
  };

  const toggleIndustry = (industry: string) => {
    setStockFilters(prev => ({
      ...prev,
      industries: prev.industries.includes(industry)
        ? prev.industries.filter(i => i !== industry)
        : [...prev.industries, industry],
    }));
  };

  const handleStockSearch = async () => {
    setStockLoading(true);
    setStockError(null);
    setStockSearched(true);
    try {
      const params: Record<string, unknown> = {
        strategy_id: stockFilters.strategy_id,
        industries: stockFilters.industries.length > 0 ? stockFilters.industries : undefined,
        min_market_cap: stockFilters.min_market_cap > 0 ? stockFilters.min_market_cap : undefined,
        max_market_cap: stockFilters.max_market_cap > 0 ? stockFilters.max_market_cap : undefined,
        min_pe: stockFilters.min_pe > 0 ? stockFilters.min_pe : undefined,
        max_pe: stockFilters.max_pe > 0 ? stockFilters.max_pe : undefined,
        min_pb: stockFilters.min_pb > 0 ? stockFilters.min_pb : undefined,
        max_pb: stockFilters.max_pb > 0 ? stockFilters.max_pb : undefined,
        min_change_pct: stockFilters.min_change_pct !== 0 ? stockFilters.min_change_pct : undefined,
        max_change_pct: stockFilters.max_change_pct !== 0 ? stockFilters.max_change_pct : undefined,
        min_turnover: stockFilters.min_turnover > 0 ? stockFilters.min_turnover : undefined,
        max_turnover: stockFilters.max_turnover > 0 ? stockFilters.max_turnover : undefined,
      };
      const response = await marketApi.stockSelection(params);
      const data = response.data;
      if (data && data.code === 200 && data.data) {
        setStockResults(data.data.items || []);
      } else {
        setStockError(data?.message || '选股失败');
      }
    } catch {
      setStockError('选股请求失败，请稍后重试');
    } finally {
      setStockLoading(false);
    }
  };

  const handleStockReset = () => {
    setStockFilters({
      strategy_id: null, industries: [], min_market_cap: 0, max_market_cap: 0,
      min_pe: 0, max_pe: 0, min_pb: 0, max_pb: 0,
      min_change_pct: 0, max_change_pct: 0, min_turnover: 0, max_turnover: 0,
    });
    setStockResults([]);
    setStockSearched(false);
  };

  // ========== ETF选股 ==========

  const updateEtfFilter = (key: keyof EtfFilterParams, value: unknown) => {
    setEtfFilters(prev => ({ ...prev, [key]: value }));
  };

  const handleEtfSearch = async (p = 1) => {
    setEtfLoading(true);
    setEtfError(null);
    setEtfSearched(true);
    setEtfPage(p);
    try {
      // 如果选择了策略，调用策略执行API
      if (etfFilters.strategy_id) {
        const response = await strategyApi.execute(etfFilters.strategy_id, 20);
        const data = response.data;
        if (data && data.code === 200 && data.data) {
          const execData = data.data;
          if (execData.error) {
            setEtfError(execData.error);
          } else if (execData.results) {
            // 策略执行结果
            setEtfResults(execData.results);
            setEtfTotal(execData.results.length);
          } else if (execData.parameters && Object.keys(execData.parameters).length > 0) {
            // 策略有参数但无代码，使用参数筛选
            const params: Record<string, unknown> = { page: p, page_size: etfPageSize };
            if (etfFilters.keyword.trim()) params.keyword = etfFilters.keyword.trim();
            params.strategy_id = etfFilters.strategy_id;
            const etfRes = await marketApi.getEtfs(params);
            const etfData = etfRes.data;
            if (etfData && etfData.code === 200 && etfData.data) {
              setEtfResults(etfData.data.items || []);
              setEtfTotal(etfData.data.total || 0);
            }
          } else {
            setEtfError('策略无有效筛选条件');
          }
        } else {
          setEtfError(data?.message || '策略执行失败');
        }
      } else {
        // 无策略，使用普通ETF筛选
        const params: Record<string, unknown> = { page: p, page_size: etfPageSize };
        if (etfFilters.keyword.trim()) params.keyword = etfFilters.keyword.trim();
        if (etfFilters.min_change_pct !== 0) params.min_change_pct = etfFilters.min_change_pct;
        if (etfFilters.max_change_pct !== 0) params.max_change_pct = etfFilters.max_change_pct;
        if (etfFilters.min_turnover > 0) params.min_turnover = etfFilters.min_turnover;
        if (etfFilters.max_turnover > 0) params.max_turnover = etfFilters.max_turnover;
        const response = await marketApi.getEtfs(params);
        const data = response.data;
        if (data && data.code === 200 && data.data) {
          setEtfResults(data.data.items || []);
          setEtfTotal(data.data.total || 0);
        } else {
          setEtfError(data?.message || 'ETF筛选失败');
        }
      }
    } catch {
      setEtfError('ETF筛选请求失败，请稍后重试');
    } finally {
      setEtfLoading(false);
    }
  };

  const handleEtfReset = () => {
    setEtfFilters({ strategy_id: null, keyword: '', min_change_pct: 0, max_change_pct: 0, min_turnover: 0, max_turnover: 0 });
    setEtfResults([]);
    setEtfSearched(false);
    setEtfTotal(0);
  };

  /** 跳转个股详情 */
  const goToDetail = (code: string) => {
    window.open(`/stocks/${code}`, '_blank');
  };

  const etfTotalPages = Math.ceil(etfTotal / etfPageSize);

  /**
   * 渲染筛选结果表格（A股和ETF共用样式）
   */
  const renderStockResults = () => {
    if (stockError) return <ErrorMessage message={stockError} />;
    if (stockLoading) {
      return (
        <div className="card p-8">
          <Loading />
          <p className="text-center text-gray-500 mt-4">正在执行选股，请稍候...</p>
        </div>
      );
    }
    if (stockSearched && stockResults.length === 0) {
      return (
        <div className="card p-8 text-center">
          <p className="text-gray-500">未找到符合条件的股票</p>
          <p className="text-sm text-gray-400 mt-1">请调整筛选条件后重试</p>
        </div>
      );
    }
    if (stockResults.length > 0) {
      return (
        <div className="card">
          <div className="p-4 border-b border-gray-200">
            <h2 className="text-lg font-semibold text-gray-900">
              选股结果 <span className="text-sm font-normal text-gray-500 ml-2">共 {stockResults.length} 只股票</span>
            </h2>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full">
              <thead>
                <tr className="bg-gray-50 border-b border-gray-200">
                  <th className="px-4 py-3 text-left text-xs font-medium text-gray-500 uppercase">代码</th>
                  <th className="px-4 py-3 text-left text-xs font-medium text-gray-500 uppercase">名称</th>
                  <th className="px-4 py-3 text-right text-xs font-medium text-gray-500 uppercase">现价</th>
                  <th className="px-4 py-3 text-right text-xs font-medium text-gray-500 uppercase">涨跌幅</th>
                  <th className="px-4 py-3 text-right text-xs font-medium text-gray-500 uppercase">PE(TTM)</th>
                  <th className="px-4 py-3 text-right text-xs font-medium text-gray-500 uppercase">PB</th>
                  <th className="px-4 py-3 text-right text-xs font-medium text-gray-500 uppercase">市值(亿)</th>
                  <th className="px-4 py-3 text-right text-xs font-medium text-gray-500 uppercase">换手率</th>
                  {stockResults.some(r => r.match_score !== undefined) && (
                    <th className="px-4 py-3 text-right text-xs font-medium text-gray-500 uppercase">匹配度</th>
                  )}
                  <th className="px-4 py-3 text-center text-xs font-medium text-gray-500 uppercase">操作</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-gray-200">
                {stockResults.map((stock) => (
                  <tr key={stock.code} className="hover:bg-gray-50 cursor-pointer" onClick={() => goToDetail(stock.code)}>
                    <td className="px-4 py-3 text-sm font-mono text-gray-900">{stock.code}</td>
                    <td className="px-4 py-3 text-sm font-medium text-gray-900">{stock.name}</td>
                    <td className="px-4 py-3 text-sm text-right font-mono">{stock.price.toFixed(2)}</td>
                    <td className={`px-4 py-3 text-sm text-right font-mono ${stock.change_pct >= 0 ? 'text-stock-up' : 'text-stock-down'}`}>
                      {stock.change_pct >= 0 ? '+' : ''}{stock.change_pct.toFixed(2)}%
                    </td>
                    <td className="px-4 py-3 text-sm text-right font-mono text-gray-600">{stock.pe_ttm > 0 ? stock.pe_ttm.toFixed(2) : '-'}</td>
                    <td className="px-4 py-3 text-sm text-right font-mono text-gray-600">{stock.pb > 0 ? stock.pb.toFixed(2) : '-'}</td>
                    <td className="px-4 py-3 text-sm text-right font-mono text-gray-600">{stock.mcap_yi.toFixed(2)}</td>
                    <td className="px-4 py-3 text-sm text-right font-mono text-gray-600">{stock.turnover_pct.toFixed(2)}%</td>
                    {stockResults.some(r => r.match_score !== undefined) && (
                      <td className="px-4 py-3 text-sm text-right">
                        {stock.match_score !== undefined && (
                          <span className={`px-2 py-0.5 rounded-full text-xs font-medium ${
                            stock.match_score >= 80 ? 'bg-green-100 text-green-700' :
                            stock.match_score >= 60 ? 'bg-yellow-100 text-yellow-700' : 'bg-gray-100 text-gray-700'
                          }`}>{stock.match_score}分</span>
                        )}
                      </td>
                    )}
                    <td className="px-4 py-3 text-sm text-center">
                      <button onClick={(e) => { e.stopPropagation(); goToDetail(stock.code); }} className="text-primary-600 hover:text-primary-800 font-medium">详情</button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      );
    }
    return null;
  };

  const renderEtfResults = () => {
    if (etfError) return <ErrorMessage message={etfError} />;
    if (etfLoading) {
      return (
        <div className="card p-8">
          <Loading />
          <p className="text-center text-gray-500 mt-4">正在执行ETF筛选，请稍候...</p>
        </div>
      );
    }
    if (etfSearched && etfResults.length === 0) {
      return (
        <div className="card p-8 text-center">
          <p className="text-gray-500">未找到符合条件的ETF</p>
          <p className="text-sm text-gray-400 mt-1">请调整筛选条件后重试</p>
        </div>
      );
    }
    if (etfResults.length > 0) {
      return (
        <div className="card">
          <div className="p-4 border-b border-gray-200 flex items-center justify-between">
            <h2 className="text-lg font-semibold text-gray-900">
              ETF选股结果 <span className="text-sm font-normal text-gray-500 ml-2">共 {etfTotal} 只匹配</span>
            </h2>
            {etfTotalPages > 1 && (
              <div className="flex items-center space-x-2">
                <button onClick={() => handleEtfSearch(etfPage - 1)} disabled={etfPage <= 1} className="px-3 py-1 text-sm border rounded disabled:opacity-50">上一页</button>
                <span className="text-sm text-gray-600">{etfPage} / {etfTotalPages}</span>
                <button onClick={() => handleEtfSearch(etfPage + 1)} disabled={etfPage >= etfTotalPages} className="px-3 py-1 text-sm border rounded disabled:opacity-50">下一页</button>
              </div>
            )}
          </div>
          <div className="overflow-x-auto">
            <table className="w-full">
              <thead>
                <tr className="bg-gray-50 border-b border-gray-200">
                  <th className="px-4 py-3 text-left text-xs font-medium text-gray-500 uppercase">代码</th>
                  <th className="px-4 py-3 text-left text-xs font-medium text-gray-500 uppercase">名称</th>
                  <th className="px-4 py-3 text-right text-xs font-medium text-gray-500 uppercase">现价</th>
                  <th className="px-4 py-3 text-right text-xs font-medium text-gray-500 uppercase">涨跌幅</th>
                  <th className="px-4 py-3 text-right text-xs font-medium text-gray-500 uppercase">成交额(万)</th>
                  <th className="px-4 py-3 text-right text-xs font-medium text-gray-500 uppercase">换手率/评分</th>
                  <th className="px-4 py-3 text-center text-xs font-medium text-gray-500 uppercase">操作</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-gray-200">
                {etfResults.map((etf) => (
                  <tr key={etf.code} className="hover:bg-gray-50 cursor-pointer" onClick={() => goToDetail(etf.code)}>
                    <td className="px-4 py-3 text-sm font-mono text-gray-900">{etf.code}</td>
                    <td className="px-4 py-3 text-sm font-medium text-gray-900">{etf.name}</td>
                    <td className="px-4 py-3 text-sm text-right font-mono">{etf.price.toFixed(3)}</td>
                    <td className={`px-4 py-3 text-sm text-right font-mono ${etf.change_pct >= 0 ? 'text-stock-up' : 'text-stock-down'}`}>
                      {etf.change_pct >= 0 ? '+' : ''}{etf.change_pct.toFixed(2)}%
                    </td>
                    <td className="px-4 py-3 text-sm text-right font-mono text-gray-600">{etf.amount_wan > 0 ? etf.amount_wan.toFixed(0) : '-'}</td>
                    <td className="px-4 py-3 text-sm text-right font-mono text-gray-600">{etf.turnover_pct != null ? etf.turnover_pct.toFixed(2) + '%' : (etf.score != null ? etf.score.toFixed(1) : '-')}</td>
                    <td className="px-4 py-3 text-sm text-center">
                      <button onClick={(e) => { e.stopPropagation(); goToDetail(etf.code); }} className="text-primary-600 hover:text-primary-800 font-medium">详情</button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      );
    }
    return null;
  };

  return (
    <div className="min-h-screen bg-gray-50">
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-6">
        {/* 页面标题 */}
        <div className="mb-6">
          <h1 className="text-2xl font-bold text-gray-900">智能选股</h1>
          <p className="text-sm text-gray-500 mt-1">使用选股策略筛选符合条件的A股或ETF</p>
        </div>

        {/* Tab切换 */}
        <div className="mb-6">
          <div className="flex space-x-1 bg-gray-100 p-1 rounded-lg w-fit">
            <button onClick={() => setActiveTab('stock')} className={`px-6 py-2 text-sm font-medium rounded-md transition-colors ${activeTab === 'stock' ? 'bg-white text-primary-700 shadow-sm' : 'text-gray-600 hover:text-gray-900'}`}>
              A股选股
            </button>
            <button onClick={() => setActiveTab('etf')} className={`px-6 py-2 text-sm font-medium rounded-md transition-colors ${activeTab === 'etf' ? 'bg-white text-primary-700 shadow-sm' : 'text-gray-600 hover:text-gray-900'}`}>
              ETF选股
            </button>
          </div>
        </div>

        {/* ========== A股选股Tab ========== */}
        {activeTab === 'stock' && (
          <div className="grid grid-cols-1 lg:grid-cols-4 gap-6">
            {/* 左侧筛选面板 */}
            <div className="lg:col-span-1">
              <div className="card p-4 sticky top-20">
                <h2 className="text-lg font-semibold text-gray-900 mb-4">筛选条件</h2>

                {/* 选股策略 */}
                <div className="mb-4">
                  <label className="block text-sm font-medium text-gray-700 mb-1">选股策略</label>
                  {loadingStrategies ? <div className="text-sm text-gray-500">加载中...</div> : (
                    <select value={stockFilters.strategy_id || ''} onChange={(e) => updateStockFilter('strategy_id', e.target.value ? Number(e.target.value) : null)} className="w-full px-3 py-2 border border-gray-300 rounded-lg text-sm focus:ring-2 focus:ring-primary-500">
                      <option value="">不使用策略</option>
                      {stockStrategies.map(s => <option key={s.id} value={s.id}>{s.name} ({SELECTION_TYPE_MAP[s.strategy_type] || s.strategy_type})</option>)}
                    </select>
                  )}
                </div>

                {/* 行业 */}
                <div className="mb-4">
                  <label className="block text-sm font-medium text-gray-700 mb-1">行业板块</label>
                  <div className="flex flex-wrap gap-1 max-h-32 overflow-y-auto">
                    {INDUSTRY_LIST.map(ind => (
                      <button key={ind} onClick={() => toggleIndustry(ind)} className={`px-2 py-1 text-xs rounded-full transition-colors ${stockFilters.industries.includes(ind) ? 'bg-primary-100 text-primary-700 border border-primary-300' : 'bg-gray-100 text-gray-600 hover:bg-gray-200'}`}>{ind}</button>
                    ))}
                  </div>
                </div>

                {/* 市值 */}
                <div className="mb-4">
                  <label className="block text-sm font-medium text-gray-700 mb-1">市值范围 (亿元)</label>
                  <div className="flex space-x-2">
                    <input type="number" placeholder="最小" value={stockFilters.min_market_cap || ''} onChange={(e) => updateStockFilter('min_market_cap', Number(e.target.value))} className="w-1/2 px-2 py-1.5 border rounded text-sm" />
                    <span className="text-gray-400 self-center">-</span>
                    <input type="number" placeholder="最大" value={stockFilters.max_market_cap || ''} onChange={(e) => updateStockFilter('max_market_cap', Number(e.target.value))} className="w-1/2 px-2 py-1.5 border rounded text-sm" />
                  </div>
                </div>

                {/* PE */}
                <div className="mb-4">
                  <label className="block text-sm font-medium text-gray-700 mb-1">PE(TTM)范围</label>
                  <div className="flex space-x-2">
                    <input type="number" placeholder="最小" value={stockFilters.min_pe || ''} onChange={(e) => updateStockFilter('min_pe', Number(e.target.value))} className="w-1/2 px-2 py-1.5 border rounded text-sm" />
                    <span className="text-gray-400 self-center">-</span>
                    <input type="number" placeholder="最大" value={stockFilters.max_pe || ''} onChange={(e) => updateStockFilter('max_pe', Number(e.target.value))} className="w-1/2 px-2 py-1.5 border rounded text-sm" />
                  </div>
                </div>

                {/* PB */}
                <div className="mb-4">
                  <label className="block text-sm font-medium text-gray-700 mb-1">PB范围</label>
                  <div className="flex space-x-2">
                    <input type="number" placeholder="最小" value={stockFilters.min_pb || ''} onChange={(e) => updateStockFilter('min_pb', Number(e.target.value))} className="w-1/2 px-2 py-1.5 border rounded text-sm" />
                    <span className="text-gray-400 self-center">-</span>
                    <input type="number" placeholder="最大" value={stockFilters.max_pb || ''} onChange={(e) => updateStockFilter('max_pb', Number(e.target.value))} className="w-1/2 px-2 py-1.5 border rounded text-sm" />
                  </div>
                </div>

                {/* 涨跌幅 */}
                <div className="mb-4">
                  <label className="block text-sm font-medium text-gray-700 mb-1">涨跌幅范围 (%)</label>
                  <div className="flex space-x-2">
                    <input type="number" placeholder="最小" value={stockFilters.min_change_pct || ''} onChange={(e) => updateStockFilter('min_change_pct', Number(e.target.value))} className="w-1/2 px-2 py-1.5 border rounded text-sm" />
                    <span className="text-gray-400 self-center">-</span>
                    <input type="number" placeholder="最大" value={stockFilters.max_change_pct || ''} onChange={(e) => updateStockFilter('max_change_pct', Number(e.target.value))} className="w-1/2 px-2 py-1.5 border rounded text-sm" />
                  </div>
                </div>

                {/* 换手率 */}
                <div className="mb-4">
                  <label className="block text-sm font-medium text-gray-700 mb-1">换手率范围 (%)</label>
                  <div className="flex space-x-2">
                    <input type="number" placeholder="最小" value={stockFilters.min_turnover || ''} onChange={(e) => updateStockFilter('min_turnover', Number(e.target.value))} className="w-1/2 px-2 py-1.5 border rounded text-sm" />
                    <span className="text-gray-400 self-center">-</span>
                    <input type="number" placeholder="最大" value={stockFilters.max_turnover || ''} onChange={(e) => updateStockFilter('max_turnover', Number(e.target.value))} className="w-1/2 px-2 py-1.5 border rounded text-sm" />
                  </div>
                </div>

                {/* 操作按钮 */}
                <div className="flex space-x-2">
                  <button onClick={handleStockSearch} disabled={stockLoading} className="flex-1 px-4 py-2 bg-primary-600 text-white rounded-lg text-sm font-medium hover:bg-primary-700 disabled:opacity-50">
                    {stockLoading ? '选股中...' : '开始选股'}
                  </button>
                  <button onClick={handleStockReset} className="px-4 py-2 bg-gray-100 text-gray-700 rounded-lg text-sm font-medium hover:bg-gray-200">重置</button>
                </div>
              </div>
            </div>

            {/* 右侧结果 */}
            <div className="lg:col-span-3">
              {renderStockResults() || (
                <div className="card p-12 text-center">
                  <h3 className="text-lg font-medium text-gray-900 mb-2">A股智能选股</h3>
                  <p className="text-gray-500">配置筛选条件后点击"开始选股"按钮</p>
                </div>
              )}
            </div>
          </div>
        )}

        {/* ========== ETF选股Tab ========== */}
        {activeTab === 'etf' && (
          <div className="grid grid-cols-1 lg:grid-cols-4 gap-6">
            {/* 左侧筛选面板 */}
            <div className="lg:col-span-1">
              <div className="card p-4 sticky top-20">
                <h2 className="text-lg font-semibold text-gray-900 mb-4">ETF筛选条件</h2>

                {/* ETF选股策略 */}
                <div className="mb-4">
                  <label className="block text-sm font-medium text-gray-700 mb-1">选股策略</label>
                  {loadingStrategies ? <div className="text-sm text-gray-500">加载中...</div> : (
                    <select value={etfFilters.strategy_id || ''} onChange={(e) => updateEtfFilter('strategy_id', e.target.value ? Number(e.target.value) : null)} className="w-full px-3 py-2 border border-gray-300 rounded-lg text-sm focus:ring-2 focus:ring-primary-500">
                      <option value="">不使用策略</option>
                      {etfStrategies.map(s => <option key={s.id} value={s.id}>{s.name} ({SELECTION_TYPE_MAP[s.strategy_type] || s.strategy_type})</option>)}
                    </select>
                  )}
                </div>

                {/* 关键词 */}
                <div className="mb-4">
                  <label className="block text-sm font-medium text-gray-700 mb-1">关键词搜索</label>
                  <input type="text" placeholder="ETF代码或名称" value={etfFilters.keyword} onChange={(e) => updateEtfFilter('keyword', e.target.value)} className="w-full px-3 py-2 border border-gray-300 rounded-lg text-sm focus:ring-2 focus:ring-primary-500" />
                </div>

                {/* 快捷标签 */}
                <div className="mb-4">
                  <label className="block text-sm font-medium text-gray-700 mb-1">快捷选择</label>
                  <div className="flex flex-wrap gap-1">
                    {['沪深300', '中证500', '创业板', '科创50', '红利', '半导体', '新能源', '医药', '消费', '军工'].map(tag => (
                      <button key={tag} onClick={() => updateEtfFilter('keyword', tag)} className={`px-2 py-1 text-xs rounded-full transition-colors ${etfFilters.keyword === tag ? 'bg-primary-100 text-primary-700 border border-primary-300' : 'bg-gray-100 text-gray-600 hover:bg-gray-200'}`}>{tag}</button>
                    ))}
                  </div>
                </div>

                {/* 涨跌幅 */}
                <div className="mb-4">
                  <label className="block text-sm font-medium text-gray-700 mb-1">涨跌幅范围 (%)</label>
                  <div className="flex space-x-2">
                    <input type="number" placeholder="最小" value={etfFilters.min_change_pct || ''} onChange={(e) => updateEtfFilter('min_change_pct', Number(e.target.value))} className="w-1/2 px-2 py-1.5 border rounded text-sm" />
                    <span className="text-gray-400 self-center">-</span>
                    <input type="number" placeholder="最大" value={etfFilters.max_change_pct || ''} onChange={(e) => updateEtfFilter('max_change_pct', Number(e.target.value))} className="w-1/2 px-2 py-1.5 border rounded text-sm" />
                  </div>
                </div>

                {/* 换手率 */}
                <div className="mb-4">
                  <label className="block text-sm font-medium text-gray-700 mb-1">换手率范围 (%)</label>
                  <div className="flex space-x-2">
                    <input type="number" placeholder="最小" value={etfFilters.min_turnover || ''} onChange={(e) => updateEtfFilter('min_turnover', Number(e.target.value))} className="w-1/2 px-2 py-1.5 border rounded text-sm" />
                    <span className="text-gray-400 self-center">-</span>
                    <input type="number" placeholder="最大" value={etfFilters.max_turnover || ''} onChange={(e) => updateEtfFilter('max_turnover', Number(e.target.value))} className="w-1/2 px-2 py-1.5 border rounded text-sm" />
                  </div>
                </div>

                {/* 操作按钮 */}
                <div className="flex space-x-2">
                  <button onClick={() => handleEtfSearch(1)} disabled={etfLoading} className="flex-1 px-4 py-2 bg-primary-600 text-white rounded-lg text-sm font-medium hover:bg-primary-700 disabled:opacity-50">
                    {etfLoading ? '筛选中...' : '开始筛选'}
                  </button>
                  <button onClick={handleEtfReset} className="px-4 py-2 bg-gray-100 text-gray-700 rounded-lg text-sm font-medium hover:bg-gray-200">重置</button>
                </div>
              </div>
            </div>

            {/* 右侧结果 */}
            <div className="lg:col-span-3">
              {renderEtfResults() || (
                <div className="card p-12 text-center">
                  <h3 className="text-lg font-medium text-gray-900 mb-2">ETF智能选股</h3>
                  <p className="text-gray-500">配置筛选条件后点击"开始筛选"按钮</p>
                </div>
              )}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
