<template>
  <el-drawer v-model="visible" :size="drawerSize" :title="detail?.title || '舆情详情'" destroy-on-close>
    <div v-if="loading" class="yq-panel-body"><el-skeleton :rows="8" animated /></div>
    <div v-else-if="!detail" class="yq-empty">未获取到详情</div>
    <div v-else class="detail-wrap">
      <!-- 头部信息 -->
      <el-descriptions :column="columns" border size="small">
        <el-descriptions-item label="来源平台">{{ platformName(detail.platformCode) }}</el-descriptions-item>
        <el-descriptions-item label="作者">{{ detail.author || '-' }}</el-descriptions-item>
        <el-descriptions-item label="发布时间">{{ formatDateTime(detail.publishTime) }}</el-descriptions-item>
        <el-descriptions-item label="入库时间">{{ formatDateTime(detail.collectTime) }}</el-descriptions-item>
        <el-descriptions-item label="主体词">{{ detail.subjectWord || '-' }}</el-descriptions-item>
        <el-descriptions-item label="互动数据">
          赞 {{ detail.likes }} / 评 {{ detail.comments }} / 转 {{ detail.shares }}
        </el-descriptions-item>
        <el-descriptions-item label="命中负面词" :span="columns">
          <el-tag v-for="word in detail.matchedWords" :key="word" size="small" type="danger" effect="plain" class="mr4">
            {{ word }}
          </el-tag>
          <span v-if="!detail.matchedWords?.length" class="yq-muted">-</span>
        </el-descriptions-item>
        <el-descriptions-item label="状态" :span="columns">
          <RiskTags
            :risk-score="detail.riskScore"
            :negative-level="detail.negativeLevel"
            :is-negative="detail.isNegative"
            :emotion-level="detail.emotionLevel"
            :spread-trend="detail.spreadTrend"
            :dispatch-status="detail.dispatchStatus"
            :is-false-positive="detail.isFalsePositive"
            :is-archived="detail.isArchived"
          />
          <el-tag size="small" type="info" effect="plain" class="ml8">
            分析模型：{{ modelVersionLabel(detail.modelVersion) }}
          </el-tag>
          <!-- 用原生 a 而非 el-link：el-link 只透传 href/target，rel 会被丢弃（无法加 noopener） -->
          <a
            v-if="detail.url"
            :href="detail.url"
            target="_blank"
            rel="noopener noreferrer"
            class="ml8 source-link"
          >原文链接</a>
        </el-descriptions-item>
      </el-descriptions>

      <!-- 正文与 AI 结论 -->
      <div class="yq-panel">
        <div class="yq-panel-title">原文内容</div>
        <div class="yq-panel-body content-text">{{ detail.content }}</div>
      </div>

      <div class="yq-panel">
        <div class="yq-panel-title">AI 研判结论</div>
        <div class="yq-panel-body">
          <el-alert
            :title="`负面摘要：${detail.negativeSummary || '-'}`"
            type="warning"
            :closable="false"
            show-icon
            class="mb10"
          />
          <el-alert
            :title="`处置建议：${detail.dispatchSuggestion || '-'}`"
            type="info"
            :closable="false"
            show-icon
            class="mb10"
          />
          <div v-if="dimensions.length" class="dim-list">
            <div v-for="item in dimensions" :key="item.name" class="dim-item">
              <span class="dim-name">{{ item.name }}</span>
              <el-progress :percentage="Math.min(100, Number(item.value) * 5)" :stroke-width="8" :show-text="false" style="flex: 1" />
              <span class="yq-muted">{{ item.value }}</span>
            </div>
          </div>
        </div>
      </div>

      <!-- 传播图谱 -->
      <div class="yq-panel">
        <div class="yq-panel-title">
          <span>传播路径与影响力</span>
          <el-button size="small" link type="primary" :loading="propagationLoading" @click="loadPropagation">
            重新拉取
          </el-button>
        </div>
        <div class="yq-panel-body">
          <PropagationGraph :data="propagation" />
        </div>
      </div>

      <!-- 预警与处置 -->
      <div class="yq-panel">
        <div class="yq-panel-title">预警与处置记录</div>
        <div class="yq-panel-body">
          <el-tabs>
            <el-tab-pane :label="`预警记录 (${detail.alerts?.length || 0})`">
              <el-empty v-if="!detail.alerts?.length" description="暂无预警记录（风险分未达预警区间）" />
              <el-timeline v-else>
                <el-timeline-item
                  v-for="alert in detail.alerts"
                  :key="alert.id"
                  :type="alertType(alert.level)"
                  :timestamp="`静默至 ${alert.silentUntil || '-'}`"
                >
                  <div class="flex-between">
                    <span>
                      <el-tag size="small" effect="dark" :color="ALERT_LEVEL[alert.level]?.color">
                        {{ ALERT_LEVEL[alert.level]?.label || alert.level }}
                      </el-tag>
                      <span class="ml8">风险分 {{ alert.riskScore }}</span>
                      <el-tag size="small" type="info" effect="plain" class="ml8">
                        {{ ALERT_STATUS[alert.status]?.label || alert.status }}
                      </el-tag>
                    </span>
                    <el-button
                      v-if="alert.status !== 'revoked' && userStore.can('alert:ack')"
                      size="small"
                      type="primary"
                      link
                      @click="ackAlert(alert.id)"
                    >
                      确认
                    </el-button>
                  </div>
                  <div class="notify-list">
                    <span v-for="item in alert.notifications" :key="item.channel" class="notify-item">
                      {{ CHANNEL_LABELS[item.channel] }}：
                      <el-tag size="small" :type="item.status === 'success' ? 'success' : 'danger'" effect="plain">
                        {{ item.status === 'success' ? '成功' : '失败' }}{{ item.isSimulated ? '（模拟）' : '' }}
                      </el-tag>
                    </span>
                  </div>
                  <div v-if="alert.revokeReason" class="yq-muted">撤回原因：{{ alert.revokeReason }}</div>
                </el-timeline-item>
              </el-timeline>
            </el-tab-pane>

            <el-tab-pane :label="`工单记录 (${detail.orders?.length || 0})`">
              <el-empty v-if="!detail.orders?.length" description="暂无派单记录" />
              <el-table v-else :data="detail.orders" size="small" border>
                <el-table-column prop="orderNo" label="工单号" width="150" />
                <el-table-column prop="dept" label="责任部门" width="100" />
                <el-table-column label="状态" width="90">
                  <template #default="{ row }">
                    <StatusTag :value="row.status" :dict="DISPATCH_STATUS" />
                  </template>
                </el-table-column>
                <el-table-column prop="remark" label="备注" show-overflow-tooltip />
                <el-table-column prop="createdAt" label="创建时间" width="150" />
              </el-table>
            </el-tab-pane>

            <el-tab-pane label="事件与复盘">
              <el-descriptions v-if="detail.event?.eventId" :column="2" border size="small">
                <el-descriptions-item label="事件">{{ detail.event.name }}</el-descriptions-item>
                <el-descriptions-item label="参与平台数">{{ detail.event.platformCount }}</el-descriptions-item>
                <el-descriptions-item label="舆情条数">{{ detail.event.postCount }}</el-descriptions-item>
                <el-descriptions-item label="峰值风险分">{{ detail.event.peakRiskScore }}</el-descriptions-item>
                <el-descriptions-item label="首现时间">{{ formatDateTime(detail.event.firstSeenAt) }}</el-descriptions-item>
                <el-descriptions-item label="最近出现">{{ formatDateTime(detail.event.lastSeenAt) }}</el-descriptions-item>
              </el-descriptions>
              <el-empty v-else description="该舆情尚未归并到事件" />
              <el-button
                v-if="detail.event?.eventId"
                class="mt10"
                size="small"
                @click="loadReview"
                :loading="reviewLoading"
              >
                生成复盘视图
              </el-button>
              <el-timeline v-if="review?.timeline?.length" class="mt10">
                <el-timeline-item
                  v-for="(item, index) in review.timeline"
                  :key="index"
                  :timestamp="item.time"
                >
                  <strong>{{ item.title }}</strong>
                  <div class="yq-muted">{{ item.detail }}</div>
                </el-timeline-item>
              </el-timeline>
              <div v-if="review?.responseDuration" class="mt10">
                <el-tag type="warning" effect="plain">
                  响应耗时：{{ review.responseDuration.text }}
                </el-tag>
              </div>
            </el-tab-pane>
          </el-tabs>
        </div>
      </div>
    </div>

    <template #footer>
      <div class="drawer-footer">
        <el-button
          v-if="userStore.can('post:false-positive')"
          :type="detail?.isFalsePositive ? 'success' : 'warning'"
          plain
          @click="toggleFalsePositive"
        >
          {{ detail?.isFalsePositive ? '撤销误报' : '标记误报' }}
        </el-button>
        <el-button v-if="userStore.can('analysis:emotion')" :loading="reanalyzing" @click="reanalyze">
          重新分析
        </el-button>
        <el-button v-if="userStore.can('dispatch:create')" type="primary" @click="dispatchVisible = true">
          一键派单
        </el-button>
        <el-button v-if="userStore.can('post:update')" type="success" plain @click="quickStatus">
          标记已回复
        </el-button>
      </div>
    </template>

    <!-- 派单弹窗 -->
    <el-dialog v-model="dispatchVisible" title="一键派单" width="460px" append-to-body>
      <el-form label-width="90px">
        <el-form-item label="责任部门" required>
          <el-select v-model="dispatchForm.dept" placeholder="请选择部门" style="width: 100%">
            <el-option v-for="dept in DEPT_OPTIONS" :key="dept" :label="dept" :value="dept" />
          </el-select>
        </el-form-item>
        <el-form-item label="处置人">
          <el-select
            v-model="dispatchForm.assigneeId"
            placeholder="可选"
            clearable
            filterable
            style="width: 100%"
          >
            <el-option
              v-for="user in operators"
              :key="user.id"
              :label="`${user.nickname}（${user.dept || '-'}）`"
              :value="user.id"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="优先级">
          <el-radio-group v-model="dispatchForm.priority">
            <el-radio v-for="item in PRIORITY_OPTIONS" :key="item.value" :value="item.value">
              {{ item.label }}
            </el-radio>
          </el-radio-group>
        </el-form-item>
        <el-form-item label="备注">
          <el-input v-model="dispatchForm.remark" type="textarea" :rows="3" placeholder="处置要求" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dispatchVisible = false">取消</el-button>
        <el-button type="primary" :loading="dispatching" @click="submitDispatch">确认派单</el-button>
      </template>
    </el-dialog>
  </el-drawer>
