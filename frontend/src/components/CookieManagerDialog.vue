<template>
  <el-dialog
    :model-value="modelValue"
    title="Cookie 管理"
    width="min(960px, 96vw)"
    top="6vh"
    @update:model-value="(val: boolean) => emit('update:modelValue', val)"
    @open="loadAll"
  >
    <div class="yq-muted cookie-tip">
      这里的 Cookie 用于让采集器以「你的登录态」访问公开页面。获取方式：浏览器登录对应站点后按
      <code>F12</code> → <code>Application</code> → <code>Cookies</code>，把整串复制下来用「批量导入」粘贴即可。
      库里没有配置时，采集会自动回落到 <code>backend/.env</code> 里的旧值。
    </div>

    <el-tabs v-model="activePlatform" @tab-change="loadItems">
      <el-tab-pane
        v-for="platform in platforms"
        :key="platform.code"
        :name="platform.code"
      >
        <template #label>
          <span class="cookie-tab">
            {{ platform.name }}
            <el-tag size="small" type="info">{{ platform.count }}</el-tag>
          </span>
        </template>

        <div class="cookie-toolbar">
          <div class="cookie-toolbar-left">
            <el-button type="primary" size="small" @click="openCreate">新增 Cookie</el-button>
            <el-button size="small" @click="openImport">批量导入</el-button>
            <el-button size="small" @click="openExport">导出</el-button>
            <el-button size="small" type="danger" plain @click="clearPlatform">清除本平台</el-button>
          </div>
          <div class="yq-muted cookie-desc">{{ platform.description }}（建议域名 {{ platform.domainHint }}）</div>
        </div>

        <el-alert
          v-if="platform.usingEnvFallback"
          type="info"
          :closable="false"
          show-icon
          class="mb10"
          title="当前库里没有该平台的 Cookie，采集正在使用 backend/.env 中的配置"
        />

        <el-table :data="filteredItems" size="small" v-loading="loading" class="cookie-table">
          <el-table-column prop="name" label="名称" min-width="150" show-overflow-tooltip />
          <el-table-column label="值" min-width="170">
            <template #default="{ row }">
              <span class="cookie-value">{{ row.value }}</span>
              <span class="yq-muted cookie-len">（{{ row.valueLength }} 字符）</span>
            </template>
          </el-table-column>
          <el-table-column prop="domain" label="域名" min-width="130" show-overflow-tooltip>
            <template #default="{ row }">{{ row.domain || platform.domainHint }}</template>
          </el-table-column>
          <el-table-column prop="path" label="路径" width="80" />
          <el-table-column label="过期时间" width="180">
            <template #default="{ row }">
              <span>{{ row.expiresAt || '会话级（未登记）' }}</span>
              <el-tag size="small" :type="expiryTagType(row.expiryStatus)" class="cookie-expiry">
                {{ expiryText(row.expiryStatus) }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column label="操作" width="120" align="center" fixed="right">
            <template #default="{ row }">
              <el-button size="small" link type="primary" @click="openEdit(row)">编辑</el-button>
              <el-button size="small" link type="danger" @click="removeItem(row)">删除</el-button>
            </template>
          </el-table-column>
        </el-table>

        <div class="yq-muted cookie-foot">
          值以密文存储、页面只显示掩码；编辑时留空表示「不修改」。过期时间留空即视为会话级，
          不确定时建议留空——系统每 6 小时会自动探测 Cookie 是否仍然有效。
        </div>
      </el-tab-pane>
    </el-tabs>

    <!-- 新增 / 编辑 -->
    <el-dialog v-model="formVisible" :title="editingId ? '编辑 Cookie' : '新增 Cookie'" width="480px" append-to-body>
      <el-form :model="form" label-width="92px">
        <el-form-item label="平台">
          <el-tag>{{ currentPlatformName }}</el-tag>
        </el-form-item>
        <el-form-item label="名称" required>
          <el-select
            v-model="form.name"
            allow-create
            filterable
            default-first-option
            placeholder="如 BDUSS / SUB / SESSDATA"
            class="cookie-full"
          >
            <el-option v-for="opt in nameSuggestions" :key="opt" :label="opt" :value="opt" />
          </el-select>
        </el-form-item>
        <el-form-item label="值" :required="!editingId">
          <el-input
            v-model="form.value"
            type="textarea"
            :rows="3"
            :placeholder="editingId ? '留空表示不修改当前值（出于安全不回显）' : '粘贴该 Cookie 的值，如 1a2b3c...'"
          />
        </el-form-item>
        <el-form-item label="域名">
          <el-input v-model="form.domain" :placeholder="`默认 ${currentPlatformDomain}`" />
        </el-form-item>
        <el-form-item label="路径">
          <el-input v-model="form.path" placeholder="/" />
        </el-form-item>
        <el-form-item label="过期时间">
          <el-date-picker
            v-model="form.expiresAt"
            type="datetime"
            value-format="YYYY-MM-DD HH:mm:ss"
            placeholder="留空表示会话级/未知"
            class="cookie-full"
          />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="formVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="submitForm">保存</el-button>
      </template>
    </el-dialog>

    <!-- 批量导入 -->
    <el-dialog v-model="importVisible" title="批量导入 Cookie" width="560px" append-to-body>
      <div class="yq-muted mb10">
        直接把浏览器复制的整串粘进来即可，例如
        <code>BDUSS=xxxx; PSTM=123456; BAIDUID=abc</code>；也支持 Chrome 插件导出的 JSON 数组。
      </div>
      <el-input v-model="importText" type="textarea" :rows="8" placeholder="粘贴 Cookie 内容..." />
      <el-radio-group v-model="importMode" class="mt10">
        <el-radio value="merge">合并（同名覆盖，推荐）</el-radio>
        <el-radio value="replace">覆盖（先清空该平台已有 Cookie）</el-radio>
      </el-radio-group>
      <template #footer>
        <el-button @click="importVisible = false">取消</el-button>
        <el-button type="primary" :loading="importing" @click="submitImport">开始导入</el-button>
      </template>
    </el-dialog>

    <!-- 导出 -->
    <el-dialog v-model="exportVisible" title="导出 Cookie" width="560px" append-to-body>
      <el-checkbox v-model="includeValues" @change="refreshExport">
        包含真实值（含凭据，请勿截图外传）
      </el-checkbox>
      <el-input v-model="exportText" type="textarea" :rows="10" readonly class="mt10" />
      <template #footer>
        <el-button @click="copyExport">复制到剪贴板</el-button>
        <el-button @click="downloadExport">下载文本</el-button>
        <el-button type="primary" @click="exportVisible = false">关闭</el-button>
      </template>
    </el-dialog>
  </el-dialog>
</template>

<script setup lang="ts">
import { ElMessage, ElMessageBox } from 'element-plus'
import { computed, reactive, ref } from 'vue'

import { cookieApi, type CookieItem, type CookiePlatformMeta } from '@/api'

defineProps<{ modelValue: boolean }>()
const emit = defineEmits<{ (e: 'update:modelValue', value: boolean): void }>()

const platforms = ref<CookiePlatformMeta[]>([])
const items = ref<CookieItem[]>([])
const loading = ref(false)
const activePlatform = ref('baidu')

const formVisible = ref(false)
const saving = ref(false)
const editingId = ref<number | null>(null)
const form = reactive({ name: '', value: '', domain: '', path: '/', expiresAt: '' as string | null })

const importVisible = ref(false)
const importing = ref(false)
const importText = ref('')
const importMode = ref<'merge' | 'replace'>('merge')

const exportVisible = ref(false)
const includeValues = ref(false)
const exportText = ref('')

const NAME_SUGGESTIONS: Record<string, string[]> = {
  baidu: ['BDUSS', 'BDUSS_BFESS', 'PSTM', 'BAIDUID', 'BAIDUID_BFESS', 'STOKEN', 'ZFY'],
  weibo: ['SUB', 'SUBP', 'SSOLoginState', 'XSRF-TOKEN', 'WBPSESS'],
  bilibili: ['SESSDATA', 'bili_jct', 'DedeUserID', 'DedeUserID__ckMd5', 'buvid3'],
}

const currentPlatform = computed(
  () => platforms.value.find((item) => item.code === activePlatform.value) || null,
)
const currentPlatformName = computed(() => currentPlatform.value?.name || '')
const currentPlatformDomain = computed(() => currentPlatform.value?.domainHint || '')
const nameSuggestions = computed(() => NAME_SUGGESTIONS[activePlatform.value] || [])
const filteredItems = computed(() =>
  items.value.filter((item) => item.platformCode === activePlatform.value),
)

function expiryText(status: string): string {
  const map: Record<string, string> = {
    expired: '已过期',
    soon: '即将过期',
    ok: '有效',
    session: '会话级',
  }
  return map[status] || '未知'
}

function expiryTagType(status: string): 'danger' | 'warning' | 'success' | 'info' {
  if (status === 'expired') return 'danger'
  if (status === 'soon') return 'warning'
  if (status === 'ok') return 'success'
  return 'info'
}

async function loadAll() {
  loading.value = true
  try {
    const data = await cookieApi.list()
    platforms.value = data.platforms || []
    items.value = data.items || []
    if (!platforms.value.some((item) => item.code === activePlatform.value)) {
      activePlatform.value = platforms.value[0]?.code || 'baidu'
    }
  } finally {
    loading.value = false
  }
}

async function loadItems() {
  const data = await cookieApi.list(activePlatform.value)
  platforms.value = data.platforms || platforms.value
  items.value = data.items || []
}

function openCreate() {
  editingId.value = null
  form.name = ''
  form.value = ''
  form.domain = currentPlatformDomain.value
  form.path = '/'
  form.expiresAt = ''
  formVisible.value = true
}

function openEdit(row: CookieItem) {
  editingId.value = row.id
  form.name = row.name
  form.value = ''
  form.domain = row.domain || currentPlatformDomain.value
  form.path = row.path || '/'
  form.expiresAt = row.expiresAt
  formVisible.value = true
}

async function submitForm() {
  if (!form.name.trim()) {
    ElMessage.warning('请填写 Cookie 名称')
    return
  }
  if (!editingId.value && !form.value.trim()) {
    ElMessage.warning('请填写 Cookie 值')
    return
  }
  saving.value = true
  try {
    const payload = {
      platformCode: activePlatform.value,
      name: form.name.trim(),
      value: form.value.trim() || undefined,
      domain: form.domain,
      path: form.path || '/',
      expiresAt: form.expiresAt || null,
    }
    if (editingId.value) await cookieApi.update(editingId.value, payload)
    else await cookieApi.save(payload)
    ElMessage.success('已保存')
    formVisible.value = false
    await loadAll()
  } finally {
    saving.value = false
  }
}

async function removeItem(row: CookieItem) {
  await ElMessageBox.confirm(
    `确定删除 Cookie「${row.name}」吗？删除后采集将不再携带该键。`,
    '删除确认',
    { type: 'warning' },
  )
  await cookieApi.remove(row.id)
  ElMessage.success('已删除')
  await loadAll()
}

async function clearPlatform() {
  const name = currentPlatformName.value
  await ElMessageBox.confirm(
    `将清空「${name}」下全部 Cookie（不会修改 backend/.env）。确定继续？`,
    '清除确认',
    { type: 'warning' },
  )
  const result = await cookieApi.clear(activePlatform.value)
  ElMessage.success(`已清除 ${result.removed ?? 0} 条`)
  await loadAll()
}

function openImport() {
  importText.value = ''
  importMode.value = 'merge'
  importVisible.value = true
}

async function submitImport() {
  if (!importText.value.trim()) {
    ElMessage.warning('请先粘贴 Cookie 内容')
    return
  }
  importing.value = true
  try {
    const result = await cookieApi.import({
      platformCode: activePlatform.value,
      text: importText.value,
      mode: importMode.value,
    })
    ElMessage.success(
      `导入完成：新增 ${result.created ?? 0} 条，更新 ${result.updated ?? 0} 条` +
        (result.removed ? `，清除 ${result.removed} 条` : ''),
    )
    importVisible.value = false
    await loadAll()
  } finally {
    importing.value = false
  }
}

async function openExport() {
  includeValues.value = false
  exportVisible.value = true
  await refreshExport()
}

async function refreshExport() {
  if (includeValues.value) {
    try {
      await ElMessageBox.confirm(
        '导出内容将包含 Cookie 真实值，等同于账号凭据。请勿截图外传或提交到代码仓库。',
        '安全确认',
        { type: 'warning', confirmButtonText: '仍然导出', cancelButtonText: '改为掩码导出' },
      )
    } catch {
      includeValues.value = false
    }
  }
  const data = await cookieApi.export(activePlatform.value, includeValues.value)
  exportText.value = data.content
}

async function copyExport() {
  try {
    await navigator.clipboard.writeText(exportText.value)
    ElMessage.success('已复制')
  } catch {
    ElMessage.warning('浏览器拒绝访问剪贴板，请手动选中复制')
  }
}

function downloadExport() {
  const blob = new Blob([exportText.value], { type: 'text/plain;charset=utf-8' })
  const link = document.createElement('a')
  link.href = URL.createObjectURL(blob)
  link.download = `cookies-${activePlatform.value}.txt`
  link.click()
  URL.revokeObjectURL(link.href)
}

defineExpose({ loadAll })
</script>

<style scoped>
.cookie-tip {
  margin-bottom: 10px;
  font-size: 12px;
  line-height: 1.6;
}

.cookie-tab {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.cookie-toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 10px;
}

.cookie-toolbar-left {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.cookie-desc {
  font-size: 12px;
}

.cookie-value {
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
  font-size: 12px;
}

.cookie-len {
  margin-left: 4px;
  font-size: 12px;
}

.cookie-expiry {
  margin-left: 6px;
}

.cookie-foot {
  margin-top: 8px;
  font-size: 12px;
  line-height: 1.6;
}

.cookie-full {
  width: 100%;
}
</style>
