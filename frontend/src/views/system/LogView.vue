<template>
  <div class="yq-page">
    <div class="yq-page-header">
      <div>
        <h2 class="yq-page-title">操作日志审计</h2>
        <p class="yq-page-desc">关键操作全量留痕 · 请求参数与密钥已脱敏 · 共 {{ pageState.total }} 条（FR-041）</p>
      </div>
      <div class="yq-toolbar">
        <el-button :icon="Refresh" @click="reload">刷新</el-button>
        <el-button :icon="Download" :loading="loading.exporting" @click="exportCsv">导出 CSV</el-button>
      </div>
    </div>

    <div class="yq-panel">
      <div class="yq-panel-body yq-toolbar">
        <el-input v-model="filters.keyword" placeholder="操作人" clearable style="width: 150px" @keyup.enter="reload" />
        <el-input v-model="filters.module" placeholder="模块，如 posts" clearable style="width: 150px" @keyup.enter="reload" />
        <el-input v-model="filters.action" placeholder="动作，如 delete" clearable style="width: 150px" @keyup.enter="reload" />
        <el-select v-model="filters.result" placeholder="结果" clearable style="width: 120px">
          <el-option label="成功" :value="1" />
          <el-option label="失败" :value="0" />
        </el-select>
        <el-date-picker
          v-model="dateRange"
          type="datetimerange"
          range-separator="至"
          start-placeholder="开始时间"
          end-placeholder="结束时间"
          value-format="YYYY-MM-DD HH:mm:ss"
          style="width: 340px"
        />
        <el-button type="primary" :icon="Search" @click="reload">查询</el-button>
        <el-button :icon="RefreshLeft" @click="resetFilters">重置</el-button>
      </div>
    </div>

    <div class="yq-panel table-scroll">
      <el-table v-loading="loading.rows" :data="rows" size="small" border row-key="id" style="width: 100%">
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

      <div class="pager">
        <el-pagination
          v-model:current-page="pageState.page"
          v-model:page-size="pageState.pageSize"
          :total="pageState.total"
          :page-sizes="[10, 20, 50, 100]"
          layout="total, sizes, prev, pager, next"
          background
          @size-change="reload"
          @current-change="loadRows"
        />
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { Download, Refresh, RefreshLeft, Search } from '@element-plus/icons-vue'

import { systemApi } from '@/api'
import { formatDateTime } from '@/utils/format'

const loading = reactive({ rows: false, exporting: false })
const filters = reactive<{ keyword: string; module: string; action: string; result: number | '' }>({
  keyword: '',
  module: '',
  action: '',
  result: '',
})
const dateRange = ref<[string, string] | null>(null)
const pageState = reactive({ page: 1, pageSize: 20, total: 0 })
const rows = ref<Record<string, any>[]>([])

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

async function loadRows() {
  loading.rows = true
  try {
    const data = await systemApi.logs({ ...buildFilters(), page: pageState.page, pageSize: pageState.pageSize })
    rows.value = (data.items ?? []) as Record<string, any>[]
    pageState.total = Number(data.total ?? 0)
  } finally {
    loading.rows = false
  }
}

function reload() {
  pageState.page = 1
  loadRows()
}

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

.pager {
  display: flex;
  justify-content: flex-end;
  padding: 12px 14px;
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
