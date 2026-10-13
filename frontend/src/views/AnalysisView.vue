<template>
  <div class="yq-page">
    <div class="yq-page-header">
      <div>
        <h2 class="yq-page-title">分析详情</h2>
        <p class="yq-page-desc">情感倾向 · 热点聚类 · 传播与向量化 · 统计口径：近 {{ filters.days }} 天</p>
      </div>
      <div class="yq-toolbar">
        <el-radio-group v-model="filters.days" size="small" @change="loadAll">
          <el-radio-button :value="7">近 7 天</el-radio-button>
          <el-radio-button :value="30">近 30 天</el-radio-button>
        </el-radio-group>
        <el-select v-model="filters.subjectId" size="small" clearable placeholder="全部主体词" style="width: 150px" @change="loadAll">
          <el-option v-for="item in subjects" :key="item.id" :label="item.word" :value="item.id" />
        </el-select>
        <el-button size="small" :icon="Refresh" @click="loadAll">刷新</el-button>
      </div>
    </div>

    <div class="yq-panel">
      <div class="yq-panel-body yq-toolbar" v-loading="loading.status">
        <el-tag :type="llmEnabled ? 'success' : 'info'" effect="plain">
          LLM：{{ llmEnabled ? '已启用' : '未启用' }}
        </el-tag>
        <el-tag v-if="status.llm?.circuit" :type="status.llm.circuit === 'closed' ? 'success' : 'warning'" effect="plain">
          熔断：{{ status.llm.circuit }}
        </el-tag>
        <el-tag type="info" effect="plain">模型模式：{{ status.modelMode === 'precision' ? '精度优先' : '速度优先' }}</el-tag>
        <el-tag type="warning" effect="plain">灵敏度：{{ senseLevelLabel }}</el-tag>
        <span class="yq-muted">{{ status.llm?.message || '' }}</span>
      </div>
    </div>

    <div class="yq-grid yq-grid-4 mt14">
      <StatCard label="平均风险分" :value="avgRisk" icon="Odometer" color="#F56C6C" />
      <StatCard label="情感样本数" :value="emotionTotal" icon="Warning" color="#E6A23C" />
      <StatCard label="话题簇数量" :value="clusters.length" icon="Histogram" color="#2b6cb0" />
      <StatCard label="向量覆盖率" :value="`${coveragePercent}%`" icon="Connection" color="#67C23A" />
    </div>

    <div class="yq-grid yq-grid-2 mt14">
      <ChartCard title="负面等级分布" :option="levelOption" :loading="loading.overview" empty-text="暂无等级数据" />
      <ChartCard title="情绪分布" :option="emotionOption" :loading="loading.overview" empty-text="暂无情绪数据" hint="愤怒 / 不满 / 失望 / 中性占比" />
      <ChartCard title="来源平台风险概览" :option="platformOption" :loading="loading.overview" empty-text="暂无平台数据" />
      <ChartCard title="传播趋势分布" :option="trendOption" :loading="loading.overview" empty-text="暂无趋势数据" hint="即将爆发 / 正在扩散 / 趋于平缓" />
    </div>

    <div class="yq-panel mt14">
      <div class="yq-panel-title">
        <span>热点话题聚类</span>
        <div class="yq-toolbar">
          <el-input-number v-model="clusterForm.minSample" :min="2" :max="200" size="small" style="width: 120px" />
          <el-button type="primary" size="small" :loading="clusterRunning" :disabled="clusterPolling" @click="runCluster">
            {{ clusterPolling ? '计算中…' : '执行聚类' }}
          </el-button>
          <el-button size="small" :icon="Refresh" :loading="clusterLoading" @click="loadClusters">刷新</el-button>
        </div>
      </div>
      <div class="yq-panel-body">
        <el-table
          v-loading="clusterLoading"
          :data="clusters"
          size="small"
          border
          row-key="id"
          class="clickable-table"
          style="width: 100%"
          @row-click="openCluster"
        >
          <el-table-column prop="name" label="话题簇" min-width="180" show-overflow-tooltip />
          <el-table-column label="关键词" min-width="220">
            <template #default="{ row }">
              <span v-if="!rowKeywords(row).length" class="yq-muted">-</span>
              <el-tag v-for="kw in rowKeywords(row)" :key="kw" size="small" effect="plain" type="info" class="kw-tag">
                {{ kw }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column label="热度" width="100">
            <template #default="{ row }">{{ formatNumber(row.heat) }}</template>
          </el-table-column>
          <el-table-column prop="sampleCount" label="样本数" width="90" />
          <el-table-column label="趋势" width="110">
            <template #default="{ row }">
              <el-tag v-if="row.trend" size="small" :type="trendType(row.trend)" effect="light">
                {{ trendLabel(row.trend) }}
              </el-tag>
              <span v-else class="yq-muted">-</span>
            </template>
          </el-table-column>
          <template #empty>
            <div class="yq-empty">暂无话题簇，点击「执行聚类」生成</div>
          </template>
        </el-table>
      </div>
    </div>

    <div class="yq-panel mt14">
      <div class="yq-panel-title">
        <span>向量化与传播分析</span>
        <div class="yq-toolbar">
          <el-button size="small" :loading="embeddingRunning" @click="runEmbedding">补齐向量</el-button>
          <el-button size="small" :loading="reanalyzing" @click="batchReanalyze">批量重算分析</el-button>
          <el-button size="small" :icon="Refresh" @click="loadEmbeddingStatus">刷新</el-button>
        </div>
      </div>
      <div class="yq-panel-body" v-loading="loading.embedding">
        <el-descriptions :column="descColumns" border size="small">
          <el-descriptions-item label="向量模型">{{ embedding.model || '-' }}</el-descriptions-item>
          <el-descriptions-item label="待补齐">{{ embedding.pendingCount ?? 0 }}</el-descriptions-item>
          <el-descriptions-item label="已缓存向量">{{ embedding.cachedVectors ?? 0 }}</el-descriptions-item>
          <el-descriptions-item label="覆盖率">{{ coveragePercent }}%</el-descriptions-item>
        </el-descriptions>
        <el-progress class="mt10" :percentage="coveragePercent" :stroke-width="10" />
        <div v-if="embedding.note" class="yq-muted mt10">{{ embedding.note }}</div>
      </div>
    </div>

    <el-drawer v-model="clusterDrawer" :size="drawerSize" :title="clusterDetailData?.name || '话题簇详情'" destroy-on-close>
      <div v-if="clusterDetailLoading" class="yq-panel-body"><el-skeleton :rows="6" animated /></div>
      <template v-else>
        <div class="yq-panel">
          <div class="yq-panel-title">概览</div>
          <div class="yq-panel-body">
            <el-descriptions :column="descColumns" border size="small">
              <el-descriptions-item label="热度">{{ formatNumber(clusterDetailData?.heat) }}</el-descriptions-item>
              <el-descriptions-item label="样本数">{{ clusterDetailData?.sampleCount ?? 0 }}</el-descriptions-item>
              <el-descriptions-item label="时间窗">
                {{ formatDateTime(clusterDetailData?.windowStart) }} ~ {{ formatDateTime(clusterDetailData?.windowEnd) }}
              </el-descriptions-item>
              <el-descriptions-item label="摘要">{{ clusterDetailData?.summary || '-' }}</el-descriptions-item>
            </el-descriptions>
            <div v-if="clusterDetailKeywords.length" class="kw-wrap mt10">
              <el-tag v-for="kw in clusterDetailKeywords" :key="kw" size="small" effect="plain" type="info">{{ kw }}</el-tag>
            </div>
          </div>
        </div>
        <div class="yq-panel">
          <div class="yq-panel-title">代表样本</div>
          <div class="yq-panel-body">
            <div v-if="!clusterSamples.length" class="yq-empty">暂无样本</div>
            <div v-for="sample in clusterSamples" :key="sample.id" class="sample-item" @click="openPost(sample.id)">
              <div class="sample-title">{{ truncate(sample.title || sample.content, 46) }}</div>
              <div class="yq-muted">{{ truncate(sample.negativeSummary || sample.content, 72) }}</div>
              <RiskTags
                :risk-score="sample.riskScore"
                :negative-level="sample.negativeLevel"
                :emotion-level="sample.emotionLevel"
                :spread-trend="sample.spreadTrend"
                :dispatch-status="sample.dispatchStatus"
              />
            </div>
          </div>
        </div>
      </template>
    </el-drawer>

    <PostDetailDrawer v-model="detailVisible" :post-id="currentPostId" @changed="loadAll" />
  </div>
</template>

<script setup lang="ts">
import type { EChartsCoreOption } from 'echarts/core'
import { computed, onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { Refresh } from '@element-plus/icons-vue'

import { analysisApi, keywordApi } from '@/api'
import ChartCard from '@/components/ChartCard.vue'
import PostDetailDrawer from '@/components/PostDetailDrawer.vue'
import RiskTags from '@/components/RiskTags.vue'
import StatCard from '@/components/StatCard.vue'
import { EMOTION_COLORS, LEVEL_COLORS, SENSE_LEVELS } from '@/utils/constants'
import { formatDateTime, formatNumber, truncate } from '@/utils/format'

interface Pair {
  name: string
  value: number
}

const filters = reactive<{ days: number; subjectId: number | null }>({ days: 7, subjectId: null })
const loading = reactive({ status: false, overview: false, embedding: false })

const status = ref<Record<string, any>>({})
const overview = ref<Record<string, any>>({})
const emotionSummary = ref<Record<string, any>>({})
const embedding = ref<Record<string, any>>({})
const subjects = ref<Record<string, any>[]>([])

const clusters = ref<Record<string, any>[]>([])
const clusterLoading = ref(false)
const clusterForm = reactive({ minSample: 10 })
const clusterRunning = ref(false)
const clusterPolling = ref(false)

const clusterDrawer = ref(false)
const clusterDetailData = ref<Record<string, any> | null>(null)
const clusterDetailLoading = ref(false)

const embeddingRunning = ref(false)
const reanalyzing = ref(false)
const detailVisible = ref(false)
const currentPostId = ref<number | null>(null)

const timers: number[] = []

const drawerSize = computed(() => (window.innerWidth < 768 ? '100%' : '62%'))
const descColumns = computed(() => (window.innerWidth < 768 ? 1 : 2))
const llmEnabled = computed(() => Boolean(status.value?.llm?.enabled) && status.value?.llm?.circuit === 'closed')
const senseLevelLabel = computed(() => {
  const level = Number(status.value?.senseLevel)
  return SENSE_LEVELS.find((item) => item.value === level)?.label.split('（')[0] ?? '-'
})

function toPairs(raw: unknown): Pair[] {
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

function parseKeywords(raw: unknown): string[] {
  if (!raw) return []
  if (Array.isArray(raw)) return raw.map((item) => String(item)).filter(Boolean)
  return String(raw)
    .split(/[,，\s]+/)
    .filter(Boolean)
}

const emotionDistribution = computed<Pair[]>(() => {
  const byEmotion = (emotionSummary.value as Record<string, any>)?.byEmotion
  if (byEmotion?.distribution) return toPairs(byEmotion.distribution)
  return toPairs(overview.value?.emotionDistribution)
})

const emotionRows = computed<Pair[]>(() => toPairs(overview.value?.emotionDistribution))
const avgRisk = computed(() =>
  Number(
    (emotionSummary.value as Record<string, any>)?.averageRiskScore ??
      (emotionSummary.value as Record<string, any>)?.byLevel?.averageRiskScore ??
      0,
  ),
)
const emotionTotal = computed(() =>
  Number((emotionSummary.value as Record<string, any>)?.total ?? emotionRows.value.reduce((sum, item) => sum + item.value, 0)),
)
const coveragePercent = computed(() => {
  const raw = Number(embedding.value?.coverage ?? 0)
  if (!Number.isFinite(raw)) return 0
  return Math.max(0, Math.min(100, Math.round(raw)))
})

function barOption(rows: Pair[], color: string): EChartsCoreOption | null {
  if (!rows.length) return null
  const sorted = [...rows].sort((a, b) => a.value - b.value)
  return {
    tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' } },
    grid: { left: 80, right: 30, top: 12, bottom: 24 },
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

function pieOption(rows: Pair[], colors: Record<string, string>): EChartsCoreOption | null {
  if (!rows.length) return null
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
          itemStyle: { color: colors[item.name] || '#909399' },
        })),
      },
    ],
  }
}

