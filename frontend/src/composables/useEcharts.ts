import * as echarts from 'echarts/core'
import { BarChart, GaugeChart, GraphChart, LineChart, PieChart, RadarChart } from 'echarts/charts'
import {
  DataZoomComponent,
  GridComponent,
  LegendComponent,
  MarkLineComponent,
  TitleComponent,
  TooltipComponent,
} from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'
import type { EChartsCoreOption } from 'echarts/core'
import { onBeforeUnmount, onMounted, ref, watch, type Ref } from 'vue'

echarts.use([
  BarChart,
  LineChart,
  PieChart,
  GaugeChart,
  GraphChart,
  RadarChart,
  GridComponent,
  TooltipComponent,
  LegendComponent,
  TitleComponent,
  DataZoomComponent,
  MarkLineComponent,
  CanvasRenderer,
])

/**
 * ECharts 按需引入 + 生命周期管理 + 容器尺寸自适应（R-19 性能优化）。
 */
export function useEcharts(option: Ref<EChartsCoreOption>, height = '300px') {
  const chartRef = ref<HTMLDivElement>()
  let instance: echarts.ECharts | null = null
  let observer: ResizeObserver | null = null

  function render() {
    if (!chartRef.value) return
    if (!instance) {
      instance = echarts.init(chartRef.value, undefined, { renderer: 'canvas' })
    }
    instance.setOption(option.value || {}, true)
  }

  function resize() {
    instance?.resize()
  }

  onMounted(() => {
    render()
    if (chartRef.value && typeof ResizeObserver !== 'undefined') {
      observer = new ResizeObserver(() => resize())
      observer.observe(chartRef.value)
    }
    window.addEventListener('resize', resize)
  })

  watch(option, () => render(), { deep: true })

  onBeforeUnmount(() => {
    observer?.disconnect()
    window.removeEventListener('resize', resize)
    instance?.dispose()
    instance = null
  })

  return { chartRef, height, resize, render, getInstance: () => instance }
}

export { echarts }