</template>

<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'

import { analysisApi, dispatchApi, postApi, systemApi } from '@/api'
import PropagationGraph from '@/components/PropagationGraph.vue'
import RiskTags from '@/components/RiskTags.vue'
import StatusTag from '@/components/StatusTag.vue'
import { usePlatformOptions } from '@/composables/usePlatformOptions'
import { useUserStore } from '@/stores/user'
import { ALERT_LEVEL, ALERT_STATUS, CHANNEL_LABELS, DEPT_OPTIONS, DISPATCH_STATUS, PRIORITY_OPTIONS } from '@/utils/constants'
import { formatDateTime } from '@/utils/format'

const props = defineProps<{ modelValue: boolean; postId: number | null }>()
const emit = defineEmits<{
  (event: 'update:modelValue', value: boolean): void
  (event: 'changed'): void
}>()

const userStore = useUserStore()
const { load: loadPlatforms, platformName } = usePlatformOptions()

const detail = ref<Record<string, any> | null>(null)
const propagation = ref<Record<string, any>>({})
const review = ref<Record<string, any> | null>(null)
const loading = ref(false)
const propagationLoading = ref(false)
const reviewLoading = ref(false)
const reanalyzing = ref(false)
const dispatchVisible = ref(false)
const dispatching = ref(false)
const operators = ref<Record<string, any>[]>([])

