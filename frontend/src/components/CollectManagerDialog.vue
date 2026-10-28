<template>
  <el-dialog
    :model-value="modelValue"
    title="采集管理（爬虫）"
    width="min(900px, 94vw)"
    @update:model-value="emit('update:modelValue', $event)"
  >
    <div class="yq-muted mb10">
      「自动采集」开启后，调度器每 5 分钟巡检一次，按各适配器的错峰槽位串行抓取（整点一轮、
      每 10 分钟一个平台，互不重叠）；「立即采集」手动执行一次（含 LLM 语义复核，约 1~3 分钟）。
      来源会按结果链接归一为真实平台。
    </div>
    <div class="cookie-entry">
      <el-button size="small" type="primary" plain @click="cookieManagerVisible = true">
        Cookie 管理
      </el-button>
      <span class="yq-muted">可视化维护各平台的登录 Cookie（新增 / 编辑 / 批量导入导出）</span>
    </div>
    <el-table :data="adapters" v-loading="adaptersLoading" size="small" class="collect-table">
      <el-table-column prop="name" label="适配器" min-width="180" show-overflow-tooltip />
      <el-table-column prop="code" label="编码" width="130" show-overflow-tooltip />
      <el-table-column label="调度周期" width="135">
        <template #default="{ row }">
          <el-tooltip :content="row.cronExpr || '手动触发'" placement="top">
            <span class="yq-muted collect-nowrap">{{ formatCron(row.cronExpr) }}</span>
          </el-tooltip>
        </template>
      </el-table-column>
      <el-table-column label="上次运行" min-width="210">
        <template #default="{ row }">
          <div class="collect-nowrap">{{ row.lastRunAt || '从未运行' }}</div>
          <el-tag v-if="row.lastStatus" :type="statusTagType(row.lastStatus)" size="small">
            {{ row.lastStatus }}
          </el-tag>
          <div v-if="row.lastMetrics" class="collect-nowrap yq-muted metrics-line">
            抓 {{ row.lastMetrics.fetched ?? 0 }} · 入 {{ row.lastMetrics.ingested ?? 0 }} ·
            风控 {{ row.lastMetrics.blocked ?? 0 }} · {{ formatDuration(row.lastMetrics.durationMs) }}
          </div>
        </template>
      </el-table-column>
      <el-table-column label="自动采集" width="90" align="center">
        <template #default="{ row }">
          <el-switch
            :model-value="row.isEnabled"
            :disabled="!row.registered"
            @change="(val: any) => toggleAdapter(row, !!val)"
          />
        </template>
      </el-table-column>
      <el-table-column label="操作" width="112" align="center" fixed="right">
        <template #default="{ row }">
          <el-button
            v-if="row.registered"
            size="small"
            type="primary"
            plain
            class="collect-run-btn"
            :loading="runningCode === row.code"
            @click="runAdapterNow(row)"
          >
            立即采集
          </el-button>
          <el-tooltip
            v-else
            content="库里登记了代码中不存在的适配器（未注册），无法采集；请执行 python scripts/seed_social_adapters.py 清理"
            placement="top"
          >
            <el-tag type="danger" size="small">未注册</el-tag>
          </el-tooltip>
        </template>
      </el-table-column>
    </el-table>
    <div class="yq-muted mt10">
      列表只保留已实现真实抓取的适配器；出现「未注册」红标说明库里登记了代码中不存在的适配器，
      执行 <code>python scripts/seed_social_adapters.py</code> 即可清退。
    </div>

    <!-- v1.31 采集凭据健康：第三方 Cookie 无法自动续期，只能探测 + 告警 -->
    <div class="credential-block">
      <div class="credential-head">
        <span class="credential-title">采集凭据（第三方 Cookie）</span>
        <el-button size="small" :loading="probing" @click="probeCredentials">重新检测</el-button>
      </div>
      <el-table :data="credentials" size="small" class="collect-table">
        <el-table-column prop="name" label="平台" min-width="170" show-overflow-tooltip />
        <el-table-column label="状态" width="88" align="center">
          <template #default="{ row }">
            <el-tag :type="credentialTagType(row.status)" size="small">
              {{ credentialStatusText(row.status) }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="说明" min-width="280" show-overflow-tooltip>
          <template #default="{ row }">
            <span class="yq-muted">{{ row.message }}</span>
            <code v-if="row.envKey" class="credential-env">{{ row.envKey }}</code>
          </template>
        </el-table-column>
        <el-table-column label="最近检测" width="150">
          <template #default="{ row }">
            <span class="collect-nowrap">{{ row.checkedAt || '未检测' }}</span>
          </template>
        </el-table-column>
      </el-table>
      <div class="yq-muted mt6">
        第三方站点的登录态 Cookie 没有服务端续期接口，只能人工登录浏览器后更新；
        系统每 6 小时自动探测一次（也可手动「重新检测」），失效会在此标红。
      </div>
    </div>
  </el-dialog>

  <CookieManagerDialog v-model="cookieManagerVisible" />
</template>

<script setup lang="ts">
import { ref, watch } from 'vue'
import { ElMessage } from 'element-plus'

import { collectApi } from '@/api'
import CookieManagerDialog from '@/components/CookieManagerDialog.vue'

/**
 * 采集管理（适配器排期 + 立即采集 + 采集凭据健康）。
 *
 * 从 `MonitorListView`（原 889 行、承担 6 个职责域）中抽出：这块与列表查询/批量处置/
 * 导入/造数没有耦合，独立后主页面只剩「列表 + 处置 + 导入/造数」。
 * 打开时自行加载数据，父组件只负责控制 `v-model`。
 */
const props = defineProps<{ modelValue: boolean }>()
const emit = defineEmits<{ (event: 'update:modelValue', value: boolean): void }>()

const adaptersLoading = ref(false)
const runningCode = ref('')
const adapters = ref<Record<string, any>[]>([])
const credentials = ref<Record<string, any>[]>([])
const probing = ref(false)
const cookieManagerVisible = ref(false)

watch(
  () => props.modelValue,
  (visible) => {
    if (visible) void loadAll()
  },
)

async function loadAll() {
  adaptersLoading.value = true
  try {
    const [adapterList] = await Promise.all([collectApi.adapters(), loadCredentials()])
    adapters.value = adapterList
  } finally {
    adaptersLoading.value = false
  }
}

async function loadCredentials() {
  try {
    credentials.value = await collectApi.credentials()
  } catch {
    /* 凭据状态是辅助信息，失败不阻断采集管理页 */
  }
}

async function probeCredentials() {
  probing.value = true
  try {
    credentials.value = await collectApi.probeCredentials()
    const abnormal = credentials.value.filter((item) =>
      ['expired', 'risk'].includes(String(item.status)),
    )
    if (abnormal.length) {
      ElMessage.warning(`${abnormal.length} 个凭据需要处理，请更新对应的 Cookie 配置`)
    } else {
      ElMessage.success('凭据检测完成')
    }
  } finally {
    probing.value = false
  }
}

function credentialStatusText(status?: string): string {
  const map: Record<string, string> = {
    valid: '有效',
    expired: '已失效',
    risk: '被风控',
    unconfigured: '未配置',
    unknown: '未知',
  }
  return map[String(status)] || '未知'
}

function credentialTagType(status?: string): 'success' | 'danger' | 'warning' | 'info' {
  if (status === 'valid') return 'success'
  if (status === 'expired') return 'danger'
  if (status === 'risk') return 'warning'
  return 'info'
}

function statusTagType(status: string) {
  if (status === 'success') return 'success'
  if (status === 'failed') return 'danger'
  if (status === 'partial') return 'warning'
  return 'info'
}

async function toggleAdapter(row: Record<string, any>, enabled: boolean) {
  const updated = await collectApi.scheduleAdapter(row.code, enabled)
  row.isEnabled = updated.isEnabled
  ElMessage.success(
    enabled
      ? `已开启「${row.name}」定时自动采集（${formatCron(row.cronExpr)}）`
      : `已停用「${row.name}」定时自动采集`,
  )
}

/** 采集是后台任务：轮询到终态（queued / running 之外都算终态） */
async function pollAdapterTask(taskId: number, timeoutMs = 10 * 60 * 1000) {
  const deadline = Date.now() + timeoutMs
  let task: Record<string, any> = {}
  while (true) {
    task = await collectApi.getTask(taskId)
    if (!['queued', 'running'].includes(String(task.status))) return task
    if (Date.now() >= deadline) return task
    await new Promise((resolve) => setTimeout(resolve, 2000))
  }
}

async function runAdapterNow(row: Record<string, any>) {
  runningCode.value = row.code
  try {
    const started = await collectApi.runAdapter(row.code)
    if (!started.started) {
      ElMessage.warning(started.message || '该适配器未实现真实抓取')
      await loadAll()
      return
    }
    ElMessage.info(`「${row.name}」采集已提交，正在后台执行…`)
    const task = await pollAdapterTask(Number(started.taskId))
    const status = String(task.status)
    const fetched = Number(task.fetched ?? 0)
    const ingested = Number(task.success ?? 0)
    const unmatched = Number(task.unmatched ?? 0)
    if (task.cookieExpired) {
      ElMessage.error(`「${row.name}」登录凭据已失效，请在「采集凭据」中更新对应 Cookie 后重试`)
    } else if (status === 'failed') {
      ElMessage.error(`「${row.name}」采集失败：${task.errorMsg || '请到采集任务列表查看详情'}`)
    } else if (status === 'queued' || status === 'running') {
      ElMessage.warning(`「${row.name}」仍在后台执行，可到采集任务列表查看进度`)
    } else if (status === 'skipped') {
      ElMessage.warning(`「${row.name}」本轮已跳过：${task.errorMsg || '条件不满足'}`)
    } else if (ingested > 0) {
      ElMessage.success(
        `「${row.name}」采集完成：抓取 ${fetched} 条，入库 ${ingested} 条` +
          (task.alerts ? `，触发预警 ${task.alerts} 条` : ''),
      )
    } else {
      ElMessage.warning(
        `「${row.name}」采集完成：抓取 ${fetched} 条，均未命中「主体词+负面词」，本次入库 0 条` +
          (unmatched ? `（过滤 ${unmatched} 条）` : ''),
      )
    }
    const metrics = task.metrics as Record<string, any> | undefined
    if (Number(metrics?.blocked ?? 0) > 0) {
      ElMessage.warning(`「${row.name}」命中风控已熔断本轮，请降低频率或更新 Cookie 后重试`)
    }
    await loadAll()
  } finally {
    runningCode.value = ''
  }
}

function formatDuration(ms?: number): string {
  const value = Number(ms ?? 0)
  if (!value || value < 0) return '—'
  if (value < 1000) return `${value}ms`
  return `${(value / 1000).toFixed(1)}s`
}

/** 调度表达式 → 可读文案（相位式排期见 backend/app/services/adapters/schedule.py） */
function formatCron(expr?: string): string {
  const text = (expr || '').trim()
  if (!text) return '手动'
  const [minute] = text.split(/\s+/)
  if (!minute) return text
  if (/^\d+$/.test(minute)) return `每小时 :${minute.padStart(2, '0')}`
  if (minute.startsWith('*/')) return `每 ${minute.slice(2)} 分钟`
  const ranged = minute.match(/^(\d+)(?:-\d+)?\/(\d+)$/)
  if (ranged) return `每 ${ranged[2]} 分钟`
  return text
}
</script>

<style scoped>
.mb10 {
  margin-bottom: 10px;
}

.mt6 {
  margin-top: 6px;
}

.mt10 {
  margin-top: 10px;
}

.cookie-entry {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 10px;
}

.collect-nowrap {
  white-space: nowrap;
}

.collect-run-btn {
  min-width: 88px;
}

.metrics-line {
  margin-top: 2px;
  font-size: 12px;
  line-height: 1.4;
}

.collect-table :deep(.el-table__cell) {
  vertical-align: middle;
}

.collect-table :deep(.el-table__body-wrapper) {
  overflow-x: auto;
}

.credential-block {
  margin-top: 16px;
  padding-top: 12px;
  border-top: 1px dashed var(--el-border-color);
}

.credential-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 8px;
}

.credential-title {
  font-weight: 600;
}

.credential-env {
  margin-left: 6px;
  font-size: 12px;
}
</style>
