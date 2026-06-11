/**
 * 策略管理页面
 *
 * 提供策略管理功能:
 * - 交易策略管理（原策略管理功能）
 * - 选股策略管理（新增功能）
 * - 策略列表（名称/描述/版本/创建时间）
 * - 创建/编辑策略（textarea编辑器）
 * - 策略参数配置
 * - 策略版本历史
 */

'use client';

import { useState, useEffect, useCallback } from 'react';
import { strategyApi } from '@/services/api';
import type { Strategy, StrategyRequest } from '@/types';
import Loading from '@/components/common/Loading';
import ErrorMessage from '@/components/common/ErrorMessage';
import Empty from '@/components/common/Empty';

/** 策略类型中文映射 */
const STRATEGY_TYPE_MAP: Record<string, string> = {
  trend: '趋势跟踪',
  mean_reversion: '均值回归',
  momentum: '动量策略',
  arbitrage: '套利策略',
  custom: '自定义',
};

/** 选股策略类型中文映射 */
const SELECTION_TYPE_MAP: Record<string, string> = {
  technical: '技术面选股',
  fundamental: '基本面选股',
  value: '价值选股',
  growth: '成长选股',
  momentum: '动量选股',
  custom: '自定义',
};

/** 策略状态中文映射 */
const STATUS_MAP: Record<string, { text: string; className: string }> = {
  draft: { text: '草稿', className: 'bg-gray-100 text-gray-700' },
  active: { text: '活跃', className: 'bg-green-100 text-green-700' },
  paused: { text: '暂停', className: 'bg-yellow-100 text-yellow-700' },
  archived: { text: '已归档', className: 'bg-red-100 text-red-700' },
};

/** Tab类型 */
type TabType = 'trading' | 'selection';

/**
 * 策略管理页面组件
 */