const dispatchForm = reactive<{ dept: string; assigneeId: number | null; priority: string; remark: string }>({
  dept: '后勤部',
  assigneeId: null,
  priority: 'normal',
  remark: '',
})

const visible = computed({
  get: () => props.modelValue,
  set: (value: boolean) => emit('update:modelValue', value),
})

const drawerSize = computed(() => (window.innerWidth < 768 ? '100%' : '62%'))
const columns = computed(() => (window.innerWidth < 768 ? 1 : 2))
const dimensions = computed(() => {
  const raw = detail.value?.riskDimensions as Record<string, number> | undefined
  if (!raw) return []
  return Object.entries(raw)
    .filter(([key]) => key !== '合计')
    .map(([name, value]) => ({ name, value }))
})

function alertType(level: string) {
  return level === 'high' ? 'danger' : level === 'mid' ? 'warning' : 'primary'
}

/**
 * `model_version` 取值口径：rule（未启用 LLM）/ rule-fallback（LLM 异常回落），
 * 其余为 LLM 复核成功时记录的真实模型名（如 deepseek-flash），此处写明具体模型。
 */
function modelVersionLabel(version?: string | null) {
  if (!version) return '-'
  if (version === 'rule') return '规则引擎（未启用 LLM）'
  if (version === 'rule-fallback') return '规则引擎（LLM 降级回落）'
  // 旧口径占位值：v1.10 前只在 LLM 复核成功时写死 'llm'，未记录具体模型
  if (version === 'llm') return 'LLM 复核（历史记录未记录具体模型）'
  return `${version}（LLM 复核）`
}

