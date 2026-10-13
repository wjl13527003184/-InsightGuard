<template>
  <div class="yq-page">
    <div class="yq-page-header">
      <div>
        <h2 class="yq-page-title">预警中心</h2>
        <p class="yq-page-desc">
          分级预警 · 静默期防轰炸（默认 {{ overview.silenceMinutes ?? 30 }} 分钟）· 值班轮询与兜底接警
        </p>
      </div>
      <div class="yq-toolbar">
        <el-radio-group v-model="days" size="small" @change="loadOverview">
          <el-radio-button :value="1">今日</el-radio-button>
          <el-radio-button :value="7">近 7 天</el-radio-button>
          <el-radio-button :value="30">近 30 天</el-radio-button>
        </el-radio-group>
        <el-button size="small" :icon="Refresh" :loading="loading.overview" @click="loadOverview">刷新概览</el-button>
      </div>
    </div>

    <div class="yq-grid yq-grid-4">
      <StatCard label="预警总数" :value="overview.total ?? 0" icon="Bell" color="#2b6cb0" :hint="`近 ${days} 天`" />
      <StatCard label="待确认" :value="overview.pending ?? 0" icon="Clock" color="#E6A23C" hint="需值班人确认" />
      <StatCard label="等级分布 低/中/高" :value="levelSummary" icon="Histogram" color="#F56C6C" hint="按分级规则命中" />
      <StatCard label="通知发送失败" :value="overview.failedSends ?? 0" icon="Warning" color="#C0302B" hint="可在发送记录中重试" />
    </div>

    <div class="yq-panel mt14">
      <div class="yq-panel-title">
        <span>当前值班人</span>
        <el-tag v-if="duty.fallback" size="small" type="warning" effect="plain">无当班记录，已启用兜底接警人</el-tag>
        <el-tag v-else size="small" type="success" effect="plain">按值班表轮值中</el-tag>
      </div>
      <div class="yq-panel-body">
        <el-descriptions :column="descColumns" border size="small">
          <el-descriptions-item label="接收人">
            {{ dutyUserLabel }}
          </el-descriptions-item>
          <el-descriptions-item label="联系电话">{{ duty.phone || '-' }}</el-descriptions-item>
          <el-descriptions-item label="责任部门">{{ duty.dept || '-' }}</el-descriptions-item>
          <el-descriptions-item label="兜底策略">
            {{ duty.fallback ? '当班无人时自动由兜底值班人接警（EDGE-014）' : '按值班表正常轮值' }}
          </el-descriptions-item>
        </el-descriptions>
      </div>
    </div>

    <el-tabs v-model="activeTab" class="mt14" @tab-change="onTabChange">
      <el-tab-pane label="预警列表" name="list">
        <div class="yq-panel">
          <div class="yq-panel-body yq-toolbar">
            <el-select v-model="listFilters.level" placeholder="预警等级" clearable style="width: 130px">
              <el-option v-for="(item, code) in ALERT_LEVEL" :key="code" :label="item.label" :value="code" />
            </el-select>
            <el-select v-model="listFilters.status" placeholder="预警状态" clearable style="width: 130px">
              <el-option v-for="(item, code) in ALERT_STATUS" :key="code" :label="item.label" :value="code" />
            </el-select>
            <el-input-number v-model="listFilters.days" :min="1" :max="90" size="small" style="width: 120px" />
            <span class="yq-muted">天内</span>
            <el-switch v-model="listFilters.mine" active-text="只看分派给我的" @change="reloadList" />
            <el-button type="primary" :icon="Search" @click="reloadList">查询</el-button>
          </div>
        </div>

        <div class="yq-panel table-scroll">
          <el-table v-loading="loading.list" :data="alerts" size="small" border row-key="id" class="wide-table">
            <el-table-column label="等级" width="110">
              <template #default="{ row }">
                <el-tag size="small" effect="dark" :color="ALERT_LEVEL[row.level]?.color">
                  {{ ALERT_LEVEL[row.level]?.label || row.level }}
                </el-tag>
              </template>
            </el-table-column>
            <el-table-column label="风险分" width="86">
              <template #default="{ row }">
                <span :style="{ color: riskColor(row.riskScore), fontWeight: 600 }">{{ row.riskScore }}</span>
              </template>
            </el-table-column>
            <el-table-column label="预警标题" min-width="240" show-overflow-tooltip>
              <template #default="{ row }">
                <div class="cell-title">{{ row.title || '-' }}</div>
                <div class="yq-muted">平台 {{ row.platformCode || '-' }} · 舆情 #{{ row.postId }}</div>
              </template>
            </el-table-column>
            <el-table-column label="状态" width="100">
              <template #default="{ row }">
                <el-tag size="small" :type="statusType(row.status)">{{ ALERT_STATUS[row.status]?.label || row.status }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column label="通知渠道" min-width="170">
              <template #default="{ row }">
                <span v-if="!row.channels?.length" class="yq-muted">-</span>
                <span v-else class="channel-tags">
                  <el-tag v-for="code in row.channels" :key="code" size="small" effect="plain">
                    {{ CHANNEL_LABELS[code] || code }}
                  </el-tag>
                </span>
              </template>
            </el-table-column>
            <el-table-column label="静默截止" width="150">
              <template #default="{ row }">{{ formatDateTime(row.silentUntil) }}</template>
            </el-table-column>
            <el-table-column label="创建时间" width="150">
              <template #default="{ row }">{{ formatDateTime(row.createdAt) }}</template>
            </el-table-column>
            <el-table-column label="操作" width="200" fixed="right">
              <template #default="{ row }">
                <el-button
                  v-if="userStore.can('alert:ack') && row.status !== 'revoked' && row.status !== 'handled'"
                  size="small"
                  link
                  type="primary"
                  @click="openAck(row)"
                >
                  确认 / 处理
                </el-button>
                <el-button size="small" link @click="openNotifications(row)">发送记录</el-button>
              </template>
            </el-table-column>
            <template #empty>
              <div class="yq-empty">暂无预警数据（风险分达到 50 以上才会触发预警）</div>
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
              @size-change="reloadList"
              @current-change="loadList"
            />
          </div>
        </div>
      </el-tab-pane>

      <el-tab-pane label="分级规则" name="rules">
        <div class="yq-panel">
          <div class="yq-panel-title">
            <span>分级预警规则</span>
            <div class="yq-toolbar">
              <el-button size="small" :loading="loading.rules" @click="loadRules">刷新</el-button>
              <el-button v-if="canEditRules" size="small" @click="resetRules">重置</el-button>
              <el-button v-if="canEditRules" size="small" type="primary" :loading="savingRules" @click="saveRules">
                保存
              </el-button>
            </div>
          </div>
          <div class="yq-panel-body">
            <el-alert
              class="mb10"
              type="info"
              :closable="false"
              show-icon
              title="区间必须从 0 开始、连续且互不重叠，仅最高档允许闭区间（如 0≤x<50 / 50≤x<90 / 90≤x≤100）"
            />
            <div class="table-scroll">
              <el-table v-loading="loading.rules" :data="ruleRows" size="small" border class="wide-table">
                <el-table-column label="档位" width="120">
                  <template #default="{ row }">
                    <el-tag size="small" effect="dark" :color="ALERT_LEVEL[row.level]?.color">
                      {{ row.levelName || ALERT_LEVEL[row.level]?.label || row.level }}
                    </el-tag>
                  </template>
                </el-table-column>
                <el-table-column label="最低分（含）" width="150">
                  <template #default="{ row }">
                    <el-input-number v-model="row.minScore" :min="0" :max="100" size="small" :disabled="!canEditRules" />
                  </template>
                </el-table-column>
                <el-table-column label="最高分" width="150">
                  <template #default="{ row }">
                    <el-input-number v-model="row.maxScore" :min="0" :max="100" size="small" :disabled="!canEditRules" />
                  </template>
                </el-table-column>
                <el-table-column label="闭区间" width="100">
                  <template #default="{ row }">
                    <el-switch v-model="row.maxInclusive" :disabled="!canEditRules" />
                  </template>
                </el-table-column>
                <el-table-column label="通知渠道" min-width="300">
                  <template #default="{ row }">
                    <el-checkbox-group v-model="row.channels" size="small" :disabled="!canEditRules">
                      <el-checkbox v-for="(label, code) in CHANNEL_LABELS" :key="code" :value="code">{{ label }}</el-checkbox>
                    </el-checkbox-group>
                  </template>
                </el-table-column>
                <el-table-column label="静默(分钟)" width="150">
                  <template #default="{ row }">
                    <el-input-number v-model="row.silenceMinutes" :min="1" :max="1440" size="small" :disabled="!canEditRules" />
                  </template>
                </el-table-column>
                <el-table-column label="启用" width="90">
                  <template #default="{ row }">
                    <el-switch v-model="row.isEnabled" :disabled="!canEditRules" />
                  </template>
                </el-table-column>
              </el-table>
            </div>
          </div>
        </div>
      </el-tab-pane>

      <el-tab-pane label="值班表" name="duty">
        <div class="yq-panel">
          <div class="yq-panel-title">
            <span>值班表（未来 14 天）</span>
            <div class="yq-toolbar">
              <el-button size="small" :loading="loading.duty" @click="loadDuty">刷新</el-button>
              <el-button v-if="canEditDuty" size="small" type="primary" @click="openDutyDialog()">新增值班</el-button>
            </div>
          </div>
          <div class="yq-panel-body table-scroll">
            <el-table v-loading="loading.duty" :data="dutyRows" size="small" border class="wide-table">
              <el-table-column prop="dutyDate" label="值班日期" width="130" />
              <el-table-column label="班次" width="150">
                <template #default="{ row }">{{ row.startTime }} ~ {{ row.endTime }}</template>
              </el-table-column>
              <el-table-column label="值班人" width="160">
                <template #default="{ row }">{{ row.userName || (row.userId ? `用户 #${row.userId}` : '-') }}</template>
              </el-table-column>
              <el-table-column prop="phone" label="电话" width="140" />
              <el-table-column prop="dept" label="部门" width="110" />
              <el-table-column label="节假日" width="100">
                <template #default="{ row }">
                  <el-tag size="small" :type="row.isHoliday ? 'warning' : 'info'" effect="plain">
                    {{ row.isHoliday ? '是' : '否' }}
                  </el-tag>
                </template>
              </el-table-column>
              <el-table-column label="类型" width="100">
                <template #default="{ row }">
                  <el-tag size="small" :type="row.isBackup ? 'success' : 'primary'" effect="plain">
                    {{ row.isBackup ? '兜底' : '主班' }}
                  </el-tag>
                </template>
              </el-table-column>
              <el-table-column v-if="canEditDuty" label="操作" width="140" fixed="right">
                <template #default="{ row }">
                  <el-button size="small" link type="primary" @click="openDutyDialog(row)">编辑</el-button>
                  <el-button size="small" link type="danger" @click="removeDuty(row)">删除</el-button>
                </template>
              </el-table-column>
              <template #empty>
                <div class="yq-empty">暂无值班安排，出现预警时将使用兜底接警人</div>
              </template>
            </el-table>
          </div>
        </div>
      </el-tab-pane>

      <el-tab-pane label="通道测试" name="test">
        <div class="yq-grid yq-grid-2">
          <div class="yq-panel">
            <div class="yq-panel-title">发送测试通知</div>
            <div class="yq-panel-body">
              <el-form label-width="90px">
                <el-form-item label="通知渠道">
                  <el-checkbox-group v-model="testChannels" :disabled="!canEditDuty">
                    <el-checkbox v-for="(label, code) in CHANNEL_LABELS" :key="code" :value="code">{{ label }}</el-checkbox>
                  </el-checkbox-group>
                </el-form-item>
                <el-form-item label="通知标题">
                  <el-input v-model="testTitle" />
                </el-form-item>
                <el-form-item>
                  <el-button v-if="canEditDuty" type="primary" :loading="loading.test" @click="runTest">发送测试</el-button>
                  <span class="yq-muted tip">未配置真实网关时返回模拟发送结果（isSimulated = true）</span>
                </el-form-item>
              </el-form>

              <el-table v-loading="loading.test" :data="testResults" size="small" border>
                <el-table-column label="渠道" width="90">
                  <template #default="{ row }">{{ CHANNEL_LABELS[row.channel] || row.channel }}</template>
                </el-table-column>
                <el-table-column prop="target" label="目标" min-width="150" show-overflow-tooltip />
                <el-table-column label="结果" width="100">
                  <template #default="{ row }">
                    <el-tag size="small" :type="row.status === 'success' ? 'success' : 'danger'" effect="plain">
                      {{ row.status === 'success' ? '成功' : '失败' }}
                    </el-tag>
                  </template>
                </el-table-column>
                <el-table-column label="模拟" width="90">
                  <template #default="{ row }">
                    <el-tag v-if="row.isSimulated" size="small" type="info" effect="plain">模拟</el-tag>
                    <span v-else class="yq-muted">真实</span>
                  </template>
                </el-table-column>
                <el-table-column prop="errorMsg" label="备注" min-width="180" show-overflow-tooltip />
                <template #empty><div class="yq-empty">尚未发起测试</div></template>
              </el-table>
            </div>
          </div>

          <div class="yq-panel">
            <div class="yq-panel-title">
              <span>当前通道配置（只读，密钥已掩码）</span>
              <el-button size="small" :loading="loading.config" @click="loadConfigs">刷新</el-button>
            </div>
            <div class="yq-panel-body" v-loading="loading.config">
              <el-descriptions title="短信通道" :column="1" border size="small" class="mb10">
                <el-descriptions-item v-for="item in smsConfigs" :key="String(item.configKey)" :label="String(item.configKey)">
                  {{ item.configValue }} <span class="yq-muted">{{ item.description || '' }}</span>
                </el-descriptions-item>
              </el-descriptions>
              <el-descriptions title="邮件通道" :column="1" border size="small">
                <el-descriptions-item v-for="item in emailConfigs" :key="String(item.configKey)" :label="String(item.configKey)">
                  {{ item.configValue }} <span class="yq-muted">{{ item.description || '' }}</span>
                </el-descriptions-item>
              </el-descriptions>
              <div v-if="!smsConfigs.length && !emailConfigs.length" class="yq-empty">暂无通道配置或无权查看</div>
            </div>
          </div>
        </div>
      </el-tab-pane>
    </el-tabs>

    <el-dialog v-model="ackVisible" title="确认 / 处理预警" width="440px">
      <el-form label-width="90px">
        <el-form-item label="处置动作">
          <el-radio-group v-model="ackForm.status">
            <el-radio value="acked">确认收到</el-radio>
            <el-radio value="handled">标记已处理</el-radio>
          </el-radio-group>
        </el-form-item>
        <el-form-item label="备注">
          <el-input v-model="ackForm.remark" type="textarea" :rows="3" placeholder="例如：已电话通知后勤负责人处置" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="ackVisible = false">取消</el-button>
        <el-button type="primary" :loading="savingAck" @click="submitAck">提交</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="dutyVisible" :title="dutyForm.id ? '编辑值班' : '新增值班'" width="460px">
      <el-form label-width="90px">
        <el-form-item label="值班日期" required>
          <el-date-picker v-model="dutyForm.dutyDate" type="date" value-format="YYYY-MM-DD" style="width: 100%" />
        </el-form-item>
        <el-form-item label="班次" required>
          <el-time-picker v-model="dutyForm.startTime" format="HH:mm" value-format="HH:mm" placeholder="开始" style="width: 46%" />
          <span class="yq-muted" style="margin: 0 6px">~</span>
          <el-time-picker v-model="dutyForm.endTime" format="HH:mm" value-format="HH:mm" placeholder="结束" style="width: 46%" />
        </el-form-item>
        <el-form-item label="值班人" required>
          <el-select
            v-model="dutyForm.userId"
            filterable
            placeholder="选择值班人"
            style="width: 100%"
            @change="onDutyUserChange"
          >
            <el-option
              v-for="item in users"
              :key="item.id"
              :label="`${item.nickname || item.username}（${item.dept || '-'}）`"
              :value="item.id"
            />
          </el-select>
          <div v-if="!users.length" class="yq-muted">无法获取用户列表时可先手动填写用户 ID</div>
          <el-input-number v-if="!users.length" v-model="dutyForm.userId" :min="1" style="margin-top: 6px" />
        </el-form-item>
        <el-form-item label="联系电话">
          <el-input v-model="dutyForm.phone" />
        </el-form-item>
        <el-form-item label="部门">
          <el-input v-model="dutyForm.dept" />
        </el-form-item>
        <el-form-item label="节假日">
          <el-switch v-model="dutyForm.isHoliday" />
        </el-form-item>
        <el-form-item label="兜底值班">
          <el-switch v-model="dutyForm.isBackup" />
          <span class="yq-muted">开启后作为无当班记录时的兜底接警人</span>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dutyVisible = false">取消</el-button>
        <el-button type="primary" :loading="loading.duty" @click="submitDuty">保存</el-button>
      </template>
    </el-dialog>

    <el-drawer v-model="notifyVisible" :size="drawerSize" title="通知发送记录" destroy-on-close>
      <div class="yq-panel-body">
        <div class="yq-muted mb10">预警 #{{ notifyRow?.id }} · {{ notifyRow?.title || '-' }}</div>
        <el-table v-loading="loading.notify" :data="notifications" size="small" border>
          <el-table-column label="渠道" width="90">
            <template #default="{ row }">{{ CHANNEL_LABELS[row.channel] || row.channel }}</template>
          </el-table-column>
          <el-table-column prop="target" label="目标" min-width="140" show-overflow-tooltip />
          <el-table-column label="状态" width="100">
            <template #default="{ row }">
              <el-tag size="small" :type="row.status === 'success' ? 'success' : 'danger'" effect="plain">
                {{ row.status === 'success' ? '成功' : '失败' }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column label="模拟" width="80">
            <template #default="{ row }">
              <el-tag v-if="row.isSimulated" size="small" type="info" effect="plain">模拟</el-tag>
              <span v-else class="yq-muted">真实</span>
            </template>
          </el-table-column>
          <el-table-column prop="errorMsg" label="备注" min-width="140" show-overflow-tooltip />
          <el-table-column label="操作" width="90">
            <template #default="{ row }">
              <el-button
                v-if="userStore.can('alert:log') && row.status === 'failed'"
                size="small"
                link
                type="primary"
                :loading="retrying === row.channel"
                @click="retryNotification(row)"
              >
                重试
              </el-button>
            </template>
          </el-table-column>
          <template #empty><div class="yq-empty">暂无发送记录</div></template>
        </el-table>
      </div>
    </el-drawer>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Refresh, Search } from '@element-plus/icons-vue'

import { alertApi, systemApi } from '@/api'
import StatCard from '@/components/StatCard.vue'
import { useUserStore } from '@/stores/user'
import { ALERT_LEVEL, ALERT_STATUS, CHANNEL_LABELS } from '@/utils/constants'
import { formatDateTime, riskColor } from '@/utils/format'

const userStore = useUserStore()

const activeTab = ref('list')
const days = ref(7)
const page = ref(1)
const pageSize = ref(20)
const total = ref(0)

const loading = reactive({ overview: false, list: false, rules: false, duty: false, notify: false, test: false, config: false })
const savingRules = ref(false)
const savingAck = ref(false)
const retrying = ref('')

const overview = ref<Record<string, any>>({})
const alerts = ref<Record<string, any>[]>([])
const ruleRows = ref<Record<string, any>[]>([])
const originalRules = ref<Record<string, any>[]>([])
const dutyRows = ref<Record<string, any>[]>([])
const users = ref<Record<string, any>[]>([])
const notifications = ref<Record<string, any>[]>([])
const testResults = ref<Record<string, any>[]>([])
const smsConfigs = ref<Record<string, any>[]>([])
const emailConfigs = ref<Record<string, any>[]>([])

const ackVisible = ref(false)
const ackRow = ref<Record<string, any> | null>(null)
const ackForm = reactive({ status: 'acked', remark: '' })

const notifyVisible = ref(false)
const notifyRow = ref<Record<string, any> | null>(null)

const dutyVisible = ref(false)
const dutyForm = reactive<any>({
  id: null,
  dutyDate: '',
  startTime: '09:00',
  endTime: '18:00',
  userId: null,
  phone: '',
  dept: '',
  isHoliday: false,
  isBackup: false,
})

const testChannels = ref<string[]>(['message'])
const testTitle = ref('舆情预警通道连通性测试')

const loadedTabs = reactive<Record<string, boolean>>({ list: true, rules: false, duty: false, test: false })
const listFilters = reactive({ level: '', status: '', mine: false, days: 7 })

const canEditRules = computed(() => userStore.can('alert:rule'))
const canEditDuty = computed(() => userStore.can('alert:duty'))
const descColumns = computed(() => (window.innerWidth < 768 ? 1 : 4))
const drawerSize = computed(() => (window.innerWidth < 768 ? '100%' : '58%'))
const duty = computed<Record<string, any>>(() => (overview.value.currentDuty ?? {}) as Record<string, any>)
const dutyUserLabel = computed(() => {
  const id = duty.value.userId
  if (!id) return '-'
  const matched = users.value.find((item) => item.id === id)
  return matched ? `${matched.nickname || matched.username}（#${id}）` : `用户 #${id}`
})
const levelSummary = computed(() => {
  const byLevel = (overview.value.byLevel ?? {}) as Record<string, number>
  return `${byLevel.low ?? 0} / ${byLevel.mid ?? 0} / ${byLevel.high ?? 0}`
})

function statusType(status: string) {
  return ALERT_STATUS[status]?.type || 'info'
}

async function loadOverview() {
  loading.overview = true
  try {
    overview.value = await alertApi.overview({ days: days.value })
    if (!users.value.length) loadUsers()
  } finally {
    loading.overview = false
  }
}

async function loadList() {
  loading.list = true
  try {
    const params: Record<string, unknown> = { page: page.value, pageSize: pageSize.value, days: listFilters.days }
    if (listFilters.level) params.level = listFilters.level
    if (listFilters.status) params.status = listFilters.status
    if (listFilters.mine) params.mine = true
    const data = await alertApi.list(params)
    alerts.value = data.items as Record<string, any>[]
    total.value = Number(data.total ?? alerts.value.length)
  } finally {
    loading.list = false
  }
}

function reloadList() {
  page.value = 1
  loadList()
}

async function loadRules() {
  loading.rules = true
  try {
    const data = await alertApi.rules()
    ruleRows.value = (data as Record<string, any>[]).map((item) => ({
      ...item,
      channels: Array.isArray(item.channels) ? [...item.channels] : [],
      maxInclusive: Boolean(item.maxInclusive),
      isEnabled: item.isEnabled !== false,
    }))
    originalRules.value = JSON.parse(JSON.stringify(ruleRows.value)) as Record<string, any>[]
    loadedTabs.rules = true
  } finally {
    loading.rules = false
  }
}

async function saveRules() {
  savingRules.value = true
  try {
    await alertApi.updateRules(ruleRows.value.map((row) => ({ ...row })))
    ElMessage.success('分级规则已保存')
    await Promise.all([loadRules(), loadOverview()])
  } finally {
    savingRules.value = false
  }
}

function resetRules() {
  ruleRows.value = JSON.parse(JSON.stringify(originalRules.value)) as Record<string, any>[]
  ElMessage.info('已恢复为上次保存的规则')
}

async function loadDuty() {
  loading.duty = true
  try {
    const data = await alertApi.duty({ days: 14 })
    dutyRows.value = ((data.items ?? []) as Record<string, any>[]).slice()
    loadedTabs.duty = true
  } finally {
    loading.duty = false
  }
}

async function loadUsers() {
  try {
    const data = await systemApi.users({ pageSize: 100 })
    users.value = data.items as Record<string, any>[]
  } catch {
    users.value = []
  }
}

async function loadConfigs() {
  loading.config = true
  try {
    const [sms, email] = await Promise.all([systemApi.configs({ group: 'sms' }), systemApi.configs({ group: 'email' })])
    smsConfigs.value = sms as unknown as Record<string, any>[]
    emailConfigs.value = email as unknown as Record<string, any>[]
    loadedTabs.test = true
  } catch {
    smsConfigs.value = []
    emailConfigs.value = []
  } finally {
    loading.config = false
  }
}

function onTabChange(name: string | number) {
  if (name === 'rules' && !loadedTabs.rules) loadRules()
  else if (name === 'duty' && !loadedTabs.duty) loadDuty()
  else if (name === 'test' && !loadedTabs.test) loadConfigs()
}

function openAck(row: Record<string, any>) {
  ackRow.value = row
  ackForm.status = 'acked'
  ackForm.remark = ''
  ackVisible.value = true
}

async function submitAck() {
  if (!ackRow.value) return
  savingAck.value = true
  try {
    await alertApi.ack(ackRow.value.id as number, { status: ackForm.status, remark: ackForm.remark })
    ElMessage.success(ackForm.status === 'acked' ? '预警已确认' : '预警已标记处理')
    ackVisible.value = false
    await Promise.all([loadList(), loadOverview()])
  } finally {
    savingAck.value = false
  }
}

async function openNotifications(row: Record<string, any>) {
  notifyRow.value = row
  notifyVisible.value = true
  loading.notify = true
  try {
    notifications.value = (await alertApi.notifications(row.id as number)) as unknown as Record<string, any>[]
  } finally {
    loading.notify = false
  }
}

async function retryNotification(item: Record<string, any>) {
  if (!notifyRow.value) return
  retrying.value = String(item.channel)
  try {
    await alertApi.retry(notifyRow.value.id as number, String(item.channel))
    ElMessage.success(`已重发 ${CHANNEL_LABELS[item.channel] || item.channel}`)
    notifications.value = (await alertApi.notifications(notifyRow.value.id as number)) as unknown as Record<string, any>[]
    await loadOverview()
  } finally {
    retrying.value = ''
  }
}

function openDutyDialog(row?: Record<string, any>) {
  if (!users.value.length) loadUsers()
  Object.assign(dutyForm, {
    id: row?.id ?? null,
    dutyDate: String(row?.dutyDate ?? ''),
    startTime: String(row?.startTime ?? '09:00'),
    endTime: String(row?.endTime ?? '18:00'),
    userId: (row?.userId as number) ?? null,
    phone: String(row?.phone ?? ''),
    dept: String(row?.dept ?? ''),
    isHoliday: Boolean(row?.isHoliday),
    isBackup: Boolean(row?.isBackup),
  })
  dutyVisible.value = true
}

function onDutyUserChange(id: number | null) {
  const matched = users.value.find((item) => item.id === id)
  if (matched) {
    dutyForm.phone = String(matched.phone ?? dutyForm.phone ?? '')
    dutyForm.dept = String(matched.dept ?? dutyForm.dept ?? '')
  }
}

async function submitDuty() {
  if (!dutyForm.dutyDate) {
    ElMessage.warning('请选择值班日期')
    return
  }
  if (!dutyForm.userId) {
    ElMessage.warning('请选择值班人')
    return
  }
  loading.duty = true
  try {
    const payload: Record<string, unknown> = {
      dutyDate: dutyForm.dutyDate,
      startTime: dutyForm.startTime,
      endTime: dutyForm.endTime,
      userId: dutyForm.userId,
      phone: dutyForm.phone,
      dept: dutyForm.dept,
      isHoliday: dutyForm.isHoliday,
      isBackup: dutyForm.isBackup,
    }
    if (dutyForm.id) payload.id = dutyForm.id
    await alertApi.upsertDuty(payload)
    ElMessage.success(dutyForm.id ? '值班安排已更新' : '值班安排已新增')
    dutyVisible.value = false
    await Promise.all([loadDuty(), loadOverview()])
  } finally {
    loading.duty = false
  }
}

async function removeDuty(row: Record<string, any>) {
  await ElMessageBox.confirm(`确认删除 ${row.dutyDate} 的值班安排？`, '删除确认', { type: 'warning' })
  await alertApi.deleteDuty(row.id as number)
  ElMessage.success('值班安排已删除')
  await loadDuty()
}

async function runTest() {
  if (!testChannels.value.length) {
    ElMessage.warning('请至少选择一个通知渠道')
    return
  }
  loading.test = true
  try {
    testResults.value = (await alertApi.testNotify({ channels: testChannels.value, title: testTitle.value })) as Record<string, any>[]
    ElMessage.success('测试通知已发送')
  } finally {
    loading.test = false
  }
}

onMounted(async () => {
  await Promise.all([loadOverview(), loadList()])
})
</script>

<style scoped>
.mt14 {
  margin-top: 14px;
}

.mb10 {
  margin-bottom: 10px;
}

.tip {
  margin-left: 10px;
}

.cell-title {
  font-weight: 600;
  font-size: 13px;
}

.channel-tags {
  display: inline-flex;
  flex-wrap: wrap;
  gap: 4px;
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
    min-width: 900px;
  }
}
</style>
