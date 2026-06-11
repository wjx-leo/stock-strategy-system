/**
 * 首页组件
 *
 * 系统入口页面，展示:
 *   - 大盘指数行情（上证/深证/创业板/科创50/北证50）
 *   - 快速操作入口
 *   - 系统状态
 */

'use client';

import { useState, useEffect } from 'react';
import Link from 'next/link';
import { marketApi, strategyApi, backtestApi } from '@/services/api';

/** 系统状态项 */
interface StatusItem {
  label: string;
  status: 'online' | 'offline' | 'warning';
  text: string;
}

/** 大盘指数数据接口 */
interface IndexData {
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
}

/**
 * 格式化金额（亿元）
 * @param amount 金额（元）
 * @returns 格式化后的字符串
 */
function formatAmount(amount: number): string {
  const yi = amount / 100000000;
  if (Math.abs(yi) >= 1) {
    return `${yi.toFixed(2)}亿`;
  }
  const wan = amount / 10000;
  return `${wan.toFixed(2)}万`;
}

/**
 * 格式化涨跌幅
 * @param pct 涨跌幅百分比
 * @returns 格式化后的字符串
 */
function formatPct(pct: number): string {
  const prefix = pct > 0 ? '+' : '';
  return `${prefix}${pct.toFixed(2)}%`;
}

/**
 * 获取涨跌幅颜色样式（与K线图颜色一致）
 * @param pct 涨跌幅
 * @returns 内联样式对象
 */
function getPctStyle(pct: number): React.CSSProperties {
  if (pct > 0) return { color: '#FF0000' };   // 上涨纯红色，与K线一致
  if (pct < 0) return { color: '#00E600' };   // 下跌亮绿色，与K线一致
  return { color: '#4B5563' };
}

/**
 * 首页主组件
 */
