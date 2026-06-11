/**
 * 回测页面
 *
 * 提供策略回测功能:
 * - 回测参数配置表单（策略选择/股票代码/时间范围/资金/手续费）
 * - 执行回测按钮
 * - 结果展示：指标卡片（胜率/收益率/最大回撤/夏普比率）
 * - 收益曲线图（策略 vs 基准）
 * - 交易明细表
 */

'use client';

import { useState, useEffect, useCallback } from 'react';
import dynamic from 'next/dynamic';
import { strategyApi, backtestApi } from '@/services/api';
import type { Strategy, BacktestResult, BacktestRequest } from '@/types';
import Loading from '@/components/common/Loading';
import Empty from '@/components/common/Empty';

// 动态导入 ECharts 组件
const BacktestChart = dynamic(() => import('@/components/charts/BacktestChart'), {
  ssr: false,
  loading: () => <Loading text="正在加载收益曲线..." />,
});

/**
 * 回测页面组件
 */
export default function BacktestPage() {
  // 策略列表
  const [strategies, setStrategies] = useState<Strategy[]>([]);
  // 回测结果列表
  const [results, setResults] = useState<BacktestResult[]>([]);
  // 当前查看的回测结果
  const [currentResult, setCurrentResult] = useState<BacktestResult | null>(null);

  // 计算默认日期: 结束日期为今天，开始日期为一年前
  const today = new Date();
  const oneYearAgo = new Date(today);
  oneYearAgo.setFullYear(today.getFullYear() - 1);
  const defaultEndDate = today.toISOString().split('T')[0];
  const defaultStartDate = oneYearAgo.toISOString().split('T')[0];

  // 回测表单状态
  const [formData, setFormData] = useState({
    strategy_id: '',
    task_name: '',
    symbols: '',
    start_date: defaultStartDate,
    end_date: defaultEndDate,
    initial_capital: '1000000',
    commission_rate: '0.0003',
    slippage: '0.001',
  });

  // UI 状态
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);

  /** 加载策略列表（只加载交易策略，不加载选股策略） */
  const loadData = useCallback(async () => {
    try {
      const [strategiesRes, resultsRes] = await Promise.allSettled([
        strategyApi.list(),
        backtestApi.listResults(),
      ]);

      if (strategiesRes.status === 'fulfilled') {
        // 只显示交易策略（strategy_category === 'trading'），过滤掉选股策略
        const allStrategies = strategiesRes.value.data.data || [];
        const tradingStrategies = allStrategies.filter(
          (s: Strategy) => s.strategy_category === 'trading'
        );
        setStrategies(tradingStrategies);
      }
      if (resultsRes.status === 'fulfilled') {
        setResults(resultsRes.value.data.data || []);
      }
    } catch (err) {
      console.error('加载数据失败:', err);
    }
  }, []);

  useEffect(() => {
    loadData();
  }, [loadData]);

  /** 执行回测 */
  const handleRunBacktest = async () => {
    // 表单校验
    if (!formData.strategy_id) {
      alert('请选择策略');
      return;
    }
    if (!formData.symbols.trim()) {
      alert('请输入股票代码');
      return;
    }
    if (!formData.task_name.trim()) {
      alert('请输入回测任务名称');
      return;
    }

    setRunning(true);
    setError(null);

    try {
      const request: BacktestRequest = {
        strategy_id: parseInt(formData.strategy_id),
        task_name: formData.task_name,
        start_date: formData.start_date,
        end_date: formData.end_date,
        symbols: formData.symbols.split(',').map((s) => s.trim()).filter(Boolean),
        initial_capital: parseFloat(formData.initial_capital),
        commission_rate: parseFloat(formData.commission_rate),
        slippage: parseFloat(formData.slippage),
      };

      const res = await backtestApi.run(request);
      const result = res.data.data;

      // 刷新回测结果列表
      loadData();
      // 自动选中刚完成的回测结果
      setCurrentResult(result);
    } catch (err) {
      setError('回测执行失败，请检查参数后重试');
      console.error('回测执行失败:', err);
    } finally {
      setRunning(false);
    }
  };

  /** 查看回测结果详情 */
  const viewResult = async (id: number) => {
    try {
      const res = await backtestApi.getResult(id);
      setCurrentResult(res.data.data);
    } catch (err) {
      console.error('获取回测结果详情失败:', err);
    }
  };

  return (
    <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-6">
      <h1 className="text-2xl font-bold text-gray-900 mb-6">策略回测</h1>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        {/* 左侧: 回测参数配置 */}
        <div className="space-y-4">
          <div className="card p-5">
            <h3 className="text-base font-semibold text-gray-800 mb-4">回测参数配置</h3>

            <div className="space-y-3">
              {/* 策略选择 */}
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-1">选择策略 *</label>
                <select
                  className="input"
                  value={formData.strategy_id}
                  onChange={(e) => setFormData((prev) => ({ ...prev, strategy_id: e.target.value }))}
                >
                  <option value="">请选择策略</option>
                  {strategies.map((s) => (
                    <option key={s.id} value={s.id}>
                      {s.name} (v{s.current_version})
                    </option>
                  ))}
                </select>
              </div>

              {/* 任务名称 */}
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-1">任务名称 *</label>
                <input
                  type="text"
                  className="input"
                  placeholder="如: MA金叉回测-2024"
                  value={formData.task_name}
                  onChange={(e) => setFormData((prev) => ({ ...prev, task_name: e.target.value }))}
                />
              </div>

              {/* 股票代码 */}
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-1">股票代码 *</label>
                <input
                  type="text"
                  className="input"
                  placeholder="如: 600000,000001,300750"
                  value={formData.symbols}
                  onChange={(e) => setFormData((prev) => ({ ...prev, symbols: e.target.value }))}
                />
                <p className="text-xs text-gray-400 mt-1">多个代码用逗号分隔</p>
              </div>

              {/* 时间范围 */}
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-sm font-medium text-gray-700 mb-1">开始日期</label>
                  <input
                    type="date"
                    className="input"
                    value={formData.start_date}
                    onChange={(e) => setFormData((prev) => ({ ...prev, start_date: e.target.value }))}
                  />
                </div>
                <div>
                  <label className="block text-sm font-medium text-gray-700 mb-1">结束日期</label>
                  <input
                    type="date"
                    className="input"
                    value={formData.end_date}
                    onChange={(e) => setFormData((prev) => ({ ...prev, end_date: e.target.value }))}
                  />
                </div>
              </div>

              {/* 初始资金 */}
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-1">初始资金</label>
                <input
                  type="number"
                  className="input"
                  value={formData.initial_capital}
                  onChange={(e) => setFormData((prev) => ({ ...prev, initial_capital: e.target.value }))}
                />
              </div>

              {/* 手续费和滑点 */}
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-sm font-medium text-gray-700 mb-1">手续费率</label>
                  <input
                    type="number"
                    className="input"
                    step="0.0001"
                    value={formData.commission_rate}
                    onChange={(e) => setFormData((prev) => ({ ...prev, commission_rate: e.target.value }))}
                  />
                </div>
                <div>
                  <label className="block text-sm font-medium text-gray-700 mb-1">滑点</label>
                  <input
                    type="number"
                    className="input"
                    step="0.001"
                    value={formData.slippage}
                    onChange={(e) => setFormData((prev) => ({ ...prev, slippage: e.target.value }))}
                  />
                </div>
              </div>
            </div>

            {/* 执行回测按钮 */}
            <button
              onClick={handleRunBacktest}
              disabled={running}
              className="btn-primary w-full mt-4 py-3"
            >
              {running ? '回测执行中...' : '执行回测'}
            </button>

            {error && <p className="text-red-500 text-sm mt-2">{error}</p>}
          </div>

          {/* 历史回测记录 */}
          <div className="card p-5">
            <h3 className="text-base font-semibold text-gray-800 mb-3">历史回测记录</h3>
            {results.length === 0 ? (
              <p className="text-sm text-gray-400 text-center py-4">暂无回测记录</p>
            ) : (
              <div className="space-y-2 max-h-64 overflow-y-auto">
                {results.map((r) => (
                  <div
                    key={r.id}
                    onClick={() => viewResult(r.id)}
                    className={`p-3 rounded-lg cursor-pointer transition-colors ${
                      currentResult?.id === r.id
                        ? 'bg-primary-50 border border-primary-200'
                        : 'bg-gray-50 hover:bg-gray-100'
                    }`}
                  >
                    <div className="flex items-center justify-between">
                      <span className="text-sm font-medium text-gray-800 truncate">{r.task_name}</span>
                      <span className={`badge text-xs ${
                        r.status === 'completed' ? 'bg-green-100 text-green-700' :
                        r.status === 'failed' ? 'bg-red-100 text-red-700' :
                        'bg-yellow-100 text-yellow-700'
                      }`}>
                        {r.status === 'completed' ? '已完成' : r.status === 'failed' ? '失败' : r.status}
                      </span>
                    </div>
                    <p className="text-xs text-gray-500 mt-1">
                      <span className="font-mono text-primary-600">{r.symbols?.join(', ') ?? '-'}</span>
                    </p>
                    <p className="text-xs text-gray-400 mt-0.5">
                      收益率: {r.total_return?.toFixed(2) ?? '-'}% | {r.created_at?.slice(0, 10)}
                    </p>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>

        {/* 右侧: 回测结果展示 */}
        <div className="lg:col-span-2 space-y-4">
          {currentResult ? (
            <>
              {/* 指标卡片 */}
              <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
                {[
                  { label: '总收益率', value: `${currentResult.total_return?.toFixed(2) ?? '-'}%`, color: (currentResult.total_return ?? 0) >= 0 ? 'text-stock-up' : 'text-stock-down' },
                  { label: '夏普比率', value: currentResult.sharpe_ratio?.toFixed(4) ?? '-', color: 'text-gray-900' },
                  { label: '最大回撤', value: `${currentResult.max_drawdown?.toFixed(2) ?? '-'}%`, color: 'text-stock-down' },
                  { label: '胜率', value: `${currentResult.win_rate?.toFixed(2) ?? '-'}%`, color: 'text-gray-900' },
                ].map((metric) => (
                  <div key={metric.label} className="card p-4 text-center">
                    <p className="text-xs text-gray-500 mb-1">{metric.label}</p>
                    <p className={`text-xl font-bold ${metric.color}`}>{metric.value}</p>
                  </div>
                ))}
              </div>

              {/* 更多指标 */}
              <div className="card p-4">
                <div className="grid grid-cols-3 md:grid-cols-6 gap-4 text-center">
                  {[
                    { label: '回测标的', value: currentResult.symbols?.join(', ') ?? '-', isMono: true },
                    { label: '初始资金', value: `¥${(currentResult.initial_capital ?? 0).toLocaleString()}` },
                    { label: '最终资金', value: `¥${(currentResult.final_capital ?? 0).toLocaleString()}` },
                    { label: '年化收益', value: `${currentResult.annual_return?.toFixed(2) ?? '-'}%` },
                    { label: '总交易次数', value: `${currentResult.total_trades}` },
                    { label: '盈亏比', value: currentResult.profit_loss_ratio?.toFixed(2) ?? '-' },
                  ].map((item) => (
                    <div key={item.label}>
                      <p className="text-xs text-gray-500">{item.label}</p>
                      <p className={`text-sm font-semibold mt-1 ${item.isMono ? 'font-mono text-primary-600' : ''}`}>{item.value}</p>
                    </div>
                  ))}
                </div>
              </div>

              {/* 收益曲线图 */}
              {currentResult.equity_curve && currentResult.equity_curve.length > 0 && (
                <div className="card p-4">
                  <h3 className="text-sm font-semibold text-gray-700 mb-3">收益曲线</h3>
                  <BacktestChart
                    equityCurve={currentResult.equity_curve}
                    initialCapital={currentResult.initial_capital}
                    height={400}
                  />
                </div>
              )}

              {/* 交易明细表 */}
              {currentResult.trades && currentResult.trades.length > 0 && (
                <div className="card overflow-hidden">
                  <div className="px-4 py-3 bg-gray-50 border-b border-gray-200">
                    <h3 className="text-sm font-semibold text-gray-700">交易明细</h3>
                  </div>
                  <div className="overflow-x-auto max-h-80 overflow-y-auto">
                    <table className="w-full text-sm">
                      <thead>
                        <tr className="bg-gray-50 sticky top-0">
                          <th className="px-3 py-2 text-left text-xs font-medium text-gray-600">日期</th>
                          <th className="px-3 py-2 text-left text-xs font-medium text-gray-600">方向</th>
                          <th className="px-3 py-2 text-right text-xs font-medium text-gray-600">价格</th>
                          <th className="px-3 py-2 text-right text-xs font-medium text-gray-600">数量</th>
                          <th className="px-3 py-2 text-right text-xs font-medium text-gray-600">盈亏</th>
                        </tr>
                      </thead>
                      <tbody>
                        {currentResult.trades.map((trade, idx) => (
                          <tr key={idx} className="border-b border-gray-100">
                            <td className="px-3 py-2 text-gray-600">{trade.date}</td>
                            <td className="px-3 py-2">
                              <span className={`badge text-xs ${
                                trade.side === 'buy' ? 'bg-red-100 text-red-700' : 'bg-green-100 text-green-700'
                              }`}>
                                {trade.side === 'buy' ? '买入' : '卖出'}
                              </span>
                            </td>
                            <td className="px-3 py-2 text-right font-mono">{trade.price?.toFixed(2)}</td>
                            <td className="px-3 py-2 text-right font-mono">{trade.quantity}</td>
                            <td className={`px-3 py-2 text-right font-mono ${
                              (trade.pnl ?? 0) > 0 ? 'text-stock-up' : (trade.pnl ?? 0) < 0 ? 'text-stock-down' : 'text-gray-500'
                            }`}>
                              {trade.pnl != null ? trade.pnl.toFixed(2) : '-'}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              )}
            </>
          ) : (
            <div className="card p-8">
              <Empty text="暂无回测结果" description="配置参数并执行回测以查看结果" />
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
