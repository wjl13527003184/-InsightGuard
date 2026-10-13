<template>
  <div class="yq-page">
    <div class="yq-page-header">
      <div>
        <h2 class="yq-page-title">通知通道配置</h2>
        <p class="yq-page-desc">预警触达通道参数 · 密钥字段掩码显示，留空表示不修改（NFR-008）</p>
      </div>
      <div class="yq-toolbar">
        <el-button :icon="Refresh" :loading="loading.sms || loading.email" @click="reloadActive">刷新</el-button>
      </div>
    </div>

    <el-alert class="mb10" type="info" :closable="false" show-icon>
      <template #title>
        本期不接入真实短信与电话网关：模拟发送同样落 alert_send_log（isSimulated = true）；配置了 SMTP 时邮件会真实发送。
      </template>
    </el-alert>

    <div class="yq-panel">
      <div class="yq-panel-body">
        <el-tabs v-model="activeTab">
          <el-tab-pane label="短信 / 电话" name="sms">
            <el-form label-width="150px" style="max-width: 640px" v-loading="loading.sms">
              <el-form-item label="短信服务商">
                <el-input v-model="smsForm.sms_provider" placeholder="mock 表示模拟发送" />
              </el-form-item>
              <el-form-item label="API Key">
                <el-input v-model="smsForm.sms_api_key" type="password" show-password :placeholder="secretHint(metaMap.sms.sms_api_key)" />
              </el-form-item>
              <el-form-item label="短信签名">
                <el-input v-model="smsForm.sms_sign" :placeholder="secretHint(metaMap.sms.sms_sign)" />
              </el-form-item>
              <el-form-item label="接入地址">
                <el-input v-model="smsForm.sms_endpoint" placeholder="https://..." />
              </el-form-item>
              <el-form-item label="启用电话外呼">
                <el-switch v-model="smsForm.phone_alert_enabled" />
                <span class="yq-muted">关闭后高档预警不再记录外呼任务</span>
              </el-form-item>
            </el-form>
            <div class="yq-toolbar">
              <el-button v-if="canEdit" type="primary" :loading="loading.saving" @click="saveGroup('sms')">保存</el-button>
              <el-button v-if="canEdit" :loading="loading.testSms" @click="runTest(['sms', 'phone'])">连通性测试（短信 + 电话）</el-button>
            </div>
          </el-tab-pane>

          <el-tab-pane label="邮箱" name="email">
            <el-form label-width="150px" style="max-width: 640px" v-loading="loading.email">
              <el-form-item label="SMTP 主机"><el-input v-model="emailForm.smtp_host" placeholder="smtp.example.com" /></el-form-item>
              <el-form-item label="SMTP 端口"><el-input-number v-model="emailForm.smtp_port" :min="1" :max="65535" /></el-form-item>
              <el-form-item label="SMTP 账号"><el-input v-model="emailForm.smtp_user" /></el-form-item>
              <el-form-item label="SMTP 密码">
                <el-input v-model="emailForm.smtp_password" type="password" show-password :placeholder="secretHint(metaMap.email.smtp_password)" />
              </el-form-item>
              <el-form-item label="发件人地址"><el-input v-model="emailForm.smtp_from" placeholder="noreply@example.com" /></el-form-item>
              <el-form-item label="使用 SSL"><el-switch v-model="emailForm.smtp_ssl" /></el-form-item>
            </el-form>
            <div class="yq-toolbar">
              <el-button v-if="canEdit" type="primary" :loading="loading.saving" @click="saveGroup('email')">保存</el-button>
              <el-button v-if="canEdit" :loading="loading.testEmail" @click="runTest(['email'])">连通性测试（邮件）</el-button>
            </div>
          </el-tab-pane>
        </el-tabs>
      </div>
    </div>

    <div v-if="testResults.length" class="yq-panel">
      <div class="yq-panel-title"><span>连通性测试结果</span></div>
      <div class="yq-panel-body table-scroll">
        <el-table :data="testResults" size="small" border>
          <el-table-column label="通道" width="90">
            <template #default="{ row }">{{ CHANNEL_LABELS[row.channel] || row.channel }}</template>
          </el-table-column>
          <el-table-column prop="target" label="目标" min-width="170" show-overflow-tooltip />
          <el-table-column label="状态" width="100">
            <template #default="{ row }">
              <el-tag size="small" :type="row.status === 'success' ? 'success' : 'danger'">
                {{ row.status === 'success' ? '成功' : '失败' }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column label="是否模拟" width="100">
            <template #default="{ row }">
              <el-tag size="small" :type="row.isSimulated ? 'warning' : 'success'" effect="plain">
                {{ row.isSimulated ? '模拟' : '真实' }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column prop="errorMsg" label="备注" min-width="200" show-overflow-tooltip />
        </el-table>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { Refresh } from '@element-plus/icons-vue'

import { alertApi, systemApi } from '@/api'
import { useUserStore } from '@/stores/user'
import { CHANNEL_LABELS } from '@/utils/constants'

const userStore = useUserStore()
const canEdit = computed(() => userStore.can('system:channel'))

const activeTab = ref('sms')
const loading = reactive({ sms: false, email: false, saving: false, testSms: false, testEmail: false })

const smsMeta = ref<Record<string, any>[]>([])
const emailMeta = ref<Record<string, any>[]>([])
const metaMap = computed<Record<string, Record<string, any>>>(() => ({
  sms: Object.fromEntries(smsMeta.value.map((item) => [String(item.configKey), item])),
  email: Object.fromEntries(emailMeta.value.map((item) => [String(item.configKey), item])),
}))

const smsForm = reactive<Record<string, any>>({
  sms_provider: '',
  sms_api_key: '',
  sms_sign: '',
  sms_endpoint: '',
  phone_alert_enabled: true,
})
const emailForm = reactive<Record<string, any>>({
  smtp_host: '',
  smtp_port: 465,
  smtp_user: '',
  smtp_password: '',
  smtp_from: '',
  smtp_ssl: true,
})

const testResults = ref<Record<string, any>[]>([])

function secretHint(item?: Record<string, any>) {
  return item?.configValue ? '已配置（掩码显示），留空表示不修改' : '未配置，请输入'
}

function toBool(value: unknown) {
  return ['true', '1', 'yes', true].includes(value as never)
}

async function loadGroup(group: 'sms' | 'email') {
  loading[group] = true
  try {
    const items = (await systemApi.configs({ group })) as unknown as Record<string, any>[]
    if (group === 'sms') {
      smsMeta.value = items
      items.forEach((item) => {
        const key = String(item.configKey)
        if (!(key in smsForm)) return
        if (key === 'phone_alert_enabled') smsForm[key] = toBool(item.configValue)
        else if (!item.isSecret) smsForm[key] = item.configValue ?? ''
      })
    } else {
      emailMeta.value = items
      items.forEach((item) => {
        const key = String(item.configKey)
        if (!(key in emailForm)) return
        if (key === 'smtp_ssl') emailForm[key] = toBool(item.configValue)
        else if (key === 'smtp_port') emailForm[key] = Number(item.configValue) || 465
        else if (!item.isSecret) emailForm[key] = item.configValue ?? ''
      })
    }
  } catch {
    if (group === 'sms') smsMeta.value = []
    else emailMeta.value = []
  } finally {
    loading[group] = false
  }
}

async function saveGroup(group: 'sms' | 'email') {
  const meta = group === 'sms' ? smsMeta.value : emailMeta.value
  const values = group === 'sms' ? smsForm : emailForm
  const items = meta
    .filter((item) => String(item.configKey) in values)
    .filter((item) => !(item.isSecret && !values[String(item.configKey)]))
    .map((item) => {
      const key = String(item.configKey)
      const raw = values[key]
      return {
        configKey: item.configKey,
        configValue: typeof raw === 'boolean' ? String(raw) : String(raw ?? ''),
        version: item.version,
      }
    })
  if (!items.length) {
    ElMessage.warning('没有需要保存的修改')
    return
  }
  loading.saving = true
  try {
    await systemApi.updateConfigs(items)
    ElMessage.success('配置已保存')
    await loadGroup(group)
  } finally {
    loading.saving = false
  }
}

async function runTest(channels: string[]) {
  const key = channels[0] === 'sms' ? 'testSms' : 'testEmail'
  loading[key] = true
  try {
    testResults.value = (await alertApi.testNotify({ channels, title: '舆情预警通道连通性测试' })) as Record<string, any>[]
    ElMessage.success('连通性测试已执行')
  } finally {
    loading[key] = false
  }
}

function reloadActive() {
  loadGroup('sms')
  loadGroup('email')
}

onMounted(reloadActive)
</script>

<style scoped>
.mb10 {
  margin-bottom: 10px;
}

.table-scroll {
  overflow-x: auto;
}
</style>
