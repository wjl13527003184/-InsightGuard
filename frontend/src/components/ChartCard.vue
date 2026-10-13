<template>
  <div class="yq-panel chart-card">
    <div class="yq-panel-title">
      <span>
        {{ title }}
        <el-tooltip v-if="hint" :content="hint" placement="top">
          <el-icon class="hint-icon"><QuestionFilled /></el-icon>
        </el-tooltip>
      </span>
      <slot name="extra" />
    </div>
    <div class="yq-panel-body">
      <div v-if="loading" class="chart-skeleton">
        <el-skeleton :rows="4" animated />
      </div>
      <div v-else-if="empty" class="yq-empty">{{ emptyText }}</div>
      <div v-else ref="chartRef" class="yq-chart" :style="{ height }" />
    </div>
  </div>
</template>

<script setup lang="ts">
import type { EChartsCoreOption } from 'echarts/core'
import { computed, ref, toRef } from 'vue'

import { useEcharts } from '@/composables/useEcharts'

const props = withDefaults(
  defineProps<{
    title: string
    option: EChartsCoreOption | null
    loading?: boolean
    emptyText?: string
    height?: string
    hint?: string
  }>(),
  {
    loading: false,
    emptyText: '暂无数据（数据首次采集后自动展示）',
    height: '300px',
    hint: '',
  },
)

const optionRef = computed<EChartsCoreOption>(() => props.option || {})
const { chartRef } = useEcharts(toRef(optionRef, 'value') as never, props.height)
const empty = computed(() => !props.option)

defineExpose({ chartRef })
</script>

<style scoped>
.chart-card {
  display: flex;
  flex-direction: column;
}

.hint-icon {
  margin-left: 4px;
  color: var(--yq-text-weak);
  cursor: help;
  vertical-align: -2px;
}

.chart-skeleton {
  padding: 8px 0;
}
</style>
