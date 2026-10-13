<template>
  <div class="yq-page">
    <div class="yq-page-header">
      <div>
        <h2 class="yq-page-title">我的待办</h2>
        <p class="yq-page-desc">仅展示指派给我的工单 · 支持状态流转、时间线追溯与归档（FR-043）</p>
      </div>
      <div class="yq-toolbar">
        <el-button size="small" :icon="Refresh" :loading="loading" @click="loadAll">刷新</el-button>
      </div>
    </div>

    <div class="yq-grid yq-grid-4">
      <StatCard label="我的待处理" :value="todo.myPending ?? 0" icon="Clock" color="#F56C6C" hint="待接单 / 处理中 / 已接单" />
      <StatCard label="我的工单总数" :value="mineTotal" icon="Tickets" color="#2b6cb0" />
      <StatCard label="状态种类（全部）" :value="allEntries.length" icon="Histogram" color="#E6A23C" />
      <StatCard label="状态种类（我的）" :value="mineEntries.length" icon="DataLine" color="#67C23A" />
    </div>

    <div class="yq-panel mt14">
      <div class="yq-panel-title">
        <span>我的工单状态分布</span>
        <span class="yq-muted">状态名与后端字典一致</span>
      </div>
      <div class="yq-panel-body">
        <div v-if="!mineEntries.length" class="yq-empty">暂无我的工单</div>
        <div v-else class="status-tags">
          <el-tag v-for="[name, count] in mineEntries" :key="name" size="small" effect="plain" type="warning">
            {{ name }}：{{ count }}
          </el-tag>
        </div>
      </div>
    </div>

    <div class="yq-panel mt14">
      <div class="yq-panel-body yq-toolbar">
        <el-select v-model="filters.status" clearable placeholder="全部状态" style="width: 140px" @change="reload">
          <el-option v-for="(item, code) in DISPATCH_STATUS" :key="code" :label="item.label" :value="code" />
        </el-select>
        <el-button type="primary" :icon="Search" @click="reload">查询</el-button>
      </div>

      <el-table v-loading="loading" :data="rows" size="small" border row-key="id" style="width: 100%">
        <el-table-column prop="orderNo" label="工单号" width="150" />
        <el-table-column label="舆情标题" min-width="200">
          <template #default="{ row }">
            <el-link type="primary" :underline="false" @click="openPost(row.postId)">
              {{ row.postTitle || '-' }}
            </el-link>
          </template>
        </el-table-column>
        <el-table-column prop="platformCode" label="平台" width="100" />
        <el-table-column label="风险分" width="90">
          <template #default="{ row }">
            <el-tag size="small" effect="dark" :color="riskColor(row.riskScore)">{{ row.riskScore ?? '-' }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="负面摘要" min-width="220">
          <template #default="{ row }">
            <span class="yq-muted">{{ truncate(row.negativeSummary, 48) }}</span>
          </template>
        </el-table-column>
        <el-table-column prop="dept" label="部门" width="100" />
        <el-table-column label="状态" width="100">
          <template #default="{ row }">
            <el-tag size="small" :type="statusType(row.status)">{{ statusLabel(row.status) }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="创建时间" width="150">
          <template #default="{ row }">{{ formatDateTime(row.createdAt) }}</template>
        </el-table-column>
        <el-table-column label="操作" width="300" fixed="right">
          <template #default="{ row }">
            <template v-if="userStore.can('dispatch:update')">
              <el-button
                v-for="action in flowActions(row.status)"
                :key="action.status"
                size="small"
                link
                :type="action.type"
                @click="changeStatus(row, action)"
              >
                {{ action.label }}
              </el-button>
            </template>
            <el-button size="small" link type="primary" @click="openTimeline(row)">时间线</el-button>
            <el-button
              v-if="userStore.can('dispatch:archive') && canArchive(row.status)"
              size="small"
              link
              type="success"
              @click="archive(row)"
            >
              归档
            </el-button>
          </template>
        </el-table-column>
        <template #empty>
          <div class="yq-empty">暂无待办工单</div>
        </template>
      </el-table>

      <div class="pager">
        <el-pagination
          v-model:current-page="page"
          v-model:page-size="pageSize"
          :total="total"
          :page-sizes="[10, 20, 50]"
          layout="total, sizes, prev, pager, next, jumper"
          background
          @size-change="reload"
          @current-change="loadList"
        />
      </div>
    </div>

    <el-drawer v-model="timelineVisible" :size="drawerSize" title="工单时间线" destroy-on-close>
      <div v-loading="timelineLoading" class="yq-panel-body">
        <el-timeline v-if="timeline.length">
          <el-timeline-item
            v-for="(item, index) in timeline"
            :key="item.id ?? index"
            :timestamp="formatDateTime(item.createdAt, 'YYYY-MM-DD HH:mm:ss')"
          >
            <div class="tl-head">
              <strong>{{ item.action || '状态变更' }}</strong>
              <el-tag v-if="item.fromStatus || item.toStatus" size="small" effect="plain">
                {{ statusLabel(item.fromStatus) }} → {{ statusLabel(item.toStatus) }}
              </el-tag>
            </div>
            <div class="yq-muted">{{ item.operatorName || '-' }}</div>
            <div v-if="item.remark" class="tl-remark">{{ item.remark }}</div>
          </el-timeline-item>
        </el-timeline>
        <el-empty v-else description="暂无时间线记录" />
      </div>
    </el-drawer>

    <PostDetailDrawer v-model="detailVisible" :post-id="currentPostId" @changed="loadAll" />
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Refresh, Search } from '@element-plus/icons-vue'

import { dispatchApi } from '@/api'
import PostDetailDrawer from '@/components/PostDetailDrawer.vue'
import StatCard from '@/components/StatCard.vue'
import { useUserStore } from '@/stores/user'
import { DISPATCH_STATUS } from '@/utils/constants'
import { formatDateTime, riskColor, truncate } from '@/utils/format'

interface FlowAction {
  label: string
  status: string
  type: string
}

const userStore = useUserStore()

const loading = ref(false)
const rows = ref<Record<string, any>[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = ref(20)

const filters = reactive<{ status: string }>({ status: '' })
const todo = ref<Record<string, any>>({})

const timelineVisible = ref(false)
const timelineLoading = ref(false)
const timeline = ref<Record<string, any>[]>([])

const detailVisible = ref(false)
const currentPostId = ref<number | null>(null)

const drawerSize = computed(() => (window.innerWidth < 768 ? '100%' : '50%'))
const mineEntries = computed<[string, number][]>(() =>
  Object.entries((todo.value?.mine ?? {}) as Record<string, number>).map(([key, value]) => [key, Number(value) || 0]),
)
const allEntries = computed<[string, number][]>(() =>
  Object.entries((todo.value?.all ?? {}) as Record<string, number>).map(([key, value]) => [key, Number(value) || 0]),
)
const mineTotal = computed(() => mineEntries.value.reduce((sum, [, value]) => sum + value, 0))

/** 与后端状态机保持一致：pending → accepted → processing → replied → closed/archived */
const FLOW: Record<string, FlowAction[]> = {
  pending: [
    { label: '接单', status: 'accepted', type: 'primary' },
    { label: '忽略', status: 'ignored', type: 'info' },
  ],
  accepted: [
    { label: '开始处理', status: 'processing', type: 'primary' },
    { label: '忽略', status: 'ignored', type: 'info' },
  ],
  processing: [
    { label: '标记已回复', status: 'replied', type: 'success' },
    { label: '忽略', status: 'ignored', type: 'info' },
  ],
  replied: [
    { label: '关闭', status: 'closed', type: 'info' },
    { label: '重新处理', status: 'processing', type: 'warning' },
  ],
  ignored: [{ label: '重新处理', status: 'processing', type: 'warning' }],
}

const ARCHIVABLE = ['replied', 'ignored', 'closed']

function flowActions(status: string): FlowAction[] {
  return FLOW[status] ?? []
}

function canArchive(status: string): boolean {
  return ARCHIVABLE.includes(status)
}

function statusLabel(code?: string): string {
  if (!code) return '-'
  return DISPATCH_STATUS[code]?.label || code
}

function statusType(code?: string): string {
  return DISPATCH_STATUS[code || '']?.type || 'info'
}

async function loadTodo() {
  todo.value = await dispatchApi.myTodo()
}

async function loadList() {
  loading.value = true
  try {
    const params: Record<string, unknown> = { mine: true, page: page.value, pageSize: pageSize.value }
    if (filters.status) params.status = filters.status
    const data = await dispatchApi.list(params)
    rows.value = (data.items ?? []) as Record<string, any>[]
    total.value = Number(data.total ?? rows.value.length)
  } finally {
    loading.value = false
  }
}

function reload() {
  page.value = 1
  loadList()
}

async function loadAll() {
  await Promise.all([loadTodo(), loadList()])
}

async function changeStatus(row: Record<string, any>, action: FlowAction) {
  await dispatchApi.updateStatus(row.id, { status: action.status, remark: action.label })
  ElMessage.success(`已${action.label}`)
  await loadAll()
}

async function archive(row: Record<string, any>) {
  const { value } = await ElMessageBox.prompt('请填写归档备注', '归档工单', {
    inputPlaceholder: '例如：已线下处置完毕，归档留存',
    inputValidator: (input) => (input && input.length >= 2 ? true : '请填写至少 2 个字的备注'),
  })
  await dispatchApi.archive(row.id, value)
  ElMessage.success('已归档，可在归档中心查看')
  await loadAll()
}

async function openTimeline(row: Record<string, any>) {
  timelineVisible.value = true
  timeline.value = []
  timelineLoading.value = true
  try {
    timeline.value = (await dispatchApi.timeline(row.id)) as unknown as Record<string, any>[]
  } finally {
    timelineLoading.value = false
  }
}

function openPost(id?: number) {
  if (!id) return
  currentPostId.value = Number(id)
  detailVisible.value = true
}

onMounted(loadAll)
</script>

<style scoped>
.mt14 {
  margin-top: 14px;
}

.status-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.pager {
  display: flex;
  justify-content: flex-end;
  padding: 12px 14px;
}

.tl-head {
  display: flex;
  align-items: center;
  gap: 8px;
}

.tl-remark {
  margin-top: 2px;
  font-size: 12px;
  color: var(--yq-text-sub);
}

@media (max-width: 768px) {
  .yq-panel :deep(.el-table) {
    display: block;
    overflow-x: auto;
  }
}
</style>
