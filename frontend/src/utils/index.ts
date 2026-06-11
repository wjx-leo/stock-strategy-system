/**
 * 通用工具函数模块
 * 
 * 提供数据格式化、日期处理、数字计算等通用功能。
 */

import dayjs from 'dayjs';

// ============================================================
// 数字格式化
// ============================================================

/**
 * 格式化金额
 * 
 * @param value 金额数值
 * @param decimals 小数位数，默认 2
 * @returns 格式化后的金额字符串
 * @example formatCurrency(1234567.89) => "1,234,567.89"
 */
export function formatCurrency(value: number, decimals: number = 2): string {
  return new Intl.NumberFormat('zh-CN', {
    style: 'decimal',
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  }).format(value);
}

/**
 * 格式化百分比
 * 
 * @param value 百分比数值（如 5.23 表示 5.23%）
 * @param decimals 小数位数，默认 2
 * @returns 格式化后的百分比字符串
 * @example formatPercent(5.23) => "+5.23%"
 */
export function formatPercent(value: number, decimals: number = 2): string {
  const sign = value > 0 ? '+' : '';
  return `${sign}${value.toFixed(decimals)}%`;
}

/**
 * 格式化成交量
 * 
 * @param value 成交量（股数）
 * @returns 格式化后的成交量字符串
 * @example formatVolume(12345678) => "1,234.57万"
 */
export function formatVolume(value: number): string {
  if (value >= 100000000) {
    return `${(value / 100000000).toFixed(2)}亿`;
  }
  if (value >= 10000) {
    return `${(value / 10000).toFixed(2)}万`;
  }
  return formatCurrency(value, 0);
}

/**
 * 格式化大数字（带单位）
 * 
 * @param value 数值
 * @returns 带单位的字符串
 * @example formatLargeNumber(1500000) => "150.00万"
 */
export function formatLargeNumber(value: number): string {
  if (Math.abs(value) >= 100000000) {
    return `${(value / 100000000).toFixed(2)}亿`;
  }
  if (Math.abs(value) >= 10000) {
    return `${(value / 10000).toFixed(2)}万`;
  }
  return value.toFixed(2);
}

// ============================================================
// 日期处理
// ============================================================

/**
 * 格式化日期
 * 
 * @param date 日期字符串或 Date 对象
 * @param format 格式模板，默认 "YYYY-MM-DD"
 * @returns 格式化后的日期字符串
 */
export function formatDate(date: string | Date, format: string = 'YYYY-MM-DD'): string {
  return dayjs(date).format(format);
}

/**
 * 格式化日期时间
 * 
 * @param date 日期字符串或 Date 对象
 * @returns 格式化后的日期时间字符串
 */
export function formatDateTime(date: string | Date): string {
  return dayjs(date).format('YYYY-MM-DD HH:mm:ss');
}

/**
 * 获取今日日期字符串
 * 
 * @param format 格式模板，默认 "YYYY-MM-DD"
 * @returns 今日日期字符串
 */
export function getToday(format: string = 'YYYY-MM-DD'): string {
  return dayjs().format(format);
}

/**
 * 获取 N 天前的日期字符串
 * 
 * @param days 天数
 * @param format 格式模板
 * @returns N 天前的日期字符串
 */
export function getDaysAgo(days: number, format: string = 'YYYY-MM-DD'): string {
  return dayjs().subtract(days, 'day').format(format);
}

// ============================================================
// 股票代码处理
// ============================================================

/**
 * 判断股票所属市场
 * 
 * @param symbol 股票代码，如 "000001" 或 "600000"
 * @returns 市场标识: "SH" | "SZ"
 */
export function getMarket(symbol: string): 'SH' | 'SZ' {
  // 上海市场: 6 开头
  if (symbol.startsWith('6')) return 'SH';
  // 深圳市场: 0/3 开头
  return 'SZ';
}

/**
 * 获取完整股票代码（带市场后缀）
 * 
 * @param symbol 股票代码
 * @returns 完整代码，如 "000001.SZ"
 */
export function getFullSymbol(symbol: string): string {
  return `${symbol}.${getMarket(symbol)}`;
}

/**
 * 判断涨跌颜色类名
 * 
 * @param value 涨跌幅数值
 * @returns Tailwind CSS 颜色类名
 */
export function getChangeColorClass(value: number): string {
  if (value > 0) return 'text-stock-up';      // 上涨 - 红色
  if (value < 0) return 'text-stock-down';    // 下跌 - 绿色
  return 'text-stock-flat';                    // 平盘 - 灰色
}

// ============================================================
// 通用工具
// ============================================================

/**
 * 防抖函数
 * 
 * @param fn 需要防抖的函数
 * @param delay 延迟时间（毫秒）
 * @returns 防抖后的函数
 */
export function debounce<T extends (...args: unknown[]) => unknown>(
  fn: T,
  delay: number
): (...args: Parameters<T>) => void {
  let timer: ReturnType<typeof setTimeout> | null = null;
  return (...args: Parameters<T>) => {
    if (timer) clearTimeout(timer);
    timer = setTimeout(() => fn(...args), delay);
  };
}

/**
 * 生成唯一 ID
 * 
 * @returns UUID 格式的唯一标识符
 */
export function generateId(): string {
  return crypto.randomUUID?.() ?? 
    'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, (c) => {
      const r = (Math.random() * 16) | 0;
      const v = c === 'x' ? r : (r & 0x3) | 0x8;
      return v.toString(16);
    });
}

/**
 * 安全解析 JSON
 * 
 * @param json JSON 字符串
 * @param fallback 解析失败时的默认值
 * @returns 解析结果
 */
export function safeJsonParse<T>(json: string, fallback: T): T {
  try {
    return JSON.parse(json) as T;
  } catch {
    return fallback;
  }
}

/**
 * 计算涨跌幅
 * 
 * @param current 当前价格
 * @param previous 前一价格
 * @returns 涨跌幅百分比
 */
export function calculateChangePercent(current: number, previous: number): number {
  if (previous === 0) return 0;
  return ((current - previous) / previous) * 100;
}
