<template>
  <div class="yq-page">
    <div class="yq-page-header">
      <div>
        <h2 class="yq-page-title">系统参数</h2>
        <p class="yq-page-desc">全部运行参数按分组维护 · 保存携带版本号防止并发覆盖（NFR-018）</p>
      </div>
      <div class="yq-toolbar">
        <el-button :icon="Refresh" :loading="loading.configs" @click="loadConfigs">刷新</el-button>
        <el-button v-if="canEdit" type="primary" :loading="loading.saving" @click="saveAll">保存全部</el-button>
      </div>
    </div>

    <div class="yq-grid yq-grid-4">
      <StatCard label="数据库连通" :value="status.database ? '正常' : '异常'" icon="Coin" :color="status.database ? '#67C23A' : '#F56C6C'" />
      <StatCard label="LLM 增强" :value="status.llm?.enabled ? '已启用' : '未启用'" icon="MagicStick" color="#2b6cb0" :hint="String(status.llm?.message || '')" />
      <StatCard label="用户数" :value="status.userCount ?? 0" icon="User" color="#E6A23C" />
      <StatCard label="当前灵敏度" :value="senseLabel" icon="Odometer" color="#909399" />
    </div>

    <div class="yq-panel mt14">
      <div class="yq-panel-title">
        <span>服务器时间：{{ status.serverTime || '-' }}</span>
        <el-button size="small" :icon="Refresh" :loading="loading.status" @click="loadStatus">刷新状态</el-button>
      </div>
      <div class="yq-panel-body">
        <el-tabs v-model="activeGroup">
          <el-tab-pane v-for="group in groups" :key="group" :label="groupLabel(group)">
            <el-form label-width="220px" style="max-width: 780px">
              <el-form-item v-for="item in grouped[group]" :key="item.configKey" :label="item.configKey">
                <template v-if="renderType(item) === 'int'">
                  <el-input-number v-model="item._model" :disabled="!canEdit" :min="0" />
                </template>
                <template v-else-if="renderType(item) === 'bool'">
                  <el-switch v-model="item._model" :disabled="!canEdit" />
                </template>
                <template v-else>
                  <el-input
                    v-model="item._model"
                    :disabled="!canEdit"
                    :type="item.isSecret ? 'password' : 'text'"
                    :show-password="Boolean(item.isSecret)"
                    :placeholder="item.isSecret ? '掩码显示，留空表示不修改' : ''"
                    style="max-width: 380px"
                  />
                </template>
                <div class="yq-muted">
                  {{ item.description || '' }}
                  <span v-if="item.isSecret"> · 密钥掩码显示，留空表示不修改</span>
                </div>
              </el-form-item>
            </el-form>
          </el-tab-pane>
        </el-tabs>
        <div v-if="!groups.length" class="yq-empty">暂无配置项</div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { Refresh } from '@element-plus/icons-vue'

import { systemApi } from '@/api'
import StatCard from '@/components/StatCard.vue'
import { useUserStore } from '@/stores/user'
import { SENSE_LEVELS } from '@/utils/constants'

const userStore = useUserStore()
const canEdit = computed(() => userStore.can('system:config'))

const loading = reactive({ configs: false, status: false, saving: false })
const items = ref<Record<string, any>[]>([])
const activeGroup = ref('')
const status = ref<Record<string, any>>({})

const GROUP_LABELS: Record<string, string> = {
  common: '通用参数',
  model: '模型与灵敏度',
  alert: '预警阈值',
  sms: '短信 / 电话',
  email: '邮箱',
}

const grouped = computed<Record<string, Record<string, any>[]>>(() => {
  const map: Record<string, Record<string, any>[]> = {}
  items.value.forEach((item) => {
    const group = String(item.group || 'common')
    map[group] = map[group] ?? []
    map[group].push(item)
  })
  return map
})

const groups = computed(() => Object.keys(grouped.value))
const senseLabel = computed(() => {
  const level = Number(status.value?.senseLevel)
  return SENSE_LEVELS.find((item) => item.value === level)?.label.split('（')[0] ?? '-'
})

function groupLabel(group: string) {
  return GROUP_LABELS[group] ?? group
}

function renderType(item: Record<string, any>) {
  const type = String(item.valueType || 'string').toLowerCase()
  if (type.includes('int') || type.includes('number')) return 'int'
  if (type.includes('bool')) return 'bool'
  return 'string'
}

function toBool(value: unknown) {
  return ['true', '1', 'yes', true].includes(value as never)
}

async function loadConfigs() {
  loading.configs = true
  try {
    const list = (await systemApi.configs({})) as unknown as Record<string, any>[]
    items.value = list.map((item) => {
      const type = renderType(item)
      let model: unknown = item.configValue
      if (item.isSecret) model = ''
      else if (type === 'bool') model = toBool(item.configValue)
      else if (type === 'int') model = Number(item.configValue) || 0
      return { ...item, _model: model }
    })
    if (!activeGroup.value && groups.value.length) activeGroup.value = groups.value[0]
  } finally {
    loading.configs = false
  }
}

async function loadStatus() {
  loading.status = true
  try {
    status.value = await systemApi.status()
  } finally {
    loading.status = false
  }
}

async function saveAll() {
  const payload = items.value
    .filter((item) => !(item.isSecret && (item._model === '' || item._model === null || item._model === undefined)))
    .map((item) => ({
      configKey: item.configKey,
      configValue: typeof item._model === 'boolean' ? String(item._model) : String(item._model ?? ''),
      version: item.version,
    }))
  if (!payload.length) {
    ElMessage.warning('没有需要保存的修改')
    return
  }
  loading.saving = true
  try {
    await systemApi.updateConfigs(payload)
    ElMessage.success('配置已保存')
    await Promise.all([loadConfigs(), loadStatus()])
  } finally {
    loading.saving = false
  }
}

onMounted(async () => {
  await Promise.all([loadConfigs(), loadStatus()])
})
</script>

<style scoped>
.mt14 {
  margin-top: 14px;
}
</style>
