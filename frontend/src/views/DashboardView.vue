<template>
  <div class="yq-page">
    <div class="yq-page-header">
      <div>
        <h2 class="yq-page-title">数据看板</h2>
        <p class="yq-page-desc">
          实时性口径：数据入库后 {{ realtimeMinutes }} 分钟内可见 · 每 {{ refreshSeconds }} 秒自动刷新 ·
          最近更新 {{ data?.updatedAt || '-' }}
        </p>
      </div>
      <div class="yq-toolbar">
        <el-radio-group v-model="filters.days" size="small" @change="loadAll">
          <el-radio-button :value="1">今日</el-radio-button>
          <el-radio-button :value="7">近 7 天</el-radio-button>
          <el-radio-button :value="30">近 30 天</el-radio-button>
        </el-radio-group>
        <el-select v-model="filters.platform" size="small" clearable placeholder="全部平台" style="width: 130px" @change="loadAll">
          <el-option v-for="item in platforms" :key="item.code" :label="item.name" :value="item.code" />
        </el-select>
        <el-select v-model="filters.subjectId" size="small" clearable placeholder="全部主体词" style="width: 150px" @change="loadAll">
          <el-option v-for="item in subjects" :key="item.id" :label="item.word" :value="item.id" />
        </el-select>
        <el-switch v-model="autoRefresh" size="small" active-text="自动刷新" />
        <el-button size="small" :icon="Refresh" @click="loadAll">刷新</el-button>
      </div>
    </div>

    <!-- 概览卡片 -->
    <div class="yq-grid yq-grid-4">
      <StatCard
        label="今日新增负面舆情"
        :value="cards.newCount ?? 0"
        icon="Warning"
        color="#F56C6C"
        :delta="cards.newCountDelta ?? 0"
      />
      <StatCard label="待处理" :value="cards.pendingCount ?? 0" icon="Clock" color="#E6A23C" :delta="cards.pendingCountDelta ?? 0" />
      <StatCard label="已处理 / 已归档" :value="`${cards.handledCount ?? 0} / ${cards.archivedCount ?? 0}`" icon="CircleCheck" color="#67C23A" />
      <StatCard label="误报标记" :value="cards.falsePositiveCount ?? 0" icon="RemoveFilled" color="#909399" hint="误报不计入统计" />
    </div>

    <!-- 趋势 + 情绪指数 -->
    <div class="yq-grid yq-grid-2 mt14">
      <ChartCard
        title="负面舆情趋势"
        :option="trendOption"
        :loading="loading.trend"
        hint="按负面等级分层展示每日新增量，用于判断爆发期或平稳期"
      />
      <ChartCard
        title="负面情绪指数"
        :option="gaugeOption"
        :loading="loading.overview"
        hint="负面占比与平均风险分综合反映当前情绪浓度"
        empty-text="暂无情绪数据"
      />
    </div>

    <!-- 热度榜 + 分布 -->
    <div class="yq-grid yq-grid-3 mt14">
      <div class="yq-panel">
        <div class="yq-panel-title">
          <span>实时热度榜 Top 5</span>
          <el-tag size="small" type="danger" effect="plain">正在发酵</el-tag>
        </div>
        <div class="yq-panel-body">
          <div v-if="!hotRanking.length" class="yq-empty">暂无快速发酵事件</div>
          <div v-for="(item, index) in hotRanking" :key="item.eventId" class="hot-item" @click="goEvent(item)">
            <span class="hot-index" :class="`hot-${Math.min(index + 1, 3)}`">{{ index + 1 }}</span>
            <div class="hot-body">
              <div class="hot-title">{{ truncate(item.title, 34) }}</div>
              <div class="yq-muted">
                {{ item.postCount }} 条 · 峰值风险 {{ item.peakRiskScore }} · 热度 {{ formatNumber(item.heat) }}
              </div>
            </div>
          </div>
        </div>
      </div>

      <ChartCard title="负面等级分布" :option="levelOption" :loading="loading.overview" empty-text="暂无等级数据" />
      <ChartCard title="来源平台分布" :option="platformOption" :loading="loading.overview" empty-text="暂无平台数据" />
    </div>

    <!-- 最近舆情 + AI 问答 -->
    <div class="yq-grid mt14 recent-grid">
      <div class="yq-panel">
        <div class="yq-panel-title">
          <span>最近负面舆情</span>
          <el-button size="small" link type="primary" @click="router.push('/monitor')">查看全部</el-button>
        </div>
        <div class="yq-panel-body">
          <el-table
            :data="recentPosts"
            v-loading="loading.overview"
            size="small"
            @row-click="(row: any) => openPost(row.id)"
            class="clickable-table"
          >
            <el-table-column prop="title" label="标题" min-width="180" show-overflow-tooltip />
            <el-table-column prop="platformCode" label="来源" width="90" />
            <el-table-column prop="publishTime" label="发布时间" width="140" />
            <el-table-column label="判定" width="230">
              <template #default="{ row }">
                <RiskTags
                  :risk-score="row.riskScore"
                  :negative-level="row.negativeLevel"
                  :emotion-level="row.emotionLevel"
                  :spread-trend="row.spreadTrend"
                />
              </template>
            </el-table-column>
          </el-table>
          <div v-if="!recentPosts.length && !loading.overview" class="yq-empty">
            暂无数据，请先在「监控列表 → 模拟造数 / 批量导入」接入数据
          </div>
        </div>
      </div>

      <div class="yq-panel">
        <div class="yq-panel-title">
          <span>快捷 AI 问答</span>
          <el-tag size="small" type="info" effect="plain">基于实时统计作答</el-tag>
        </div>
        <div class="yq-panel-body">
          <AiAskPanel @open-post="openPost" />
        </div>
      </div>
    </div>

    <PostDetailDrawer v-model="detailVisible" :post-id="currentPostId" @changed="loadAll" />
  </div>
