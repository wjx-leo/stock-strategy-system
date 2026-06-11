/**
 * K线图组件
 *
 * 使用 ECharts 实现专业的K线图展示:
 * - 蜡烛图 (Candlestick) + 成交量柱状图
 * - 支持技术指标叠加线 (MA/BOLL 等)
 * - 支持独立窗口指标 (MACD/RSI/KDJ 等)
 * - 支持买卖信号标记点
 */

'use client';

import { useMemo } from 'react';
import ReactECharts from 'echarts-for-react';
import type { EChartsOption } from 'echarts';
import type { KlineData, TradeSignal, IndicatorDataPoint } from '@/types';

/** A股涨跌颜色常量: 红涨绿跌，使用高对比度配色 */
const COLOR_UP = '#FF0000';    // 上涨: 纯红色
const COLOR_DOWN = '#00E600';  // 下跌: 亮绿色

/** 组件属性 */
interface KlineChartProps {
  /** K线数据 */
  klineData: KlineData[];
  /** 技术指标叠加数据 (overlay 类型，如 MA) */
  overlayIndicators?: IndicatorDataPoint[];
  /** 叠加指标名称列表 */
  overlayNames?: string[];
  /** 独立窗口指标数据 (separate 类型，如 MACD) */
  separateIndicators?: IndicatorDataPoint[];
  /** 独立窗口指标名称 */
  separateName?: string;
  /** 买卖信号标记 */
  signals?: TradeSignal[];
  /** 图表高度 */
  height?: number;
  /** 加载状态 */
  loading?: boolean;
  /** 是否为分时图模式 */
  isTimeline?: boolean;
  /** 是否仅显示独立窗口指标（不显示K线和成交量） */
  separateOnly?: boolean;
}

/**
 * K线图组件
 *
 * @param klineData K线数据数组
 * @param overlayIndicators 叠加指标数据
 * @param overlayNames 叠加指标名称
 * @param separateIndicators 独立窗口指标数据
 * @param separateName 独立窗口指标名称
 * @param signals 买卖信号
 * @param height 图表高度
 * @param loading 加载状态
 */
