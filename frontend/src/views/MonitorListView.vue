<template>
  <div class="yq-page">
    <div class="yq-page-header">
      <div>
        <h2 class="yq-page-title">监控列表</h2>
        <p class="yq-page-desc">
          仅展示命中「主体词 + 负面词」的负面舆情 · 当前共 {{ total }} 条有效数据（不含误报与已删除）
        </p>
      </div>
      <div class="yq-toolbar">
        <el-button v-if="userStore.can('collect:import')" :icon="Upload" @click="importVisible = true">批量导入</el-button>
        <el-button v-if="userStore.can('collect:import')" :icon="Connection" @click="openCollectManager">采集管理</el-button>
        <el-button v-if="userStore.can('collect:generate')" :icon="MagicStick" @click="generateVisible = true">模拟造数</el-button>
        <el-button v-if="userStore.can('post:export')" :icon="Download" :loading="exporting" @click="exportPosts">
          导出明细
        </el-button>
      </div>
    </div>

    <!-- 筛选条 -->
    <div class="yq-panel">
      <div class="yq-panel-body yq-toolbar">
        <el-input
          v-model="filters.keyword"
          placeholder="标题 / 正文 / 作者"
          clearable
          style="width: 190px"
          @keyup.enter="reload"
        >
          <template #prefix><el-icon><Search /></el-icon></template>
        </el-input>
        <el-select v-model="filters.platform" placeholder="来源平台" clearable style="width: 130px">
          <el-option v-for="item in options.platforms" :key="item.code" :label="item.name" :value="item.code" />
        </el-select>
        <el-select v-model="filters.subjectId" placeholder="主体词" clearable style="width: 150px">
          <el-option v-for="item in options.subjects" :key="item.id" :label="item.word" :value="item.id" />
        </el-select>
        <el-select v-model="filters.negativeLevel" placeholder="负面等级" clearable style="width: 130px">
          <el-option v-for="item in options.negativeLevels" :key="item" :label="item" :value="item" />
        </el-select>
        <el-select v-model="filters.emotionLevel" placeholder="情绪强度" clearable style="width: 120px">
          <el-option v-for="item in options.emotionLevels" :key="item" :label="item" :value="item" />
        </el-select>
        <el-select v-model="filters.dispatchStatus" placeholder="处置状态" clearable style="width: 130px">
          <el-option v-for="item in options.dispatchStatuses" :key="item.value" :label="item.label" :value="item.value" />
        </el-select>
        <el-slider
          v-model="riskRange"
          range
          :min="0"
          :max="100"
          :step="5"
          style="width: 170px"
          :marks="{ 50: '50', 70: '70', 90: '90' }"
        />
        <el-date-picker
          v-model="dateRange"
          type="datetimerange"
          range-separator="至"
          start-placeholder="开始时间"
          end-placeholder="结束时间"
          value-format="YYYY-MM-DD HH:mm:ss"
          style="width: 340px"
        />
        <el-select v-model="filters.sort" style="width: 150px">
          <el-option v-for="item in options.sorts" :key="item.value" :label="item.label" :value="item.value" />
        </el-select>
        <el-button type="primary" :icon="Search" @click="reload">查询</el-button>
        <el-button :icon="RefreshLeft" @click="resetFilters">重置</el-button>
        <el-switch v-model="filters.includeFalsePositive" active-text="含误报" @change="reload" />
      </div>
    </div>

    <!-- 批量操作条 -->
    <div v-if="selection.length" class="yq-panel batch-bar">
      <div class="yq-panel-body yq-toolbar">
        <span>已选 <strong>{{ selection.length }}</strong> 条</span>
        <el-button v-if="userStore.can('dispatch:create')" type="primary" size="small" @click="batchDispatchVisible = true">
          批量派单
        </el-button>
        <el-button v-if="userStore.can('post:batch')" size="small" @click="batch('ignore')">批量忽略</el-button>
        <el-button v-if="userStore.can('dispatch:archive')" size="small" @click="batch('archive')">批量归档</el-button>
        <el-button v-if="userStore.can('post:false-positive')" size="small" type="warning" plain @click="batchFalsePositive">
          批量标记误报
        </el-button>
        <el-button v-if="userStore.can('post:delete')" size="small" type="danger" plain @click="batch('delete')">批量删除</el-button>
      </div>
    </div>

    <!-- 列表 -->
    <div class="yq-panel">
      <el-table
        v-loading="loading"
        :data="rows"
        size="small"
        border
        row-key="id"
        @selection-change="(rows: any[]) => (selection = rows)"
        @row-click="(row: any) => openPost(row.id)"
        class="clickable-table"
      >
        <el-table-column type="selection" width="42" />
        <el-table-column label="舆情内容" min-width="210">
          <template #default="{ row }">
            <div class="cell-title">{{ row.title || truncate(row.content, 40) }}</div>
            <div class="yq-muted">{{ truncate(row.negativeSummary || row.content, 62) }}</div>
            <div class="cell-terms">
              <el-tag v-for="word in row.matchedWords" :key="word" size="small" type="danger" effect="plain">
                {{ word }}
              </el-tag>
            </div>
          </template>
        </el-table-column>
        <el-table-column label="判定结果" width="205">
          <template #default="{ row }">
            <RiskTags
              :risk-score="row.riskScore"
              :negative-level="row.negativeLevel"
              :is-negative="row.isNegative"
              :emotion-level="row.emotionLevel"
              :spread-trend="row.spreadTrend"
              :dispatch-status="row.dispatchStatus"
              :is-archived="row.isArchived"
            />
          </template>
        </el-table-column>
        <el-table-column label="来源" width="78">
          <template #default="{ row }">{{ platformName(row.platformCode) }}</template>
        </el-table-column>
        <el-table-column width="132">
          <template #header>
            <el-tooltip content="原文链接中文章的发布时间（北京时间）" placement="top">
              <span class="collect-nowrap">发布时间</span>
            </el-tooltip>
          </template>
          <template #default="{ row }">{{ formatDateTime(row.publishTime) }}</template>
        </el-table-column>
        <el-table-column width="132">
          <template #header>
            <el-tooltip content="该条舆情进入本系统的时间（北京时间）" placement="top">
              <span class="collect-nowrap">入库时间</span>
            </el-tooltip>
          </template>
          <template #default="{ row }">
            <span class="yq-muted">{{ formatDateTime(row.collectTime) }}</span>
          </template>
        </el-table-column>
        <el-table-column label="互动" width="96">
          <template #default="{ row }">
            <span class="yq-muted">{{ formatNumber(row.likes) }} / {{ formatNumber(row.comments) }} / {{ formatNumber(row.shares) }}</span>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="106" fixed="right">
          <template #default="{ row }">
            <el-button size="small" link type="primary" @click.stop="openPost(row.id)">详情</el-button>
            <el-button
              v-if="userStore.can('dispatch:create')"
              size="small"
              link
              type="warning"
              @click.stop="quickDispatch(row)"
            >
              派单
            </el-button>
          </template>
        </el-table-column>
        <template #empty>
          <div class="yq-empty">暂无数据，请先「批量导入」或「模拟造数」</div>
        </template>
      </el-table>

      <PagerBar
        v-model:page="page"
        v-model:page-size="pageSize"
        :total="total"
        :page-sizes="PAGE_SIZE_OPTIONS_LARGE"
        :layout="PAGE_LAYOUT_WITH_JUMPER"
        @change="loadPosts"
        @size-change="reload"
      />
    </div>

    <!-- 详情抽屉 -->
    <PostDetailDrawer v-model="detailVisible" :post-id="currentPostId" @changed="reload" />

    <!-- 导入弹窗 -->
    <el-dialog v-model="importVisible" title="批量导入舆情数据" width="560px">
      <el-alert type="info" :closable="false" class="mb10">
        <template #title>
          支持 CSV / Excel；必填列「内容/正文」；列名可用中文（标题、内容、作者、平台、链接、发布时间、点赞、评论、转发）
        </template>
      </el-alert>
      <el-upload
        drag
        :auto-upload="false"
        :limit="1"
        :on-change="onFileChange"
        :file-list="fileList"
        accept=".csv,.xlsx,.xls,.txt"
      >
        <el-icon class="el-icon--upload"><UploadFilled /></el-icon>
        <div class="el-upload__text">拖拽文件到此处，或<em>点击选择</em></div>
        <template #tip>
          <div class="yq-muted">
            单文件 ≤ {{ limits.maxFileMB }}MB，行数 ≤ {{ limits.maxRows }}；
            超过 {{ limits.asyncThresholdRows }} 行自动转异步任务，可在下方任务列表查看进度
          </div>
        </template>
      </el-upload>
      <div class="yq-toolbar mt10">
        <el-checkbox v-model="dryRun">仅校验不入库（预检）</el-checkbox>
        <el-button type="primary" :loading="importing" :disabled="!selectedFile" @click="submitImport">
          开始导入
        </el-button>
        <el-button @click="loadTasks">刷新任务列表</el-button>
      </div>

      <el-table :data="tasks" size="small" class="mt10" max-height="220">
        <el-table-column prop="fileName" label="文件 / 任务" min-width="150" show-overflow-tooltip />
        <el-table-column prop="status" label="状态" width="90">
          <template #default="{ row }">
            <el-tag size="small" :type="statusType(row.status)">{{ row.status }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="进度" width="120">
          <template #default="{ row }">
            <el-progress :percentage="row.progress" :stroke-width="6" />
          </template>
        </el-table-column>
        <el-table-column label="成功/未命中/失败/重复" width="170">
          <template #default="{ row }">
            <span class="yq-muted">{{ row.success }} / {{ row.unmatched }} / {{ row.failed }} / {{ row.duplicated }}</span>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="110">
          <template #default="{ row }">
            <el-button v-if="row.failed > 0" size="small" link type="primary" @click="downloadErrors(row.id)">
              错误明细
            </el-button>
          </template>
        </el-table-column>
      </el-table>
    </el-dialog>

    <!-- 模拟造数弹窗 -->
    <el-dialog v-model="generateVisible" title="模拟造数（演示与验收）" width="460px">
      <el-form label-width="100px">
        <el-form-item label="生成条数">
          <el-input-number v-model="generateForm.count" :min="1" :max="50000" :step="50" />
        </el-form-item>
        <el-form-item label="时间跨度">
          <el-input-number v-model="generateForm.daySpan" :min="1" :max="90" /> 天
        </el-form-item>
        <el-form-item label="负面比例">
          <el-slider v-model="generateForm.negativeRatio" :min="0" :max="1" :step="0.05" show-input />
          <div class="yq-muted">其余为正向样本，用于验证「只让负面词入库」过滤效果</div>
        </el-form-item>
        <el-form-item label="限定主体词">
          <el-select v-model="generateForm.subjectId" clearable placeholder="全部主体词" style="width: 100%">
            <el-option v-for="item in options.subjects" :key="item.id" :label="item.word" :value="item.id" />
          </el-select>
        </el-form-item>
        <el-form-item label="同步返回">
          <el-switch v-model="generateForm.synchronous" />
          <span class="yq-muted">建议小数据量开启，便于立即查看结果</span>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="generateVisible = false">取消</el-button>
        <el-button type="primary" :loading="generating" @click="submitGenerate">开始生成</el-button>
      </template>
    </el-dialog>

    <!-- 采集管理弹窗 -->
    <el-dialog v-model="collectManagerVisible" title="采集管理（爬虫）" width="min(900px, 94vw)">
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
      <el-table
        :data="adapters"
        v-loading="adaptersLoading"
        size="small"
        class="collect-table"
      >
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
            <el-tag v-if="row.lastStatus" :type="statusTagType(row.lastStatus)" size="small">{{ row.lastStatus }}</el-tag>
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

    <!-- v1.32 可视化 Cookie 管理 -->
    <CookieManagerDialog v-model="cookieManagerVisible" />

    <!-- 批量派单 -->
    <el-dialog v-model="batchDispatchVisible" title="批量派单" width="460px">
      <el-form label-width="90px">
        <el-form-item label="责任部门" required>
          <el-select v-model="dispatchForm.dept" style="width: 100%">
            <el-option v-for="dept in DEPT_OPTIONS" :key="dept" :label="dept" :value="dept" />
          </el-select>
        </el-form-item>
        <el-form-item label="优先级">
          <el-radio-group v-model="dispatchForm.priority">
            <el-radio v-for="item in PRIORITY_OPTIONS" :key="item.value" :value="item.value">{{ item.label }}</el-radio>
          </el-radio-group>
        </el-form-item>
        <el-form-item label="备注">
          <el-input v-model="dispatchForm.remark" type="textarea" :rows="3" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="batchDispatchVisible = false">取消</el-button>
        <el-button type="primary" :loading="dispatching" @click="submitBatchDispatch">确认派单</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { useRoute } from 'vue-router'
import { ElMessage, ElMessageBox, type UploadFile } from 'element-plus'
import { Connection, Download, MagicStick, RefreshLeft, Search, Upload, UploadFilled } from '@element-plus/icons-vue'

import { collectApi, dispatchApi, postApi } from '@/api'
import CookieManagerDialog from '@/components/CookieManagerDialog.vue'
import PagerBar from '@/components/PagerBar.vue'
import PostDetailDrawer from '@/components/PostDetailDrawer.vue'
import RiskTags from '@/components/RiskTags.vue'
import { usePagedList } from '@/composables/usePagedList'
import { usePlatformOptions } from '@/composables/usePlatformOptions'
import { usePostDetail } from '@/composables/usePostDetail'
import { useUserStore } from '@/stores/user'
import {
  DEPT_OPTIONS,
  PAGE_LAYOUT_WITH_JUMPER,
  PAGE_SIZE_OPTIONS_LARGE,
  PRIORITY_OPTIONS,
} from '@/utils/constants'
import { formatDateTime, formatNumber, truncate } from '@/utils/format'

const route = useRoute()
const userStore = useUserStore()
// 来源列展示中文平台名，字典复用筛选条件下拉已拉取的平台列表
const { seed: seedPlatforms, load: loadPlatforms, platformName } = usePlatformOptions()

const exporting = ref(false)
const importing = ref(false)
const generating = ref(false)
const dispatching = ref(false)

const selection = ref<Record<string, any>[]>([])
const riskRange = ref<[number, number]>([0, 100])
const dateRange = ref<[string, string] | null>(null)

const filters = reactive<Record<string, any>>({
  keyword: '',
  platform: '',
  subjectId: null,
  negativeLevel: '',
  emotionLevel: '',
  dispatchStatus: '',
  sort: 'risk_desc',
  includeFalsePositive: false,
})

const options = reactive<Record<string, any>>({
  platforms: [],
  subjects: [],
  negativeLevels: [],
  emotionLevels: [],
  dispatchStatuses: [],
  sorts: [],
})

const limits = reactive<Record<string, number>>({ maxFileMB: 20, maxRows: 100000, asyncThresholdRows: 2000 })

const { detailVisible, currentPostId, openPost } = usePostDetail()
const importVisible = ref(false)
const generateVisible = ref(false)
const batchDispatchVisible = ref(false)
const selectedFile = ref<File | null>(null)
const fileList = ref<UploadFile[]>([])
const dryRun = ref(false)
const tasks = ref<Record<string, any>[]>([])

const generateForm = reactive({ count: 200, daySpan: 14, negativeRatio: 0.7, subjectId: null as number | null, synchronous: true })
const dispatchForm = reactive({ dept: '后勤部', priority: 'normal', remark: '' })

// ---- 采集管理（爬虫）----
const collectManagerVisible = ref(false)
const adaptersLoading = ref(false)
const runningCode = ref('')
const adapters = ref<Record<string, any>[]>([])

// v1.31：采集凭据（第三方 Cookie）健康状态
const credentials = ref<Record<string, any>[]>([])
const probing = ref(false)

// v1.32：可视化 Cookie 管理
const cookieManagerVisible = ref(false)

async function openCollectManager() {
  collectManagerVisible.value = true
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

async function toggleAdapter(row: Record<string, any>, enabled: boolean) {
  const updated = await collectApi.scheduleAdapter(row.code, enabled)
  row.isEnabled = updated.isEnabled
  ElMessage.success(enabled ? `已开启「${row.name}」定时自动采集（${formatCron(row.cronExpr)}）` : `已停用「${row.name}」定时自动采集`)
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
      await openCollectManager()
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
        (task.alerts ? `，触发预警 ${task.alerts} 条` : '')
      )
    } else {
      ElMessage.warning(
        `「${row.name}」采集完成：抓取 ${fetched} 条，均未命中「主体词+负面词」，本次入库 0 条` +
        (unmatched ? `（过滤 ${unmatched} 条）` : '')
      )
    }
    const metrics = task.metrics as Record<string, any> | undefined
    if (Number(metrics?.blocked ?? 0) > 0) {
      ElMessage.warning(`「${row.name}」命中风控已熔断本轮，请降低频率或更新 Cookie 后重试`)
    }
    await openCollectManager()
  } finally {
    runningCode.value = ''
  }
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
  if (ranged) return `每小时 :${ranged[1].padStart(2, '0')} 起，每 ${ranged[2]} 分钟`
  return text
}