const levelOption = computed(() => pieOption(toPairs(overview.value?.levelDistribution), LEVEL_COLORS))
const emotionOption = computed(() => pieOption(emotionDistribution.value, EMOTION_COLORS))
const platformOption = computed(() =>
  barOption(toPairs(overview.value?.platformOverview).map((item) => ({ name: item.name, value: item.value })), '#2b6cb0'),
)
const trendOption = computed(() => barOption(toPairs(overview.value?.trendDistribution), '#E6A23C'))

const clusterDetailKeywords = computed(() => parseKeywords(clusterDetailData.value?.keywords))
const clusterSamples = computed<Record<string, any>[]>(() => (clusterDetailData.value?.samples ?? []) as Record<string, any>[])

function rowKeywords(row: Record<string, any>): string[] {
  return parseKeywords(row?.keywords)
}

function trendLabel(trend: string) {
  return { up: '上升', flat: '平稳', down: '回落' }[trend] ?? trend
}

function trendType(trend: string) {
  return { up: 'danger', flat: 'info', down: 'success' }[trend] ?? 'info'
}

async function loadStatus() {
  loading.status = true
  try {
    status.value = await analysisApi.status()
  } finally {
    loading.status = false
  }
}

async function loadOverview() {
  loading.overview = true
  try {
    const params: Record<string, unknown> = { days: filters.days }
    overview.value = await analysisApi.overview(params)
    emotionSummary.value = await analysisApi.emotionSummary({ days: filters.days, groupBy: 'negativeLevel' })
  } finally {
    loading.overview = false
  }
}

