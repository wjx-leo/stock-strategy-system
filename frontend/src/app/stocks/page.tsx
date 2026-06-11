/**
 * 股票筛选页面
 *
 * 提供全市场股票和ETF筛选功能:
 * - A股筛选：关键词搜索、行业、概念、PE/市值/涨跌幅筛选
 * - ETF查询：关键词搜索ETF，查看实时行情
 */

'use client';

import { useState, useEffect, useCallback } from 'react';
import { marketApi } from '@/services/api';
import type { StockListItem } from '@/types';
import Loading from '@/components/common/Loading';
import ErrorMessage from '@/components/common/ErrorMessage';
import Empty from '@/components/common/Empty';

/** 概念板块项 */
interface ConceptBoard {
  code: string;
  name: string;
}

/** 搜索历史项 */
interface SearchHistoryItem {
  id: string;
  label: string;
  filters: Record<string, string>;
  timestamp: number;
}

/** ETF结果项 */
interface EtfItem {
  code: string;
  name: string;
  price: number;
  change_pct: number;
  amount_wan: number;
  turnover_pct: number;
}

const HISTORY_KEY = 'stock_search_history';
const ETF_HISTORY_KEY = 'etf_search_history';
const MAX_HISTORY = 10;

/** Tab类型 */
type TabType = 'stock' | 'etf';

/**
 * 股票筛选页面组件
 */
