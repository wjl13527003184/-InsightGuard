<template>
  <div class="login-page">
    <div class="login-shell">
      <!-- 左侧：校园品牌区（校徽 + 校名拼接的院校标识） -->
      <section class="brand-panel">
        <div class="brand-grid" aria-hidden="true"></div>
        <div class="brand-orbit" aria-hidden="true"></div>
        <div class="brand-campus" aria-hidden="true">
          <svg viewBox="0 0 640 180" preserveAspectRatio="xMidYMax slice" fill="currentColor">
            <circle cx="66" cy="122" r="24" />
            <rect x="62" y="136" width="8" height="44" rx="3" />
            <rect x="150" y="92" width="126" height="88" rx="4" />
            <path d="M142 92 L213 54 L284 92 Z" />
            <rect x="300" y="56" width="52" height="124" rx="4" />
            <path d="M292 56 L326 28 L360 56 Z" />
            <rect x="392" y="108" width="104" height="72" rx="4" />
            <rect x="516" y="128" width="96" height="52" rx="4" />
            <rect x="0" y="174" width="640" height="6" />
          </svg>
        </div>

        <div class="brand-content">
          <div class="brand-mark">
            <img class="brand-logo" :src="schoolLogo" alt="广东白云学院校徽" />
            <div class="brand-wordmark">
              <img class="brand-name" :src="schoolName" alt="广东白云学院" />
              <span class="brand-name-en">GUANGDONG BAIYUN UNIVERSITY</span>
            </div>
          </div>

          <h2 class="brand-title">校园舆情分析平台</h2>
          <p class="brand-subtitle">从监测发现到分级处置、归档复盘的闭环管理，守护校园网络空间</p>

          <ul class="brand-points">
            <li><el-icon><DataLine /></el-icon><span>全平台舆情监测</span></li>
            <li><el-icon><BellFilled /></el-icon><span>风险分级预警</span></li>
            <li><el-icon><CircleCheck /></el-icon><span>派单闭环处置</span></li>
          </ul>
        </div>

        <p class="brand-footer">© {{ currentYear }} 广东白云学院 · 校园舆情分析平台</p>
      </section>

      <!-- 右侧：登录表单区 -->
      <section class="form-panel">
        <div class="form-card">
          <header class="form-head">
            <p class="form-eyebrow">Guangdong Baiyun University</p>
            <h1>欢迎登录</h1>
            <p class="form-desc">请使用统一身份账号登录，进入校园舆情分析平台</p>
          </header>

          <el-form ref="formRef" :model="form" :rules="rules" size="large" @submit.prevent="submit">
            <el-form-item prop="username">
              <el-input v-model="form.username" placeholder="登录账号" clearable autocomplete="username">
                <template #prefix><el-icon><User /></el-icon></template>
              </el-input>
            </el-form-item>
            <el-form-item prop="password">
              <el-input
                v-model="form.password"
                type="password"
                placeholder="密码"
                show-password
                autocomplete="current-password"
                @keyup.enter="submit"
              >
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

            <div class="form-options">
              <el-checkbox v-model="remember">记住账号</el-checkbox>
              <button type="button" class="link-btn" @click="help('forgot')">忘记密码？</button>
            </div>

            <el-form-item class="submit-item">
              <el-button class="submit-btn" type="primary" :loading="loading" @click="submit">登 录</el-button>
            </el-form-item>
          </el-form>

          <div class="form-links">
            <button type="button" class="link-btn" @click="help('account')">账号问题</button>
            <span class="dot">·</span>
            <button type="button" class="link-btn" @click="help('contact')">联系管理员</button>
          </div>

          <div v-if="showDemoTip" class="demo-card">
            <div class="demo-head">
              <el-icon><InfoFilled /></el-icon>
              <span>演示账号（仅开发环境显示，口令见 frontend/.env.development）</span>
            </div>
            <div class="demo-list">
              <button
                v-for="item in demoAccounts"
                :key="item.username"
                type="button"
                class="demo-chip"
                @click="quick(item.username)"
              >
                {{ item.username }}（{{ item.label }}）
              </button>
            </div>
          </div>

          <p class="form-copyright">技术支持：学校信息中心 · 仅限校内授权人员使用</p>
        </div>
      </section>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, type FormInstance, type FormRules } from 'element-plus'

import { authApi } from '@/api'
import schoolLogo from '@/assets/brand/university-logo.png'
import schoolName from '@/assets/brand/university-name.svg'
import { useAppStore } from '@/stores/app'
import { useUserStore } from '@/stores/user'

const router = useRouter()
const route = useRoute()
const userStore = useUserStore()
const appStore = useAppStore()

const REMEMBER_KEY = 'yq_remember_username'
const rememberedUser = localStorage.getItem(REMEMBER_KEY) || ''

const formRef = ref<FormInstance>()
const loading = ref(false)
// 不在源码中保留任何口令字面量：默认留空，由用户输入或开发期快捷登录填充
const form = reactive({ username: rememberedUser, password: '', captchaCode: '' })
const remember = ref(Boolean(rememberedUser))
const currentYear = new Date().getFullYear()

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

const demoAccounts = [
  { username: 'admin', label: '超级管理员' },
  { username: 'analyst', label: '分析员' },
  { username: 'operator', label: '值班处置' },
  { username: 'viewer', label: '只读访客' },
]

const helpText: Record<'forgot' | 'account' | 'contact', string> = {
  forgot: '请联系学校信息中心重置密码，或通过统一身份认证平台自助找回',
  account: '账号由学校统一身份中心分配，如需开通或调整权限请联系信息中心',
  contact: '请联系学校信息中心（工作日 8:30–17:30）协助处理',
}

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

function help(kind: keyof typeof helpText) {
  ElMessage.info(helpText[kind])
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
    if (remember.value) localStorage.setItem(REMEMBER_KEY, form.username.trim())
    else localStorage.removeItem(REMEMBER_KEY)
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

<style scoped src="./login-view.css"></style>