async function loadSubjects() {
  try {
    const data = await keywordApi.listSubjects({ pageSize: 100 })
    subjects.value = (data.items ?? []) as Record<string, any>[]
  } catch {
    subjects.value = []
  }
}

async function loadClusters() {
  clusterLoading.value = true
  try {
    const data = await analysisApi.listClusters({ days: filters.days, pageSize: 20, subjectId: filters.subjectId ?? undefined })
    clusters.value = (data.items ?? []) as Record<string, any>[]
  } finally {
    clusterLoading.value = false
  }
}

async function loadEmbeddingStatus() {
  loading.embedding = true
  try {
    embedding.value = await analysisApi.embeddingStatus()
  } finally {
    loading.embedding = false
  }
}

async function loadAll() {
  await Promise.all([loadOverview(), loadClusters(), loadEmbeddingStatus()])
}

function pollTask(id: number, handlers: { onSuccess?: (task: Record<string, any>) => void; onFail?: (task: Record<string, any>) => void; onTimeout?: () => void; onSettled?: () => void }) {
  let count = 0
  const timer = window.setInterval(async () => {
    count += 1
    if (count > 40) {
      finish()
      handlers.onTimeout?.()
      return
    }
    try {
      const task = await analysisApi.getTask(id)
      if (task?.status === 'success') {
        finish()
        handlers.onSuccess?.(task)
      } else if (task?.status === 'failed') {
        finish()
        handlers.onFail?.(task)
      }
    } catch {
      finish()
    }
  }, 1500)

  function finish() {
    window.clearInterval(timer)
    const index = timers.indexOf(timer)
    if (index >= 0) timers.splice(index, 1)
    handlers.onSettled?.()
  }

  timers.push(timer)
}