export default function StocksPage() {
  // 当前Tab
  const [activeTab, setActiveTab] = useState<TabType>('stock');

  // ========== A股筛选状态 ==========
  const [filters, setFilters] = useState({
    keyword: '',
    industry: '',
    concept: '',
    pe_min: '',
    pe_max: '',
    mcap_min: '',
    mcap_max: '',
    change_min: '',
    change_max: '',
  });
  const [industries, setIndustries] = useState<string[]>([]);
  const [concepts, setConcepts] = useState<ConceptBoard[]>([]);
  const [stocks, setStocks] = useState<StockListItem[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(50);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [searched, setSearched] = useState(false);
  const [searchHistory, setSearchHistory] = useState<SearchHistoryItem[]>([]);

  // ========== ETF查询状态 ==========
  const [etfKeyword, setEtfKeyword] = useState('');
  const [etfResults, setEtfResults] = useState<EtfItem[]>([]);
  const [etfTotal, setEtfTotal] = useState(0);
  const [etfPage, setEtfPage] = useState(1);
  const [etfPageSize] = useState(50);
  const [etfLoading, setEtfLoading] = useState(false);
  const [etfError, setEtfError] = useState<string | null>(null);
  const [etfSearched, setEtfSearched] = useState(false);
  const [etfSearchHistory, setEtfSearchHistory] = useState<string[]>([]);

  /** 从 localStorage 加载搜索历史 */
  useEffect(() => {
    try {
      const raw = localStorage.getItem(HISTORY_KEY);
      if (raw) setSearchHistory(JSON.parse(raw));
      const etfRaw = localStorage.getItem(ETF_HISTORY_KEY);
      if (etfRaw) setEtfSearchHistory(JSON.parse(etfRaw));
    } catch { /* 忽略 */ }
  }, []);

  /** 页面加载时获取行业和概念列表 */
  useEffect(() => {
    const loadOptions = async () => {
      try {
        const [indRes, conRes] = await Promise.all([
          marketApi.getIndustries(),
          marketApi.getConcepts(),
        ]);
        setIndustries(indRes.data.data || []);
        setConcepts(conRes.data.data || []);
      } catch (err) {
        console.error('获取行业/概念列表失败:', err);
      }
    };
    loadOptions();
  }, []);

  /** 加载股票列表数据 */
  const loadStocks = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const params: Record<string, string | number> = { page, page_size: pageSize };
      if (filters.keyword) params.keyword = filters.keyword;
      if (filters.industry) params.industry = filters.industry;
      if (filters.concept) params.concept = filters.concept;
      if (filters.pe_min) params.pe_min = parseFloat(filters.pe_min);
      if (filters.pe_max) params.pe_max = parseFloat(filters.pe_max);
      if (filters.mcap_min) params.mcap_min = parseFloat(filters.mcap_min);
      if (filters.mcap_max) params.mcap_max = parseFloat(filters.mcap_max);
      if (filters.change_min) params.change_min = parseFloat(filters.change_min);
      if (filters.change_max) params.change_max = parseFloat(filters.change_max);

      const response = await marketApi.getStocks(params);
      const data = response.data.data;
      setStocks(data.items || []);
      setTotal(data.total || 0);
      setSearched(true);
    } catch (err) {
      setError('获取股票列表失败，请稍后重试');
      console.error('加载股票列表失败:', err);
    } finally {
      setLoading(false);
    }
  }, [page, pageSize, filters]);

  /** 翻页时加载数据 */
  useEffect(() => {
    if (searched) loadStocks();
  }, [page, searched, loadStocks]);

  /** 处理筛选条件变更 */
  const handleFilterChange = (field: string, value: string) => {
    setFilters((prev) => ({ ...prev, [field]: value }));
  };

  /** 重置筛选条件 */
  const handleReset = () => {
    setFilters({ keyword: '', industry: '', concept: '', pe_min: '', pe_max: '', mcap_min: '', mcap_max: '', change_min: '', change_max: '' });
    setPage(1);
    setSearched(false);
    setStocks([]);
    setTotal(0);
  };

  /** 执行筛选 */
  const handleSearch = (e: React.FormEvent) => {
    e.preventDefault();
    saveSearchHistory();
    setPage(1);
    loadStocks();
  };

  /** 生成筛选条件描述 */
  const buildFilterLabel = (): string => {
    const parts: string[] = [];
    if (filters.keyword) parts.push(filters.keyword);
    if (filters.industry) parts.push(filters.industry);
    if (filters.concept) parts.push(filters.concept);
    if (filters.pe_min || filters.pe_max) parts.push(`PE:${filters.pe_min || '0'}~${filters.pe_max || '∞'}`);
    if (filters.mcap_min || filters.mcap_max) parts.push(`市值:${filters.mcap_min || '0'}~${filters.mcap_max || '∞'}亿`);
    if (filters.change_min || filters.change_max) parts.push(`涨跌:${filters.change_min || '-∞'}~${filters.change_max || '∞'}%`);
    return parts.join(' | ') || '全部股票';
  };

  /** 保存搜索历史 */
  const saveSearchHistory = () => {
    const label = buildFilterLabel();
    const activeFilters: Record<string, string> = {};
    Object.entries(filters).forEach(([key, val]) => { if (val) activeFilters[key] = val; });
    const newItem: SearchHistoryItem = { id: Date.now().toString(), label, filters: activeFilters, timestamp: Date.now() };
    setSearchHistory((prev) => {
      const filtered = prev.filter((h) => h.label !== label);
      const updated = [newItem, ...filtered].slice(0, MAX_HISTORY);
      try { localStorage.setItem(HISTORY_KEY, JSON.stringify(updated)); } catch { /* */ }
      return updated;
    });
  };

  /** 恢复搜索历史 */
  const applyHistory = (item: SearchHistoryItem) => {
    const newFilters = {
      keyword: item.filters.keyword || '', industry: item.filters.industry || '', concept: item.filters.concept || '',
      pe_min: item.filters.pe_min || '', pe_max: item.filters.pe_max || '', mcap_min: item.filters.mcap_min || '',
      mcap_max: item.filters.mcap_max || '', change_min: item.filters.change_min || '', change_max: item.filters.change_max || '',
    };
    setFilters(newFilters);
    setPage(1);
    setSearched(true);
    setTimeout(() => loadStocksWithFilters(newFilters), 0);
  };

  /** 使用指定条件加载 */
  const loadStocksWithFilters = useCallback(async (f: typeof filters) => {
    setLoading(true);
    setError(null);
    try {
      const params: Record<string, string | number> = { page: 1, page_size: pageSize };
      if (f.keyword) params.keyword = f.keyword;
      if (f.industry) params.industry = f.industry;
      if (f.concept) params.concept = f.concept;
      if (f.pe_min) params.pe_min = parseFloat(f.pe_min);
      if (f.pe_max) params.pe_max = parseFloat(f.pe_max);
      if (f.mcap_min) params.mcap_min = parseFloat(f.mcap_min);
      if (f.mcap_max) params.mcap_max = parseFloat(f.mcap_max);
      if (f.change_min) params.change_min = parseFloat(f.change_min);
      if (f.change_max) params.change_max = parseFloat(f.change_max);
      const response = await marketApi.getStocks(params);
      const data = response.data.data;
      setStocks(data.items || []);
      setTotal(data.total || 0);
      setSearched(true);
    } catch (err) {
      setError('获取股票列表失败，请稍后重试');
    } finally {
      setLoading(false);
    }
  }, [pageSize]);

  /** 删除搜索历史 */
  const removeHistory = (id: string) => {
    setSearchHistory((prev) => {
      const updated = prev.filter((h) => h.id !== id);
      try { localStorage.setItem(HISTORY_KEY, JSON.stringify(updated)); } catch { /* */ }
      return updated;
    });
  };

  /** 清空搜索历史 */
  const clearHistory = () => {
    setSearchHistory([]);
    try { localStorage.removeItem(HISTORY_KEY); } catch { /* */ }
  };

  /** 跳转个股详情 */
  const goToDetail = (code: string) => {
    window.open(`/stocks/${code}`, '_blank');
  };

  /** ========== ETF查询 ========== */
  /** 保存ETF搜索历史 */
  const saveEtfHistory = (keyword: string) => {
    if (!keyword.trim()) return;
    setEtfSearchHistory((prev) => {
      const updated = [keyword.trim(), ...prev.filter((k) => k !== keyword.trim())].slice(0, MAX_HISTORY);
      try { localStorage.setItem(ETF_HISTORY_KEY, JSON.stringify(updated)); } catch { /* */ }
      return updated;
    });
  };

  /** 删除ETF搜索历史 */
  const removeEtfHistory = (keyword: string) => {
    setEtfSearchHistory((prev) => {
      const updated = prev.filter((k) => k !== keyword);
      try { localStorage.setItem(ETF_HISTORY_KEY, JSON.stringify(updated)); } catch { /* */ }
      return updated;
    });
  };

  /** 清空ETF搜索历史 */
  const clearEtfHistory = () => {
    setEtfSearchHistory([]);
    try { localStorage.removeItem(ETF_HISTORY_KEY); } catch { /* */ }
  };

  const handleEtfSearch = async (p = 1) => {
    setEtfLoading(true);
    setEtfError(null);
    setEtfSearched(true);
    setEtfPage(p);
    // 保存搜索历史
    if (etfKeyword.trim()) saveEtfHistory(etfKeyword);
    try {
      const params: Record<string, unknown> = { page: p, page_size: etfPageSize };
      if (etfKeyword.trim()) params.keyword = etfKeyword.trim();
      const response = await marketApi.getEtfs(params);
      const data = response.data;
      if (data && data.code === 200 && data.data) {
        setEtfResults(data.data.items || []);
        setEtfTotal(data.data.total || 0);
      } else {
        setEtfError(data?.message || '查询ETF失败');
      }
    } catch {
      setEtfError('ETF查询请求失败，请稍后重试');
    } finally {
      setEtfLoading(false);
    }
  };

  const etfTotalPages = Math.ceil(etfTotal / etfPageSize);

  return (
    <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-6">
      {/* Tab切换 */}
      <div className="flex items-center justify-between mb-6">
        <div className="flex space-x-1 bg-gray-100 p-1 rounded-lg">
          <button
            onClick={() => setActiveTab('stock')}
            className={`px-5 py-2 text-sm font-medium rounded-md transition-colors ${
              activeTab === 'stock' ? 'bg-white text-primary-700 shadow-sm' : 'text-gray-600 hover:text-gray-900'
            }`}
          >
            A股筛选
          </button>
          <button
            onClick={() => setActiveTab('etf')}
            className={`px-5 py-2 text-sm font-medium rounded-md transition-colors ${
              activeTab === 'etf' ? 'bg-white text-primary-700 shadow-sm' : 'text-gray-600 hover:text-gray-900'
            }`}
          >
            ETF查询
          </button>
        </div>
      </div>

      {/* ========== A股筛选Tab ========== */}
      {activeTab === 'stock' && (
        <>
          {/* 筛选条件表单 */}
          <div className="card p-6 mb-6">
            <form onSubmit={handleSearch}>
              <div className="grid grid-cols-1 md:grid-cols-3 gap-4 mb-4">
                <div>
                  <label className="block text-sm font-medium text-gray-700 mb-1">代码/名称搜索</label>
                  <input type="text" className="input" placeholder="输入股票代码或名称" value={filters.keyword} onChange={(e) => handleFilterChange('keyword', e.target.value)} />
                </div>
                <div>
                  <label className="block text-sm font-medium text-gray-700 mb-1">行业筛选</label>
                  <select className="input" value={filters.industry} onChange={(e) => handleFilterChange('industry', e.target.value)}>
                    <option value="">全部行业</option>
                    {industries.map((ind) => <option key={ind} value={ind}>{ind}</option>)}
                  </select>
                </div>
                <div>
                  <label className="block text-sm font-medium text-gray-700 mb-1">概念/题材</label>
                  <select className="input" value={filters.concept} onChange={(e) => handleFilterChange('concept', e.target.value)}>
                    <option value="">全部概念</option>
                    {concepts.map((c) => <option key={c.code} value={c.name}>{c.name}</option>)}
                  </select>
                </div>
              </div>
              <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-5 gap-4">
                <div>
                  <label className="block text-sm font-medium text-gray-700 mb-1">PE范围</label>
                  <div className="flex items-center space-x-2">
                    <input type="number" className="input" placeholder="最小" value={filters.pe_min} onChange={(e) => handleFilterChange('pe_min', e.target.value)} />
                    <span className="text-gray-500">~</span>
                    <input type="number" className="input" placeholder="最大" value={filters.pe_max} onChange={(e) => handleFilterChange('pe_max', e.target.value)} />
                  </div>
                </div>
                <div>
                  <label className="block text-sm font-medium text-gray-700 mb-1">市值(亿)</label>
                  <div className="flex items-center space-x-2">
                    <input type="number" className="input" placeholder="最小" value={filters.mcap_min} onChange={(e) => handleFilterChange('mcap_min', e.target.value)} />
                    <span className="text-gray-500">~</span>
                    <input type="number" className="input" placeholder="最大" value={filters.mcap_max} onChange={(e) => handleFilterChange('mcap_max', e.target.value)} />
                  </div>
                </div>
                <div>
                  <label className="block text-sm font-medium text-gray-700 mb-1">涨跌幅(%)</label>
                  <div className="flex items-center space-x-2">
                    <input type="number" className="input" step="0.1" placeholder="最小" value={filters.change_min} onChange={(e) => handleFilterChange('change_min', e.target.value)} />
                    <span className="text-gray-500">~</span>
                    <input type="number" className="input" step="0.1" placeholder="最大" value={filters.change_max} onChange={(e) => handleFilterChange('change_max', e.target.value)} />
                  </div>
                </div>
                <div className="flex items-end space-x-2">
                  <button type="submit" className="btn-primary">筛选</button>
                  <button type="button" className="btn-secondary" onClick={handleReset}>重置</button>
                </div>
                {searched && (
                  <div className="flex items-end">
                    <span className="text-sm text-gray-500 pb-2">共 {total} 只股票</span>
                  </div>
                )}
              </div>
            </form>
          </div>

          {/* 股票列表区域 */}
          {!searched ? (
            searchHistory.length > 0 ? (
              <div className="card p-6">
                <div className="flex items-center justify-between mb-4">
                  <h3 className="text-sm font-semibold text-gray-700">搜索历史</h3>
                  <button onClick={clearHistory} className="text-xs text-gray-400 hover:text-gray-600">清空历史</button>
                </div>
                <div className="flex flex-wrap gap-2">
                  {searchHistory.map((item) => (
                    <div key={item.id} className="group flex items-center bg-gray-50 hover:bg-primary-50 rounded-lg px-3 py-2 cursor-pointer border border-gray-200 hover:border-primary-200" onClick={() => applyHistory(item)}>
                      <span className="text-sm text-gray-700 group-hover:text-primary-700">{item.label}</span>
                      <button onClick={(e) => { e.stopPropagation(); removeHistory(item.id); }} className="ml-2 text-gray-300 hover:text-gray-500">✕</button>
                    </div>
                  ))}
                </div>
              </div>
            ) : (
              <div className="card p-12 text-center">
                <div className="text-4xl mb-4">🔍</div>
                <p className="text-gray-500 text-lg">请输入筛选条件后点击"筛选"按钮查询股票</p>
                <p className="text-gray-400 text-sm mt-2">支持全市场约5000只A股的搜索，可按代码/名称、行业、概念题材、PE、市值、涨跌幅等条件筛选</p>
              </div>
            )
          ) : loading ? (
            <Loading text="正在加载股票数据..." />
          ) : error ? (
            <ErrorMessage message={error} onRetry={loadStocks} />
          ) : stocks.length === 0 ? (
            <Empty text="暂无符合条件的股票，请调整筛选条件" />
          ) : (
            <div className="card overflow-hidden">
              <div className="overflow-x-auto">
                <table className="w-full text-sm">
                  <thead>
                    <tr className="bg-gray-50 border-b border-gray-200">
                      <th className="px-4 py-3 text-left font-medium text-gray-600">代码</th>
                      <th className="px-4 py-3 text-left font-medium text-gray-600">名称</th>
                      <th className="px-4 py-3 text-left font-medium text-gray-600">行业</th>
                      <th className="px-4 py-3 text-right font-medium text-gray-600">最新价</th>
                      <th className="px-4 py-3 text-right font-medium text-gray-600">涨跌幅</th>
                      <th className="px-4 py-3 text-right font-medium text-gray-600">PE(TTM)</th>
                      <th className="px-4 py-3 text-right font-medium text-gray-600">PB</th>
                      <th className="px-4 py-3 text-right font-medium text-gray-600">总市值(亿)</th>
                      <th className="px-4 py-3 text-right font-medium text-gray-600">换手率(%)</th>
                    </tr>
                  </thead>
                  <tbody>
                    {stocks.map((stock) => (
                      <tr key={stock.code} className="border-b border-gray-100 hover:bg-blue-50 cursor-pointer" onClick={() => goToDetail(stock.code)}>
                        <td className="px-4 py-3 font-mono text-primary-600">{stock.code}</td>
                        <td className="px-4 py-3 font-medium">{stock.name}</td>
                        <td className="px-4 py-3 text-gray-500">{stock.industry || '-'}</td>
                        <td className="px-4 py-3 text-right font-mono">{stock.price?.toFixed(2) ?? '-'}</td>
                        <td className={`px-4 py-3 text-right font-mono ${stock.change_pct > 0 ? 'text-stock-up' : stock.change_pct < 0 ? 'text-stock-down' : 'text-gray-500'}`}>
                          {stock.change_pct > 0 ? '+' : ''}{stock.change_pct?.toFixed(2) ?? '0.00'}%
                        </td>
                        <td className="px-4 py-3 text-right font-mono">{stock.pe_ttm?.toFixed(2) ?? '-'}</td>
                        <td className="px-4 py-3 text-right font-mono">{stock.pb?.toFixed(2) ?? '-'}</td>
                        <td className="px-4 py-3 text-right font-mono">{stock.mcap_yi?.toFixed(2) ?? '-'}</td>
                        <td className="px-4 py-3 text-right font-mono">{stock.turnover_pct?.toFixed(2) ?? '-'}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <div className="flex items-center justify-between px-4 py-3 bg-gray-50 border-t border-gray-200">
                <div className="flex items-center space-x-2">
                  <span className="text-sm text-gray-600">每页</span>
                  <select className="input text-sm py-1 px-2 w-16" value={pageSize} onChange={(e) => { setPageSize(Number(e.target.value)); setPage(1); }}>
                    <option value={20}>20</option><option value={50}>50</option><option value={100}>100</option>
                  </select>
                  <span className="text-sm text-gray-600">条</span>
                </div>
                <div className="flex items-center space-x-4">
                  <button onClick={() => setPage((p) => Math.max(1, p - 1))} disabled={page <= 1} className="btn-secondary text-sm disabled:opacity-50">上一页</button>
                  <span className="text-sm text-gray-600">第 {page} 页 / 共 {Math.max(1, Math.ceil(total / pageSize))} 页</span>
                  <button onClick={() => setPage((p) => p + 1)} disabled={page >= Math.ceil(total / pageSize)} className="btn-secondary text-sm disabled:opacity-50">下一页</button>
                </div>
              </div>
            </div>
          )}
        </>
      )}

      {/* ========== ETF查询Tab ========== */}
      {activeTab === 'etf' && (
        <>
          {/* ETF搜索栏 */}
          <div className="card p-4 mb-6">
            <div className="flex items-center space-x-4">
              <input
                type="text"
                placeholder="输入ETF代码或名称搜索（如：510300、沪深300、半导体）"
                value={etfKeyword}
                onChange={(e) => setEtfKeyword(e.target.value)}
                onKeyDown={(e) => { if (e.key === 'Enter') handleEtfSearch(1); }}
                className="flex-1 px-4 py-2.5 border border-gray-300 rounded-lg text-sm focus:ring-2 focus:ring-primary-500 focus:border-primary-500"
              />
              <button onClick={() => handleEtfSearch(1)} disabled={etfLoading} className="btn-primary whitespace-nowrap">
                {etfLoading ? '查询中...' : '搜索'}
              </button>
              <button onClick={() => { setEtfKeyword(''); setEtfResults([]); setEtfSearched(false); setEtfTotal(0); }} className="btn-secondary whitespace-nowrap">清空</button>
            </div>
            <div className="flex flex-wrap gap-2 mt-3">
              <span className="text-xs text-gray-500">快捷：</span>
              {['沪深300', '中证500', '创业板', '科创50', '红利', '半导体', '新能源', '医药', '消费', '军工'].map(tag => (
                <button key={tag} onClick={() => { setEtfKeyword(tag); setTimeout(() => handleEtfSearch(1), 0); }} className="px-2 py-0.5 text-xs bg-gray-100 text-gray-600 rounded-full hover:bg-primary-100 hover:text-primary-700">{tag}</button>
              ))}
            </div>
            {/* ETF搜索历史 */}
            {etfSearchHistory.length > 0 && !etfSearched && (
              <div className="mt-3 pt-3 border-t border-gray-200">
                <div className="flex items-center justify-between mb-2">
                  <span className="text-xs text-gray-500">搜索历史</span>
                  <button onClick={clearEtfHistory} className="text-xs text-gray-400 hover:text-gray-600">清空</button>
                </div>
                <div className="flex flex-wrap gap-2">
                  {etfSearchHistory.map((keyword) => (
                    <div key={keyword} className="group flex items-center bg-gray-50 hover:bg-primary-50 rounded-lg px-3 py-1.5 cursor-pointer border border-gray-200 hover:border-primary-200">
                      <span className="text-sm text-gray-700 group-hover:text-primary-700" onClick={() => { setEtfKeyword(keyword); setTimeout(() => handleEtfSearch(1), 0); }}>{keyword}</span>
                      <button onClick={(e) => { e.stopPropagation(); removeEtfHistory(keyword); }} className="ml-2 text-gray-300 hover:text-gray-500 text-xs">✕</button>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>

          {/* ETF结果 */}
          {etfError && <ErrorMessage message={etfError} />}
          {etfLoading ? (
            <Loading text="正在查询ETF数据..." />
          ) : etfSearched && etfResults.length === 0 ? (
            <Empty text="未找到匹配的ETF，请尝试其他关键词" />
          ) : etfResults.length > 0 ? (
            <div className="card">
              <div className="p-4 border-b border-gray-200 flex items-center justify-between">
                <h2 className="text-lg font-semibold text-gray-900">
                  ETF查询结果 <span className="text-sm font-normal text-gray-500 ml-2">共 {etfTotal} 只</span>
                </h2>
                {etfTotalPages > 1 && (
                  <div className="flex items-center space-x-2">
                    <button onClick={() => handleEtfSearch(etfPage - 1)} disabled={etfPage <= 1} className="btn-secondary text-sm disabled:opacity-50">上一页</button>
                    <span className="text-sm text-gray-600">{etfPage} / {etfTotalPages}</span>
                    <button onClick={() => handleEtfSearch(etfPage + 1)} disabled={etfPage >= etfTotalPages} className="btn-secondary text-sm disabled:opacity-50">下一页</button>
                  </div>
                )}
              </div>
              <div className="overflow-x-auto">
                <table className="w-full text-sm">
                  <thead>
                    <tr className="bg-gray-50 border-b border-gray-200">
                      <th className="px-4 py-3 text-left font-medium text-gray-600">代码</th>
                      <th className="px-4 py-3 text-left font-medium text-gray-600">名称</th>
                      <th className="px-4 py-3 text-right font-medium text-gray-600">现价</th>
                      <th className="px-4 py-3 text-right font-medium text-gray-600">涨跌幅</th>
                      <th className="px-4 py-3 text-right font-medium text-gray-600">成交额(万)</th>
                      <th className="px-4 py-3 text-right font-medium text-gray-600">换手率</th>
                    </tr>
                  </thead>
                  <tbody>
                    {etfResults.map((etf) => (
                      <tr key={etf.code} className="border-b border-gray-100 hover:bg-blue-50 cursor-pointer" onClick={() => goToDetail(etf.code)}>
                        <td className="px-4 py-3 font-mono text-primary-600">{etf.code}</td>
                        <td className="px-4 py-3 font-medium">{etf.name}</td>
                        <td className="px-4 py-3 text-right font-mono">{etf.price.toFixed(3)}</td>
                        <td className={`px-4 py-3 text-right font-mono ${etf.change_pct >= 0 ? 'text-stock-up' : 'text-stock-down'}`}>
                          {etf.change_pct >= 0 ? '+' : ''}{etf.change_pct.toFixed(2)}%
                        </td>
                        <td className="px-4 py-3 text-right font-mono text-gray-600">{etf.amount_wan > 0 ? etf.amount_wan.toFixed(0) : '-'}</td>
                        <td className="px-4 py-3 text-right font-mono text-gray-600">{etf.turnover_pct.toFixed(2)}%</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          ) : (
            <div className="card p-12 text-center">
              <div className="text-4xl mb-4">📊</div>
              <p className="text-gray-500 text-lg">输入关键词搜索ETF，或点击快捷标签浏览</p>
              <p className="text-gray-400 text-sm mt-2">支持沪深两市ETF查询，包含宽基、行业、主题等各类ETF</p>
            </div>
          )}
        </>
      )}
    </div>
  );
}
