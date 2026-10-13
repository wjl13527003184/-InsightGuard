<template>
  <div class="yq-page">
    <div class="yq-page-header">
      <div>
        <h2 class="yq-page-title">报表中心</h2>
        <p class="yq-page-desc">
          日报 / 周报 / 自定义区间 / 舆情明细导出 · 区间跨度 ≤ 366 天 · 明细 ≤ 20 万行 · 支持 xlsx / csv / pdf
        </p>
      </div>
      <div class="yq-toolbar">
        <el-button size="small" :icon="Refresh" :loading="loading.tasks" @click="refreshAll">刷新</el-button>
      </div>
    </div>

    <div class="yq-grid yq-grid-4">
      <StatCard label="舆情总量（近 7 天）" :value="kpi.totalPosts ?? 0" icon="DataLine" color="#2b6cb0" />
      <StatCard label="平均风险分" :value="kpi.averageRiskScore ?? 0" icon="Odometer" color="#E6A23C" />
      <StatCard label="处置完成率" :value="percentText(kpi.handleRate)" icon="CircleCheck" color="#67C23A" hint="已处置 / 工单总量" />
      <StatCard label="误报率" :value="percentText(kpi.falsePositiveRate)" icon="RemoveFilled" color="#909399" hint="误报不参与统计" />
    </div>

    <div class="yq-panel mt14">
      <div class="yq-panel-title">
        <span>生成报表</span>
        <el-tag size="small" type="info" effect="plain">异步任务，可离开页面</el-tag>
      </div>
      <div class="yq-panel-body">
        <el-form label-width="96px">
          <div class="form-grid">
            <el-form-item label="报表类型">
              <el-select v-model="form.type" placeholder="请选择报表类型" style="width: 100%" @change="onTypeChange">
                <el-option v-for="item in types" :key="String(item.type)" :label="String(item.name)" :value="String(item.type)" />
              </el-select>
              <div class="yq-muted form-tip">默认区间：{{ defaultDays }} 天</div>
            </el-form-item>
            <el-form-item label="统计区间">
              <el-date-picker
                v-model="range"
                type="datetimerange"
                range-separator="至"
                start-placeholder="开始时间"
                end-placeholder="结束时间"
                value-format="YYYY-MM-DD HH:mm:ss"
                style="width: 100%"
              />
            </el-form-item>
            <el-form-item label="导出格式">
              <el-radio-group v-model="form.fileFormat">
                <el-radio value="xlsx">Excel</el-radio>
                <el-radio value="csv">CSV</el-radio>
                <el-radio value="pdf">PDF</el-radio>
              </el-radio-group>
            </el-form-item>
            <el-form-item label="明细条数">
              <el-input-number v-model="form.postLimit" :min="0" :max="5000" :step="100" />
              <span class="yq-muted form-tip">0 表示不附明细</span>
            </el-form-item>
            <el-form-item label="统计维度" class="span-2">
              <el-checkbox-group v-model="form.dimensions">
                <el-checkbox v-for="item in DIMENSION_OPTIONS" :key="item.value" :value="item.value">{{ item.label }}</el-checkbox>
              </el-checkbox-group>
            </el-form-item>
          </div>
          <el-form-item>
            <el-button v-if="canCreate" type="primary" :icon="DocumentAdd" :loading="creating" @click="submitReport">
              生成报表
            </el-button>
            <el-button @click="resetForm">重置表单</el-button>
          </el-form-item>
        </el-form>
      </div>
    </div>

    <div class="yq-panel">
      <div class="yq-panel-title">
        <span>报表任务</span>
        <el-tag v-if="hasRunning" size="small" type="warning" effect="plain">生成中，2 秒自动刷新</el-tag>
      </div>
      <div class="yq-panel-body yq-toolbar">
        <el-select v-model="filters.type" placeholder="报表类型" clearable style="width: 140px">
          <el-option v-for="item in types" :key="String(item.type)" :label="String(item.name)" :value="String(item.type)" />
        </el-select>
        <el-select v-model="filters.status" placeholder="任务状态" clearable style="width: 130px">
          <el-option v-for="(label, code) in STATUS_LABELS" :key="code" :label="label" :value="code" />
        </el-select>
        <el-switch v-model="filters.mine" active-text="仅看我的" @change="reloadTasks" />
        <el-button type="primary" :icon="Search" @click="reloadTasks">查询</el-button>
      </div>

      <div class="table-scroll">
        <el-table v-loading="loading.tasks" :data="rows" size="small" border row-key="id" class="wide-table">
          <el-table-column label="标题 / 类型" min-width="220">
            <template #default="{ row }">
              <div class="cell-title">{{ row.title || row.fileName || `报表 #${row.id}` }}</div>
              <div class="yq-muted">{{ typeLabel(row.type) }} · {{ row.fileFormat }} · 任务号 {{ row.id }}</div>
            </template>
          </el-table-column>
          <el-table-column label="区间" min-width="230">
            <template #default="{ row }">{{ formatDateTime(row.rangeStart) }} ~ {{ formatDateTime(row.rangeEnd) }}</template>
          </el-table-column>
          <el-table-column label="状态" width="100">
            <template #default="{ row }">
              <el-tag size="small" :type="statusType(row.status)">{{ STATUS_LABELS[row.status] || row.status }}</el-tag>
            </template>
          </el-table-column>
          <el-table-column label="文件大小" width="100">
            <template #default="{ row }">{{ formatFileSize(row.fileSize) }}</template>
          </el-table-column>
          <el-table-column label="创建时间" width="150">
            <template #default="{ row }">{{ formatDateTime(row.createdAt) }}</template>
          </el-table-column>
          <el-table-column prop="errorMsg" label="失败原因" min-width="160" show-overflow-tooltip />
          <el-table-column label="操作" width="190" fixed="right">
            <template #default="{ row }">
              <el-button
                v-if="row.status === 'success'"
                size="small"
                link
                type="primary"
                :loading="downloading === row.id"
                @click="download(row)"
              >
                下载
              </el-button>
              <el-button v-if="canCreate && row.status !== 'running'" size="small" link @click="retry(row)">重跑</el-button>
              <el-button v-if="canCreate" size="small" link type="danger" @click="removeTask(row)">删除</el-button>
            </template>
          </el-table-column>
          <template #empty>
            <div class="yq-empty">暂无报表任务，先在上方生成一份</div>
          </template>
        </el-table>
      </div>

      <div class="pager">
        <el-pagination
          v-model:current-page="page"
          v-model:page-size="pageSize"
          :total="total"
          :page-sizes="[10, 20, 50]"
          layout="total, sizes, prev, pager, next"
          background
          @size-change="reloadTasks"
          @current-change="loadTasks"
        />
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import dayjs from 'dayjs'
import { computed, onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { DocumentAdd, Refresh, Search } from '@element-plus/icons-vue'

import { dashboardApi, reportApi } from '@/api'
import StatCard from '@/components/StatCard.vue'
import { useUserStore } from '@/stores/user'
import { DIMENSION_OPTIONS } from '@/utils/constants'
import { formatDateTime, formatFileSize } from '@/utils/format'

const userStore = useUserStore()

const STATUS_LABELS: Record<string, string> = {
  queued: '排队中',
  running: '生成中',
  success: '已完成',
  failed: '失败',
}

const RUNNING_STATUS = ['queued', 'running']

const loading = reactive({ tasks: false })
const creating = ref(false)
const downloading = ref<number | null>(null)
const rows = ref<Record<string, any>[]>([])
const types = ref<Record<string, any>[]>([])
const kpi = ref<Record<string, any>>({})
const total = ref(0)
const page = ref(1)
const pageSize = ref(10)
const range = ref<[string, string] | null>(null)

const filters = reactive({ type: '', status: '', mine: false })
const form = reactive({ type: 'weekly', fileFormat: 'xlsx', dimensions: ['time', 'platform', 'level'], postLimit: 500 })

let pollTimer: number | undefined

const canCreate = computed(() => userStore.can('report:create'))
const hasRunning = computed(() => rows.value.some((row) => RUNNING_STATUS.includes(String(row.status))))
const defaultDays = computed(() => Number(types.value.find((item) => item.type === form.type)?.defaultDays ?? 7))

function percentText(value: unknown): string {
  if (value === null || value === undefined || value === '') return '-'
  const num = Number(value)
  return Number.isNaN(num) ? String(value) : `${num.toFixed(1)}%`
}

function typeLabel(code: string): string {
  return String(types.value.find((item) => item.type === code)?.name ?? code)
}

function statusType(status: string) {
  if (status === 'success') return 'success'
  if (status === 'failed') return 'danger'
  if (status === 'running') return 'primary'
  return 'warning'
}

function onTypeChange() {
  // 切换类型时按默认区间预填，减少手工操作
  const days = defaultDays.value
  const end = dayjs().add(1, 'day').startOf('day')
  const start = end.subtract(days, 'day')
  range.value = [start.format('YYYY-MM-DD HH:mm:ss'), end.format('YYYY-MM-DD HH:mm:ss')]
}

async function loadTypes() {
  try {
    types.value = (await reportApi.types()) as unknown as Record<string, any>[]
    if (types.value.length && !types.value.some((item) => item.type === form.type)) {
      form.type = String(types.value[0].type)
    }
    onTypeChange()
  } catch {
    types.value = []
  }
}

async function loadKpi() {
  try {
    kpi.value = await dashboardApi.kpi({ days: 7 })
  } catch {
    kpi.value = {}
  }
}

async function loadTasks() {
  loading.tasks = true
  try {
    const params: Record<string, unknown> = { page: page.value, pageSize: pageSize.value }
    if (filters.type) params.type = filters.type
    if (filters.status) params.status = filters.status
    if (filters.mine) params.mine = true
    const data = await reportApi.list(params)
    rows.value = data.items as Record<string, any>[]
    total.value = Number(data.total ?? rows.value.length)
    syncPolling()
  } finally {
    loading.tasks = false
  }
}

function reloadTasks() {
  page.value = 1
  loadTasks()
}

async function refreshAll() {
  await Promise.all([loadKpi(), loadTasks()])
}

async function submitReport() {
  if (!form.type) {
    ElMessage.warning('请选择报表类型')
    return
  }
  if (!range.value) {
    ElMessage.warning('请选择统计区间')
    return
  }
  if (dayjs(range.value[1]).diff(dayjs(range.value[0]), 'day') > 366) {
    ElMessage.error('统计区间跨度不能超过 366 天')
    return
  }
  creating.value = true
  try {
    const task = await reportApi.create({
      type: form.type,
      rangeStart: range.value[0],
      rangeEnd: range.value[1],
      fileFormat: form.fileFormat,
      dimensions: form.dimensions,
      postLimit: form.postLimit,
    })
    ElMessage.success(`报表任务已创建（任务号 ${task.id}），生成完成后可下载`)
    page.value = 1
    await loadTasks()
  } finally {
    creating.value = false
  }
}

function resetForm() {
  form.fileFormat = 'xlsx'
  form.dimensions = ['time', 'platform', 'level']
  form.postLimit = 500
  onTypeChange()
}

async function download(row: Record<string, any>) {
  downloading.value = row.id as number
  try {
    await reportApi.downloadFile(row.id as number)
    ElMessage.success('下载已开始')
  } finally {
    downloading.value = null
  }
}

async function retry(row: Record<string, any>) {
  await reportApi.retry(row.id as number)
  ElMessage.success('已提交重新生成')
  await loadTasks()
}

async function removeTask(row: Record<string, any>) {
  await ElMessageBox.confirm(`确认删除报表任务 #${row.id}？`, '删除确认', { type: 'warning' })
  await reportApi.remove(row.id as number)
  ElMessage.success('已删除')
  await loadTasks()
}

function startPolling() {
  stopPolling()
  pollTimer = window.setInterval(pollRunning, 2000)
}

function stopPolling() {
  if (pollTimer) window.clearInterval(pollTimer)
  pollTimer = undefined
}

function syncPolling() {
  if (hasRunning.value && !pollTimer) startPolling()
  if (!hasRunning.value) stopPolling()
}

async function pollRunning() {
  const running = rows.value.filter((row) => RUNNING_STATUS.includes(String(row.status)))
  if (!running.length) {
    stopPolling()
    return
  }
  await Promise.all(
    running.map(async (row) => {
      try {
        const fresh = await reportApi.get(row.id as number)
        const index = rows.value.findIndex((item) => item.id === row.id)
        if (index >= 0) rows.value[index] = { ...rows.value[index], ...fresh }
      } catch {
        /* 单条轮询失败不影响其它任务 */
      }
    }),
  )
  if (!rows.value.some((row) => RUNNING_STATUS.includes(String(row.status)))) stopPolling()
}

onMounted(async () => {
  await Promise.all([loadTypes(), loadKpi(), loadTasks()])
  onTypeChange()
})

onBeforeUnmount(stopPolling)
</script>

<style scoped>
.mt14 {
  margin-top: 14px;
}

.form-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 0 16px;
}

.span-2 {
  grid-column: span 2;
}

.form-tip {
  margin-left: 8px;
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
  .form-grid {
    grid-template-columns: minmax(0, 1fr);
  }

  .span-2 {
    grid-column: span 1;
  }

  .table-scroll {
    overflow-x: auto;
  }

  .table-scroll :deep(.el-table) {
    min-width: 1000px;
  }
}
</style>