export default function KlineChart({
  klineData,
  overlayIndicators = [],
  overlayNames = [],
  separateIndicators = [],
  separateName = '',
  signals = [],
  height = 600,
  loading = false,
  isTimeline = false,
  separateOnly = false,
}: KlineChartProps) {
  /**
   * 构建 ECharts 配置项
   * 使用 useMemo 避免每次渲染都重新计算
   */
  const option = useMemo<EChartsOption>(() => {
    if (!klineData || klineData.length === 0) {
      return {};
    }

    // ---- 仅显示独立窗口指标模式（如单独的MACD图） ----
    if (separateOnly && separateIndicators.length > 0) {
      const dates = klineData.map((k) => k.datetime);

      const colors: Record<string, string> = {
        DIF: '#f59e0b',
        DEA: '#3b82f6',
        MACD: '#8b5cf6',
        K: '#ef4444',
        D: '#3b82f6',
        J: '#f59e0b',
        RSI: '#f59e0b',
        WR: '#f59e0b',
        CCI: '#f59e0b',
      };

      const allKeys = new Set<string>();
      separateIndicators.forEach((point) => {
        Object.keys(point.values).forEach((k) => allKeys.add(k));
      });

      const series: EChartsOption['series'] = [];
      const colorMap: Record<string, string> = {};

      allKeys.forEach((key) => {
        const seriesData = separateIndicators.map((point) => point.values[key] ?? null);
        const lineColor = colors[key] || '#999';
        colorMap[key] = lineColor;

        if (key === 'MACD') {
          series!.push({
            name: key,
            type: 'bar',
            data: seriesData,
            barWidth: 2,
            itemStyle: {
              color: (params: { dataIndex: number }) => {
                const val = seriesData[params.dataIndex];
                return val !== null && val !== undefined && val >= 0 ? COLOR_UP : COLOR_DOWN;
              },
            },
          });
        } else {
          series!.push({
            name: key,
            type: 'line',
            data: seriesData,
            smooth: true,
            lineStyle: { width: 1.5, color: lineColor },
            itemStyle: { color: lineColor },
            symbol: 'none',
          });
        }
      });

      return {
        animation: false,
        backgroundColor: '#ffffff',
        legend: {
          data: (series as { name: string }[]).map((s) => s.name),
          top: 0,
          left: 'center',
          itemWidth: 14,
          itemHeight: 8,
          textStyle: { color: '#64748b', fontSize: 11 },
        },
        tooltip: {
          trigger: 'axis',
          backgroundColor: 'rgba(255, 255, 255, 0.95)',
          borderColor: '#e2e8f0',
          textStyle: { color: '#1e293b', fontSize: 12 },
          formatter: (params: unknown) => {
            const items = Array.isArray(params) ? params : [params];
            if (items.length === 0) return '';
            const first = items[0] as { axisValue: string };
            let html = `<div style="font-weight:600;margin-bottom:4px">${first.axisValue}</div>`;
            for (const item of items) {
              const p = item as { seriesName: string; value: number; marker: string };
              if (p.value !== null && p.value !== undefined) {
                const color = colorMap[p.seriesName] || '#1e293b';
                html += `<div>${p.marker}<span style="color:${color}">${p.seriesName}: ${typeof p.value === 'number' ? p.value.toFixed(4) : p.value}</span></div>`;
              }
            }
            return html;
          },
        },
        grid: { left: 60, right: 20, top: 30, bottom: 50 },
        xAxis: {
          type: 'category',
          data: dates,
          axisLine: { lineStyle: { color: '#e2e8f0' } },
          axisLabel: {
            color: '#94a3b8',
            fontSize: 11,
            formatter: (value: string) => {
              const parts = value.split(' ');
              return parts.length > 1 ? parts[1].slice(0, 5) : parts[0].slice(5);
            },
            interval: (_idx: number, value: string) => {
              const minute = parseInt(value.split(':')[1], 10);
              return minute === 0 || minute === 30;
            },
          },
          axisTick: { show: false },
        },
        yAxis: {
          type: 'value',
          splitLine: { lineStyle: { color: '#f1f5f9' } },
          axisLabel: { color: '#94a3b8', fontSize: 11 },
          scale: true,
        },
        dataZoom: [
          { type: 'inside', start: 0, end: 100 },
        ],
        series,
      } as EChartsOption;
    }

    // ---- 分时图模式: 使用折线展示分钟级价格 ----
    if (isTimeline) {
      // 只保留最后一个交易日的数据（过滤掉上一交易日的数据）
      // 通过找到最后一个日期分界点来确定当日数据起始位置
      let todayStartIdx = 0;
      const dates = klineData.map((k) => k.datetime.split(' ')[0]);
      const lastDate = dates[dates.length - 1];
      for (let i = dates.length - 1; i >= 0; i--) {
        if (dates[i] !== lastDate) {
          todayStartIdx = i + 1;
          break;
        }
      }
      const todayData = klineData.slice(todayStartIdx);

      // 提取时间和价格数据
      const times = todayData.map((k) => {
        const parts = k.datetime.split(' ');
        return parts.length > 1 ? parts[1].slice(0, 5) : parts[0].slice(5);
      });
      const closePrices = todayData.map((k) => k.close);
      const volumes = todayData.map((k) => k.volume);

      // 计算昨收价（使用今日第一根K线的开盘价近似，或取前一日最后一根的收盘价）
      const prevClose = todayData.length > 0 ? todayData[0].open : klineData[0].open;

      // 计算分钟均线（从当日数据开始的累计均价）
      const avgPrices: (number | null)[] = [];
      let cumAmount = 0;
      let cumVolume = 0;
      for (let i = 0; i < todayData.length; i++) {
        cumAmount += todayData[i].amount || (todayData[i].close * todayData[i].volume);
        cumVolume += todayData[i].volume;
        avgPrices.push(cumVolume > 0 ? cumAmount / cumVolume : null);
      }

      // 涨跌颜色映射
      const volumeColors = todayData.map((k, i) => {
        if (i === 0) return k.close >= k.open ? COLOR_UP : COLOR_DOWN;
        return k.close >= todayData[i - 1].close ? COLOR_UP : COLOR_DOWN;
      });

      const timelineOption: EChartsOption = {
        animation: false,
        backgroundColor: '#ffffff',

        tooltip: {
          trigger: 'axis',
          backgroundColor: 'rgba(255, 255, 255, 0.95)',
          borderColor: '#e2e8f0',
          textStyle: { color: '#1e293b', fontSize: 12 },
          formatter: (params: unknown) => {
            const items = Array.isArray(params) ? params : [params];
            if (items.length === 0) return '';
            const first = items[0] as { axisValue: string; dataIndex: number };
            const idx = first.dataIndex;
            const k = todayData[idx];
            if (!k) return '';
            const chg = k.close - prevClose;
            const chgPct = prevClose ? (chg / prevClose * 100) : 0;
            const color = chg >= 0 ? COLOR_UP : COLOR_DOWN;
            let html = `<div style="font-weight:600;margin-bottom:4px">${first.axisValue}</div>`;
            html += `<div>价格：<span style="color:${color};font-weight:600">${k.close.toFixed(2)}</span></div>`;
            html += `<div>涨跌：<span style="color:${color}">${chg >= 0 ? '+' : ''}${chg.toFixed(2)} (${chgPct >= 0 ? '+' : ''}${chgPct.toFixed(2)}%)</span></div>`;
            html += `<div>成交量：${k.volume >= 10000 ? (k.volume / 10000).toFixed(0) + '万' : k.volume}</div>`;
            if (avgPrices[idx] != null) {
              html += `<div>均价：<span style="color:#f59e0b;font-weight:600">${avgPrices[idx]!.toFixed(2)}</span></div>`;
            }
            return html;
          },
        },

        legend: { show: false },

        grid: [
          { left: 60, right: 20, top: 30, height: '50%' },
          { left: 60, right: 20, top: '72%', height: '22%' },
        ],

        xAxis: [
          {
            type: 'category',
            data: times,
            gridIndex: 0,
            axisLine: { lineStyle: { color: '#e2e8f0' } },
            axisLabel: {
              color: '#94a3b8',
              fontSize: 11,
              // 使用自定义函数，只在整点和半点显示标签
              formatter: (value: string) => {
                const minute = parseInt(value.split(':')[1], 10);
                if (minute === 0 || minute === 30) return value;
                return '';
              },
              showMinLabel: true,
              showMaxLabel: true,
            },
            axisTick: { show: false },
          },
          {
            type: 'category',
            data: times,
            gridIndex: 1,
            axisLine: { lineStyle: { color: '#e2e8f0' } },
            axisLabel: { show: false },
            axisTick: { show: false },
          },
        ] as never,

        yAxis: [
          {
            type: 'value',
            gridIndex: 0,
            splitLine: { lineStyle: { color: '#f1f5f9' } },
            axisLabel: { color: '#94a3b8', fontSize: 11 },
            scale: true,
          },
          {
            type: 'value',
            gridIndex: 1,
            splitLine: { show: false },
            axisLabel: {
              color: '#94a3b8',
              fontSize: 11,
              formatter: (val: number) => {
                if (val >= 10000) return (val / 10000).toFixed(0) + '万';
                if (val >= 1000) return (val / 1000).toFixed(0) + '千';
                return val.toString();
              },
            },
          },
        ],

        dataZoom: [
          { type: 'inside', xAxisIndex: [0, 1], start: 0, end: 100 },
        ],

        series: [
          // 分时价格折线
          {
            name: '分时价格',
            type: 'line',
            data: closePrices,
            xAxisIndex: 0,
            yAxisIndex: 0,
            symbol: 'none',
            lineStyle: {
              width: 1.5,
              color: '#3b82f6',
            },
            areaStyle: {
              color: {
                type: 'linear',
                x: 0, y: 0, x2: 0, y2: 1,
                colorStops: [
                  { offset: 0, color: 'rgba(59, 130, 246, 0.15)' },
                  { offset: 1, color: 'rgba(59, 130, 246, 0.01)' },
                ],
              },
            },
            // 昨收参考线
            markLine: {
              silent: true,
              symbol: 'none',
              lineStyle: { color: '#94a3b8', type: 'dashed', width: 1 },
              data: [{ yAxis: prevClose }],
              label: {
                position: 'insideEndTop',
                formatter: `昨收 ${prevClose.toFixed(2)}`,
                color: '#94a3b8',
                fontSize: 10,
              },
            },
          },
          // 均价线（黄色）
          {
            name: '均价',
            type: 'line',
            data: avgPrices,
            xAxisIndex: 0,
            yAxisIndex: 0,
            symbol: 'none',
            lineStyle: {
              width: 1,
              color: '#f59e0b',
            },
          },
          // 成交量柱状图
          {
            name: '成交量',
            type: 'bar',
            data: volumes,
            xAxisIndex: 1,
            yAxisIndex: 1,
            barMaxWidth: 4,
            itemStyle: {
              color: (params: { dataIndex: number }) => volumeColors[params.dataIndex],
            },
          },
        ],
      };

      return timelineOption;
    }

    // ---- 以下为常规K线图模式 ----
    const dates = klineData.map((k) => k.datetime.split(' ')[0]);
    const ohlcData = klineData.map((k) => [k.open, k.close, k.low, k.high]);
    const volumes = klineData.map((k) => k.volume);

    // 判断涨跌颜色 (A股: 红涨绿跌)
    const volumeColors = klineData.map((k) =>
      k.close >= k.open ? COLOR_UP : COLOR_DOWN
    );

    // ---- 构建叠加指标系列 ----
    // 按子键名定义颜色，不依赖 Object.keys 顺序
    const OVERLAY_KEY_COLORS: Record<string, Record<string, string>> = {
      MA: { MA5: '#f59e0b', MA10: '#3b82f6', MA20: '#ef4444' },
      EMA: { EMA5: '#f59e0b', EMA10: '#3b82f6', EMA20: '#ef4444' },
      BOLL: { UPPER: '#3b82f6', MID: '#f59e0b', LOWER: '#ef4444' },
    };
    const OVERLAY_DEFAULT_COLORS = ['#f59e0b', '#3b82f6', '#ef4444', '#8b5cf6', '#06b6d4'];
    const overlaySeries: EChartsOption['series'] = [];

    overlayNames.forEach((name) => {
      if (overlayIndicators.length === 0) return;

      const subKeys = Object.keys(overlayIndicators[0]?.values || {});
      const keyColorMap = OVERLAY_KEY_COLORS[name];

      subKeys.forEach((key, idx) => {
        const indicatorData = overlayIndicators.map(
          (point) => point.values[key] ?? null
        );
        const lineColor = keyColorMap?.[key] || OVERLAY_DEFAULT_COLORS[idx % OVERLAY_DEFAULT_COLORS.length];
        overlaySeries.push({
          name: key,
          type: 'line' as const,
          data: indicatorData,
          smooth: true,
          lineStyle: { width: 1.5, color: lineColor },
          itemStyle: { color: lineColor },
          symbol: 'none',
          xAxisIndex: 0,
          yAxisIndex: 0,
        });
      });
    });

    // ---- 构建买卖信号标记 ----
    const buySignals: [string, number][] = [];
    const sellSignals: [string, number][] = [];

    signals.forEach((signal) => {
      if (signal.type === 'buy') {
        buySignals.push([signal.date.split(' ')[0], signal.price]);
      } else {
        sellSignals.push([signal.date.split(' ')[0], signal.price]);
      }
    });

    // ---- 构建独立窗口指标系列 ----
    const separateSeries: EChartsOption['series'] = [];

    if (separateIndicators.length > 0 && separateName) {
      // 从指标数据中提取所有子指标名
      const allKeys = new Set<string>();
      separateIndicators.forEach((point) => {
        Object.keys(point.values).forEach((k) => allKeys.add(k));
      });

      const colors: Record<string, string> = {
        DIF: '#f59e0b',
        DEA: '#3b82f6',
        MACD: '#8b5cf6',
        K: '#ef4444',
        D: '#3b82f6',
        J: '#f59e0b',
        RSI: '#f59e0b',
        WR: '#f59e0b',
        CCI: '#f59e0b',
        MID: '#f59e0b',
        UPPER: '#ef4444',
        LOWER: '#22c55e',
        '+DI': '#ef4444',
        '-DI': '#22c55e',
        ADX: '#f59e0b',
        ADXR: '#3b82f6',
      };

      allKeys.forEach((key) => {
        const seriesData = separateIndicators.map(
          (point) => point.values[key] ?? null
        );
        const lineColor = colors[key] || '#999';

        // MACD 使用柱状图
        if (key === 'MACD') {
          separateSeries.push({
            name: key,
            type: 'bar',
            data: seriesData,
            barWidth: 2,
            itemStyle: {
              color: (params: { dataIndex: number }) => {
                const val = seriesData[params.dataIndex];
                return val !== null && val !== undefined && val >= 0
                  ? COLOR_UP
                  : COLOR_DOWN;
              },
            },
            xAxisIndex: 2,
            yAxisIndex: 2,
          });
        } else {
          separateSeries.push({
            name: key,
            type: 'line',
            data: seriesData,
            smooth: true,
            lineStyle: { width: 1.5, color: lineColor },
            itemStyle: { color: lineColor },
            symbol: 'none',
            xAxisIndex: 2,
            yAxisIndex: 2,
          });
        }
      });
    }

    // 是否有独立窗口指标
    const hasSeparate = separateSeries.length > 0;

    // ---- ECharts 配置项 ----
    const chartOption: EChartsOption = {
      animation: false,
      backgroundColor: '#ffffff',

      // 提示框配置
      tooltip: {
        trigger: 'axis',
        axisPointer: {
          type: 'cross',
          crossStyle: {
            color: '#999',
          },
        },
        backgroundColor: 'rgba(255, 255, 255, 0.95)',
        borderColor: '#e2e8f0',
        textStyle: {
          color: '#1e293b',
          fontSize: 12,
        },
        formatter: (params: unknown) => {
          const items = Array.isArray(params) ? params : [params];
          if (items.length === 0) return '';
          const first = items[0] as { axisValue: string; data: number[] };
          const date = first.axisValue;
          // 通过 dataIndex 从原始数据取 OHLC，避免 ECharts 内部重排导致数据不准
          const candle = items.find((it) => (it as { seriesName: string }).seriesName === 'K线') as
            | { dataIndex: number }
            | undefined;
          if (candle) {
            const k = klineData[candle.dataIndex];
            if (!k) return '';
            const open = k.open;
            const close = k.close;
            const low = k.low;
            const high = k.high;
            const color = close >= open ? COLOR_UP : COLOR_DOWN;
            let html = `<div style="font-weight:600;margin-bottom:4px">${date}</div>`;
            html += `<div>开：<span style="color:${color}">${open?.toFixed(2) ?? '-'}</span></div>`;
            html += `<div>收：<span style="color:${color}">${close?.toFixed(2) ?? '-'}</span></div>`;
            html += `<div>低：<span style="color:${color}">${low?.toFixed(2) ?? '-'}</span></div>`;
            html += `<div>高：<span style="color:${color}">${high?.toFixed(2) ?? '-'}</span></div>`;
            // 其他系列（指标线）
            items.forEach((it) => {
              const item = it as { seriesName: string; data: number | null; color: string };
              if (item.seriesName !== 'K线' && item.data !== null && item.data !== undefined) {
                html += `<div><span style="display:inline-block;width:8px;height:8px;border-radius:50%;background:${item.color};margin-right:4px"></span>${item.seriesName}：<b>${typeof item.data === 'number' ? item.data.toFixed(4) : item.data}</b></div>`;
              }
            });
            return html;
          }
          // 非K线tooltip（成交量、指标等）
          let html = `<div style="font-weight:600;margin-bottom:4px">${date}</div>`;
          items.forEach((it) => {
            const item = it as { seriesName: string; data: number | null; color: string };
            if (item.data !== null && item.data !== undefined) {
              html += `<div><span style="display:inline-block;width:8px;height:8px;border-radius:50%;background:${item.color};margin-right:4px"></span>${item.seriesName}：<b>${typeof item.data === 'number' ? item.data.toFixed(4) : item.data}</b></div>`;
            }
          });
          return html;
        },
      },

      // 图例配置
      legend: {
        data: ['K线', ...overlayNames, ...separateSeries.map((s) => s.name as string)],
        top: 0,
        left: 'center',
        textStyle: {
          fontSize: 12,
          color: '#64748b',
        },
        itemWidth: 14,
        itemHeight: 8,
      },

      // 网格布局: 主图 + 成交量 + 独立窗口
      grid: hasSeparate
        ? [
            { left: 60, right: 20, top: 40, height: '40%' },   // 主K线图
            { left: 60, right: 20, top: '55%', height: '15%' }, // 成交量
            { left: 60, right: 20, top: '75%', height: '20%' }, // 独立指标
          ]
        : [
            { left: 60, right: 20, top: 40, height: '55%' },   // 主K线图
            { left: 60, right: 20, top: '75%', height: '15%' }, // 成交量
          ],

      // X轴（barCategoryGap 控制K线柱间距，减小到10%让柱子更紧凑）
      xAxis: hasSeparate
        ? [
            {
              type: 'category',
              data: dates,
              gridIndex: 0,
              barCategoryGap: '0%',
              axisLine: { lineStyle: { color: '#e2e8f0' } },
              axisLabel: { show: false },
              axisTick: { show: false },
            },
            {
              type: 'category',
              data: dates,
              gridIndex: 1,
              barCategoryGap: '0%',
              axisLine: { lineStyle: { color: '#e2e8f0' } },
              axisLabel: { show: false },
              axisTick: { show: false },
            },
            {
              type: 'category',
              data: dates,
              gridIndex: 2,
              barCategoryGap: '0%',
              axisLine: { lineStyle: { color: '#e2e8f0' } },
              axisLabel: {
                color: '#94a3b8',
                fontSize: 11,
                formatter: (value: string) => value.slice(5),
              },
              axisTick: { show: false },
            },
          ] as never
        : [
            {
              type: 'category',
              data: dates,
              gridIndex: 0,
              barCategoryGap: '0%',
              axisLine: { lineStyle: { color: '#e2e8f0' } },
              axisLabel: { show: false },
              axisTick: { show: false },
            },
            {
              type: 'category',
              data: dates,
              gridIndex: 1,
              barCategoryGap: '0%',
              axisLine: { lineStyle: { color: '#e2e8f0' } },
              axisLabel: {
                color: '#94a3b8',
                fontSize: 11,
                formatter: (value: string) => value.slice(5),
              },
              axisTick: { show: false },
            },
          ] as never,

      // Y轴
      yAxis: hasSeparate
        ? [
            {
              type: 'value',
              gridIndex: 0,
              splitLine: { lineStyle: { color: '#f1f5f9' } },
              axisLabel: { color: '#94a3b8', fontSize: 11 },
              scale: true,
            },
            {
              type: 'value',
              gridIndex: 1,
              splitLine: { show: false },
              axisLabel: {
                color: '#94a3b8',
                fontSize: 11,
                formatter: (val: number) => {
                  if (val >= 10000) return (val / 10000).toFixed(0) + '万';
                  if (val >= 1000) return (val / 1000).toFixed(0) + '千';
                  return val.toString();
                },
              },
            },
            {
              type: 'value',
              gridIndex: 2,
              splitLine: { lineStyle: { color: '#f1f5f9' } },
              axisLabel: { color: '#94a3b8', fontSize: 11 },
              scale: true,
            },
          ]
        : [
            {
              type: 'value',
              gridIndex: 0,
              splitLine: { lineStyle: { color: '#f1f5f9' } },
              axisLabel: { color: '#94a3b8', fontSize: 11 },
              scale: true,
            },
            {
              type: 'value',
              gridIndex: 1,
              splitLine: { show: false },
              axisLabel: {
                color: '#94a3b8',
                fontSize: 11,
                formatter: (val: number) => {
                  if (val >= 10000) return (val / 10000).toFixed(0) + '万';
                  return val.toString();
                },
              },
            },
          ],

      // 缩放和拖拽（默认显示近半年数据）
      dataZoom: [
        {
          type: 'inside',
          xAxisIndex: hasSeparate ? [0, 1, 2] : [0, 1],
          start: 40,
          end: 100,
        },
        {
          type: 'slider',
          xAxisIndex: hasSeparate ? [0, 1, 2] : [0, 1],
          start: 40,
          end: 100,
          bottom: 10,
          height: 20,
          borderColor: '#e2e8f0',
          fillerColor: 'rgba(59, 130, 246, 0.1)',
          handleStyle: {
            color: '#3b82f6',
          },
        },
      ],

      // 系列数据
      series: [
        // K线蜡烛图
        {
          name: 'K线',
          type: 'candlestick',
          data: ohlcData,
          xAxisIndex: 0,
          yAxisIndex: 0,
          barCategoryGap: '0%',
          barGap: '0%',
          itemStyle: {
            // A股: 红涨绿跌 (高对比度)
            color: COLOR_UP,
            color0: COLOR_DOWN,
            borderColor: COLOR_UP,
            borderColor0: COLOR_DOWN,
          },
        } as never,

        // 成交量柱状图
        {
          name: '成交量',
          type: 'bar',
          data: volumes,
          xAxisIndex: hasSeparate ? 1 : 1,
          yAxisIndex: hasSeparate ? 1 : 1,
          barMaxWidth: 24,
          itemStyle: {
            color: (params: { dataIndex: number }) =>
              volumeColors[params.dataIndex],
          },
        } as never,

        // 买入信号标记
        ...(buySignals.length > 0
          ? [{
              name: '买入信号',
              type: 'scatter' as const,
              data: buySignals.map((s) => [s[0], s[1]]),
              xAxisIndex: 0,
              yAxisIndex: 0,
              symbol: 'triangle' as const,
              symbolSize: 12,
              symbolRotate: 0,
              itemStyle: { color: COLOR_UP },
              label: { show: false },
              z: 10,
            }]
          : []),

        // 卖出信号标记
        ...(sellSignals.length > 0
          ? [{
              name: '卖出信号',
              type: 'scatter' as const,
              data: sellSignals.map((s) => [s[0], s[1]]),
              xAxisIndex: 0,
              yAxisIndex: 0,
              symbol: 'diamond' as const,
              symbolSize: 12,
              symbolRotate: 180,
              itemStyle: { color: COLOR_DOWN },
              label: { show: false },
              z: 10,
            }]
          : []),

        // 叠加指标线
        ...overlaySeries as never[],

        // 独立窗口指标
        ...separateSeries as never[],
      ] as EChartsOption['series'],
    };

    return chartOption;
  }, [klineData, overlayIndicators, overlayNames, separateIndicators, separateName, signals, isTimeline, separateOnly]);

  return (
    <ReactECharts
      option={option}
      style={{ width: '100%', height: `${height}px` }}
      opts={{ renderer: 'canvas' }}
      notMerge={true}
      showLoading={loading}
      loadingOption={{
        text: '数据加载中...',
        color: '#3b82f6',
        textColor: '#64748b',
        maskColor: 'rgba(255, 255, 255, 0.8)',
      }}
    />
  );
}