function formatDuration(ms?: number): string {
  const value = Number(ms ?? 0)
  if (!value || value < 0) return '—'
  if (value < 1000) return `${value}ms`
  return `${(value / 1000).toFixed(1)}s`
}

function statusTagType(status: string) {
  if (status === 'success') return 'success'
  if (status === 'failed') return 'danger'
  if (status === 'running') return 'primary'
  if (status === 'timeout') return 'warning'
  return 'info'
}

function buildParams(): Record<string, unknown> {
  const params: Record<string, unknown> = {
    sort: filters.sort,
    riskMin: riskRange.value[0],
    riskMax: riskRange.value[1],
    includeFalsePositive: filters.includeFalsePositive,
  }
  if (filters.keyword) params.keyword = filters.keyword
  if (filters.platform) params.platform = filters.platform
  if (filters.subjectId) params.subjectId = filters.subjectId
  if (filters.negativeLevel) params.negativeLevel = filters.negativeLevel
  if (filters.emotionLevel) params.emotionLevel = filters.emotionLevel
  if (filters.dispatchStatus) params.dispatchStatus = filters.dispatchStatus
  if (dateRange.value) {
    params.startTime = dateRange.value[0]
    params.endTime = dateRange.value[1]
  }
  if (route.query.eventId) params.eventId = route.query.eventId
  return params
}

