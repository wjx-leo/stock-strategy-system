'use client';

/**
 * 自选股列表页面
 *
 * 功能：
 * - 显示用户添加的自选股列表
 * - 支持按分组筛选
 * - 支持删除自选股
 * - 点击股票跳转到详情页
 * - 显示实时行情数据（价格、涨跌幅等）
 */

import { useState, useEffect, useCallback } from 'react';
import Link from 'next/link';
import { watchlistApi } from '@/services/api';
import type { RealtimeQuote } from '@/types';
import Loading from '@/components/common/Loading';
import ErrorMessage from '@/components/common/ErrorMessage';

/** 自选股项 */
interface WatchlistItem {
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
}

/** 自选股+行情数据 */
interface WatchlistWithQuote extends WatchlistItem {
  quote?: RealtimeQuote;
}

/**
 * 自选股列表页面
 */
export default function WatchlistPage() {
  const [watchlist, setWatchlist] = useState<WatchlistWithQuote[]>([]);
  const [groups, setGroups] = useState<string[]>([]);
  const [selectedGroup, setSelectedGroup] = useState<string>('');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  /** 加载自选股列表（含实时行情） */
  const loadWatchlist = useCallback(async () => {
    try {
      setLoading(true);
      setError(null);

      // 获取自选股列表（API已包含实时行情数据）
      const res = await watchlistApi.list(selectedGroup || undefined);
      const items = res.data?.data || [];

      // 直接使用API返回的行情数据
      const itemsWithQuotes = items.map(item => ({
        ...item,
        quote: {
          code: item.code,
          name: item.name,
          price: item.price,
          change_pct: item.change_pct,
          change_amt: item.change,
          amount_wan: item.volume,
          high: item.high,
          low: item.low,
          open: item.open,
          last_close: item.price - item.change,
          turnover_pct: 0,
          pe_ttm: 0,
          amplitude_pct: 0,
          mcap_yi: 0,
          float_mcap_yi: 0,
          pb: 0,
          limit_up: 0,
          limit_down: 0,
          vol_ratio: 0,
          pe_static: 0,
        }
      }));
      setWatchlist(itemsWithQuotes);
    } catch (err) {
      setError(err instanceof Error ? err.message : '加载自选股失败');
    } finally {
      setLoading(false);
    }
  }, [selectedGroup]);

  /** 加载分组列表 */
  const loadGroups = useCallback(async () => {
    try {
      const res = await watchlistApi.getGroups();
      setGroups(res.data?.data || []);
    } catch {
      // 忽略错误
    }
  }, []);

  /** 页面加载 */
  useEffect(() => {
    loadGroups();
  }, [loadGroups]);

  useEffect(() => {
    loadWatchlist();
  }, [loadWatchlist]);

  /** 删除自选股 */
  const handleRemove = useCallback(async (code: string) => {
    if (!confirm('确定要从自选中删除吗？')) return;

    try {
      await watchlistApi.remove(code);
      // 重新加载列表
      loadWatchlist();
    } catch (err) {
      console.error('删除自选股失败:', err);
    }
  }, [loadWatchlist]);

  /** 格式化涨跌幅 */
  const formatPct = (value?: number) => {
    if (value === undefined || value === null || isNaN(value)) return '--';
    return `${value >= 0 ? '+' : ''}${value.toFixed(2)}%`;
  };

  /** 获取涨跌幅样式 */
  const getPctStyle = (value?: number) => {
    if (!value) return { color: '#666' };
    return { color: value > 0 ? '#FF0000' : value < 0 ? '#00E600' : '#666' };
  };

  /** 格式化价格 */
  const formatPrice = (value?: number) => {
    if (value === undefined || value === null || isNaN(value)) return '--';
    return value.toFixed(2);
  };

  if (loading) {
    return (
      <div className="flex justify-center items-center h-64">
        <Loading />
      </div>
    );
  }

  if (error) {
    return <ErrorMessage message={error} />;
  }

  return (
    <div className="min-h-screen bg-gray-50">
      <div className="max-w-7xl mx-auto px-4 py-6">
        {/* 页面标题 */}
        <div className="flex justify-between items-center mb-6">
          <h1 className="text-2xl font-bold text-gray-900">自选股</h1>
          <div className="flex items-center space-x-4">
            {/* 分组筛选 */}
            <select
              value={selectedGroup}
              onChange={(e) => setSelectedGroup(e.target.value)}
              className="px-3 py-2 border border-gray-300 rounded-lg text-sm focus:ring-2 focus:ring-blue-500 focus:border-blue-500"
            >
              <option value="">全部分组</option>
              {groups.map(group => (
                <option key={group} value={group}>{group}</option>
              ))}
            </select>
            <span className="text-sm text-gray-500">
              共 {watchlist.length} 只
            </span>
          </div>
        </div>

        {/* 自选股列表 */}
        {watchlist.length === 0 ? (
          <div className="text-center py-12">
            <div className="text-gray-400 text-lg mb-4">暂无自选股</div>
            <p className="text-gray-500 mb-6">您可以在个股详情页添加自选股</p>
            <Link
              href="/stocks"
              className="inline-block px-6 py-2 bg-blue-600 text-white rounded-lg hover:bg-blue-700 transition-colors"
            >
              去选股
            </Link>
          </div>
        ) : (
          <div className="bg-white rounded-lg shadow overflow-hidden">
            <table className="w-full">
              <thead className="bg-gray-50 border-b">
                <tr>
                  <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">
                    股票
                  </th>
                  <th className="px-6 py-3 text-right text-xs font-medium text-gray-500 uppercase tracking-wider">
                    最新价
                  </th>
                  <th className="px-6 py-3 text-right text-xs font-medium text-gray-500 uppercase tracking-wider">
                    涨跌幅
                  </th>
                  <th className="px-6 py-3 text-right text-xs font-medium text-gray-500 uppercase tracking-wider">
                    涨跌额
                  </th>
                  <th className="px-6 py-3 text-right text-xs font-medium text-gray-500 uppercase tracking-wider">
                    成交量
                  </th>
                  <th className="px-6 py-3 text-center text-xs font-medium text-gray-500 uppercase tracking-wider">
                    分组
                  </th>
                  <th className="px-6 py-3 text-center text-xs font-medium text-gray-500 uppercase tracking-wider">
                    操作
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-gray-200">
                {watchlist.map((item) => (
                  <tr key={item.id} className="hover:bg-gray-50 transition-colors">
                    <td className="px-6 py-4">
                      <Link href={`/stocks/${item.code}`} className="block">
                        <div className="font-medium text-gray-900">{item.name}</div>
                        <div className="text-sm text-gray-500">{item.code}</div>
                      </Link>
                    </td>
                    <td className="px-6 py-4 text-right">
                      <span className="font-medium" style={getPctStyle(item.quote?.change_pct)}>
                        {formatPrice(item.quote?.price)}
                      </span>
                    </td>
                    <td className="px-6 py-4 text-right">
                      <span className="font-medium" style={getPctStyle(item.quote?.change_pct)}>
                        {formatPct(item.quote?.change_pct)}
                      </span>
                    </td>
                    <td className="px-6 py-4 text-right">
                      <span style={getPctStyle(item.quote?.change_amt)}>
                        {item.quote?.change_amt !== undefined
                          ? `${item.quote.change_amt >= 0 ? '+' : ''}${item.quote.change_amt.toFixed(2)}`
                          : '--'}
                      </span>
                    </td>
                    <td className="px-6 py-4 text-right text-gray-600">
                      {item.quote?.amount_wan !== undefined
                        ? `${(item.quote.amount_wan / 10000).toFixed(0)}万`
                        : '--'}
                    </td>
                    <td className="px-6 py-4 text-center">
                      <span className="px-2 py-1 text-xs bg-gray-100 text-gray-600 rounded">
                        {item.group_name}
                      </span>
                    </td>
                    <td className="px-6 py-4 text-center">
                      <button
                        onClick={() => handleRemove(item.code)}
                        className="text-red-600 hover:text-red-800 text-sm font-medium"
                      >
                        删除
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
