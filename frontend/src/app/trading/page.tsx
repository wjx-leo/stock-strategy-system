/**
 * 模拟交易页面
 *
 * 提供模拟交易功能:
 * - 账户概览（总资产/可用资金/持仓市值/总盈亏）
 * - 下单面板（股票代码/买卖方向/数量/价格/订单类型）
 * - 持仓列表（股票/数量/成本/现价/盈亏/盈亏比）
 * - 交易历史表
 * - 一键重置按钮（带确认弹窗）
 */

'use client';

import { useState, useEffect, useCallback } from 'react';
import { tradingApi, marketApi } from '@/services/api';
import type { Account, Order, Position, TradeHistory, OrderRequest } from '@/types';
import Loading from '@/components/common/Loading';
import ErrorMessage from '@/components/common/ErrorMessage';
import Empty from '@/components/common/Empty';

/**
 * 模拟交易页面组件
 */
export default function TradingPage() {
  // 数据状态
  const [account, setAccount] = useState<Account | null>(null);
  const [positions, setPositions] = useState<Position[]>([]);
  const [orders, setOrders] = useState<Order[]>([]);
  const [tradeHistory, setTradeHistory] = useState<TradeHistory[]>([]);

  // 下单表单状态
  const [orderForm, setOrderForm] = useState({
    symbol: '',
    side: 'buy' as 'buy' | 'sell',
    order_type: 'limit' as 'market' | 'limit',
    price: '',
    quantity: '',
    remark: '',
  });

  // 查询股票信息
  const [quoteInfo, setQuoteInfo] = useState<{ name: string; price: number } | null>(null);

  // UI 状态
  const [loading, setLoading] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [activeTab, setActiveTab] = useState<'positions' | 'orders' | 'history'>('positions');
  const [showResetConfirm, setShowResetConfirm] = useState(false);

  /** 加载所有交易数据 */
  const loadTradingData = useCallback(async () => {
    setLoading(true);
    setError(null);

    try {
      const [accountRes, positionsRes, ordersRes, historyRes] = await Promise.allSettled([
        tradingApi.getAccount(),
        tradingApi.listPositions(),
        tradingApi.listOrders({ limit: 100 }),
        tradingApi.getTradeHistory(100),
      ]);

      if (accountRes.status === 'fulfilled') {
        setAccount(accountRes.value.data.data);
      }
      if (positionsRes.status === 'fulfilled') {
        setPositions(positionsRes.value.data.data || []);
      }
      if (ordersRes.status === 'fulfilled') {
        setOrders(ordersRes.value.data.data || []);
      }
      if (historyRes.status === 'fulfilled') {
        setTradeHistory(historyRes.value.data.data || []);
      }
    } catch (err) {
      setError('加载交易数据失败');
      console.error('加载交易数据失败:', err);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadTradingData();
  }, [loadTradingData]);

  /** 查询股票信息 */
  const handleQueryQuote = async () => {
    if (!orderForm.symbol || orderForm.symbol.length !== 6) return;

    try {
      const res = await marketApi.getQuote(orderForm.symbol);
      const quote = res.data.data;
      setQuoteInfo({ name: quote.name, price: quote.price });
      // 自动填充价格
      if (orderForm.order_type === 'limit') {
        setOrderForm((prev) => ({ ...prev, price: quote.price.toFixed(2) }));
      }
    } catch {
      setQuoteInfo(null);
    }
  };

  /** 股票代码变化时查询行情 */
  useEffect(() => {
    if (orderForm.symbol.length === 6) {
      handleQueryQuote();
    } else {
      setQuoteInfo(null);
    }
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [orderForm.symbol]);

  /** 提交订单 */
  const handleSubmitOrder = async () => {
    // 表单校验
    if (!orderForm.symbol || orderForm.symbol.length !== 6) {
      alert('请输入正确的6位股票代码');
      return;
    }
    if (!orderForm.quantity || parseInt(orderForm.quantity) <= 0) {
      alert('请输入有效的委托数量');
      return;
    }
    if (parseInt(orderForm.quantity) % 100 !== 0) {
      alert('委托数量必须为100的整数倍');
      return;
    }
    if (orderForm.order_type === 'limit' && (!orderForm.price || parseFloat(orderForm.price) <= 0)) {
      alert('限价单请输入有效的委托价格');
      return;
    }

    setSubmitting(true);
    try {
      const request: OrderRequest = {
        symbol: orderForm.symbol,
        side: orderForm.side,
        order_type: orderForm.order_type,
        quantity: parseInt(orderForm.quantity),
        remark: orderForm.remark || undefined,
      };

      if (orderForm.order_type === 'limit' && orderForm.price) {
        request.price = parseFloat(orderForm.price);
      }

      await tradingApi.placeOrder(request);

      // 下单成功，刷新数据
      loadTradingData();
      // 重置表单
      setOrderForm({
        symbol: '',
        side: 'buy',
        order_type: 'limit',
        price: '',
        quantity: '',
        remark: '',
      });
      setQuoteInfo(null);
    } catch (err: unknown) {
      const axiosErr = err as { response?: { data?: { detail?: string } } };
      alert(axiosErr.response?.data?.detail || '下单失败');
      console.error('下单失败:', err);
    } finally {
      setSubmitting(false);
    }
  };

  /** 撤单 */
  const handleCancelOrder = async (orderId: number) => {
    if (!confirm('确定要撤销此订单吗？')) return;

    try {
      await tradingApi.cancelOrder(orderId);
      loadTradingData();
    } catch (err) {
      alert('撤单失败');
      console.error('撤单失败:', err);
    }
  };

  /** 系统重置 */
  const handleReset = async () => {
    try {
      await tradingApi.reset();
      setShowResetConfirm(false);
      loadTradingData();
    } catch (err) {
      alert('重置失败');
      console.error('重置失败:', err);
    }
  };

  if (loading) {
    return <Loading text="正在加载交易数据..." />;
  }

  return (
    <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-6">
      <div className="flex items-center justify-between mb-6">
        <h1 className="text-2xl font-bold text-gray-900">模拟交易</h1>
        <button
          onClick={() => setShowResetConfirm(true)}
          className="btn-secondary text-red-600 border-red-200 hover:bg-red-50"
        >
          一键重置
        </button>
      </div>

      {error && <ErrorMessage message={error} onRetry={loadTradingData} />}

      {/* 账户概览 */}
      {account && (
        <div className="grid grid-cols-2 md:grid-cols-6 gap-4 mb-6">
          {[
            { label: '总资产', value: `¥${(account.total_assets ?? 0).toLocaleString('zh-CN', { minimumFractionDigits: 2 })}` },
            { label: '可用资金', value: `¥${(account.cash ?? 0).toLocaleString('zh-CN', { minimumFractionDigits: 2 })}` },
            { label: '持仓市值', value: `¥${(account.market_value ?? 0).toLocaleString('zh-CN', { minimumFractionDigits: 2 })}` },
            {
              label: '总盈亏',
              value: `¥${(account.total_profit ?? 0).toLocaleString('zh-CN', { minimumFractionDigits: 2 })}`,
              color: (account.total_profit ?? 0) >= 0 ? 'text-stock-up' : 'text-stock-down',
            },
            {
              label: '未实现盈亏',
              value: `¥${(account.unrealized_pnl ?? 0).toLocaleString('zh-CN', { minimumFractionDigits: 2 })}`,
              color: (account.unrealized_pnl ?? 0) >= 0 ? 'text-stock-up' : 'text-stock-down',
            },
            {
              label: '已实现盈亏',
              value: `¥${(account.realized_pnl ?? 0).toLocaleString('zh-CN', { minimumFractionDigits: 2 })}`,
              color: (account.realized_pnl ?? 0) >= 0 ? 'text-stock-up' : 'text-stock-down',
            },
          ].map((item) => (
            <div key={item.label} className="card p-4 text-center">
              <p className="text-xs text-gray-500 mb-1">{item.label}</p>
              <p className={`text-lg font-bold ${item.color || 'text-gray-900'}`}>{item.value}</p>
            </div>
          ))}
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        {/* 左侧: 下单面板 */}
        <div className="card p-5">
          <h3 className="text-base font-semibold text-gray-800 mb-4">下单</h3>

          <div className="space-y-3">
            {/* 股票代码 */}
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">股票代码</label>
              <div className="relative">
                <input
                  type="text"
                  className="input"
                  placeholder="如: 600000"
                  maxLength={6}
                  value={orderForm.symbol}
                  onChange={(e) => setOrderForm((prev) => ({ ...prev, symbol: e.target.value.replace(/\D/g, '') }))}
                />
                {quoteInfo && (
                  <span className="absolute right-3 top-1/2 -translate-y-1/2 text-sm text-gray-500">
                    {quoteInfo.name} {quoteInfo.price.toFixed(2)}
                  </span>
                )}
              </div>
            </div>

            {/* 买卖方向 */}
            <div className="grid grid-cols-2 gap-2">
              <button
                onClick={() => setOrderForm((prev) => ({ ...prev, side: 'buy' }))}
                className={`py-2 rounded-lg text-sm font-medium transition-colors ${
                  orderForm.side === 'buy'
                    ? 'bg-red-600 text-white'
                    : 'bg-gray-100 text-gray-600 hover:bg-gray-200'
                }`}
              >
                买入
              </button>
              <button
                onClick={() => setOrderForm((prev) => ({ ...prev, side: 'sell' }))}
                className={`py-2 rounded-lg text-sm font-medium transition-colors ${
                  orderForm.side === 'sell'
                    ? 'bg-green-600 text-white'
                    : 'bg-gray-100 text-gray-600 hover:bg-gray-200'
                }`}
              >
                卖出
              </button>
            </div>

            {/* 订单类型 */}
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">订单类型</label>
              <select
                className="input"
                value={orderForm.order_type}
                onChange={(e) => setOrderForm((prev) => ({ ...prev, order_type: e.target.value as 'market' | 'limit' }))}
              >
                <option value="limit">限价单</option>
                <option value="market">市价单</option>
              </select>
            </div>

            {/* 委托价格 (限价单) */}
            {orderForm.order_type === 'limit' && (
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-1">委托价格</label>
                <input
                  type="number"
                  className="input"
                  placeholder="输入价格"
                  step="0.01"
                  value={orderForm.price}
                  onChange={(e) => setOrderForm((prev) => ({ ...prev, price: e.target.value }))}
                />
              </div>
            )}

            {/* 委托数量 */}
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">委托数量 (股)</label>
              <input
                type="number"
                className="input"
                placeholder="100的整数倍"
                step="100"
                value={orderForm.quantity}
                onChange={(e) => setOrderForm((prev) => ({ ...prev, quantity: e.target.value }))}
              />
            </div>

            {/* 预估金额 */}
            {orderForm.quantity && orderForm.price && orderForm.order_type === 'limit' && (
              <div className="text-sm text-gray-500">
                预估金额: ¥{(parseFloat(orderForm.price) * parseInt(orderForm.quantity)).toLocaleString('zh-CN', { minimumFractionDigits: 2 })}
              </div>
            )}

            {/* 备注 */}
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">备注</label>
              <input
                type="text"
                className="input"
                placeholder="可选"
                value={orderForm.remark}
                onChange={(e) => setOrderForm((prev) => ({ ...prev, remark: e.target.value }))}
              />
            </div>
          </div>

          {/* 提交按钮 */}
          <button
            onClick={handleSubmitOrder}
            disabled={submitting}
            className={`w-full mt-4 py-3 rounded-lg text-white font-medium transition-colors ${
              orderForm.side === 'buy'
                ? 'bg-red-600 hover:bg-red-700'
                : 'bg-green-600 hover:bg-green-700'
            } disabled:opacity-50`}
          >
            {submitting ? '提交中...' : orderForm.side === 'buy' ? '确认买入' : '确认卖出'}
          </button>
        </div>

        {/* 右侧: 持仓/订单/交易历史 */}
        <div className="lg:col-span-2">
          {/* 标签切换 */}
          <div className="flex items-center space-x-1 mb-4 bg-gray-100 rounded-lg p-1">
            {[
              { key: 'positions', label: `持仓 (${positions.length})` },
              { key: 'orders', label: `订单 (${orders.length})` },
              { key: 'history', label: `成交历史 (${tradeHistory.length})` },
            ].map((tab) => (
              <button
                key={tab.key}
                onClick={() => setActiveTab(tab.key as typeof activeTab)}
                className={`flex-1 py-2 text-sm rounded-md font-medium transition-colors ${
                  activeTab === tab.key
                    ? 'bg-white text-gray-900 shadow-sm'
                    : 'text-gray-600 hover:text-gray-900'
                }`}
              >
                {tab.label}
              </button>
            ))}
          </div>

          {/* 持仓列表 */}
          {activeTab === 'positions' && (
            <div className="card overflow-hidden">
              {positions.length === 0 ? (
                <Empty text="暂无持仓" />
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full text-sm">
                    <thead>
                      <tr className="bg-gray-50 border-b border-gray-200">
                        <th className="px-3 py-2.5 text-left text-xs font-medium text-gray-600">股票</th>
                        <th className="px-3 py-2.5 text-right text-xs font-medium text-gray-600">数量</th>
                        <th className="px-3 py-2.5 text-right text-xs font-medium text-gray-600">成本</th>
                        <th className="px-3 py-2.5 text-right text-xs font-medium text-gray-600">现价</th>
                        <th className="px-3 py-2.5 text-right text-xs font-medium text-gray-600">市值</th>
                        <th className="px-3 py-2.5 text-right text-xs font-medium text-gray-600">盈亏</th>
                        <th className="px-3 py-2.5 text-right text-xs font-medium text-gray-600">盈亏比</th>
                      </tr>
                    </thead>
                    <tbody>
                      {positions.map((pos) => (
                        <tr key={pos.id} className="border-b border-gray-100 hover:bg-gray-50">
                          <td className="px-3 py-2.5">
                            <div>
                              <span className="font-mono text-primary-600">{pos.symbol}</span>
                              <span className="text-gray-500 ml-2">{pos.symbol_name}</span>
                            </div>
                          </td>
                          <td className="px-3 py-2.5 text-right font-mono">{pos.total_quantity}</td>
                          <td className="px-3 py-2.5 text-right font-mono">{pos.avg_cost?.toFixed(2)}</td>
                          <td className="px-3 py-2.5 text-right font-mono">{pos.current_price?.toFixed(2)}</td>
                          <td className="px-3 py-2.5 text-right font-mono">
                            ¥{pos.market_value?.toLocaleString('zh-CN', { minimumFractionDigits: 2 })}
                          </td>
                          <td className={`px-3 py-2.5 text-right font-mono ${
                            (pos.unrealized_pnl ?? 0) >= 0 ? 'text-stock-up' : 'text-stock-down'
                          }`}>
                            {pos.unrealized_pnl != null ? pos.unrealized_pnl.toFixed(2) : '-'}
                          </td>
                          <td className={`px-3 py-2.5 text-right font-mono ${
                            (pos.unrealized_pnl_rate ?? 0) >= 0 ? 'text-stock-up' : 'text-stock-down'
                          }`}>
                            {pos.unrealized_pnl_rate != null ? `${pos.unrealized_pnl_rate.toFixed(2)}%` : '-'}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          )}

          {/* 订单列表 */}
          {activeTab === 'orders' && (
            <div className="card overflow-hidden">
              {orders.length === 0 ? (
                <Empty text="暂无订单" />
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full text-sm">
                    <thead>
                      <tr className="bg-gray-50 border-b border-gray-200">
                        <th className="px-3 py-2.5 text-left text-xs font-medium text-gray-600">时间</th>
                        <th className="px-3 py-2.5 text-left text-xs font-medium text-gray-600">股票</th>
                        <th className="px-3 py-2.5 text-left text-xs font-medium text-gray-600">方向</th>
                        <th className="px-3 py-2.5 text-right text-xs font-medium text-gray-600">价格</th>
                        <th className="px-3 py-2.5 text-right text-xs font-medium text-gray-600">数量</th>
                        <th className="px-3 py-2.5 text-left text-xs font-medium text-gray-600">状态</th>
                        <th className="px-3 py-2.5 text-center text-xs font-medium text-gray-600">操作</th>
                      </tr>
                    </thead>
                    <tbody>
                      {orders.map((order) => (
                        <tr key={order.id} className="border-b border-gray-100 hover:bg-gray-50">
                          <td className="px-3 py-2.5 text-gray-500 text-xs">{order.created_at?.slice(0, 19)}</td>
                          <td className="px-3 py-2.5">
                            <span className="font-mono">{order.symbol}</span>
                            <span className="text-gray-400 ml-1">{order.symbol_name}</span>
                          </td>
                          <td className="px-3 py-2.5">
                            <span className={`badge text-xs ${
                              order.side === 'buy' ? 'bg-red-100 text-red-700' : 'bg-green-100 text-green-700'
                            }`}>
                              {order.side === 'buy' ? '买入' : '卖出'}
                            </span>
                          </td>
                          <td className="px-3 py-2.5 text-right font-mono">
                            {(order.avg_fill_price ?? order.price ?? 0).toFixed(2)}
                          </td>
                          <td className="px-3 py-2.5 text-right font-mono">{order.quantity}</td>
                          <td className="px-3 py-2.5">
                            <span className={`badge text-xs ${
                              order.status === 'filled' ? 'bg-green-100 text-green-700' :
                              order.status === 'cancelled' ? 'bg-gray-100 text-gray-600' :
                              'bg-yellow-100 text-yellow-700'
                            }`}>
                              {order.status === 'filled' ? '已成交' :
                               order.status === 'cancelled' ? '已撤销' :
                               order.status === 'pending' ? '待执行' :
                               order.status}
                            </span>
                          </td>
                          <td className="px-3 py-2.5 text-center">
                            {(order.status === 'pending' || order.status === 'submitted') && (
                              <button
                                onClick={() => handleCancelOrder(order.id)}
                                className="text-xs text-red-500 hover:text-red-700"
                              >
                                撤单
                              </button>
                            )}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          )}

          {/* 交易历史 */}
          {activeTab === 'history' && (
            <div className="card overflow-hidden">
              {tradeHistory.length === 0 ? (
                <Empty text="暂无交易历史" />
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full text-sm">
                    <thead>
                      <tr className="bg-gray-50 border-b border-gray-200">
                        <th className="px-3 py-2.5 text-left text-xs font-medium text-gray-600">时间</th>
                        <th className="px-3 py-2.5 text-left text-xs font-medium text-gray-600">股票</th>
                        <th className="px-3 py-2.5 text-left text-xs font-medium text-gray-600">方向</th>
                        <th className="px-3 py-2.5 text-right text-xs font-medium text-gray-600">价格</th>
                        <th className="px-3 py-2.5 text-right text-xs font-medium text-gray-600">数量</th>
                        <th className="px-3 py-2.5 text-right text-xs font-medium text-gray-600">金额</th>
                        <th className="px-3 py-2.5 text-right text-xs font-medium text-gray-600">手续费</th>
                        <th className="px-3 py-2.5 text-right text-xs font-medium text-gray-600">盈亏</th>
                      </tr>
                    </thead>
                    <tbody>
                      {tradeHistory.map((trade) => (
                        <tr key={trade.id} className="border-b border-gray-100 hover:bg-gray-50">
                          <td className="px-3 py-2.5 text-gray-500 text-xs">{trade.traded_at?.slice(0, 19)}</td>
                          <td className="px-3 py-2.5">
                            <span className="font-mono">{trade.symbol}</span>
                            <span className="text-gray-400 ml-1">{trade.symbol_name}</span>
                          </td>
                          <td className="px-3 py-2.5">
                            <span className={`badge text-xs ${
                              trade.side === 'buy' ? 'bg-red-100 text-red-700' : 'bg-green-100 text-green-700'
                            }`}>
                              {trade.side === 'buy' ? '买入' : '卖出'}
                            </span>
                          </td>
                          <td className="px-3 py-2.5 text-right font-mono">{trade.price?.toFixed(2)}</td>
                          <td className="px-3 py-2.5 text-right font-mono">{trade.quantity}</td>
                          <td className="px-3 py-2.5 text-right font-mono">
                            ¥{trade.amount?.toLocaleString('zh-CN', { minimumFractionDigits: 2 })}
                          </td>
                          <td className="px-3 py-2.5 text-right font-mono text-gray-500">
                            {trade.total_fee?.toFixed(2)}
                          </td>
                          <td className={`px-3 py-2.5 text-right font-mono ${
                            (trade.realized_pnl ?? 0) > 0 ? 'text-stock-up' : (trade.realized_pnl ?? 0) < 0 ? 'text-stock-down' : 'text-gray-500'
                          }`}>
                            {trade.realized_pnl != null ? trade.realized_pnl.toFixed(2) : '-'}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          )}
        </div>
      </div>

      {/* 重置确认弹窗 */}
      {showResetConfirm && (
        <div className="fixed inset-0 bg-black bg-opacity-50 z-50 flex items-center justify-center p-4">
          <div className="bg-white rounded-xl w-full max-w-sm p-6">
            <h3 className="text-lg font-bold text-gray-900 mb-2">确认重置</h3>
            <p className="text-sm text-gray-600 mb-6">
              重置将清空所有持仓、订单和交易记录，并将账户资金恢复至初始值。此操作不可逆，确定要继续吗？
            </p>
            <div className="flex items-center justify-end space-x-3">
              <button
                onClick={() => setShowResetConfirm(false)}
                className="btn-secondary"
              >
                取消
              </button>
              <button
                onClick={handleReset}
                className="px-4 py-2 bg-red-600 text-white rounded-lg hover:bg-red-700 transition-colors"
              >
                确认重置
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
