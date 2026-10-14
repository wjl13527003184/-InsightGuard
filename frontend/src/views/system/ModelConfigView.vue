<template>
  <div class="yq-page">
    <div class="yq-page-header">
      <div>
        <h2 class="yq-page-title">模型配置</h2>
        <p class="yq-page-desc">
          登记多个大模型并指定「当前使用」 · API 密钥加密存储、接口只回显掩码 · 共 {{ rows.length }} 个模型
        </p>
      </div>
      <div class="yq-toolbar">
        <el-button :icon="Refresh" :loading="loading.list" @click="loadModels">刷新</el-button>
        <el-button v-if="canEdit" type="primary" :icon="Plus" @click="openCreate">新增模型</el-button>
      </div>
    </div>

    <el-alert class="mb10" type="info" :closable="false" show-icon>
      <template #title>
        这里管理各服务商的接入参数（地址 / 密钥 / 采样参数）；分析链路的模型策略仍在「模型与灵敏度」中切换。
      </template>
    </el-alert>

    <div class="yq-panel">
      <div class="yq-panel-body yq-toolbar">
        <el-input
          v-model="filters.keyword"
          placeholder="模型名称"
          clearable
          style="width: 180px"
          @keyup.enter="loadModels"
        />
        <el-select v-model="filters.modelType" placeholder="模型类型" clearable style="width: 150px" @change="loadModels">
          <el-option v-for="item in modelTypes" :key="item.value" :label="item.label" :value="item.value" />
        </el-select>
        <el-select v-model="filters.isEnabled" placeholder="状态" clearable style="width: 120px" @change="loadModels">
          <el-option label="已启用" :value="true" />
          <el-option label="已禁用" :value="false" />
        </el-select>
        <el-button type="primary" :icon="Search" @click="loadModels">查询</el-button>
        <el-button :icon="RefreshLeft" @click="resetFilters">重置</el-button>
      </div>
    </div>

    <div class="yq-panel table-scroll">
      <el-table v-loading="loading.list" :data="rows" size="small" border row-key="id">
        <el-table-column label="模型名称" min-width="170">
          <template #default="{ row }">
            <div class="cell-title">{{ row.name || '-' }}</div>
            <div v-if="row.remark" class="yq-muted">{{ truncate(row.remark, 30) }}</div>
          </template>
        </el-table-column>
        <el-table-column label="模型类型" width="130">
          <template #default="{ row }">
            <el-tag size="small" effect="plain">{{ typeLabel(row.modelType) }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="API 地址" min-width="220" show-overflow-tooltip>
          <template #default="{ row }">{{ row.apiBase || '-' }}</template>
        </el-table-column>
        <el-table-column label="API 密钥" width="150">
          <template #default="{ row }">
            <span :class="{ 'yq-muted': !row.hasApiKey }">{{ row.hasApiKey ? row.apiKey : '未配置' }}</span>
          </template>
        </el-table-column>
        <el-table-column label="模型参数" min-width="180">
          <template #default="{ row }">
            <span class="yq-muted">
              温度 {{ row.temperature }} · {{ formatNumber(row.maxTokens) }} 令牌 · Top P {{ row.topP }}
            </span>
          </template>
        </el-table-column>
        <el-table-column label="启用" width="90">
          <template #default="{ row }">
            <el-switch
              :model-value="row.isEnabled"
              :disabled="!canEdit || togglingId === row.id"
              @change="(value: any) => toggleStatus(row, Boolean(value))"
            />
          </template>
        </el-table-column>
        <el-table-column label="当前使用" width="110">
          <template #default="{ row }">
            <el-tag v-if="row.isDefault" size="small" type="success" effect="dark">当前使用</el-tag>
            <span v-else class="yq-muted">-</span>
          </template>
        </el-table-column>
        <el-table-column v-if="canEdit" label="操作" width="200" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" @click="openEdit(row)">编辑</el-button>
            <el-button
              link
              type="success"
              :disabled="row.isDefault || !row.isEnabled"
              @click="setDefault(row)"
            >
              设为当前
            </el-button>
            <el-button link type="danger" @click="remove(row)">删除</el-button>
          </template>
        </el-table-column>
        <template #empty>
          <div class="yq-empty">暂无模型配置，点击右上角「新增模型」开始登记</div>
        </template>
      </el-table>
    </div>

    <el-dialog
      v-model="dialog.visible"
      :title="dialog.editing ? '编辑模型' : '新增模型'"
      :width="dialogWidth"
      :close-on-click-modal="false"
    >
      <el-form label-width="100px" label-position="right">
        <el-form-item label="模型名称" required>
          <el-input v-model="form.name" maxlength="64" placeholder="如 deepseek-chat，同一名称不可重复" />
        </el-form-item>
        <el-form-item label="模型类型">
          <el-select v-model="form.modelType" style="width: 100%" @change="onTypeChange">
            <el-option v-for="item in modelTypes" :key="item.value" :label="item.label" :value="item.value" />
          </el-select>
        </el-form-item>
        <el-form-item label="API 地址">
          <el-input v-model="form.apiBase" maxlength="255" placeholder="https://api.example.com/v1" />
        </el-form-item>
        <el-form-item label="API 密钥">
          <el-input v-model="form.apiKey" maxlength="512" show-password placeholder="留空生成不含密钥的配置" />
          <div class="yq-muted">
            {{ dialog.editing ? '加密存储；保持掩码或留空表示不修改原密钥' : '加密存储，接口只回显掩码' }}
          </div>
        </el-form-item>

        <el-divider content-position="left">模型参数</el-divider>
        <el-row :gutter="12">
          <el-col :xs="24" :md="12">
            <el-form-item label="温度">
              <el-input-number v-model="form.temperature" :min="0" :max="2" :step="0.1" :precision="2" style="width: 100%" />
            </el-form-item>
          </el-col>
          <el-col :xs="24" :md="12">
            <el-form-item label="最大令牌数">
              <el-input-number v-model="form.maxTokens" :min="1" :max="32768" :step="128" style="width: 100%" />
            </el-form-item>
          </el-col>
          <el-col :xs="24" :md="12">
            <el-form-item label="Top P">
              <el-input-number v-model="form.topP" :min="0" :max="1" :step="0.05" :precision="2" style="width: 100%" />
            </el-form-item>
          </el-col>
          <el-col :xs="24" :md="12">
            <el-form-item label="超时（秒）">
              <el-input-number v-model="form.timeoutSeconds" :min="1" :max="600" style="width: 100%" />
            </el-form-item>
          </el-col>
        </el-row>

        <el-divider content-position="left">状态</el-divider>
        <el-row :gutter="12">
          <el-col :xs="24" :md="12">
            <el-form-item label="启用">
              <el-switch v-model="form.isEnabled" />
              <span class="yq-muted">禁用后不参与「当前使用」</span>
            </el-form-item>
          </el-col>
          <el-col :xs="24" :md="12">
            <el-form-item label="设为当前">
              <el-switch v-model="form.isDefault" :disabled="!form.isEnabled" />
              <span class="yq-muted">全局唯一</span>
            </el-form-item>
          </el-col>
        </el-row>
        <el-form-item label="备注">
          <el-input v-model="form.remark" type="textarea" :rows="2" maxlength="255" show-word-limit />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialog.visible = false">取消</el-button>
        <el-button type="primary" :loading="dialog.saving" @click="submit">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Plus, Refresh, RefreshLeft, Search } from '@element-plus/icons-vue'