export default function HomePage() {
  /** 系统状态 */
  const [systemStatus, setSystemStatus] = useState<StatusItem[]>([
    { label: '后端服务', status: 'offline', text: '检测中...' },
    { label: '数据库', status: 'offline', text: '检测中...' },
    { label: '行情数据源', status: 'offline', text: '检测中...' },
    { label: '技术指标引擎', status: 'offline', text: '检测中...' },
  ]);

  /** 统计数据 */
  const [stats, setStats] = useState({ strategies: 0, backtests: 0, accounts: 0 });

  /** 大盘指数数据 */
  const [indices, setIndices] = useState<IndexData[]>([]);

  /** 检测系统状态 */
  useEffect(() => {
    const checkStatus = async () => {
      const results: StatusItem[] = [];

      // 检测后端服务
      try {
        const healthRes = await fetch('/api/v1/health', { signal: AbortSignal.timeout(3000) });
        const healthData = await healthRes.json();
        results.push({
          label: '后端服务',
          status: healthData.status === 'healthy' ? 'online' : 'warning',
          text: healthData.status === 'healthy' ? '运行中' : '异常',
        });
        // 数据库状态
        results.push({
          label: '数据库',
          status: healthData.database === 'connected' ? 'online' : 'warning',
          text: healthData.database === 'connected' ? '已连接' : '未连接',
        });
      } catch {
        results.push({ label: '后端服务', status: 'offline', text: '离线' });
        results.push({ label: '数据库', status: 'offline', text: '离线' });
      }

      // 检测行情数据源
      try {
        const quoteRes = await marketApi.getQuote('000001');
        results.push({
          label: '行情数据源',
          status: quoteRes.data?.code === 200 ? 'online' : 'warning',
          text: quoteRes.data?.code === 200 ? '已就绪' : '异常',
        });
      } catch {
        results.push({ label: '行情数据源', status: 'warning', text: '连接中' });
      }

      // 检测技术指标引擎
      try {
        const builtinRes = await fetch('/api/v1/indicators/builtin', { signal: AbortSignal.timeout(3000) });
        const builtinData = await builtinRes.json();
        const count = builtinData?.data?.length ?? 0;
        results.push({
          label: '技术指标引擎',
          status: count > 0 ? 'online' : 'warning',
          text: count > 0 ? `已就绪(${count}个指标)` : '异常',
        });
      } catch {
        results.push({ label: '技术指标引擎', status: 'warning', text: '连接中' });
      }

      setSystemStatus(results);
    };

    checkStatus();
  }, []);

  /** 加载统计数据 */
  useEffect(() => {
    const loadStats = async () => {
      try {
        const [strategiesRes, backtestRes] = await Promise.allSettled([
          strategyApi.list(),
          backtestApi.listResults(),
        ]);
        const strategyCount = strategiesRes.status === 'fulfilled' ? (strategiesRes.value.data?.data?.length ?? 0) : 0;
        const backtestCount = backtestRes.status === 'fulfilled' ? (backtestRes.value.data?.data?.length ?? 0) : 0;
        setStats({ strategies: strategyCount, backtests: backtestCount, accounts: 0 });
      } catch {
        // 忽略错误
      }
    };
    loadStats();
  }, []);

  /** 加载首页所有行情数据（聚合接口，一次请求返回所有数据） */
  useEffect(() => {
    const loadHomepageData = async () => {
      try {
        const res = await marketApi.getHomepage();
        const data = res.data?.data;
        if (data) {
          setIndices(data.indices || []);
        }
      } catch (e) {
        console.error('加载首页数据失败:', e);
      }
    };
    loadHomepageData();
  }, []);

  /**
   * 渲染指数卡片
   */
  const renderIndexCard = (index: IndexData) => {
    const isUp = index.change_pct > 0;
    const isDown = index.change_pct < 0;
    const bgColor = isUp ? 'bg-red-50' : isDown ? 'bg-green-50' : 'bg-gray-50';
    const borderColor = isUp ? 'border-red-200' : isDown ? 'border-green-200' : 'border-gray-200';
    const pctStyle = getPctStyle(index.change_pct);

    return (
      <div key={index.code} className={`${bgColor} ${borderColor} border rounded-lg p-4`}>
        <div className="text-sm text-gray-600 mb-1">{index.name}</div>
        <div className="text-xl font-bold" style={pctStyle}>
          {index.price.toFixed(2)}
        </div>
        <div className="text-sm mt-1" style={pctStyle}>
          {formatPct(index.change_pct)}
          <span className="text-xs text-gray-500 ml-2">
            {index.change_amt > 0 ? '+' : ''}{index.change_amt.toFixed(2)}
          </span>
        </div>
      </div>
    );
  };

  return (
    <main className="min-h-screen bg-gray-50">
      {/* 主内容区域 */}
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-6">

        {/* 大盘指数行情 */}
        <div className="mb-6">
          <h2 className="text-lg font-semibold text-gray-900 mb-3">大盘行情</h2>
          <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-5 gap-4">
            {indices.length > 0 ? (
              indices.map(renderIndexCard)
            ) : (
              <div className="col-span-5 text-center py-8 text-gray-400">加载中...</div>
            )}
          </div>
        </div>

        {/* 快速操作和系统状态 */}
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-6 mb-6">
          {/* 快速操作卡片 */}
          <div className="card p-6">
            <h2 className="text-lg font-semibold text-gray-900 mb-4">
              快速操作
            </h2>
            <div className="grid grid-cols-2 gap-4">
              <Link
                href="/strategies"
                className="btn-primary flex items-center justify-center space-x-2 py-3"
              >
                <span>+</span>
                <span>创建策略</span>
              </Link>
              <Link
                href="/backtest"
                className="btn-secondary flex items-center justify-center space-x-2 py-3"
              >
                <span>▶</span>
                <span>开始回测</span>
              </Link>
              <Link
                href="/stocks"
                className="btn-secondary flex items-center justify-center space-x-2 py-3"
              >
                <span>📊</span>
                <span>查看行情</span>
              </Link>
              <Link
                href="/trading"
                className="btn-secondary flex items-center justify-center space-x-2 py-3"
              >
                <span>💰</span>
                <span>模拟交易</span>
              </Link>
            </div>
          </div>

          {/* 系统状态卡片 */}
          <div className="card p-6">
            <h2 className="text-lg font-semibold text-gray-900 mb-4">
              系统状态
            </h2>
            <div className="space-y-4">
              {systemStatus.map((item) => (
                <div key={item.label} className="flex items-center justify-between">
                  <span className="text-sm text-gray-500">{item.label}</span>
                  <span className={`badge ${
                    item.status === 'online'
                      ? 'bg-green-100 text-green-700'
                      : item.status === 'warning'
                      ? 'bg-yellow-100 text-yellow-700'
                      : 'bg-red-100 text-red-700'
                  }`}>
                    {item.text}
                  </span>
                </div>
              ))}
            </div>
          </div>
        </div>

        {/* 统计概览卡片 */}
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-6 mb-6">
          <div className="card p-6">
            <div className="flex items-center justify-between">
              <div>
                <p className="text-sm text-gray-500">策略总数</p>
                <p className="text-2xl font-bold mt-1">{stats.strategies}</p>
              </div>
              <div className="text-3xl">📊</div>
            </div>
          </div>
          <div className="card p-6">
            <div className="flex items-center justify-between">
              <div>
                <p className="text-sm text-gray-500">回测完成</p>
                <p className="text-2xl font-bold mt-1">{stats.backtests}</p>
              </div>
              <div className="text-3xl">📈</div>
            </div>
          </div>
          <div className="card p-6">
            <div className="flex items-center justify-between">
              <div>
                <p className="text-sm text-gray-500">模拟账户</p>
                <p className="text-2xl font-bold mt-1">{stats.accounts}</p>
              </div>
              <div className="text-3xl">💰</div>
            </div>
          </div>
          <div className="card p-6">
            <div className="flex items-center justify-between">
              <div>
                <p className="text-sm text-gray-500">今日盈亏</p>
                <p className="text-2xl font-bold mt-1">¥0.00</p>
              </div>
              <div className="text-3xl">📉</div>
            </div>
          </div>
        </div>
      </div>

      {/* 页脚 */}
      <footer className="bg-white border-t border-gray-200 mt-8">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-4">
          <p className="text-center text-sm text-gray-500">
            股票策略验证、回测与模拟交易系统 &copy; 2026
          </p>
        </div>
      </footer>
    </main>
  );
}
