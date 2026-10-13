<template>
  <div class="yq-page">
    <div class="yq-page-header">
      <div>
        <h2 class="yq-page-title">模型与灵敏度</h2>
        <p class="yq-page-desc">调整识别灵敏度与模型策略 · 保存时携带版本号防止并发覆盖（EDGE-007）</p>
      </div>
      <div class="yq-toolbar">
        <el-button :icon="Refresh" :loading="loading.configs" @click="loadConfigs">刷新</el-button>
        <el-button v-if="canEdit" type="primary" :loading="loading.saving" @click="saveConfigs">保存配置</el-button>
      </div>
    </div>

    <div class="yq-grid yq-grid-2">
      <div class="yq-panel">
        <div class="yq-panel-title"><span>情感分析灵敏度</span></div>
        <div class="yq-panel-body" v-loading="loading.configs">
          <el-radio-group v-model="form.sense_level" :disabled="!canEdit" class="sense-group">
            <el-radio v-for="item in SENSE_LEVELS" :key="item.value" :value="item.value" class="sense-item">
              {{ item.label }}
            </el-radio>
          </el-radio-group>
          <el-alert class="mt10" type="info" :closable="false" show-icon>
            <template #title>
              <span v-if="form.sense_level === 3">高灵敏：疑似负面即入库，召回高但噪声多，需配合误报标记回流调优。</span>
              <span v-else-if="form.sense_level === 1">低灵敏：仅入库明确负面，误报少但可能漏报早期苗头。</span>
              <span v-else>中灵敏（默认）：兼顾召回与准确率，建议日常值守使用。</span>
            </template>
          </el-alert>
          <div class="yq-muted mt10">灵敏度只影响「疑似负面」的判定阈值，不会绕过「主体词 + 负面词」的入库前置条件。</div>
        </div>
      </div>

      <div class="yq-panel">
        <div class="yq-panel-title"><span>模型策略（热切换）</span></div>
        <div class="yq-panel-body" v-loading="loading.configs">
          <el-form label-width="130px">
            <el-form-item label="模型模式">
              <el-radio-group v-model="form.model_mode" :disabled="!canEdit">
                <el-radio value="speed">速度优先（仅规则打分）</el-radio>
                <el-radio value="precision">精度优先（规则 + LLM 复核）</el-radio>
              </el-radio-group>
            </el-form-item>
            <el-form-item label="启用 LLM 增强">
              <el-switch v-model="form.llm_enhance" :disabled="!canEdit" />
              <span class="yq-muted">关闭或未配置 API Key 时自动降级为规则结果</span>
            </el-form-item>
          </el-form>
        </div>
      </div>
    </div>

    <div class="yq-panel">
      <div class="yq-panel-title">
        <span>分析链路状态</span>
        <el-button size="small" :icon="Refresh" :loading="loading.status" @click="loadStatus">刷新状态</el-button>
      </div>
      <div class="yq-panel-body" v-loading="loading.status">
        <el-descriptions :column="descColumns" border>
          <el-descriptions-item label="LLM 增强">
            <el-tag size="small" :type="llmEnabled ? 'success' : 'info'">{{ llmEnabled ? '已启用' : '未启用' }}</el-tag>
          </el-descriptions-item>
          <el-descriptions-item label="熔断状态">
            <el-tag size="small" :type="status.llm?.circuit === 'closed' ? 'success' : 'warning'">
              {{ status.llm?.circuit || '-' }}
            </el-tag>
          </el-descriptions-item>
          <el-descriptions-item label="模型名">{{ status.llm?.model || '-' }}</el-descriptions-item>
          <el-descriptions-item label="规则引擎" :span="descColumns">
            {{ status.ruleEngine || 'jieba 分词 + 词典权重 + 传播热度加权' }}
          </el-descriptions-item>
          <el-descriptions-item label="降级说明" :span="descColumns">{{ status.llm?.message || '无' }}</el-descriptions-item>
          <el-descriptions-item label="向量化" :span="descColumns">
            模型 {{ status.embedding?.model || '-' }} · 待补齐 {{ status.embedding?.pendingCount ?? 0 }} 条
          </el-descriptions-item>
        </el-descriptions>

        <div class="yq-toolbar mt10">
          <el-button v-if="userStore.can('analysis:emotion')" type="warning" :loading="loading.reanalyze" @click="batchReanalyze">
            批量重算分析
          </el-button>
          <span v-if="reanalyzeResult" class="yq-muted">
            已扫描 {{ reanalyzeResult.scanned ?? 0 }} 条，重算 {{ reanalyzeResult.analyzed ?? 0 }} 条
          </span>
        </div>
        <div class="yq-muted mt10">
          提示：切换灵敏度或模型模式后，历史数据不会自动重算，可点击「批量重算分析」按模型模式回填。
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { Refresh } from '@element-plus/icons-vue'

