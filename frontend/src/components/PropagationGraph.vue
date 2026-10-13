<template>
  <div>
    <el-row :gutter="12">
      <el-col :xs="24" :md="16">
        <div v-if="!nodes.length" class="yq-empty">暂无传播数据（该事件下暂无可分析的节点）</div>
        <div v-else ref="chartRef" class="yq-chart" style="height: 360px" />
      </el-col>
      <el-col :xs="24" :md="8">
        <div class="panel-block">
          <div class="block-title">关键传播者（KOL）</div>
          <el-scrollbar max-height="140px">
            <div v-if="!data.kols?.length" class="yq-muted">暂无识别到 KOL</div>
            <div v-for="kol in data.kols" :key="kol.id" class="kol-item">
              <span class="kol-name">{{ kol.name }}</span>
              <el-tag size="small" effect="plain" type="danger">影响力 {{ kol.influenceScore }}</el-tag>
            </div>
          </el-scrollbar>
        </div>
        <div class="panel-block">
          <div class="block-title">平台分布</div>
          <div v-for="item in data.platformDistribution || []" :key="item.name" class="dist-item">
            <span>{{ platformName(item.name) }}</span>
            <el-progress
              :percentage="percent(item.value)"
              :stroke-width="8"
              :show-text="false"
              style="flex: 1; margin: 0 8px"
            />
            <span class="yq-muted">{{ item.value }}</span>
          </div>
        </div>
        <div class="panel-block">
          <div class="block-title">扩散趋势</div>
          <el-tag :type="trendType as never" effect="dark">{{ data.trend || '未知' }}</el-tag>
          <span class="yq-muted" style="margin-left: 8px">基于事件内舆情时间分布推算</span>
        </div>
      </el-col>
    </el-row>
  </div>
</template>

<script setup lang="ts">
import type { EChartsCoreOption } from 'echarts/core'
import { computed, ref } from 'vue'

import { useEcharts } from '@/composables/useEcharts'
import { usePlatformOptions } from '@/composables/usePlatformOptions'
import { TREND_LABELS } from '@/utils/constants'
import { riskColor } from '@/utils/format'

interface PropNode {
  id: number
  type: string
  name: string
  platformCode: string | null
  influenceScore: number
  isKol: boolean
}
interface PropEdge {
  source: number
  target: number
  volume: number
}

const props = defineProps<{
  data: {
    nodes?: PropNode[]
    edges?: PropEdge[]
    kols?: PropNode[]
    platformDistribution?: { name: string; value: number }[]
    trend?: string
  }
}>()

const { load: loadPlatforms, platformName } = usePlatformOptions()
void loadPlatforms()

const nodes = computed(() => props.data.nodes || [])
const trendType = computed(() => TREND_LABELS[props.data.trend || ''] || 'info')
const maxPlatform = computed(() =>
  Math.max(1, ...(props.data.platformDistribution || []).map((item) => item.value)),
)

function percent(value: number) {
  return Math.round((value * 100) / maxPlatform.value)
}

const option = computed<EChartsCoreOption>(() => ({
  tooltip: {
    formatter: (params: any) =>
      params.dataType === 'edge'
        ? `传播量：${params.data.volume}`
        : `${params.data.name}<br/>影响力：${params.data.value}`,
  },
  legend: { data: ['平台', 'KOL', '普通账号'], top: 0 },
  series: [
    {
      type: 'graph',
      layout: 'force',
      roam: true,
      draggable: true,
      force: { repulsion: 260, edgeLength: [60, 160], gravity: 0.08 },
      label: { show: true, fontSize: 11, position: 'right' },
      lineStyle: { color: '#c8cdd6', curveness: 0.12, width: 1.4 },
      emphasis: { focus: 'adjacency', lineStyle: { width: 3 } },
      categories: [
        { name: '平台', itemStyle: { color: '#2b6cb0' } },
        { name: 'KOL', itemStyle: { color: '#C0302B' } },
        { name: '普通账号', itemStyle: { color: '#909399' } },
      ],
      data: nodes.value.map((node) => ({
        id: String(node.id),
        // 平台节点后端存的是编码，图上展示中文名
        name: node.type === 'platform' ? platformName(node.platformCode) : node.name,
        value: node.influenceScore,
        symbolSize: Math.max(16, Math.min(56, 16 + node.influenceScore * 0.4)),
        category: node.type === 'platform' ? 0 : node.isKol ? 1 : 2,
        itemStyle: { color: node.type === 'platform' ? riskColor(node.influenceScore) : undefined },
      })),
      links: (props.data.edges || []).map((edge) => ({
        source: String(edge.source),
        target: String(edge.target),
        volume: edge.volume,
      })),
    },
  ],
}))

const { chartRef } = useEcharts(
  computed(() => (nodes.value.length ? option.value : {})) as never,
  '360px',
)
</script>

<style scoped>
.panel-block {
  margin-bottom: 12px;
  padding: 10px;
  border: 1px solid var(--yq-border);
  border-radius: 6px;
}

.block-title {
  margin-bottom: 6px;
  font-weight: 600;
  font-size: 13px;
}

.kol-item,
.dist-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 3px 0;
  font-size: 12px;
}

.kol-name {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
</style>