const { rows, total, page, pageSize, loading, load: loadPosts, reload } = usePagedList({
  fetcher: (params) => postApi.list(params),
  params: buildParams,
})

function resetFilters() {
  filters.keyword = ''
  filters.platform = ''
  filters.subjectId = null
  filters.negativeLevel = ''
  filters.emotionLevel = ''
  filters.dispatchStatus = ''
  filters.sort = 'risk_desc'
  filters.includeFalsePositive = false
  riskRange.value = [0, 100]
  dateRange.value = null
  reload()
}

async function loadOptions() {
  try {
    const [filterOptions, template] = await Promise.all([postApi.filterOptions(), collectApi.templates()])
    Object.assign(options, filterOptions)
    Object.assign(limits, (template as Record<string, any>).limits ?? {})
    seedPlatforms(options.platforms as Record<string, any>[])
  } catch {
    /* 忽略 */
  }
  await loadPlatforms()
}

function quickDispatch(row: Record<string, any>) {
  selection.value = [row]
  batchDispatchVisible.value = true
}

async function submitBatchDispatch() {
  const ids = selection.value.map((item) => item.id as number)
  if (!ids.length) return
  dispatching.value = true
  try {
    const result = await dispatchApi.create({
      postIds: ids,
      dept: dispatchForm.dept,
      priority: dispatchForm.priority,
      remark: dispatchForm.remark || '批量派单',
    })
    const failed = result.failedItems as { id: number; reason: string }[]
    ElMessage.success(`派单成功 ${(result.successIds as number[]).length} 条${failed.length ? `，失败 ${failed.length} 条` : ''}`)
    if (failed.length) {
      ElMessageBox.alert(
        failed.map((item) => `#${item.id}：${item.reason}`).join('<br/>'),
        '部分派单未成功',
        { dangerouslyUseHTMLString: true },
      )
    }
    batchDispatchVisible.value = false
    await loadPosts()
  } finally {
    dispatching.value = false
  }
}

