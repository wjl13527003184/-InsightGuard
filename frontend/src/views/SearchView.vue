<template>
  <div class="yq-page">
    <div class="yq-page-header">
      <div>
        <h2 class="yq-page-title">检索中心</h2>
        <p class="yq-page-desc">
          关键词检索与语义相似检索双模式 · 当前命中 {{ result.total ?? 0 }} 条 · 索引覆盖 {{ indexCoverage }}%
        </p>
      </div>
      <div class="yq-toolbar">
        <el-radio-group v-model="form.mode" size="small" @change="reload">
          <el-radio-button value="keyword">关键词</el-radio-button>
          <el-radio-button value="semantic">语义</el-radio-button>
        </el-radio-group>
      </div>
    </div>

    <div class="yq-panel">
      <div class="yq-panel-body yq-toolbar">
        <el-autocomplete
          v-model="form.q"
          :fetch-suggestions="fetchSuggest"
          placeholder="输入关键信息，回车检索"
          clearable
          style="width: 320px"
          @keyup.enter="reload"
        >
          <template #prefix><el-icon><Search /></el-icon></template>
        </el-autocomplete>
        <el-select v-model="form.platform" clearable placeholder="全部平台" style="width: 140px" @change="reload">
          <el-option v-for="item in platforms" :key="item.code" :label="item.name" :value="item.code" />
        </el-select>
        <el-select v-model="form.days" style="width: 130px" @change="reload">
          <el-option :value="7" label="近 7 天" />
          <el-option :value="30" label="近 30 天" />
          <el-option :value="90" label="近 90 天" />
        </el-select>
        <el-button type="primary" :icon="Search" :loading="loading" @click="reload">检索</el-button>
      </div>
    </div>

    <div class="yq-grid search-grid mt14">
      <div class="yq-panel">
        <div class="yq-panel-title">
          <span>
            检索结果
            <el-tag v-if="form.mode === 'keyword' && result.indexHit" size="small" type="success" effect="plain" class="ml8">
              倒排索引命中
            </el-tag>
            <el-tag v-else-if="form.mode === 'keyword' && hasSearched" size="small" type="info" effect="plain" class="ml8">
              LIKE 回退
            </el-tag>
          </span>
          <span v-if="form.mode === 'semantic' && result.model" class="yq-muted">模型：{{ result.model }}</span>
        </div>
        <div class="yq-panel-body" v-loading="loading">
          <el-alert
            v-if="form.mode === 'semantic' && result.degraded"
            type="warning"
            :closable="false"
            show-icon
            class="mb10"
            title="当前为哈希向量兜底（未安装 sentence-transformers）"
            :description="String(result.note || '')"
          />

          <div v-if="form.mode === 'keyword' && result.terms?.length" class="terms-row">
            <span class="yq-muted">分词结果：</span>
            <el-tag v-for="term in result.terms" :key="term" size="small" type="danger" effect="plain">{{ term }}</el-tag>
          </div>

          <div v-if="!results.length" class="yq-empty">
            {{ hasSearched ? '没有匹配的舆情，请调整关键词或切换检索模式' : '请输入关键词后回车检索（支持标题 / 正文 / 作者）' }}
          </div>

          <div v-for="item in results" :key="item.id" class="result-item" @click="openPost(item.id)">
            <div class="result-title" v-html="renderTitle(item)" />
            <div class="result-snippet" v-html="renderSnippet(item)" />
            <div class="result-meta">
              <span class="yq-muted">
                {{ platformName(item.platformCode) }} · {{ item.author || '匿名' }} · {{ formatDateTime(item.publishTime) }}
              </span>
              <RiskTags
                :risk-score="item.riskScore"
                :negative-level="item.negativeLevel"
                :emotion-level="item.emotionLevel"
                :spread-trend="item.spreadTrend"
                :dispatch-status="item.dispatchStatus"
              />
              <span v-if="form.mode === 'semantic' && item.similarity !== undefined" class="sim-wrap">
                <el-progress :percentage="similarityPercent(item.similarity)" :stroke-width="8" :show-text="false" style="width: 90px" />
                <el-tag size="small" effect="plain" type="info">相似度 {{ similarityPercent(item.similarity) }}%</el-tag>
              </span>
            </div>
          </div>
        </div>

        <PagerBar
          v-if="form.mode === 'keyword' && totalPages > 1"
          v-model:page="form.page"
          v-model:page-size="form.pageSize"
          :total="result.total"
          :layout="PAGE_LAYOUT_WITH_JUMPER"
          @change="doSearch"
          @size-change="doSearch"
        />
      </div>

      <div class="yq-panel">
        <div class="yq-panel-title">
          <span>索引状态</span>
          <el-button size="small" :loading="rebuilding" @click="rebuildIndex">重建索引</el-button>
        </div>
        <div class="yq-panel-body" v-loading="indexLoading">
          <div class="stat-row"><span>倒排词条</span><b>{{ formatNumber(indexStats.termRows) }}</b></div>
          <div class="stat-row"><span>去重词条</span><b>{{ formatNumber(indexStats.distinctTerms) }}</b></div>
          <div class="stat-row"><span>已索引舆情</span><b>{{ formatNumber(indexStats.indexedPosts) }}</b></div>
          <div class="stat-row"><span>舆情总量</span><b>{{ formatNumber(indexStats.totalPosts) }}</b></div>
          <div class="stat-row"><span>覆盖率</span><b>{{ indexCoverage }}%</b></div>
          <el-progress class="mt10" :percentage="indexCoverage" :stroke-width="10" />
          <div class="yq-muted mt10">倒排表由 jieba 分词写入，不依赖 MySQL ngram 解析器配置</div>
        </div>
      </div>
    </div>

    <PostDetailDrawer v-model="detailVisible" :post-id="currentPostId" @changed="doSearch" />
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { Search } from '@element-plus/icons-vue'

