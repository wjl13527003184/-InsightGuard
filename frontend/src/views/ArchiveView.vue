<template>
  <div class="yq-page">
    <PageHeader title="归档中心" :desc="`已闭环的处置工单 · 当前共 ${total} 条（只读）`">
      <el-button size="small" :icon="Refresh" :loading="loading" @click="load">刷新</el-button>
    </PageHeader>

    <el-alert
      class="mb10"
      type="info"
      :closable="false"
      show-icon
      title="归档工单为只读记录，如需重新处置请在「监控列表」中操作"
    />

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
      <el-table v-loading="loading" :data="rows" size="small" border row-key="id" class="wide-table">
        <el-table-column prop="orderNo" label="工单号" width="150" />
        <el-table-column label="舆情标题" min-width="240" show-overflow-tooltip>
          <template #default="{ row }">
            <div class="cell-title">{{ row.postTitle || '-' }}</div>
            <div class="yq-muted">舆情 #{{ row.postId }} · {{ platformName(row.platformCode) }}</div>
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
            <StatusTag :value="row.status" :dict="DISPATCH_STATUS" effect="plain" />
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
            <el-button size="small" link type="primary" @click="openPost(row.postId)">查看详情</el-button>
          </template>
        </el-table-column>
        <template #empty>
          <div class="yq-empty">暂无归档工单</div>
        </template>
      </el-table>

      <PagerBar
        v-model:page="page"
        v-model:page-size="pageSize"
        :total="total"
        @change="load"
        @size-change="reload"
      />
    </div>

    <PostDetailDrawer v-model="detailVisible" :post-id="currentPostId" />
  </div>
</template>

<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { Refresh } from '@element-plus/icons-vue'

import { dispatchApi } from '@/api'
import FilterBar, { type FilterField } from '@/components/FilterBar.vue'
import PageHeader from '@/components/PageHeader.vue'
import PagerBar from '@/components/PagerBar.vue'
import PostDetailDrawer from '@/components/PostDetailDrawer.vue'
import StatusTag from '@/components/StatusTag.vue'
import { usePagedList } from '@/composables/usePagedList'
import { usePlatformOptions } from '@/composables/usePlatformOptions'
import { usePostDetail } from '@/composables/usePostDetail'
import { DEPT_OPTIONS, DISPATCH_STATUS } from '@/utils/constants'
import { formatDateTime, riskColor } from '@/utils/format'

const { load: loadPlatforms, platformName } = usePlatformOptions()

const dateRange = ref<[string, string] | null>(null)
const filters = reactive({ dept: '', keyword: '' })

const filterFields: FilterField[] = [
  { key: 'dept', type: 'select', placeholder: '责任部门', options: DEPT_OPTIONS, width: '140px' },
  { key: 'keyword', type: 'input', placeholder: '标题 / 关键词', width: '200px' },
]

const { detailVisible, currentPostId, openPost } = usePostDetail()

function buildParams(): Record<string, unknown> {
  const params: Record<string, unknown> = {}
  if (filters.dept) params.dept = filters.dept
  if (filters.keyword) params.keyword = filters.keyword
  if (dateRange.value) {
    params.startTime = dateRange.value[0]
    params.endTime = dateRange.value[1]
  }
  return params
}

const { rows, total, page, pageSize, loading, load, reload } = usePagedList({
  fetcher: (params) => dispatchApi.archives(params),
  params: buildParams,
})

function resetFilters() {
  filters.dept = ''
  filters.keyword = ''
  dateRange.value = null
  reload()
}

onMounted(async () => {
  await Promise.all([load(), loadPlatforms()])
})
</script>

<style scoped>
@media (max-width: 768px) {
  .table-scroll {
    overflow-x: auto;
  }

  .table-scroll :deep(.el-table) {
    min-width: 1040px;
  }
}
</style>