async function batch(action: string) {
  const ids = selection.value.map((item) => item.id as number)
  if (!ids.length) return
  const labels: Record<string, string> = {
    ignore: '批量忽略',
    delete: '批量删除（移入回收站）',
    archive: '批量归档',
  }
  await ElMessageBox.confirm(`确认对选中的 ${ids.length} 条执行「${labels[action] ?? action}」？`, '操作确认', {
    type: 'warning',
  })
  const result = await postApi.batch({ action, ids, payload: { remark: labels[action] ?? action } })
  const failed = result.failedItems as { id: number; reason: string }[]
  ElMessage.success(`成功 ${(result.successIds as number[]).length} 条${failed.length ? `，失败 ${failed.length} 条` : ''}`)
  if (failed.length) {
    ElMessageBox.alert(failed.map((item) => `#${item.id}：${item.reason}`).join('<br/>'), '部分操作未成功', {
      dangerouslyUseHTMLString: true,
    })
  }
  await loadPosts()
}

async function batchFalsePositive() {
  const ids = selection.value.map((item) => item.id as number)
  if (!ids.length) return
  const { value } = await ElMessageBox.prompt('请填写误报原因（将进入反馈池用于模型调优）', '批量标记误报', {
    inputValidator: (input) => (input && input.length >= 2 ? true : '请填写至少 2 个字的原因'),
  })
  const result = await postApi.batch({ action: 'false-positive', ids, payload: { reason: value } })
  ElMessage.success(`已标记误报 ${(result.successIds as number[]).length} 条，相关预警已撤回`)
  await loadPosts()
}

