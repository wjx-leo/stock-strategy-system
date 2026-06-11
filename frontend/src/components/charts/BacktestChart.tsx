/**
 * 回测收益曲线组件
 *
 * 使用 ECharts 展示回测结果:
 * - 策略收益率曲线
 * - 基准收益率曲线
 * - 回撤曲线
 */

'use client';

import { useMemo } from 'react';
import ReactECharts from 'echarts-for-react';
import type { EChartsOption } from 'echarts';
import type { EquityCurvePoint } from '@/types';

/** 组件属性 */
interface BacktestChartProps {
  /** 收益曲线数据 */
  equityCurve: EquityCurvePoint[];
  /** 初始资金 (用于计算收益率) */
  initialCapital: number;
  /** 图表高度 */
  height?: number;
}

/**
 * 回测收益曲线图组件
 *
 * 展示策略 vs 基准的收益对比及回撤曲线
 */
export default function BacktestChart({
  equityCurve,
  initialCapital,
  height = 500,
}: BacktestChartProps) {
  /** 构建 ECharts 配置项 */
  const option = useMemo<EChartsOption>(() => {
    if (!equityCurve || equityCurve.length === 0) {
      return {};
    }

    // 提取数据
    const dates = equityCurve.map((p) => p.date);
    const strategyReturns = equityCurve.map(
      (p) => ((p.equity - initialCapital) / initialCapital) * 100
    );
    const benchmarkReturns = equityCurve.map(
      (p) => (((p.benchmark ?? initialCapital) - initialCapital) / initialCapital) * 100
    );
    const drawdowns = equityCurve.map((p) => p.drawdown ?? 0);

    return {
      animation: false,
      backgroundColor: '#ffffff',

      // 提示框配置
      tooltip: {
        trigger: 'axis',
        backgroundColor: 'rgba(255, 255, 255, 0.95)',
        borderColor: '#e2e8f0',
        textStyle: {
          color: '#1e293b',
          fontSize: 12,
        },
        formatter: (params: unknown) => {
          if (!Array.isArray(params) || params.length === 0) return '';
          const first = params[0] as { dataIndex: number; seriesName: string; value: number; marker: string };
          const date = dates[first.dataIndex] || '';
          let html = `<div style="font-weight:600;margin-bottom:4px">${date}</div>`;
          (params as { seriesName: string; value: number; marker: string }[]).forEach((item) => {
            html += `<div style="display:flex;align-items:center;gap:6px">${item.marker}<span>${item.seriesName}: ${(item.value as number).toFixed(2)}%</span></div>`;
          });
          return html;
        },
      },

      // 图例配置
      legend: {
        data: ['策略收益率', '基准收益率', '回撤'],
        top: 0,
        left: 'center',
        textStyle: {
          fontSize: 12,
          color: '#64748b',
        },
      },

      // 网格布局
      grid: [
        { left: 60, right: 20, top: 40, height: '55%' },   // 收益曲线
        { left: 60, right: 20, top: '70%', height: '22%' }, // 回撤曲线
      ],

      // X轴
      xAxis: [
        {
          type: 'category',
          data: dates,
          gridIndex: 0,
          axisLine: { lineStyle: { color: '#e2e8f0' } },
          axisLabel: { show: false },
          axisTick: { show: false },
        },
        {
          type: 'category',
          data: dates,
          gridIndex: 1,
          axisLine: { lineStyle: { color: '#e2e8f0' } },
          axisLabel: {
            color: '#94a3b8',
            fontSize: 11,
            formatter: (value: string) => value.slice(5),
          },
          axisTick: { show: false },
        },
      ],

      // Y轴
      yAxis: [
        {
          type: 'value',
          gridIndex: 0,
          splitLine: { lineStyle: { color: '#f1f5f9' } },
          axisLabel: {
            color: '#94a3b8',
            fontSize: 11,
            formatter: '{value}%',
          },
          scale: true,
        },
        {
          type: 'value',
          gridIndex: 1,
          splitLine: { lineStyle: { color: '#f1f5f9' } },
          axisLabel: {
            color: '#94a3b8',
            fontSize: 11,
            formatter: '{value}%',
          },
          inverse: true, // 回撤曲线反转Y轴
        },
      ],

      // 缩放和拖拽
      dataZoom: [
        {
          type: 'inside',
          xAxisIndex: [0, 1],
          start: 0,
          end: 100,
        },
        {
          type: 'slider',
          xAxisIndex: [0, 1],
          bottom: 10,
          height: 20,
          borderColor: '#e2e8f0',
          fillerColor: 'rgba(59, 130, 246, 0.1)',
          handleStyle: { color: '#3b82f6' },
        },
      ],

      // 系列数据
      series: [
        // 策略收益率曲线
        {
          name: '策略收益率',
          type: 'line',
          data: strategyReturns,
          xAxisIndex: 0,
          yAxisIndex: 0,
          smooth: true,
          symbol: 'none',
          lineStyle: {
            width: 2,
            color: '#3b82f6',
          },
          areaStyle: {
            color: {
              type: 'linear',
              x: 0, y: 0, x2: 0, y2: 1,
              colorStops: [
                { offset: 0, color: 'rgba(59, 130, 246, 0.2)' },
                { offset: 1, color: 'rgba(59, 130, 246, 0.02)' },
              ],
            },
          },
        },

        // 基准收益率曲线
        {
          name: '基准收益率',
          type: 'line',
          data: benchmarkReturns,
          xAxisIndex: 0,
          yAxisIndex: 0,
          smooth: true,
          symbol: 'none',
          lineStyle: {
            width: 1.5,
            color: '#94a3b8',
            type: 'dashed',
          },
        },

        // 回撤曲线
        {
          name: '回撤',
          type: 'line',
          data: drawdowns,
          xAxisIndex: 1,
          yAxisIndex: 1,
          smooth: true,
          symbol: 'none',
          lineStyle: {
            width: 1.5,
            color: '#ef4444',
          },
          areaStyle: {
            color: {
              type: 'linear',
              x: 0, y: 0, x2: 0, y2: 1,
              colorStops: [
                { offset: 0, color: 'rgba(239, 68, 68, 0.15)' },
                { offset: 1, color: 'rgba(239, 68, 68, 0.02)' },
              ],
            },
          },
        },
      ],
    };
  }, [equityCurve, initialCapital]);

  return (
    <ReactECharts
      option={option}
      style={{ width: '100%', height: `${height}px` }}
      opts={{ renderer: 'canvas' }}
    />
  );
}
