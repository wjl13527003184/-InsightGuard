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
    const el = chartRef.value
    if (!el) return
    // 容器可能因 v-if 切换被销毁后重建（如 ChartCard 的 loading / empty 分支），
    // 此时旧实例绑定的是已下线的 DOM，必须按当前 DOM 重新初始化，否则图表不可见。
    if (!instance || instance.getDom() !== el) {
      instance?.dispose()
      instance = echarts.init(el, undefined, { renderer: 'canvas' })
    }
    instance.setOption(option.value || {}, true)
  }

  function resize() {
    instance?.resize()
  }

  function observe(el?: HTMLDivElement) {
    observer?.disconnect()
    observer = null
    if (el && typeof ResizeObserver !== 'undefined') {
      observer = new ResizeObserver(() => resize())
      observer.observe(el)
    }
  }

  // 图表容器多为条件渲染：必须等 DOM 真正挂载后再 init，
  // 否则 chartRef 为空会静默跳过渲染，且不会再次触发。
  watch(
    chartRef,
    (el) => {
      if (el) {
        render()
        observe(el)
      } else {
        observe()
        instance?.dispose()
        instance = null
      }
    },
    { flush: 'post' },
  )

  // flush: 'post' 保证回调在 DOM 更新之后执行，容器新建当次即可拿到真实尺寸。
  watch(option, () => render(), { deep: true, flush: 'post' })

  onMounted(() => {
    render()
    observe(chartRef.value)
    window.addEventListener('resize', resize)
  })

  onBeforeUnmount(() => {
    observer?.disconnect()
    window.removeEventListener('resize', resize)
    instance?.dispose()
    instance = null
  })

  return { chartRef, height, resize, render, getInstance: () => instance }
}

export { echarts }