</template>

<script setup lang="ts">
import type { EChartsCoreOption } from 'echarts/core'
import { computed, onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { Refresh } from '@element-plus/icons-vue'

import { dashboardApi, keywordApi } from '@/api'
import AiAskPanel from '@/components/AiAskPanel.vue'
import ChartCard from '@/components/ChartCard.vue'
import PostDetailDrawer from '@/components/PostDetailDrawer.vue'
import RiskTags from '@/components/RiskTags.vue'
import StatCard from '@/components/StatCard.vue'
import { ALERT_LEVEL, LEVEL_COLORS } from '@/utils/constants'
import { formatNumber, riskColor, truncate } from '@/utils/format'

const router = useRouter()

const filters = reactive<{ days: number; platform: string; subjectId: number | null }>({
  days: 7,
  platform: '',
  subjectId: null,
})

const data = ref<Record<string, any> | null>(null)
const trend = ref<Record<string, any> | null>(null)
const platforms = ref<Record<string, any>[]>([])
const subjects = ref<Record<string, any>[]>([])
const autoRefresh = ref(true)
const refreshSeconds = ref(30)
const realtimeMinutes = ref(5)
const loading = reactive({ overview: false, trend: false })
const detailVisible = ref(false)
const currentPostId = ref<number | null>(null)

let timer: number | undefined

const cards = computed(() => data.value?.cards ?? {})
const hotRanking = computed(() => (data.value?.hotRanking ?? []) as Record<string, any>[])
const recentPosts = computed(() => (data.value?.recentPosts ?? []) as Record<string, any>[])

const trendOption = computed<EChartsCoreOption | null>(() => {
  if (!trend.value?.dates?.length) return null
  return {
    tooltip: { trigger: 'axis' },
    legend: { data: (trend.value.series as { name: string }[]).map((item) => item.name), bottom: 0 },
    grid: { left: 40, right: 20, top: 20, bottom: 46 },
    xAxis: { type: 'category', data: trend.value.dates, axisLabel: { formatter: (value: string) => value.slice(5) } },
    yAxis: { type: 'value', minInterval: 1 },
    series: [
      ...(trend.value.series as { name: string; data: number[] }[]).map((item) => ({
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
        data: trend.value.totals as number[],
      },
    ],
  }
})

const gaugeOption = computed<EChartsCoreOption | null>(() => {
  const index = data.value?.emotionIndex
  if (!index) return null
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
        data: [{ value: index.negativeRatio ?? 0, name: '负面占比' }],
      },
    ],
  }
})

