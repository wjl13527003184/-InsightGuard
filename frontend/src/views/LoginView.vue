<template>
  <div class="login-page">
    <div class="login-card">
      <div class="login-brand">
        <el-icon class="login-icon"><Monitor /></el-icon>
        <div>
          <h1>舆情分析后台平台</h1>
          <p>只让负面词入库 · 从发现到归档的闭环处置</p>
        </div>
      </div>

      <el-form ref="formRef" :model="form" :rules="rules" size="large" @submit.prevent="submit">
        <el-form-item prop="username">
          <el-input v-model="form.username" placeholder="登录账号" clearable>
            <template #prefix><el-icon><User /></el-icon></template>
          </el-input>
        </el-form-item>
        <el-form-item prop="password">
          <el-input v-model="form.password" type="password" placeholder="密码" show-password @keyup.enter="submit">
            <template #prefix><el-icon><Lock /></el-icon></template>
          </el-input>
        </el-form-item>
        <el-form-item v-if="captcha.enabled" prop="captchaCode" class="captcha-item">
          <div class="captcha-row">
            <el-input
              v-model="form.captchaCode"
              placeholder="验证码"
              maxlength="8"
              autocomplete="off"
              clearable
              @keyup.enter="submit"
            >
              <template #prefix><el-icon><Key /></el-icon></template>
            </el-input>
            <button
              type="button"
              class="captcha-image"
              :disabled="captchaLoading"
              :title="captchaHint"
              :aria-label="`图形验证码，${captchaHint}`"
              @click="loadCaptcha()"
            >
              <img v-if="captcha.image" :src="captcha.image" alt="图形验证码" />
              <el-icon v-else-if="captchaLoading" class="is-loading"><Loading /></el-icon>
              <span v-else class="captcha-retry">点击获取</span>
            </button>
          </div>
          <div class="captcha-hint">{{ captchaHint }}</div>
        </el-form-item>
        <el-form-item>
          <el-button type="primary" style="width: 100%" :loading="loading" @click="submit">登 录</el-button>
        </el-form-item>
      </el-form>

      <el-alert v-if="showDemoTip" type="info" :closable="false" show-icon class="login-tip">
        <template #title>
          <div class="tip-title">演示账号（仅开发环境显示，口令见 frontend/.env.development）</div>
          <div class="tip-list" @click="fill">
            <el-link type="primary" @click="quick('admin')">admin（超级管理员）</el-link>
            <el-link type="primary" @click="quick('analyst')">analyst（分析员）</el-link>
            <el-link type="primary" @click="quick('operator')">operator（值班处置）</el-link>
            <el-link type="primary" @click="quick('viewer')">viewer（只读访客）</el-link>
          </div>
        </template>
      </el-alert>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, type FormInstance, type FormRules } from 'element-plus'

import { authApi } from '@/api'
import { useAppStore } from '@/stores/app'
import { useUserStore } from '@/stores/user'

const router = useRouter()
const route = useRoute()
const userStore = useUserStore()
const appStore = useAppStore()

const formRef = ref<FormInstance>()
const loading = ref(false)
// 不在源码中保留任何口令字面量：默认留空，由用户输入或开发期快捷登录填充
const form = reactive({ username: '', password: '', captchaCode: '' })

/**
 * 图形验证码（v1.20）：由服务端生成并校验，具备有效期与一次性使用特性。
 * 前端只持有 captchaId 与图片，答案不落前端。
 */
const captcha = reactive({ enabled: true, id: '', image: '', expiresIn: 120 })
const captchaLoading = ref(false)
const captchaExpireAt = ref(0)
const tickNow = ref(Date.now())
let tickTimer: number | undefined

const remainSeconds = computed(() => {
  if (!captcha.id) return 0
  return Math.max(0, Math.ceil((captchaExpireAt.value - tickNow.value) / 1000))
})

const captchaHint = computed(() => {
  if (captchaLoading.value) return '正在获取验证码…'
  if (!captcha.id) return '验证码获取失败，点击图片重试'
  if (remainSeconds.value <= 0) return '验证码已过期，点击图片换一张'
  return `看不清？点击图片换一张（${remainSeconds.value}s 后过期）`
})

/**
 * 演示账号入口仅在开发构建中渲染（生产构建 `import.meta.env.DEV` 为 false，
 * 该分支连同口令一同被摇树移除，不会进入产物）。
 */
const showDemoTip = import.meta.env.DEV
/** 开发期演示口令取自 frontend/.env.development 的 VITE_DEMO_PASSWORD。 */
const demoPassword = String(import.meta.env.VITE_DEMO_PASSWORD ?? '')

const rules: FormRules = {
  username: [{ required: true, message: '请输入登录账号', trigger: 'blur' }],
  password: [{ required: true, message: '请输入密码', trigger: 'blur' }],
  captchaCode: [
    {
      validator: (_rule: unknown, value: unknown, callback: (error?: Error) => void) => {
        if (!captcha.enabled) return callback()
        if (!String(value ?? '').trim()) return callback(new Error('请输入验证码'))
        return callback()
      },
      trigger: 'blur',
    },
  ],
}

