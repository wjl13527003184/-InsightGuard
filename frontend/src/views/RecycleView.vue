<template>
  <div class="yq-page">
    <div class="yq-page-header">
      <div>
        <h2 class="yq-page-title">回收站</h2>
        <p class="yq-page-desc">软删除的负面舆情，可恢复 · 当前共 {{ total }} 条</p>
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
      title="回收站数据不参与任何统计、看板与预警（软删除口径，EDGE-026）"
    />

    <div class="yq-panel table-scroll">
      <el-table v-loading="loading" :data="rows" size="small" border row-key="id" class="wide-table">
        <el-table-column label="标题" min-width="260" show-overflow-tooltip>
          <template #default="{ row }">
            <div class="cell-title">{{ row.title || '-' }}</div>
          </template>
        </el-table-column>
        <el-table-column label="平台" width="110">
          <template #default="{ row }">{{ platformName(row.platformCode) }}</template>
        </el-table-column>
        <el-table-column label="命中负面词" min-width="200">
          <template #default="{ row }">
            <span v-if="!row.matchedWords?.length" class="yq-muted">-</span>
            <span v-else class="word-tags">
              <el-tag v-for="word in row.matchedWords" :key="word" size="small" type="danger" effect="plain">{{ word }}</el-tag>
            </span>
          </template>
        </el-table-column>
        <el-table-column label="删除时间" width="170">
          <template #default="{ row }">{{ formatDateTime(row.deletedAt, 'YYYY-MM-DD HH:mm:ss') }}</template>
        </el-table-column>
        <el-table-column label="操作" width="110" fixed="right">
          <template #default="{ row }">
            <el-button
              v-if="canRestore"
              size="small"
              link
              type="primary"
              :loading="restoring === row.id"
              @click="restore(row)"
            >
              恢复
            </el-button>
          </template>
        </el-table-column>
        <template #empty>
          <div class="yq-empty">回收站为空</div>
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
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { Refresh } from '@element-plus/icons-vue'

import { postApi } from '@/api'
import PagerBar from '@/components/PagerBar.vue'
import { usePagedList } from '@/composables/usePagedList'
import { usePlatformOptions } from '@/composables/usePlatformOptions'
import { useUserStore } from '@/stores/user'
import { formatDateTime } from '@/utils/format'

const userStore = useUserStore()
const { load: loadPlatforms, platformName } = usePlatformOptions()

const restoring = ref<number | null>(null)
const { rows, total, page, pageSize, loading, load, reload } = usePagedList({
  fetcher: (params) => postApi.recycle(params),
})

const canRestore = computed(() => userStore.can(['post:restore', 'post:delete']))

async function restore(row: Record<string, any>) {
  restoring.value = row.id as number
  try {
    await postApi.restore(row.id as number)
    ElMessage.success('已恢复，重新计入统计')
    await load()
  } finally {
    restoring.value = null
  }
}

onMounted(async () => {
  await Promise.all([load(), loadPlatforms()])
})
</script>

<style scoped>
.mb10 {
  margin-bottom: 10px;
}

.cell-title {
  font-weight: 600;
  font-size: 13px;
}

.word-tags {
  display: inline-flex;
  flex-wrap: wrap;
  gap: 4px;
}

@media (max-width: 768px) {
  .table-scroll {
    overflow-x: auto;
  }

  .table-scroll :deep(.el-table) {
    min-width: 760px;
  }
}
</style>
