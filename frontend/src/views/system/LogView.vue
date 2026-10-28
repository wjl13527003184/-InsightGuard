<template>
  <div class="yq-page">
    <div class="yq-page-header">
      <div>
        <h2 class="yq-page-title">操作日志审计</h2>
        <p class="yq-page-desc">关键操作全量留痕 · 请求参数与密钥已脱敏 · 共 {{ total }} 条（FR-041）</p>
      </div>
      <div class="yq-toolbar">
        <el-button :icon="Refresh" @click="reload">刷新</el-button>
        <el-button :icon="Download" :loading="loading.exporting" @click="exportCsv">导出 CSV</el-button>
      </div>
    </div>

    <div class="yq-panel">
      <FilterBar
        v-model="filters"
        v-model:date-range="dateRange"
        :fields="filterFields"
        @search="reload"
        @reset="resetFilters"
      />
    </div>

    <div class="yq-panel table-scroll">
      <el-table v-loading="rowsLoading" :data="rows" size="small" border row-key="id" style="width: 100%">
        <el-table-column type="expand">
          <template #default="{ row }">
            <div class="expand-box">
              <div class="expand-title">请求参数（已脱敏）</div>
              <pre class="expand-pre">{{ pretty(row.params) }}</pre>
              <div class="expand-title">变更前</div>
              <pre class="expand-pre">{{ pretty(row.before) }}</pre>
              <div class="expand-title">变更后</div>
              <pre class="expand-pre">{{ pretty(row.after) }}</pre>
              <div class="expand-title">User-Agent</div>
              <pre class="expand-pre">{{ row.ua || '-' }}</pre>
            </div>
          </template>
        </el-table-column>
        <el-table-column label="时间" width="160">
          <template #default="{ row }">{{ formatDateTime(row.createdAt, 'YYYY-MM-DD HH:mm:ss') }}</template>
        </el-table-column>
        <el-table-column prop="operatorName" label="操作人" width="120" />
        <el-table-column prop="module" label="模块" width="110" />
        <el-table-column prop="action" label="动作" min-width="140" show-overflow-tooltip />
        <el-table-column label="对象" min-width="150">
          <template #default="{ row }">{{ row.targetType }}{{ row.targetId ? `#${row.targetId}` : '' }}</template>
        </el-table-column>
        <el-table-column label="结果" width="90">
          <template #default="{ row }">
            <el-tag size="small" :type="row.result === 1 ? 'success' : 'danger'">
              {{ row.result === 1 ? '成功' : '失败' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="costMs" label="耗时(ms)" width="100" />
        <el-table-column prop="ip" label="IP" width="140" />
        <el-table-column prop="errorMsg" label="错误信息" min-width="160" show-overflow-tooltip />
        <template #empty><div class="yq-empty">暂无日志</div></template>
      </el-table>

      <PagerBar
        v-model:page="page"
        v-model:page-size="pageSize"
        :total="total"
        :page-sizes="PAGE_SIZE_OPTIONS_LARGE"
        @change="loadRows"
        @size-change="reload"
      />
    </div>
  </div>
</template>

<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { Download, Refresh } from '@element-plus/icons-vue'

import { systemApi } from '@/api'
import FilterBar, { type FilterField } from '@/components/FilterBar.vue'
import PagerBar from '@/components/PagerBar.vue'
import { usePagedList } from '@/composables/usePagedList'
import { PAGE_SIZE_OPTIONS_LARGE } from '@/utils/constants'
import { formatDateTime } from '@/utils/format'

const loading = reactive({ exporting: false })
const filters = reactive<{ keyword: string; module: string; action: string; result: number | '' }>({
  keyword: '',
  module: '',
  action: '',
  result: '',
})
const dateRange = ref<[string, string] | null>(null)

const filterFields: FilterField[] = [
  { key: 'keyword', type: 'input', placeholder: '操作人', width: '150px' },
  { key: 'module', type: 'input', placeholder: '模块，如 posts', width: '150px' },
  { key: 'action', type: 'input', placeholder: '动作，如 delete', width: '150px' },
  {
    key: 'result',
    type: 'select',
    placeholder: '结果',
    width: '120px',
    options: [
      { label: '成功', value: 1 },
      { label: '失败', value: 0 },
    ],
  },
]

function buildFilters(): Record<string, unknown> {
  const params: Record<string, unknown> = {}
  if (filters.keyword) params.keyword = filters.keyword
  if (filters.module) params.module = filters.module
  if (filters.action) params.action = filters.action
  if (filters.result !== '') params.result = filters.result
  if (dateRange.value) {
    params.startTime = dateRange.value[0]
    params.endTime = dateRange.value[1]
  }
  return params
}

function pretty(value: unknown) {
  if (!value) return '-'
  if (typeof value === 'string') {
    try {
      return JSON.stringify(JSON.parse(value), null, 2)
    } catch {
      return value
    }
  }
  return JSON.stringify(value, null, 2)
}

const {
  rows,
  total,
  page,
  pageSize,
  loading: rowsLoading,
  load: loadRows,
  reload,
} = usePagedList({
  fetcher: (params) => systemApi.logs(params),
  params: buildFilters,
})

function resetFilters() {
  filters.keyword = ''
  filters.module = ''
  filters.action = ''
  filters.result = ''
  dateRange.value = null
  reload()
}

async function exportCsv() {
  loading.exporting = true
  try {
    await systemApi.downloadLogs(buildFilters())
    ElMessage.success('导出已开始')
  } finally {
    loading.exporting = false
  }
}

onMounted(loadRows)
</script>

<style scoped>
.table-scroll {
  overflow-x: auto;
}

.expand-box {
  padding: 6px 16px 12px;
}

.expand-title {
  margin: 6px 0;
  font-weight: 600;
}

.expand-pre {
  margin: 0 0 6px;
  padding: 8px 10px;
  max-height: 240px;
  overflow: auto;
  background: var(--yq-bg);
  border: 1px solid var(--yq-border);
  border-radius: 4px;
  font-size: 12px;
  line-height: 1.5;
  white-space: pre-wrap;
  word-break: break-all;
}
</style>