async function loadCaptcha(options: { silent?: boolean } = {}): Promise<void> {
  if (captchaLoading.value) return
  captchaLoading.value = true
  try {
    const data = await authApi.captcha(form.username.trim() || undefined)
    captcha.enabled = data.enabled !== false
    captcha.id = captcha.enabled ? data.captchaId : ''
    captcha.image = captcha.enabled ? data.image : ''
    captcha.expiresIn = data.expiresIn || 120
    captchaExpireAt.value = captcha.id ? Date.now() + captcha.expiresIn * 1000 : 0
    form.captchaCode = ''
    if (!options.silent && !captcha.enabled) formRef.value?.clearValidate('captchaCode')
  } catch {
    /* 提示已由请求拦截器统一处理（如 429 获取过于频繁） */
    captcha.id = ''
    captcha.image = ''
    captchaExpireAt.value = 0
  } finally {
    captchaLoading.value = false
  }
}

function startTicker(): void {
  stopTicker()
  tickTimer = window.setInterval(() => {
    tickNow.value = Date.now()
    // 到期自动换一张，用户不会拿着已过期的验证码去提交
    if (captcha.id && remainSeconds.value <= 0) void loadCaptcha({ silent: true })
  }, 1000)
}

function stopTicker(): void {
  if (tickTimer) {
    window.clearInterval(tickTimer)
    tickTimer = undefined
  }
}

function quick(username: string) {
  form.username = username
  form.password = demoPassword
}

function fill() {
  /* 占位，避免点击容器时冒泡报错 */
}

async function submit() {
  const valid = await formRef.value?.validate().catch(() => false)
  if (!valid) return
  if (captcha.enabled && !captcha.id) {
    await loadCaptcha({ silent: true })
    ElMessage.warning('验证码已失效，请重新输入')
    return
  }
  loading.value = true
  try {
    await userStore.login(
      form.username.trim(),
      form.password,
      captcha.enabled ? { captchaId: captcha.id, captchaCode: form.captchaCode.trim() } : undefined,
    )
    ElMessage.success(`欢迎回来，${userStore.displayName}`)
    appStore.refreshUnread().catch(() => undefined)
    const redirect = (route.query.redirect as string) || '/dashboard'
    router.replace(redirect)
  } catch {
    /* 错误提示已在拦截器统一处理；验证码为一次性，失败后必须换一张再试 */
    if (captcha.enabled) void loadCaptcha({ silent: true })
  } finally {
    loading.value = false
  }
}

onMounted(() => {
  void loadCaptcha()
  startTicker()
})

onBeforeUnmount(stopTicker)
</script>

<style scoped>
.login-page {
  display: flex;
  align-items: center;
  justify-content: center;
  min-height: 100vh;
  padding: 20px;
  background: linear-gradient(135deg, #1b2a41 0%, #2b6cb0 55%, #4d8fd6 100%);
}

.login-card {
  width: 100%;
  max-width: 420px;
  padding: 32px 28px;
  background: var(--yq-panel);
  border-radius: 14px;
  box-shadow: 0 18px 48px rgba(0, 0, 0, 0.28);
}

.login-brand {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-bottom: 24px;
}

.login-icon {
  font-size: 36px;
  color: var(--yq-primary);
}

.login-brand h1 {
  margin: 0;
  font-size: 19px;
}

.login-brand p {
  margin: 4px 0 0;
  color: var(--yq-text-weak);
  font-size: 12px;
}

/* 验证码：输入框自适应剩余宽度，图片按钮固定宽度；窄屏下等比缩小 */
.captcha-row {
  display: flex;
  align-items: stretch;
  gap: 10px;
  width: 100%;
}

.captcha-row .el-input {
  flex: 1 1 auto;
  min-width: 0;
}

.captcha-image {
  display: flex;
  flex: 0 0 132px;
  align-items: center;
  justify-content: center;
  width: 132px;
  height: 40px;
  padding: 0;
  overflow: hidden;
  font-size: 12px;
  color: var(--yq-text-weak);
  cursor: pointer;
  background: #f6f8fc;
  border: 1px solid var(--el-border-color);
  border-radius: 6px;
  transition: border-color 0.2s ease;
}

.captcha-image:hover:not(:disabled) {
  border-color: var(--yq-primary);
}

.captcha-image:disabled {
  cursor: progress;
  opacity: 0.75;
}

.captcha-image img {
  display: block;
  width: 100%;
  height: 100%;
  object-fit: cover;
}

.captcha-hint {
  width: 100%;
  margin-top: 4px;
  font-size: 12px;
  line-height: 1.4;
  color: var(--yq-text-weak);
}

.login-tip {
  margin-top: 4px;
}

.tip-title {
  font-weight: 600;
}

.tip-list {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  margin-top: 6px;
  font-size: 12px;
}

/* 移动端（375 断点）：收窄内边距与验证码图片，避免输入框被挤压 */
@media (max-width: 400px) {
  .login-card {
    padding: 26px 18px;
  }

  .captcha-image {
    flex-basis: 112px;
    width: 112px;
  }
}
</style>
