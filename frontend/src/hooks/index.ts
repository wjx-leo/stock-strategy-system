/**
 * 自定义 React Hooks 模块
 * 
 * 提供可复用的业务逻辑钩子:
 *   - useApi: 通用 API 请求 Hook（带 loading/error 状态）
 *   - useDebounce: 防抖 Hook
 *   - useLocalStorage: 本地存储 Hook
 */

'use client';

import { useState, useEffect, useCallback, useRef } from 'react';

// ============================================================
// 通用 API 请求 Hook
// ============================================================

/** useApi 返回值类型 */
interface UseApiResult<T> {
  data: T | null;             // 响应数据
  isLoading: boolean;         // 加载中
  error: string | null;       // 错误信息
  execute: () => Promise<void>; // 手动触发请求
  reset: () => void;          // 重置状态
}

/**
 * 通用 API 请求 Hook
 * 
 * @param apiFn API 请求函数
 * @param immediate 是否立即执行，默认 true
 * @returns 请求状态和操作方法
 */
export function useApi<T>(
  apiFn: () => Promise<{ data: T }>,
  immediate: boolean = true
): UseApiResult<T> {
  const [data, setData] = useState<T | null>(null);
  const [isLoading, setIsLoading] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  /** 执行请求 */
  const execute = useCallback(async () => {
    setIsLoading(true);
    setError(null);
    try {
      const response = await apiFn();
      setData(response.data);
    } catch (err) {
      const message = err instanceof Error ? err.message : '请求失败';
      setError(message);
    } finally {
      setIsLoading(false);
    }
  }, [apiFn]);

  /** 重置状态 */
  const reset = useCallback(() => {
    setData(null);
    setIsLoading(false);
    setError(null);
  }, []);

  /** 立即执行请求 */
  useEffect(() => {
    if (immediate) {
      execute();
    }
  }, [immediate, execute]);

  return { data, isLoading, error, execute, reset };
}

// ============================================================
// 防抖 Hook
// ============================================================

/**
 * 防抖 Hook
 * 
 * @param value 需要防抖的值
 * @param delay 延迟时间（毫秒）
 * @returns 防抖后的值
 */
export function useDebounce<T>(value: T, delay: number): T {
  const [debouncedValue, setDebouncedValue] = useState<T>(value);

  useEffect(() => {
    const timer = setTimeout(() => {
      setDebouncedValue(value);
    }, delay);

    return () => {
      clearTimeout(timer);
    };
  }, [value, delay]);

  return debouncedValue;
}

// ============================================================
// 本地存储 Hook
// ============================================================

/**
 * 本地存储 Hook
 * 
 * @param key 存储键名
 * @param initialValue 初始值
 * @returns [当前值, 设置值函数]
 */
export function useLocalStorage<T>(
  key: string,
  initialValue: T
): [T, (value: T | ((prev: T) => T)) => void] {
  const [storedValue, setStoredValue] = useState<T>(() => {
    if (typeof window === 'undefined') {
      return initialValue;
    }
    try {
      const item = window.localStorage.getItem(key);
      return item ? (JSON.parse(item) as T) : initialValue;
    } catch {
      return initialValue;
    }
  });

  /** 设置值并同步到 localStorage */
  const setValue = useCallback(
    (value: T | ((prev: T) => T)) => {
      try {
        const valueToStore = value instanceof Function ? value(storedValue) : value;
        setStoredValue(valueToStore);
        if (typeof window !== 'undefined') {
          window.localStorage.setItem(key, JSON.stringify(valueToStore));
        }
      } catch (error) {
        console.error('写入 localStorage 失败:', error);
      }
    },
    [key, storedValue]
  );

  return [storedValue, setValue];
}

// ============================================================
// 定时器 Hook
// ============================================================

/**
 * 定时器 Hook
 * 
 * @param callback 回调函数
 * @param interval 间隔时间（毫秒），null 时暂停
 */
export function useInterval(callback: () => void, interval: number | null): void {
  const savedCallback = useRef(callback);

  useEffect(() => {
    savedCallback.current = callback;
  }, [callback]);

  useEffect(() => {
    if (interval === null) return;

    const timer = setInterval(() => {
      savedCallback.current();
    }, interval);

    return () => clearInterval(timer);
  }, [interval]);
}