async function exportPosts() {
  exporting.value = true
  try {
    const task = await postApi.exportPosts({ fileFormat: 'xlsx', postLimit: 1000, filters: buildParams() })
    ElMessage.success(`导出任务已创建（任务号 ${task.id}），可在「报表中心」下载`)
  } finally {
    exporting.value = false
  }
}

function onFileChange(file: UploadFile) {
  selectedFile.value = (file.raw as File) ?? null
  fileList.value = [file]
}

async function submitImport() {
  if (!selectedFile.value) return
  importing.value = true
  try {
    const task = await collectApi.import(selectedFile.value, { dryRun: dryRun.value })
    ElMessage.success(dryRun.value ? '预检完成，请查看错误明细' : `导入任务已创建（任务号 ${task.id}）`)
    await loadTasks()
    if (!dryRun.value) await loadPosts()
  } finally {
    importing.value = false
  }
}

async function loadTasks() {
  const data = await collectApi.listTasks({ pageSize: 10 })
  tasks.value = data.items as Record<string, any>[]
}

async function downloadErrors(id: number) {
  await collectApi.downloadErrors(id)
}

async function submitGenerate() {
  generating.value = true
  try {
    const task = await collectApi.generate({ ...generateForm })
    ElMessage.success(`造数完成：入库 ${task.success} 条，未命中 ${task.unmatched} 条，触发预警 ${task.alerts} 条`)
    generateVisible.value = false
    await loadPosts()
  } finally {
    generating.value = false
  }
}