const levelOption = computed<EChartsCoreOption | null>(() => {
  const rows = data.value?.levelDistribution as { name: string; value: number }[] | undefined
  if (!rows?.length) return null
  return {
    tooltip: { trigger: 'item', formatter: '{b}: {c} 条 ({d}%)' },
    legend: { bottom: 0 },
    series: [
      {
        type: 'pie',
        radius: ['42%', '68%'],
        center: ['50%', '44%'],
        itemStyle: { borderColor: 'transparent', borderWidth: 2 },
        label: { formatter: '{b}\n{d}%', fontSize: 11 },
        data: rows.map((item) => ({
          name: item.name,
          value: item.value,
          itemStyle: { color: LEVEL_COLORS[item.name] || '#909399' },
        })),
      },
    ],
  }
})

const platformOption = computed<EChartsCoreOption | null>(() => {
  const rows = data.value?.platformDistribution as { name: string; value: number }[] | undefined
  if (!rows?.length) return null
  const sorted = [...rows].sort((a, b) => a.value - b.value)
  return {
    tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' } },
    grid: { left: 70, right: 24, top: 12, bottom: 24 },
    xAxis: { type: 'value', minInterval: 1 },
    yAxis: { type: 'category', data: sorted.map((item) => item.name) },
    series: [
      {
        type: 'bar',
        barWidth: 12,
        itemStyle: { borderRadius: [0, 6, 6, 0], color: '#2b6cb0' },
        data: sorted.map((item) => item.value),
        label: { show: true, position: 'right', fontSize: 11 },
      },
    ],
  }
})

async function loadAll() {
  loading.overview = true
  loading.trend = true
  try {
    const params: Record<string, unknown> = { days: filters.days }
    if (filters.platform) params.platform = filters.platform
    if (filters.subjectId) params.subjectId = filters.subjectId

    const [overview, trendData] = await Promise.all([
      dashboardApi.overview(params),
      dashboardApi.trend(params),
    ])
    data.value = overview
    trend.value = trendData
  } finally {
    loading.overview = false
    loading.trend = false
  }
}

async function loadMeta() {
  try {
    const [platformList, meta, subjectData] = await Promise.all([
      dashboardApi.platforms(),
      dashboardApi.meta(),
      keywordApi.listSubjects({ pageSize: 100 }),
    ])
    platforms.value = platformList as unknown as Record<string, any>[]
    subjects.value = subjectData.items as Record<string, any>[]
    refreshSeconds.value = Number(meta.refreshSeconds ?? 30)
    realtimeMinutes.value = Number(meta.realtimeMinutes ?? 5)
  } catch {
    /* 元信息失败不阻塞看板 */
  }
}

function openPost(id: number) {
  currentPostId.value = id
  detailVisible.value = true
}

function goEvent(item: Record<string, any>) {
  router.push({ path: '/monitor', query: { eventId: String(item.eventId ?? '') } })
}

function startTimer() {
  stopTimer()
  timer = window.setInterval(() => {
    if (autoRefresh.value && !document.hidden) loadAll()
  }, refreshSeconds.value * 1000)
}

function stopTimer() {
  if (timer) window.clearInterval(timer)
  timer = undefined
}

onMounted(async () => {
  await loadMeta()
  await loadAll()
  startTimer()
})

onBeforeUnmount(stopTimer)

void ALERT_LEVEL
void riskColor
</script>

<style scoped>
.mt14 {
  margin-top: 14px;
}

.recent-grid {
  grid-template-columns: 2fr 1fr;
}

@media (max-width: 1200px) {
  .recent-grid {
    grid-template-columns: minmax(0, 1fr);
  }
}

.hot-item {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 8px 4px;
  border-bottom: 1px dashed var(--yq-border);
  cursor: pointer;
}

.hot-item:last-child {
  border-bottom: none;
}

.hot-item:hover {
  background: var(--yq-bg);
}

.hot-index {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 22px;
  height: 22px;
  border-radius: 6px;
  font-size: 12px;
  font-weight: 700;
  background: #eceff4;
  color: var(--yq-text-sub);
  flex-shrink: 0;
}

.hot-1 {
  background: #f56c6c;
  color: #fff;
}

.hot-2 {
  background: #e6a23c;
  color: #fff;
}

.hot-3 {
  background: #409eff;
  color: #fff;
}

.hot-body {
  min-width: 0;
}

.hot-title {
  font-size: 13px;
  font-weight: 600;
}

.clickable-table :deep(.el-table__row) {
  cursor: pointer;
}
</style>