import { postApi, searchApi } from '@/api'
import PagerBar from '@/components/PagerBar.vue'
import PostDetailDrawer from '@/components/PostDetailDrawer.vue'
import RiskTags from '@/components/RiskTags.vue'
import { usePlatformOptions } from '@/composables/usePlatformOptions'
import { PAGE_LAYOUT_WITH_JUMPER } from '@/utils/constants'
import { formatDateTime, formatNumber, highlight, toDateRange, truncate } from '@/utils/format'

const { seed: seedPlatforms, platformName } = usePlatformOptions()

const form = reactive({
  q: '',
  mode: 'keyword' as 'keyword' | 'semantic',
  platform: '',
  days: 30,
  page: 1,
  pageSize: 20,
})

const loading = ref(false)
const rebuilding = ref(false)
const indexLoading = ref(false)
const hasSearched = ref(false)

const result = ref<Record<string, any>>({})
const indexStats = ref<Record<string, any>>({})
const platforms = ref<Record<string, any>[]>([])
const detailVisible = ref(false)
const currentPostId = ref<number | null>(null)

const results = computed<Record<string, any>[]>(() => (result.value?.items ?? []) as Record<string, any>[])
const totalPages = computed(() => Math.ceil(Number(result.value?.total ?? 0) / form.pageSize))
const indexCoverage = computed(() => {
  const raw = Number(indexStats.value?.coverage ?? 0)
  if (!Number.isFinite(raw)) return 0
  return Math.max(0, Math.min(100, Math.round(raw)))
})

function similarityPercent(value: number): number {
  const num = Number(value ?? 0)
  if (!Number.isFinite(num)) return 0
  return Math.max(0, Math.min(100, Math.round(num <= 1 ? num * 100 : num)))
}

function renderTitle(item: Record<string, any>): string {
  const text = truncate(item.title || item.content || '', 80)
  return form.mode === 'keyword' ? highlight(text, (result.value?.terms ?? []) as string[]) : text
}

function renderSnippet(item: Record<string, any>): string {
  const text = truncate(item.negativeSummary || item.content || '', 150)
  return form.mode === 'keyword' ? highlight(text, (result.value?.terms ?? []) as string[]) : text
}

async function fetchSuggest(queryString: string, cb: (arg: Record<string, any>[]) => void) {
  if (!queryString) {
    cb([])
    return
  }
  try {
    const list = await searchApi.suggest({ prefix: queryString })
    cb((list ?? []).map((item) => ({ value: item })))
  } catch {
    cb([])
  }
}

async function doSearch() {
  if (!form.q?.trim()) {
    ElMessage.warning('请输入检索内容')
    return
  }
  loading.value = true
  hasSearched.value = true
  try {
    const [startTime, endTime] = toDateRange(form.days)
    const params: Record<string, unknown> = {
      q: form.q.trim(),
      mode: form.mode,
      startTime,
      endTime,
      page: form.page,
      pageSize: form.pageSize,
    }
    if (form.platform) params.platform = form.platform
    result.value = await searchApi.search(params)
  } finally {
    loading.value = false
  }
}

function reload() {
  form.page = 1
  if (!form.q?.trim()) return
  doSearch()
}

async function loadIndexStats() {
  indexLoading.value = true
  try {
    indexStats.value = await searchApi.indexStats()
  } finally {
    indexLoading.value = false
  }
}

async function loadPlatforms() {
  try {
    const data = await postApi.filterOptions()
    platforms.value = ((data as Record<string, any>).platforms ?? []) as Record<string, any>[]
    seedPlatforms(platforms.value)
  } catch {
    platforms.value = []
  }
}

async function rebuildIndex() {
  rebuilding.value = true
  try {
    const result = await searchApi.rebuildIndex({ limit: 2000 })
    ElMessage.success(`索引重建完成，新增索引 ${result.indexedPosts ?? 0} 条`)
    await loadIndexStats()
  } finally {
    rebuilding.value = false
  }
}

function openPost(id: number) {
  if (!id) return
  currentPostId.value = Number(id)
  detailVisible.value = true
}

onMounted(async () => {
  await Promise.all([loadIndexStats(), loadPlatforms()])
})
</script>

<style scoped>
.mt14 {
  margin-top: 14px;
}

.mt10 {
  margin-top: 10px;
}

.ml8 {
  margin-left: 8px;
}

.mb10 {
  margin-bottom: 10px;
}

.search-grid {
  grid-template-columns: 2fr 1fr;
}

@media (max-width: 1200px) {
  .search-grid {
    grid-template-columns: minmax(0, 1fr);
  }
}

.terms-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  margin-bottom: 10px;
}

.result-item {
  padding: 10px 4px;
  border-bottom: 1px dashed var(--yq-border);
  cursor: pointer;
}

.result-item:hover {
  background: var(--yq-bg);
}

.result-title {
  font-weight: 600;
  font-size: 14px;
  line-height: 1.5;
}

.result-snippet {
  margin-top: 4px;
  color: var(--yq-text-sub);
  font-size: 12px;
  line-height: 1.6;
}

.result-meta {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
  margin-top: 6px;
}

.sim-wrap {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.stat-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 6px 0;
  border-bottom: 1px dashed var(--yq-border);
  font-size: 13px;
}

.stat-row:last-of-type {
  border-bottom: none;
}

@media (max-width: 768px) {
  .result-meta {
    flex-direction: column;
    align-items: flex-start;
  }
}
</style>
