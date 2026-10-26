<template>
  <span class="risk-tags">
    <el-tag v-if="riskScore !== null && riskScore !== undefined" size="small" effect="dark" :color="riskColor(riskScore)" class="score-tag">
      {{ riskScore }}
    </el-tag>
    <el-tag v-if="isNonNegative || negativeLevel" size="small" effect="plain" :style="{ color: levelColor, borderColor: levelColor }">
      {{ levelLabel }}
    </el-tag>
    <el-tag v-if="emotionLevel" size="small" effect="plain" :style="{ color: emotionColor, borderColor: emotionColor }">
      {{ emotionLevel }}
    </el-tag>
    <!-- 传播趋势的「未知」只代表互动量不足、算不出走势，不代表情绪/负面判定失败 -->
    <el-tooltip v-if="spreadTrend" :content="trendHint" placement="top">
      <el-tag size="small" :type="trendType as never" effect="light">{{ spreadTrend }}</el-tag>
    </el-tooltip>
    <el-tag v-if="showDispatchTag" size="small" :type="statusType as never" effect="plain">
      {{ statusLabel }}
    </el-tag>
    <el-tag v-if="isFalsePositive" size="small" type="info" effect="light">误报</el-tag>
    <el-tag v-if="isArchived" size="small" type="success" effect="light">已归档</el-tag>
  </span>
</template>

<script setup lang="ts">
import { computed } from 'vue'

import { DISPATCH_STATUS, EMOTION_COLORS, LEVEL_COLORS, TREND_LABELS } from '@/utils/constants'
import { riskColor } from '@/utils/format'

const props = withDefaults(
  defineProps<{
    riskScore?: number | null
    negativeLevel?: string | null
    isNegative?: boolean | null
    emotionLevel?: string | null
    spreadTrend?: string | null
    dispatchStatus?: string | null
    isFalsePositive?: boolean
    isArchived?: boolean
  }>(),
  {
    riskScore: null,
    negativeLevel: null,
    isNegative: true,
    emotionLevel: null,
    spreadTrend: null,
    dispatchStatus: null,
    isFalsePositive: false,
    isArchived: false,
  },
)

// 语义复核判定非负面时，展示「非负面」而不是 0–49 分档的「轻微抱怨」
const isNonNegative = computed(() => props.isNegative === false)
const levelLabel = computed(() => (isNonNegative.value ? '非负面' : props.negativeLevel))
const levelColor = computed(() =>
  isNonNegative.value ? LEVEL_COLORS['非负面'] : LEVEL_COLORS[props.negativeLevel || ''] || '#909399',
)
const emotionColor = computed(() => EMOTION_COLORS[props.emotionLevel || ''] || '#909399')
const trendType = computed(() => TREND_LABELS[props.spreadTrend || ''] || 'info')
// 「未知」容易被误读成「系统判定失败」，这里把口径写清楚：它只表示传播热度算不出来
const trendHint = computed(() =>
  props.spreadTrend === '未知'
    ? '传播趋势：赞/评/转等互动量不足，暂无法判断走势（与情绪、负面判定无关）'
    : `传播趋势：${props.spreadTrend}`,
)
const statusType = computed(() => DISPATCH_STATUS[props.dispatchStatus || '']?.type || 'info')
const statusLabel = computed(() => DISPATCH_STATUS[props.dispatchStatus || '']?.label || props.dispatchStatus)
// 已归档的舆情 dispatchStatus 也是 archived，与下面的归档标签指同一事实，
// 同时渲染会出现两个一模一样的「已归档」，故此处让位给归档标签
const showDispatchTag = computed(
  () => Boolean(props.dispatchStatus) && !(props.isArchived && props.dispatchStatus === 'archived'),
)
</script>

<style scoped>
.risk-tags {
  display: inline-flex;
  flex-wrap: wrap;
  gap: 4px;
  align-items: center;
}

.score-tag {
  color: #fff;
  border: none;
  font-weight: 600;
}
</style>