async function runCluster() {
  clusterRunning.value = true
  try {
    const task = await analysisApi.runCluster({ minSample: clusterForm.minSample })
    const taskId = Number(task?.id ?? 0)
    if (!taskId) {
      ElMessage.success('聚类任务已提交')
      await loadClusters()
      return
    }
    ElMessage.info('聚类任务已提交，正在计算…')
    clusterPolling.value = true
    pollTask(taskId, {
      onSuccess: async () => {
        ElMessage.success('聚类完成')
        await loadClusters()
      },
      onFail: (row) => ElMessage.warning(String(row?.errorMsg || '聚类失败')),
      onTimeout: () => ElMessage.warning('聚类任务超时，请在任务列表查看结果'),
      onSettled: () => {
        clusterPolling.value = false
      },
    })
  } finally {
    clusterRunning.value = false
  }
}

async function openCluster(row: Record<string, any>) {
  clusterDrawer.value = true
  clusterDetailData.value = null
  clusterDetailLoading.value = true
  try {
    clusterDetailData.value = await analysisApi.clusterDetail(row.id, { sampleLimit: 20 })
  } finally {
    clusterDetailLoading.value = false
  }
}

async function runEmbedding() {
  embeddingRunning.value = true
  try {
    const task = await analysisApi.runEmbedding({ limit: 2000 })
    const taskId = Number(task?.id ?? 0)
    if (!taskId) {
      await loadEmbeddingStatus()
      return
    }
    ElMessage.info('向量补齐任务已提交')
    pollTask(taskId, {
      onSuccess: async () => {
        ElMessage.success('向量补齐完成')
        await loadEmbeddingStatus()
      },
      onFail: (row) => ElMessage.warning(String(row?.errorMsg || '向量补齐失败')),
      onTimeout: () => ElMessage.warning('向量补齐超时，请稍后刷新状态'),
    })
  } finally {
    embeddingRunning.value = false
  }
}

async function batchReanalyze() {
  reanalyzing.value = true
  try {
    const result = await analysisApi.batchReanalyze({ limit: 200 })
    ElMessage.success(`重算完成：扫描 ${result.scanned ?? 0} 条，重算 ${result.analyzed ?? 0} 条`)
    await loadAll()
  } finally {
    reanalyzing.value = false
  }
}

function openPost(id: number) {
  if (!id) return
  currentPostId.value = Number(id)
  detailVisible.value = true
}

onMounted(async () => {
  await Promise.all([loadStatus(), loadSubjects()])
  await loadAll()
})

onBeforeUnmount(() => {
  timers.forEach((timer) => window.clearInterval(timer))
  timers.length = 0
})
</script>

<style scoped>
.mt14 {
  margin-top: 14px;
}

.mt10 {
  margin-top: 10px;
}

.clickable-table :deep(.el-table__row) {
  cursor: pointer;
}

.kw-tag {
  margin: 0 4px 4px 0;
}

.kw-wrap {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.sample-item {
  padding: 10px 12px;
  border: 1px solid var(--yq-border);
  border-radius: 6px;
  cursor: pointer;
}

.sample-item + .sample-item {
  margin-top: 10px;
}

.sample-item:hover {
  background: var(--yq-bg);
}

.sample-title {
  margin-bottom: 4px;
  font-weight: 600;
  font-size: 13px;
}
</style>
