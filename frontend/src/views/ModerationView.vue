<template>
  <div class="yq-page">
    <div class="yq-page-header">
      <div>
        <h2 class="yq-page-title">内容审核</h2>
        <p class="yq-page-desc">
          覆盖标题 / 正文 / 评论三通道 · 识别插字符、繁体、近义与错字写法 ·
          复核阈值 {{ thresholds.review }} / 拦截阈值 {{ thresholds.block }}（v1.27）
        </p>
      </div>
      <div class="yq-toolbar">
        <el-button :icon="Refresh" @click="refreshAll">刷新</el-button>
      </div>
    </div>

    <div class="stat-row">
      <div class="stat-card">
        <div class="stat-label">放行</div>
        <div class="stat-value">{{ conclusions.pass }}</div>
        <div class="yq-muted">权重低于复核阈值</div>
      </div>
      <div class="stat-card">
        <div class="stat-label">挂起复核</div>
        <div class="stat-value warn">{{ conclusions.review }}</div>
        <div class="yq-muted">入库但不推送预警</div>
      </div>
      <div class="stat-card">
        <div class="stat-label">冻结拦截</div>
        <div class="stat-value danger">{{ conclusions.block }}</div>
        <div class="yq-muted">不计入统计、不对外通知</div>
      </div>
      <div class="stat-card">
        <div class="stat-label">待人工复核</div>
        <div class="stat-value">{{ pendingTotal }}</div>
        <div class="yq-muted">近 {{ stats.days || 7 }} 天</div>
      </div>
    </div>

    <el-tabs v-model="tab" class="yq-panel" @tab-change="onTabChange">
      <el-tab-pane label="待人工复核" name="pending">
        <div class="table-wrap">
          <el-table v-loading="pendingLoading" :data="pendingRows" size="small" border row-key="id">
            <el-table-column label="结论" width="96">
              <template #default="{ row }">
                <el-tag size="small" :type="row.conclusion === 'block' ? 'danger' : 'warning'">
                  {{ row.conclusion === 'block' ? '已冻结' : '待复核' }}
                </el-tag>
              </template>
            </el-table-column>
            <el-table-column prop="title" label="标题" min-width="220" show-overflow-tooltip />
            <el-table-column prop="content" label="内容摘要" min-width="260" show-overflow-tooltip />
            <el-table-column label="命中词" min-width="150">
              <template #default="{ row }">
                <el-tag v-for="word in row.matchedWords" :key="word" size="small" class="word-tag">{{ word }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column prop="riskScore" label="风险分" width="90" />
            <el-table-column label="发布时间" width="160">
              <template #default="{ row }">{{ row.publishedAt || '-' }}</template>
            </el-table-column>
            <el-table-column label="操作" width="176" align="center" fixed="right">
              <template #default="{ row }">
                <el-button size="small" type="primary" plain :icon="Select" @click="confirm(row)">确认</el-button>
                <el-button size="small" type="danger" plain :icon="CloseBold" @click="reject(row)">误报</el-button>
              </template>
            </el-table-column>
            <template #empty><div class="yq-empty">没有待复核内容</div></template>
          </el-table>
          <PagerBar
            v-model:page="pendingPage"
            v-model:page-size="pendingPageSize"
            :total="pendingTotal"
            @change="loadPending"
            @size-change="loadPending"
          />
        </div>
      </el-tab-pane>

      <el-tab-pane label="审核流水" name="logs">
        <div class="yq-toolbar filter-row">
          <el-select v-model="filters.conclusion" placeholder="结论" clearable style="width: 130px">
            <el-option label="放行" value="pass" />
            <el-option label="挂起复核" value="review" />
            <el-option label="冻结拦截" value="block" />
          </el-select>
          <el-input v-model="filters.keyword" placeholder="命中词" clearable style="width: 140px" @keyup.enter="reloadLogs" />
          <el-select v-model="filters.days" style="width: 120px">
            <el-option label="最近 1 天" :value="1" />
            <el-option label="最近 7 天" :value="7" />
            <el-option label="最近 30 天" :value="30" />
          </el-select>
          <el-button type="primary" :icon="Search" @click="reloadLogs">查询</el-button>
        </div>
        <div class="table-wrap">
          <el-table v-loading="logsLoading" :data="logRows" size="small" border row-key="id">
            <el-table-column label="时间" width="160">
              <template #default="{ row }">{{ row.createdAt }}</template>
            </el-table-column>
            <el-table-column label="结论" width="96">
              <template #default="{ row }">
                <el-tag size="small" :type="conclusionTag(row.conclusion)">{{ conclusionText(row.conclusion) }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column label="字段" width="110">
              <template #default="{ row }">{{ fieldText(row.hitFields) }}</template>
            </el-table-column>
            <el-table-column label="命中词" min-width="150">
              <template #default="{ row }">
                <el-tag v-for="word in row.matchedWords" :key="word" size="small" class="word-tag">{{ word }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column label="写法" width="120">
              <template #default="{ row }">{{ variantText(row.variantTypes) }}</template>
            </el-table-column>
            <el-table-column prop="matchedWeight" label="权重" width="80" />
            <el-table-column prop="riskScore" label="风险分" width="86" />
            <el-table-column prop="snippet" label="命中片段" min-width="260" show-overflow-tooltip />
            <el-table-column label="复核" width="96">
              <template #default="{ row }">{{ reviewText(row.reviewStatus) }}</template>
            </el-table-column>
            <el-table-column prop="ruleVersion" label="规则版本" width="120" />
            <template #empty><div class="yq-empty">暂无审核记录</div></template>
          </el-table>
          <PagerBar
            v-model:page="logPage"
            v-model:page-size="logPageSize"
            :total="logTotal"
            @change="loadLogs"
            @size-change="loadLogs"
          />
        </div>
      </el-tab-pane>

      <el-tab-pane label="规则命中统计" name="stats">
        <div class="stat-columns">
          <div class="stat-block">
            <div class="stat-block-title">命中词 Top 10</div>
            <div v-if="!stats.topWords?.length" class="yq-empty">暂无数据</div>
            <div v-for="item in stats.topWords" :key="item.word" class="rank-row">
              <span class="rank-word">{{ item.word }}</span>
              <el-progress :percentage="percent(item.count)" :stroke-width="10" :show-text="false" />
              <span class="rank-count">{{ item.count }}</span>
            </div>
          </div>
          <div class="stat-block">
            <div class="stat-block-title">命中写法分布（看规避手法）</div>
            <div v-if="!stats.variantTypes?.length" class="yq-empty">暂无数据</div>
            <div v-for="item in stats.variantTypes" :key="item.variant" class="rank-row">
              <span class="rank-word">{{ variantLabel(item.variant) }}</span>
              <el-progress :percentage="percent(item.count, 'variant')" :stroke-width="10" :show-text="false" />
              <span class="rank-count">{{ item.count }}</span>
            </div>
          </div>
        </div>
        <div class="yq-muted mt10">
          「归一化」= 靠插空格/星号/零宽字符/繁体还原后命中；「插字」= 允许中间插 1~2 个汉字；
          「近义 / 错字」来自变体别名库。某类占比异常时，说明该类规避手法正在流行，可优先补别名。
        </div>
      </el-tab-pane>
    </el-tabs>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { CloseBold, Refresh, Search, Select } from '@element-plus/icons-vue'

import { moderationApi } from '@/api'
import PagerBar from '@/components/PagerBar.vue'
import { usePagedList } from '@/composables/usePagedList'

const tab = ref<'pending' | 'logs' | 'stats'>('pending')
const stats = ref<Record<string, any>>({})
const thresholds = computed(() => ({
  review: stats.value.thresholds?.review ?? '-',
  block: stats.value.thresholds?.block ?? '-',
}))
const conclusions = computed(() => ({
  pass: stats.value.conclusions?.pass ?? 0,
  review: stats.value.conclusions?.review ?? 0,
  block: stats.value.conclusions?.block ?? 0,
}))

const filters = reactive<{ conclusion: string; keyword: string; days: number }>({
  conclusion: '',
  keyword: '',
  days: 7,
})

const {
  rows: logRows,
  total: logTotal,
  page: logPage,
  pageSize: logPageSize,
  loading: logsLoading,
  load: loadLogs,
  reload: reloadLogs,
} = usePagedList({
  fetcher: (params) => moderationApi.logs(params),
  params: () => {
    const query: Record<string, unknown> = { days: filters.days }
    if (filters.conclusion) query.conclusion = filters.conclusion
    if (filters.keyword) query.keyword = filters.keyword
    return query
  },
})

const {
  rows: pendingRows,
  total: pendingTotal,
  page: pendingPage,
  pageSize: pendingPageSize,
  loading: pendingLoading,
  load: loadPending,
} = usePagedList({ fetcher: (params) => moderationApi.pending(params), params: () => ({}) })

function conclusionText(value: string) {
  return { pass: '放行', review: '挂起复核', block: '冻结拦截' }[value] ?? value
}

function conclusionTag(value: string) {
  return ({ pass: 'success', review: 'warning', block: 'danger' } as Record<string, string>)[value] ?? 'info'
}

function fieldText(fields: string[] = []) {
  const map: Record<string, string> = { title: '标题', content: '正文', comments: '评论' }
  return fields.map((item) => map[item] ?? item).join(' / ') || '-'
}

function variantText(variants: string[] = []) {
  return variants.map((item) => variantLabel(item)).join(' / ') || '-'
}

function variantLabel(variant: string) {
  const map: Record<string, string> = {
    exact: '精确',
    normalized: '归一化',
    inserted: '插字',
    synonym: '近义',
    typo: '错字',
    variant: '变体',
  }
  return map[variant] ?? variant
}

function reviewText(status: string) {
  return (
    { pending: '待复核', confirmed: '已确认', rejected: '已否决', none: '-' } as Record<string, string>
  )[status] ?? status
}

function percent(count: number, scope: 'word' | 'variant' = 'word') {
  const list = scope === 'word' ? stats.value.topWords ?? [] : stats.value.variantTypes ?? []
  const max = Math.max(1, ...list.map((item: Record<string, number>) => item.count))
  return Math.round((count / max) * 100)
}

async function loadStats() {
  stats.value = await moderationApi.stats({ days: filters.days })
}

function refreshAll() {
  loadStats()
  if (tab.value === 'pending') loadPending()
  else reloadLogs()
}

function onTabChange(name: string | number) {
  if (name === 'logs') reloadLogs()
  if (name === 'stats') loadStats()
}

async function confirm(row: Record<string, any>) {
  await ElMessageBox.confirm(
    `确认「${row.title || row.content?.slice(0, 20)}」确实构成负面舆情？确认后将解除冻结并补发预警。`,
    '确认放行',
    { type: 'warning' },
  )
  await moderationApi.review(row.id, { action: 'confirm' })
  ElMessage.success('已确认放行')
  await Promise.all([loadPending(), loadStats()])
}

async function reject(row: Record<string, any>) {
  const { value } = await ElMessageBox.prompt('请填写误报原因（用于规则迭代）', '判为误报', {
    inputPlaceholder: '例如：负面词命中但语境是正面表扬',
    inputValidator: (text: string) => (text && text.trim().length >= 2 ? true : '请至少填写 2 个字'),
  })
  await moderationApi.review(row.id, { action: 'reject', reason: value })
  ElMessage.success('已标记误报')
  await Promise.all([loadPending(), loadStats()])
}

onMounted(async () => {
  await Promise.all([loadStats(), loadPending()])
})
</script>

<style scoped>
.stat-row {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
  gap: 12px;
  margin-bottom: 12px;
}

.stat-card {
  padding: 14px 16px;
  background: var(--yq-bg-card, #fff);
  border: 1px solid var(--yq-border);
  border-radius: 6px;
}

.stat-label {
  font-size: 13px;
  color: var(--yq-text-muted, #909399);
}

.stat-value {
  margin: 6px 0 2px;
  font-size: 24px;
  font-weight: 600;
}

.stat-value.warn {
  color: #e6a23c;
}

.stat-value.danger {
  color: #c0302b;
}

.filter-row {
  padding: 0 0 12px;
}

.table-wrap {
  overflow-x: auto;
}

.word-tag {
  margin: 0 4px 2px 0;
}

.stat-columns {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(320px, 1fr));
  gap: 16px;
}

.stat-block {
  padding: 12px 16px;
  border: 1px solid var(--yq-border);
  border-radius: 6px;
}

.stat-block-title {
  margin-bottom: 10px;
  font-weight: 600;
}

.rank-row {
  display: grid;
  grid-template-columns: 110px 1fr 44px;
  gap: 8px;
  align-items: center;
  margin-bottom: 8px;
}

.rank-word {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.rank-count {
  text-align: right;
  color: var(--yq-text-muted, #909399);
}
</style>