import { systemApi } from '@/api'
import { useUserStore } from '@/stores/user'
import { formatNumber, truncate } from '@/utils/format'

const userStore = useUserStore()
const canEdit = computed(() => userStore.can('system:model'))

const loading = reactive({ list: false })
const togglingId = ref<number | null>(null)
const rows = ref<Record<string, any>[]>([])
const modelTypes = ref<Record<string, any>[]>([])

const filters = reactive<{ keyword: string; modelType: string; isEnabled: boolean | '' }>({
  keyword: '',
  modelType: '',
  isEnabled: '',
})

const dialog = reactive({ visible: false, editing: false, id: 0, saving: false })
const form = reactive<Record<string, any>>({
  name: '',
  modelType: 'deepseek',
  apiBase: '',
  apiKey: '',
  temperature: 0.2,
  maxTokens: 2048,
  topP: 1,
  timeoutSeconds: 30,
  isEnabled: true,
  isDefault: false,
  remark: '',
  version: 1,
})

// 小屏用视口宽度，保证对话框不溢出。
// 注意：必须用响应式的视口宽度，直接读 window.innerWidth 会被 computed 永久缓存，
// 导致窗口缩小后弹窗仍按首次渲染的宽度渲染而撑出屏幕。
const viewportWidth = ref(window.innerWidth)
const dialogWidth = computed(() => (viewportWidth.value < 768 ? '92vw' : '640px'))

function syncViewport() {
  viewportWidth.value = window.innerWidth
}

function typeLabel(value?: string) {
  return modelTypes.value.find((item) => item.value === value)?.label || value || '-'
}

