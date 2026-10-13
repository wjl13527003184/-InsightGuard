<template>
  <div class="yq-page">
    <div class="yq-page-header">
      <div>
        <h2 class="yq-page-title">归档中心</h2>
        <p class="yq-page-desc">已闭环的处置工单 · 当前共 {{ total }} 条（只读）</p>
      </div>
      <div class="yq-toolbar">
        <el-button size="small" :icon="Refresh" :loading="loading" @click="load">刷新</el-button>
      </div>
    </div>

    <el-alert
      class="mb10"
      type="info"
      :closable="false"
      show-icon
      title="归档工单为只读记录，如需重新处置请在「监控列表」中操作"
    />

    <div class="yq-panel">
      <div class="yq-panel-body yq-toolbar">
        <el-select v-model="filters.dept" placeholder="责任部门" clearable style="width: 140px">
          <el-option v-for="dept in DEPT_OPTIONS" :key="dept" :label="dept" :value="dept" />
        </el-select>
        <el-input v-model="filters.keyword" placeholder="标题 / 关键词" clearable style="width: 200px" @keyup.enter="reload">
          <template #prefix><el-icon><Search /></el-icon></template>
        </el-input>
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
      <el-table v-loading="loading" :data="rows" size="small" border row-key="id" class="wide-table">
        <el-table-column prop="orderNo" label="工单号" width="150" />
        <el-table-column label="舆情标题" min-width="240" show-overflow-tooltip>
          <template #default="{ row }">
            <div class="cell-title">{{ row.postTitle || '-' }}</div>
            <div class="yq-muted">舆情 #{{ row.postId }} · {{ row.platformCode || '-' }}</div>
          </template>
        </el-table-column>
        <el-table-column prop="dept" label="责任部门" width="120" />
        <el-table-column label="处置人" width="130">
          <template #default="{ row }">{{ row.assigneeName || '-' }}</template>
        </el-table-column>
        <el-table-column label="风险分" width="90">
          <template #default="{ row }">
            <span :style="{ color: riskColor(row.riskScore), fontWeight: 600 }">{{ row.riskScore ?? '-' }}</span>
          </template>
        </el-table-column>
        <el-table-column label="状态" width="110">
          <template #default="{ row }">
            <el-tag size="small" :type="DISPATCH_STATUS[row.status]?.type || 'info'" effect="plain">
              {{ DISPATCH_STATUS[row.status]?.label || row.status }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="回复时间" width="150">
          <template #default="{ row }">{{ formatDateTime(row.repliedAt) }}</template>
        </el-table-column>
        <el-table-column label="归档时间" width="150">
          <template #default="{ row }">{{ formatDateTime(row.archivedAt) }}</template>
        </el-table-column>
        <el-table-column label="操作" width="110" fixed="right">
          <template #default="{ row }">
            <el-button size="small" link type="primary" @click="openDetail(row)">查看详情</el-button>
          </template>
        </el-table-column>
        <template #empty>
          <div class="yq-empty">暂无归档工单</div>
        </template>
      </el-table>

      <div class="pager">
        <el-pagination
          v-model:current-page="page"
          v-model:page-size="pageSize"
          :total="total"
          :page-sizes="[10, 20, 50]"
          layout="total, sizes, prev, pager, next"
          background
          @size-change="reload"
          @current-change="load"
        />
      </div>
    </div>

    <PostDetailDrawer v-model="detailVisible" :post-id="currentPostId" />
  </div>
</template>

<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { Refresh, RefreshLeft, Search } from '@element-plus/icons-vue'

import { dispatchApi } from '@/api'
import PostDetailDrawer from '@/components/PostDetailDrawer.vue'
import { DEPT_OPTIONS, DISPATCH_STATUS } from '@/utils/constants'
import { formatDateTime, riskColor } from '@/utils/format'

const loading = ref(false)
const rows = ref<Record<string, any>[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = ref(20)
const dateRange = ref<[string, string] | null>(null)
const filters = reactive({ dept: '', keyword: '' })

const detailVisible = ref(false)
const currentPostId = ref<number | null>(null)

function buildParams(): Record<string, unknown> {
  const params: Record<string, unknown> = { page: page.value, pageSize: pageSize.value }
  if (filters.dept) params.dept = filters.dept
  if (filters.keyword) params.keyword = filters.keyword
  if (dateRange.value) {
    params.startTime = dateRange.value[0]
    params.endTime = dateRange.value[1]
  }
  return params
}

async function load() {
  loading.value = true
  try {
    const data = await dispatchApi.archives(buildParams())
    rows.value = data.items as Record<string, any>[]
    total.value = Number(data.total ?? rows.value.length)
  } finally {
    loading.value = false
  }
}

function reload() {
  page.value = 1
  load()
}

function resetFilters() {
  filters.dept = ''
  filters.keyword = ''
  dateRange.value = null
  reload()
}

function openDetail(row: Record<string, any>) {
  if (!row.postId) return
  currentPostId.value = row.postId as number
  detailVisible.value = true
}

onMounted(load)
</script>

<style scoped>
.mb10 {
  margin-bottom: 10px;
}

.cell-title {
  font-weight: 600;
  font-size: 13px;
}

.pager {
  display: flex;
  justify-content: flex-end;
  padding: 12px 14px;
}

@media (max-width: 768px) {
  .table-scroll {
    overflow-x: auto;
  }

  .table-scroll :deep(.el-table) {
    min-width: 1040px;
  }
}
</style>