async function load() {
  if (!props.postId) return
  loading.value = true
  try {
    detail.value = await postApi.detail(props.postId)
    dispatchForm.dept = detail.value?.subjectWord ? dispatchForm.dept : dispatchForm.dept
    await loadPropagation()
  } finally {
    loading.value = false
  }
}

async function loadPropagation() {
  if (!props.postId) return
  propagationLoading.value = true
  try {
    propagation.value = await analysisApi.propagation(props.postId, { depth: 2 })
  } finally {
    propagationLoading.value = false
  }
}

async function loadReview() {
  const eventId = detail.value?.event?.eventId
  if (!eventId) return
  reviewLoading.value = true
  try {
    review.value = await dispatchApi.review(String(eventId))
  } finally {
    reviewLoading.value = false
  }
}

async function loadOperators() {
  if (operators.value.length || !userStore.can('system:user')) return
  try {
    const data = await systemApi.users({ pageSize: 100, roleCode: 'operator' })
    operators.value = data.items as Record<string, any>[]
  } catch {
    operators.value = []
  }
}

async function submitDispatch() {
  if (!props.postId) return
  dispatching.value = true
  try {
    const result = await dispatchApi.create({
      postIds: [props.postId],
      dept: dispatchForm.dept,
      assigneeId: dispatchForm.assigneeId,
      priority: dispatchForm.priority,
      remark: dispatchForm.remark || '来自舆情详情的派单',
    })
    if ((result.failedItems as unknown[])?.length) {
      ElMessage.warning((result.failedItems as { reason: string }[])[0].reason)
    } else {
      ElMessage.success('派单成功')
      dispatchVisible.value = false
      await load()
      emit('changed')
    }
  } finally {
    dispatching.value = false
  }
}

async function quickStatus() {
  if (!props.postId) return
  await postApi.updateStatus(props.postId, { status: 'replied', remark: '来自详情的快捷处置' })
  ElMessage.success('已标记为已回复')
  await load()
  emit('changed')
}

async function toggleFalsePositive() {
  if (!props.postId || !detail.value) return
  if (detail.value.isFalsePositive) {
    await postApi.revokeFalsePositive(props.postId)
    ElMessage.success('已撤销误报标记，统计口径已恢复')
  } else {
    const { value } = await ElMessageBox.prompt('请填写误报原因（用于模型调优）', '标记误报', {
      inputPlaceholder: '例如：正常咨询，AI 误判为投诉',
      inputValidator: (input) => (input && input.length >= 2 ? true : '请填写至少 2 个字的原因'),
    })
    await postApi.markFalsePositive(props.postId, value)
    ElMessage.success('已标记误报，相关预警已撤回')
  }
  await load()
  emit('changed')
}

async function reanalyze() {
  if (!props.postId) return
  reanalyzing.value = true
  try {
    await postApi.reanalyze(props.postId, true)
    ElMessage.success('重新分析完成')
    await load()
    emit('changed')
  } finally {
    reanalyzing.value = false
  }
}

async function ackAlert(alertId: number) {
  await postApi.updateStatus(props.postId as number, { status: 'processing', remark: '由详情页确认预警' })
  ElMessage.success('已确认预警')
  await load()
  emit('changed')
  void alertId
}

watch(
  () => [props.modelValue, props.postId],
  ([open]) => {
    if (open) {
      review.value = null
      loadOperators()
      load()
      loadPlatforms()
    }
  },
  { immediate: true },
)
</script>

<style scoped>
.detail-wrap > * + * {
  margin-top: 12px;
}

.source-link {
  color: var(--el-color-primary);
  text-decoration: none;
}

.source-link:hover {
  text-decoration: underline;
}

.content-text {
  white-space: pre-wrap;
  line-height: 1.7;
}

.dim-list {
  display: grid;
  gap: 6px;
}

.dim-item {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 12px;
}

.dim-name {
  width: 130px;
  color: var(--yq-text-sub);
  flex-shrink: 0;
}

.notify-list {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  margin-top: 4px;
  font-size: 12px;
}

.drawer-footer {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  justify-content: flex-end;
}

.mr4 {
  margin-right: 4px;
}

.ml8 {
  margin-left: 8px;
}

.mb10 {
  margin-bottom: 10px;
}

.mt10 {
  margin-top: 10px;
}

.flex-between {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
</style>