async function loadTypes() {
  try {
    modelTypes.value = (await systemApi.modelTypes()) as unknown as Record<string, any>[]
  } catch {
    modelTypes.value = []
  }
}

async function loadModels() {
  loading.list = true
  try {
    rows.value = (await systemApi.models({
      keyword: filters.keyword || undefined,
      modelType: filters.modelType || undefined,
      isEnabled: filters.isEnabled === '' ? undefined : filters.isEnabled,
    })) as unknown as Record<string, any>[]
  } finally {
    loading.list = false
  }
}

function resetFilters() {
  filters.keyword = ''
  filters.modelType = ''
  filters.isEnabled = ''
  loadModels()
}

function defaultApiBaseOf(type: string) {
  return String(modelTypes.value.find((item) => item.value === type)?.defaultApiBase || '')
}

/** 切换类型时联动默认地址；仅在地址为空或仍是其它类型的默认地址时才覆盖，避免改掉手填的自定义地址。 */
function onTypeChange(value: string) {
  const known = modelTypes.value.map((item) => String(item.defaultApiBase || '')).filter(Boolean)
  const current = String(form.apiBase || '').trim()
  if (!current || known.includes(current)) {
    form.apiBase = defaultApiBaseOf(value)
  }
}

function openCreate() {
  dialog.editing = false
  dialog.id = 0
  const first = String(modelTypes.value[0]?.value || 'deepseek')
  Object.assign(form, {
    name: '',
    modelType: first,
    apiBase: defaultApiBaseOf(first),
    apiKey: '',
    temperature: 0.2,
    maxTokens: 2048,
    topP: 1,
    timeoutSeconds: 30,
    isEnabled: true,
    isDefault: false,
    remark: '',
    version: 1,
  })
  dialog.visible = true
}

function openEdit(row: Record<string, any>) {
  dialog.editing = true
  dialog.id = row.id
  Object.assign(form, {
    name: row.name,
    modelType: row.modelType,
    apiBase: row.apiBase || '',
    // 回显的是掩码，提交时后端会识别为「不修改密钥」
    apiKey: row.apiKey || '',
    temperature: row.temperature,
    maxTokens: row.maxTokens,
    topP: row.topP,
    timeoutSeconds: row.timeoutSeconds,
    isEnabled: row.isEnabled,
    isDefault: row.isDefault,
    remark: row.remark || '',
    version: row.version,
  })
  dialog.visible = true
}

async function submit() {
  if (!String(form.name || '').trim()) {
    ElMessage.warning('请填写模型名称')
    return
  }
  if (form.isDefault && !form.isEnabled) {
    ElMessage.warning('请先启用该模型，再设为当前使用')
    return
  }
  dialog.saving = true
  try {
    if (dialog.editing) {
      await systemApi.updateModel(dialog.id, { ...form })
      ElMessage.success('模型配置已更新')
    } else {
      await systemApi.createModel({ ...form })
      ElMessage.success('模型配置已创建')
    }
    dialog.visible = false
    await loadModels()
  } finally {
    dialog.saving = false
  }
}

async function toggleStatus(row: Record<string, any>, isEnabled: boolean) {
  togglingId.value = row.id
  try {
    await systemApi.changeModelStatus(row.id, isEnabled)
    ElMessage.success(isEnabled ? '已启用' : '已禁用，「当前使用」已自动让位')
  } catch {
    /* 失败时下面的重新加载会把开关拨回真实状态 */
  } finally {
    togglingId.value = null
    await loadModels()
  }
}

async function setDefault(row: Record<string, any>) {
  await systemApi.setDefaultModel(row.id)
  ElMessage.success(`已将「${row.name}」设为当前使用`)
  await loadModels()
}

async function remove(row: Record<string, any>) {
  await ElMessageBox.confirm(`确认删除模型「${row.name}」？删除后不再出现在列表中。`, '删除确认', {
    type: 'warning',
  })
  await systemApi.deleteModel(row.id)
  ElMessage.success('已删除')
  await loadModels()
}

onMounted(async () => {
  window.addEventListener('resize', syncViewport)
  await loadTypes()
  await loadModels()
})

onBeforeUnmount(() => {
  window.removeEventListener('resize', syncViewport)
})
</script>

<style scoped>
.mb10 {
  margin-bottom: 10px;
}

.table-scroll {
  overflow-x: auto;
}

@media (max-width: 768px) {
  .table-scroll :deep(.el-table) {
    min-width: 900px;
  }
}
</style>
