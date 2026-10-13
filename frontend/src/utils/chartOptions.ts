import type { EChartsCoreOption } from 'echarts/core'

import { LEVEL_COLORS } from '@/utils/constants'

/** 分布类图表的数据点（与后端 `distribution()` 返回结构一致）。 */
export interface Pair {
  name: string
  value: number
}

/** 折线序列（与后端 `trend()` 的 `series` 结构一致）。 */
export interface TrendSeries {
  name: string
  data: number[]
}

/**
 * 图表 option 构造器（FR-023 / FR-024）。
 *
 * 原先 `DashboardView.vue` 与 `AnalysisView.vue` 各写一份饼图与横向柱状图 option
 * （配色、圆角、图例位置、grid 内边距需双份同步），本模块作为唯一实现。
 * 统一后横向柱状图的 grid 取两处中较宽的一档（left 80 / right 30），
 * 避免分类名较长时被裁切。
 */

const HBAR_GRID = { left: 80, right: 30, top: 12, bottom: 24 }
const PIE_RADIUS: [string, string] = ['42%', '68%']
const PIE_CENTER: [string, string] = ['50%', '44%']

/**
 * 把后端分布数据规整成 `Pair[]`。
 *
 * 兼容三种形态：数组（`{name|platformCode|label, value|count}`）、
 * 纯对象字典（`{ 等级: 数量 }`）、空值。原先 `AnalysisView` 内有一份私有实现，
 * 看板也需要同样处理，故上收为公用工具。
 */
export function toPairs(raw: unknown): Pair[] {
  if (!raw) return []
  if (Array.isArray(raw)) {
    return (raw as Record<string, any>[]).map((item) => ({
      name: String(item?.name ?? item?.platformCode ?? item?.label ?? ''),
      value: Number(item?.value ?? item?.count ?? 0),
    }))
  }
  if (typeof raw === 'object') {
    return Object.entries(raw as Record<string, unknown>).map(([key, value]) => ({
      name: key,
      value: Number(value ?? 0),
    }))
  }
  return []
}

/** 饼图：传入分布数据与配色字典（按 `name` 取色，未命中回落灰色）。 */
export function pieOption(rows: Pair[], colors: Record<string, string>): EChartsCoreOption | null {
  if (!rows.length) return null
  return {
    tooltip: { trigger: 'item', formatter: '{b}: {c} 条 ({d}%)' },
    legend: { bottom: 0 },
    series: [
      {
        type: 'pie',
        radius: PIE_RADIUS,
        center: PIE_CENTER,
        itemStyle: { borderColor: 'transparent', borderWidth: 2 },
        label: { formatter: '{b}\n{d}%', fontSize: 11 },
        data: rows.map((item) => ({
          name: item.name,
          value: item.value,
          itemStyle: { color: colors[item.name] || '#909399' },
        })),
      },
    ],
  }
}

/** 横向柱状图：按数值升序排列，使最大值显示在顶部。 */
export function hbarOption(rows: Pair[], color: string): EChartsCoreOption | null {
  if (!rows.length) return null
  const sorted = [...rows].sort((a, b) => a.value - b.value)
  return {
    tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' } },
    grid: HBAR_GRID,
    xAxis: { type: 'value', minInterval: 1 },
    yAxis: { type: 'category', data: sorted.map((item) => item.name) },
    series: [
      {
        type: 'bar',
        barWidth: 12,
        itemStyle: { borderRadius: [0, 6, 6, 0], color },
        data: sorted.map((item) => item.value),
        label: { show: true, position: 'right', fontSize: 11 },
      },
    ],
  }
}

/** 负面等级分层趋势：各等级堆叠面积 + 合计虚线（看板专用）。 */
export function trendStackOption(
  dates: string[],
  series: TrendSeries[],
  totals: number[],
): EChartsCoreOption | null {
  if (!dates.length) return null
  return {
    tooltip: { trigger: 'axis' },
    legend: { data: series.map((item) => item.name), bottom: 0 },
    grid: { left: 40, right: 20, top: 20, bottom: 46 },
    xAxis: { type: 'category', data: dates, axisLabel: { formatter: (value: string) => value.slice(5) } },
    yAxis: { type: 'value', minInterval: 1 },
    series: [
      ...series.map((item) => ({
        name: item.name,
        type: 'line',
        smooth: true,
        symbolSize: 5,
        stack: 'total',
        areaStyle: { opacity: 0.16 },
        itemStyle: { color: LEVEL_COLORS[item.name] || '#2b6cb0' },
        data: item.data,
      })),
      {
        name: '合计',
        type: 'line',
        smooth: true,
        symbolSize: 0,
        lineStyle: { type: 'dashed', width: 1.5, color: '#606266' },
        itemStyle: { color: '#606266' },
        data: totals,
      },
    ],
  }
}

/** 负面占比仪表盘（看板专用）。 */
export function gaugeOption(negativeRatio: number): EChartsCoreOption {
  return {
    series: [
      {
        type: 'gauge',
        startAngle: 200,
        endAngle: -20,
        min: 0,
        max: 100,
        progress: { show: true, width: 16 },
        axisLine: { lineStyle: { width: 16 } },
        pointer: { width: 5 },
        axisTick: { show: false },
        splitLine: { length: 12 },
        axisLabel: { distance: 18, fontSize: 10 },
        detail: {
          valueAnimation: true,
          fontSize: 22,
          offsetCenter: [0, '62%'],
          formatter: (value: number) => `${value}%`,
        },
        data: [{ value: negativeRatio, name: '负面占比' }],
      },
    ],
  }
}