function statusType(status: string) {
  if (status === 'success') return 'success'
  if (status === 'failed') return 'danger'
  if (status === 'partial') return 'warning'
  return 'info'
}

onMounted(async () => {
  await loadOptions()
  await loadPosts()
})
</script>

<style scoped>
.mt10 {
  margin-top: 10px;
}

.mb10 {
  margin-bottom: 10px;
}

.batch-bar {
  margin-top: 12px;
}

.cell-title {
  font-weight: 600;
  font-size: 13px;
}

.cell-terms {
  margin-top: 4px;
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
}

.clickable-table :deep(.el-table__row) {
  cursor: pointer;
}

/* 采集管理表格：避免时间/表达式折行导致行高不一致，按钮不被横向滚动遮挡 */
.collect-nowrap {
  white-space: nowrap;
}

.collect-run-btn {
  min-width: 88px;
}

/* 采集指标摘要（抓取/入库/风控/耗时）：与主行区分层级，不抢视线 */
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

/* v1.32 Cookie 管理入口：与适配器列表分离，避免误以为「在采集表格里编辑」 */
.cookie-entry {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 10px;
}

/* v1.31 采集凭据健康区块：与适配器列表视觉分层，提示「这是另一类需要人工维护的配置」 */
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
  font-size: 13px;
}

.credential-env {
  margin-left: 6px;
  padding: 0 4px;
  border-radius: 3px;
  background: var(--el-fill-color-light);
  font-size: 12px;
}

.mt6 {
  margin-top: 6px;
}
</style>