export default function StrategiesPage() {
  // 当前Tab
  const [activeTab, setActiveTab] = useState<TabType>('trading');

  // 策略列表状态
  const [strategies, setStrategies] = useState<Strategy[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // 编辑器状态
  const [showEditor, setShowEditor] = useState(false);
  const [editingStrategy, setEditingStrategy] = useState<Strategy | null>(null);
  const [formData, setFormData] = useState<StrategyRequest & { strategy_category?: string }>({
    name: '',
    description: '',
    strategy_type: 'trend',
    strategy_category: 'trading',
    is_etf: false,
    code: '',
    parameters: {},
    change_note: '',
  });
  const [saving, setSaving] = useState(false);

  // 版本历史状态
  const [showVersions, setShowVersions] = useState(false);
  const [versionList, setVersionList] = useState<{ id: number; version: string; change_note: string | null; created_at: string }[]>([]);

  /** 加载策略列表 */
  const loadStrategies = useCallback(async () => {
    setLoading(true);
    setError(null);

    try {
      const res = await strategyApi.list();
      setStrategies(res.data.data || []);
    } catch (err) {
      setError('获取策略列表失败');
      console.error('加载策略失败:', err);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadStrategies();
  }, [loadStrategies]);

  /** 根据当前Tab过滤策略 */
  const filteredStrategies = strategies.filter((s) => s.strategy_category === activeTab);

  /** 打开创建策略编辑器 */
  const openCreate = () => {
    setEditingStrategy(null);
    setFormData({
      name: '',
      description: '',
      strategy_type: activeTab === 'trading' ? 'trend' : 'technical',
      strategy_category: activeTab,
      is_etf: false,
      code: activeTab === 'trading'
        ? '# 交易策略代码\n# 在此编写您的交易策略\n'
        : '# 选股策略代码\n# 在此编写您的选股逻辑\n# 返回符合条件的股票列表\n',
      parameters: {},
      change_note: '初始版本',
    });
    setShowEditor(true);
  };

  /** 打开编辑策略编辑器（先请求详情获取完整 code/parameters） */
  const openEdit = async (strategy: Strategy) => {
    try {
      const res = await strategyApi.get(strategy.id);
      const full = res.data.data;
      setEditingStrategy(full);
      setFormData({
        name: full.name,
        description: full.description || '',
        strategy_type: full.strategy_type,
        strategy_category: full.strategy_category,
        is_etf: full.is_etf || false,
        code: full.code || '',
        parameters: full.parameters || {},
        change_note: '',
      });
      setShowEditor(true);
    } catch {
      alert('获取策略详情失败');
    }
  };

  /** 保存策略(创建或更新) */
  const handleSave = async () => {
    if (!formData.name.trim()) {
      alert('请输入策略名称');
      return;
    }

    setSaving(true);
    try {
      if (editingStrategy) {
        await strategyApi.update(editingStrategy.id, formData);
      } else {
        await strategyApi.create(formData);
      }
      setShowEditor(false);
      loadStrategies();
    } catch (err) {
      alert(editingStrategy ? '更新策略失败' : '创建策略失败');
      console.error('保存策略失败:', err);
    } finally {
      setSaving(false);
    }
  };

  /** 删除策略 */
  const handleDelete = async (id: number, name: string) => {
    if (!confirm(`确定要删除策略 "${name}" 吗？此操作不可恢复。`)) return;

    try {
      await strategyApi.delete(id);
      loadStrategies();
    } catch (err) {
      alert('删除策略失败');
      console.error('删除策略失败:', err);
    }
  };

  /** 查看版本历史 */
  const viewVersions = async (strategyId: number) => {
    try {
      const res = await strategyApi.getVersions(strategyId);
      setVersionList(res.data.data || []);
      setShowVersions(true);
    } catch (err) {
      console.error('获取版本历史失败:', err);
    }
  };

  const typeMap = activeTab === 'trading' ? STRATEGY_TYPE_MAP : SELECTION_TYPE_MAP;

  return (
    <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-6">
      {/* 标题栏 */}
      <div className="flex items-center justify-between mb-6">
        <h1 className="text-2xl font-bold text-gray-900">策略管理</h1>
        <button onClick={openCreate} className="btn-primary">
          + 创建策略
        </button>
      </div>

      {/* Tab切换 */}
      <div className="flex space-x-1 bg-gray-100 rounded-lg p-1 mb-6">
        <button
          onClick={() => setActiveTab('trading')}
          className={`flex-1 py-2 px-4 text-sm font-medium rounded-md transition-colors ${
            activeTab === 'trading'
              ? 'bg-white text-primary-600 shadow-sm'
              : 'text-gray-500 hover:text-gray-700'
          }`}
        >
          交易策略
        </button>
        <button
          onClick={() => setActiveTab('selection')}
          className={`flex-1 py-2 px-4 text-sm font-medium rounded-md transition-colors ${
            activeTab === 'selection'
              ? 'bg-white text-primary-600 shadow-sm'
              : 'text-gray-500 hover:text-gray-700'
          }`}
        >
          选股策略
        </button>
      </div>

      {/* 错误提示 */}
      {error && <ErrorMessage message={error} onRetry={loadStrategies} />}

      {/* 策略列表 */}
      {loading ? (
        <Loading text="正在加载策略列表..." />
      ) : filteredStrategies.length === 0 ? (
        <Empty
          text={`暂无${activeTab === 'trading' ? '交易' : '选股'}策略`}
          description="点击上方按钮创建您的第一个策略"
        />
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
          {filteredStrategies.map((strategy) => {
            const statusInfo = STATUS_MAP[strategy.status] || { text: strategy.status, className: 'bg-gray-100 text-gray-700' };
            return (
              <div key={strategy.id} className="card p-5">
                <div className="flex items-start justify-between mb-3">
                  <div>
                    <h3 className="text-lg font-semibold text-gray-900">{strategy.name}</h3>
                    <p className="text-sm text-gray-500 mt-1">{strategy.description || '暂无描述'}</p>
                  </div>
                  <span className={`badge ${statusInfo.className}`}>{statusInfo.text}</span>
                </div>

                <div className="flex items-center space-x-4 text-xs text-gray-400 mb-4">
                  <span>类型: {typeMap[strategy.strategy_type] || strategy.strategy_type}</span>
                  {strategy.strategy_category === 'selection' && (
                    <span className={strategy.is_etf ? 'text-purple-600 font-medium' : 'text-blue-600 font-medium'}>
                      {strategy.is_etf ? 'ETF' : 'A股'}
                    </span>
                  )}
                  <span>版本: {strategy.current_version}</span>
                  <span>创建: {strategy.created_at?.slice(0, 10)}</span>
                </div>

                {/* 操作按钮 */}
                <div className="flex items-center space-x-2">
                  <button
                    onClick={() => openEdit(strategy)}
                    className="btn-secondary text-xs px-3 py-1.5"
                  >
                    编辑
                  </button>
                  <button
                    onClick={() => viewVersions(strategy.id)}
                    className="btn-secondary text-xs px-3 py-1.5"
                  >
                    版本历史
                  </button>
                  {!strategy.is_builtin && (
                    <button
                      onClick={() => handleDelete(strategy.id, strategy.name)}
                      className="text-xs text-red-500 hover:text-red-700 px-3 py-1.5"
                    >
                      删除
                    </button>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      )}

      {/* 策略编辑器弹窗 */}
      {showEditor && (
        <div className="fixed inset-0 bg-black bg-opacity-50 z-50 flex items-center justify-center p-4">
          <div className="bg-white rounded-xl w-full max-w-4xl max-h-[90vh] overflow-y-auto">
            <div className="p-6">
              <div className="flex items-center justify-between mb-6">
                <h2 className="text-xl font-bold">
                  {editingStrategy ? '编辑' : '创建'}{activeTab === 'trading' ? '交易' : '选股'}策略
                </h2>
                <button
                  onClick={() => setShowEditor(false)}
                  className="text-gray-400 hover:text-gray-600"
                >
                  <svg className="w-6 h-6" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M6 18L18 6M6 6l12 12" />
                  </svg>
                </button>
              </div>

              <div className="space-y-4">
                {/* 策略名称 */}
                <div>
                  <label className="block text-sm font-medium text-gray-700 mb-1">策略名称 *</label>
                  <input
                    type="text"
                    className="input"
                    placeholder="输入策略名称"
                    value={formData.name}
                    onChange={(e) => setFormData((prev) => ({ ...prev, name: e.target.value }))}
                  />
                </div>

                {/* 策略类型 */}
                <div>
                  <label className="block text-sm font-medium text-gray-700 mb-1">策略类型</label>
                  <select
                    className="input"
                    value={formData.strategy_type}
                    onChange={(e) => setFormData((prev) => ({ ...prev, strategy_type: e.target.value }))}
                  >
                    {activeTab === 'trading' ? (
                      <>
                        <option value="trend">趋势跟踪</option>
                        <option value="mean_reversion">均值回归</option>
                        <option value="momentum">动量策略</option>
                        <option value="arbitrage">套利策略</option>
                        <option value="custom">自定义</option>
                      </>
                    ) : (
                      <>
                        <option value="technical">技术面选股</option>
                        <option value="fundamental">基本面选股</option>
                        <option value="value">价值选股</option>
                        <option value="growth">成长选股</option>
                        <option value="momentum">动量选股</option>
                        <option value="custom">自定义</option>
                      </>
                    )}
                  </select>
                </div>

                {/* 是否ETF（仅选股策略显示） */}
                {activeTab === 'selection' && (
                  <div>
                    <label className="block text-sm font-medium text-gray-700 mb-1">投资标的</label>
                    <select
                      className="input"
                      value={formData.is_etf ? 'etf' : 'stock'}
                      onChange={(e) => setFormData((prev) => ({ ...prev, is_etf: e.target.value === 'etf' }))}
                    >
                      <option value="stock">A股</option>
                      <option value="etf">ETF</option>
                    </select>
                  </div>
                )}

                {/* 策略描述 */}
                <div>
                  <label className="block text-sm font-medium text-gray-700 mb-1">策略描述</label>
                  <textarea
                    className="input"
                    rows={2}
                    placeholder={activeTab === 'trading' ? '简要描述策略的交易逻辑' : '简要描述选股条件和逻辑'}
                    value={formData.description || ''}
                    onChange={(e) => setFormData((prev) => ({ ...prev, description: e.target.value }))}
                  />
                </div>

                {/* 策略代码 */}
                <div>
                  <label className="block text-sm font-medium text-gray-700 mb-1">策略代码</label>
                  <textarea
                    className="input font-mono text-sm"
                    rows={15}
                    placeholder="在此编写策略代码..."
                    value={formData.code || ''}
                    onChange={(e) => setFormData((prev) => ({ ...prev, code: e.target.value }))}
                  />
                </div>

                {/* 变更说明 */}
                <div>
                  <label className="block text-sm font-medium text-gray-700 mb-1">变更说明</label>
                  <input
                    type="text"
                    className="input"
                    placeholder="本次修改说明"
                    value={formData.change_note || ''}
                    onChange={(e) => setFormData((prev) => ({ ...prev, change_note: e.target.value }))}
                  />
                </div>
              </div>

              {/* 操作按钮 */}
              <div className="flex items-center justify-end space-x-3 mt-6">
                <button onClick={() => setShowEditor(false)} className="btn-secondary">
                  取消
                </button>
                <button onClick={handleSave} disabled={saving} className="btn-primary">
                  {saving ? '保存中...' : '保存'}
                </button>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* 版本历史弹窗 */}
      {showVersions && (
        <div className="fixed inset-0 bg-black bg-opacity-50 z-50 flex items-center justify-center p-4">
          <div className="bg-white rounded-xl w-full max-w-lg max-h-[80vh] overflow-y-auto">
            <div className="p-6">
              <div className="flex items-center justify-between mb-4">
                <h2 className="text-xl font-bold">版本历史</h2>
                <button
                  onClick={() => setShowVersions(false)}
                  className="text-gray-400 hover:text-gray-600"
                >
                  <svg className="w-6 h-6" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M6 18L18 6M6 6l12 12" />
                  </svg>
                </button>
              </div>

              {versionList.length === 0 ? (
                <p className="text-gray-500 text-center py-8">暂无版本记录</p>
              ) : (
                <div className="space-y-3">
                  {versionList.map((v) => (
                    <div key={v.id} className="flex items-center justify-between p-3 bg-gray-50 rounded-lg">
                      <div>
                        <span className="font-mono text-sm font-medium text-primary-600">
                          v{v.version}
                        </span>
                        <p className="text-xs text-gray-500 mt-1">
                          {v.change_note || '无说明'}
                        </p>
                      </div>
                      <span className="text-xs text-gray-400">{v.created_at?.slice(0, 19)}</span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
