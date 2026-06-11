/**
 * 全局状态管理模块
 * 
 * 使用 Zustand 管理全局状态，包括:
 *   - 策略列表状态
 *   - 交易账户状态
 *   - 全局 UI 状态（主题、侧边栏等）
 */

import { create } from 'zustand';
import type { Strategy, Account, BacktestResult } from '@/types';

// ============================================================
// 策略管理状态
// ============================================================

/** 策略 Store 状态类型 */
interface StrategyStore {
  strategies: Strategy[];                 // 策略列表
  currentStrategy: Strategy | null;       // 当前选中的策略
  isLoading: boolean;                     // 加载状态

  setStrategies: (strategies: Strategy[]) => void;
  setCurrentStrategy: (strategy: Strategy | null) => void;
  addStrategy: (strategy: Strategy) => void;
  updateStrategy: (id: number, updates: Partial<Strategy>) => void;
  removeStrategy: (id: number) => void;
  setLoading: (loading: boolean) => void;
}

/** 策略 Store 实例 */
export const useStrategyStore = create<StrategyStore>((set) => ({
  strategies: [],
  currentStrategy: null,
  isLoading: false,

  setStrategies: (strategies) => set({ strategies }),

  setCurrentStrategy: (strategy) => set({ currentStrategy: strategy }),

  addStrategy: (strategy) =>
    set((state) => ({ strategies: [...state.strategies, strategy] })),

  updateStrategy: (id, updates) =>
    set((state) => ({
      strategies: state.strategies.map((s) =>
        s.id === id ? { ...s, ...updates } : s
      ),
      currentStrategy:
        state.currentStrategy?.id === id
          ? { ...state.currentStrategy, ...updates }
          : state.currentStrategy,
    })),

  removeStrategy: (id) =>
    set((state) => ({
      strategies: state.strategies.filter((s) => s.id !== id),
      currentStrategy:
        state.currentStrategy?.id === id ? null : state.currentStrategy,
    })),

  setLoading: (isLoading) => set({ isLoading }),
}));

// ============================================================
// 交易账户状态
// ============================================================

/** 交易 Store 状态类型 */
interface TradingStore {
  accounts: Account[];                    // 账户列表
  currentAccount: Account | null;         // 当前选中的账户
  isLoading: boolean;                     // 加载状态

  setAccounts: (accounts: Account[]) => void;
  setCurrentAccount: (account: Account | null) => void;
  updateAccount: (id: number, updates: Partial<Account>) => void;
  setLoading: (loading: boolean) => void;
}

/** 交易 Store 实例 */
export const useTradingStore = create<TradingStore>((set) => ({
  accounts: [],
  currentAccount: null,
  isLoading: false,

  setAccounts: (accounts) => set({ accounts }),

  setCurrentAccount: (account) => set({ currentAccount: account }),

  updateAccount: (id, updates) =>
    set((state) => ({
      accounts: state.accounts.map((a) =>
        a.id === id ? { ...a, ...updates } : a
      ),
      currentAccount:
        state.currentAccount?.id === id
          ? { ...state.currentAccount, ...updates }
          : state.currentAccount,
    })),

  setLoading: (isLoading) => set({ isLoading }),
}));

// ============================================================
// 回测状态
// ============================================================

/** 回测 Store 状态类型 */
interface BacktestStore {
  results: BacktestResult[];              // 回测结果列表
  currentResult: BacktestResult | null;   // 当前查看的回测结果
  isRunning: boolean;                     // 是否有回测正在运行

  setResults: (results: BacktestResult[]) => void;
  setCurrentResult: (result: BacktestResult | null) => void;
  addResult: (result: BacktestResult) => void;
  setRunning: (running: boolean) => void;
}

/** 回测 Store 实例 */
export const useBacktestStore = create<BacktestStore>((set) => ({
  results: [],
  currentResult: null,
  isRunning: false,

  setResults: (results) => set({ results }),

  setCurrentResult: (result) => set({ currentResult: result }),

  addResult: (result) =>
    set((state) => ({ results: [result, ...state.results] })),

  setRunning: (isRunning) => set({ isRunning }),
}));

// ============================================================
// 全局 UI 状态
// ============================================================

/** UI Store 状态类型 */
interface UIStore {
  theme: 'light' | 'dark';               // 主题模式
  sidebarCollapsed: boolean;              // 侧边栏是否折叠

  toggleTheme: () => void;
  toggleSidebar: () => void;
  setTheme: (theme: 'light' | 'dark') => void;
}

/** UI Store 实例 */
export const useUIStore = create<UIStore>((set) => ({
  theme: 'light',
  sidebarCollapsed: false,

  toggleTheme: () =>
    set((state) => ({ theme: state.theme === 'light' ? 'dark' : 'light' })),

  toggleSidebar: () =>
    set((state) => ({ sidebarCollapsed: !state.sidebarCollapsed })),

  setTheme: (theme) => set({ theme }),
}));