import { analysisApi, systemApi } from '@/api'
import { useUserStore } from '@/stores/user'
import { SENSE_LEVELS } from '@/utils/constants'

const userStore = useUserStore()
const canEdit = computed(() => userStore.can('system:model'))

const loading = reactive({ configs: false, status: false, saving: false, reanalyze: false })
const meta = ref<Record<string, any>[]>([])
const form = reactive<{ sense_level: number; model_mode: string; llm_enhance: boolean }>({
  sense_level: 2,
  model_mode: 'precision',
  llm_enhance: true,
})
const status = ref<Record<string, any>>({})
const reanalyzeResult = ref<Record<string, any> | null>(null)

const descColumns = computed(() => (window.innerWidth < 768 ? 1 : 3))
const llmEnabled = computed(() => Boolean(status.value?.llm?.enabled) && status.value?.llm?.circuit === 'closed')

function toBool(value: unknown) {
  return ['true', '1', 'yes', true].includes(value as never)
}

async function loadConfigs() {
  loading.configs = true
  try {
    const items = (await systemApi.configs({ group: 'model' })) as unknown as Record<string, any>[]
    meta.value = items
    items.forEach((item) => {
      const key = String(item.configKey)
      if (key === 'sense_level') form.sense_level = Number(item.configValue) || 2
      else if (key === 'model_mode') form.model_mode = String(item.configValue || 'precision')
      else if (key === 'llm_enhance') form.llm_enhance = toBool(item.configValue)
    })
  } finally {
    loading.configs = false
  }
}

async function saveConfigs() {
  const values: Record<string, string> = {
    sense_level: String(form.sense_level),
    model_mode: form.model_mode,
    llm_enhance: form.llm_enhance ? 'true' : 'false',
  }
  const items = meta.value
    .filter((item) => String(item.configKey) in values)
    .map((item) => ({ configKey: item.configKey, configValue: values[String(item.configKey)], version: item.version }))
  if (!items.length) {
    ElMessage.warning('未获取到可保存的配置项')
    return
  }
  loading.saving = true
  try {
    await systemApi.updateConfigs(items)
    ElMessage.success('配置已保存并即时生效')
    await Promise.all([loadConfigs(), loadStatus()])
  } finally {
    loading.saving = false
  }
}

async function loadStatus() {
  loading.status = true
  try {
    status.value = await analysisApi.status()
  } finally {
    loading.status = false
  }
}

async function batchReanalyze() {
  loading.reanalyze = true
  try {
    reanalyzeResult.value = await analysisApi.batchReanalyze({ limit: 200 })
    ElMessage.success(`重算完成：扫描 ${reanalyzeResult.value.scanned ?? 0} 条，重算 ${reanalyzeResult.value.analyzed ?? 0} 条`)
  } finally {
    loading.reanalyze = false
  }
}

onMounted(async () => {
  await Promise.all([loadConfigs(), loadStatus()])
})
</script>

<style scoped>
.mt10 {
  margin-top: 10px;
}

.sense-group {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 8px;
}

.sense-item {
  height: auto;
  margin-right: 0;
}
</style>
