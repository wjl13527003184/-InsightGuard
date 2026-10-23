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

<style scoped>
.login-page {
  display: flex;
  align-items: center;
  justify-content: center;
  min-height: 100vh;
  padding: clamp(12px, 3.2vh, 32px) clamp(12px, 3vw, 40px);
  color: #0f2942;
  background:
    radial-gradient(70% 55% at 12% 0%, #e7eff8 0%, rgba(231, 239, 248, 0) 62%),
    #eef3f9;

  /* 校验错误态用更沉稳的砖红，避免默认亮粉红与深蓝品牌色冲突 */
  --el-color-danger: #c85a56;
  --el-color-error: #c85a56;
}

.login-shell {
  display: flex;
  width: 100%;
  max-width: 1360px;
  min-height: min(760px, calc(100vh - 64px));
  overflow: hidden;
  background: #fff;
  border-radius: 26px;
  box-shadow:
    0 30px 70px rgba(18, 50, 79, 0.14),
    0 2px 8px rgba(18, 50, 79, 0.05);
}

/* ---------------------------------------------------------------- 左侧品牌区 */
.brand-panel {
  position: relative;
  display: flex;
  flex: 1 1 48%;
  flex-direction: column;
  justify-content: center;
  overflow: hidden;
  padding: 64px clamp(36px, 4.6vw, 80px) 88px;
  color: #fff;
  background:
    radial-gradient(72% 56% at 88% 2%, rgba(112, 182, 246, 0.24) 0%, rgba(112, 182, 246, 0) 62%),
    radial-gradient(60% 52% at 4% 96%, rgba(72, 146, 200, 0.2) 0%, rgba(72, 146, 200, 0) 66%),
    linear-gradient(155deg, #12324f 0%, #1b4a76 44%, #25608f 100%);
}

/* 右缘极淡收束：让深蓝在最右端略微下沉，避免与白色形成生硬亮边 */
.brand-panel::after {
  position: absolute;
  top: 0;
  right: 0;
  bottom: 0;
  width: 64px;
  pointer-events: none;
  content: '';
  background: linear-gradient(270deg, rgba(255, 255, 255, 0.06), rgba(255, 255, 255, 0));
}

.brand-grid {
  position: absolute;
  inset: 0;
  background-image: radial-gradient(rgba(255, 255, 255, 0.14) 1px, transparent 1px);
  background-size: 28px 28px;
  opacity: 0.32;
  mask-image: linear-gradient(180deg, rgba(0, 0, 0, 0.9), transparent 78%);
}

.brand-orbit {
  position: absolute;
  top: -150px;
  right: -170px;
  width: 620px;
  height: 620px;
  border: 1px solid rgba(255, 255, 255, 0.1);
  border-radius: 50%;
}

.brand-orbit::before {
  position: absolute;
  inset: 120px;
  content: '';
  background: radial-gradient(circle, rgba(120, 190, 255, 0.16), transparent 70%);
  border-radius: 50%;
}

.brand-orbit::after {
  position: absolute;
  inset: 86px;
  content: '';
  border: 1px solid rgba(255, 255, 255, 0.14);
  border-radius: 50%;
}

.brand-campus {
  position: absolute;
  right: 0;
  bottom: 0;
  left: 0;
  height: 160px;
  color: rgba(255, 255, 255, 0.06);
  pointer-events: none;
}

.brand-campus svg {
  display: block;
  width: 100%;
  height: 100%;
}

.brand-content {
  position: relative;
  z-index: 2;
  max-width: 560px;
}

/* 校徽 + 校名左右拼接，形成院校标识 */
.brand-mark {
  display: flex;
  align-items: center;
  gap: clamp(14px, 2vw, 22px);
}

.brand-logo {
  width: 92px;
  height: 92px;
  padding: 5px;
  background: #fff;
  border-radius: 50%;
  box-shadow: 0 14px 34px rgba(0, 0, 0, 0.34);
}

/* 中文校名为矢量字形，任意缩放保持锐利；英文副标用文本渲染，避免位图模糊 */
.brand-wordmark {
  display: flex;
  flex-direction: column;
  gap: 7px;
}

.brand-name {
  display: block;
  width: 208px;
  height: auto;
}

.brand-name-en {
  font-size: 10.5px;
  line-height: 1;
  letter-spacing: 0.1em;
  color: rgba(255, 255, 255, 0.88);
  white-space: nowrap;
}

.brand-title {
  margin: 34px 0 0;
  padding-top: 18px;
  font-size: clamp(24px, 2.4vw, 32px);
  font-weight: 600;
  letter-spacing: 0.08em;
}

/* 标题上的细装饰线，呼应校徽的典雅基调 */
.brand-title::before {
  display: block;
  width: 34px;
  height: 2px;
  margin-bottom: 18px;
  content: '';
  background: linear-gradient(90deg, rgba(214, 177, 110, 0.95), rgba(214, 177, 110, 0));
  border-radius: 2px;
}

.brand-subtitle {
  margin: 12px 0 0;
  font-size: 14px;
  line-height: 1.9;
  color: rgba(255, 255, 255, 0.74);
}

.brand-points {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  padding: 0;
  margin: 30px 0 0;
  list-style: none;
}

.brand-points li {
  display: flex;
  gap: 7px;
  align-items: center;
  padding: 8px 14px;
  font-size: 13px;
  color: rgba(255, 255, 255, 0.86);
  background: rgba(255, 255, 255, 0.09);
  border: 1px solid rgba(255, 255, 255, 0.16);
  border-radius: 999px;
  backdrop-filter: blur(6px);
}

.brand-points .el-icon {
  font-size: 15px;
  color: #8fc6ff;
}

.brand-footer {
  position: absolute;
  bottom: 30px;
  left: clamp(40px, 6vw, 96px);
  z-index: 2;
  margin: 0;
  font-size: 12px;
  letter-spacing: 0.04em;
  color: rgba(255, 255, 255, 0.45);
}

/* ---------------------------------------------------------------- 右侧表单区 */
.form-panel {
  position: relative;
  display: flex;
  flex: 1 1 52%;
  align-items: center;
  justify-content: center;
  padding: 48px clamp(24px, 3vw, 48px);
  background: linear-gradient(180deg, #ffffff 0%, #fbfdff 100%);
}

/* 左缘极淡的蓝色过渡：让白色区域在分界处轻微承接品牌色 */
.form-panel::before {
  position: absolute;
  top: 0;
  bottom: 0;
  left: 0;
  width: 40px;
  pointer-events: none;
  content: '';
  background: linear-gradient(90deg, rgba(29, 74, 118, 0.05), rgba(255, 255, 255, 0));
}

.form-card {
  position: relative;
  z-index: 2;
  width: 100%;
  max-width: 396px;
  padding: 8px 4px;
}

.form-eyebrow {
  margin: 0 0 10px;
  font-family: Georgia, 'Times New Roman', serif;
  font-size: 10.5px;
  letter-spacing: 0.26em;
  color: #77909f;
  text-transform: uppercase;
}

.form-head h1 {
  margin: 0;
  font-size: 25px;
  font-weight: 600;
  letter-spacing: 0.06em;
  color: #0f2942;
}

.form-desc {
  margin: 10px 0 26px;
  font-size: 13px;
  line-height: 1.7;
  color: #6f8499;
}

:deep(.el-form-item) {
  margin-bottom: 18px;
}

:deep(.el-input__wrapper) {
  padding: 2px 14px;
  background: #f7f9fc;
  border-radius: 10px;
  box-shadow: 0 0 0 1px #e3eaf3 inset;
  transition: box-shadow 0.2s ease, background 0.2s ease;
}

:deep(.el-input__wrapper.is-focus) {
  background: #fff;
  box-shadow:
    0 0 0 1px #2f7fd0 inset,
    0 0 0 4px rgba(47, 127, 208, 0.12);
}

:deep(.el-input__inner) {
  height: 40px;
}

:deep(.el-input__prefix) {
  color: #9bb0c6;
}

.form-options {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin: -2px 0 18px;
}

:deep(.el-checkbox) {
  height: 24px;
}

:deep(.el-checkbox__label) {
  font-size: 13px;
  color: #7088a0;
}

.link-btn {
  padding: 0;
  font-size: 13px;
  color: #2f7fd0;
  cursor: pointer;
  background: none;
  border: 0;
}

.link-btn:hover {
  color: #155e9e;
  text-decoration: underline;
}

:deep(.submit-btn) {
  width: 100%;
  height: 46px;
  font-size: 15px;
  letter-spacing: 0.14em;
  border: 0;
  background: linear-gradient(135deg, #1a4e80, #2a72ad);
  box-shadow: 0 10px 22px rgba(26, 78, 128, 0.24);
}

:deep(.submit-btn:hover) {
  background: linear-gradient(135deg, #1f5a92, #3080bf);
}

.submit-item {
  margin-bottom: 0 !important;
}

.form-links {
  display: flex;
  gap: 10px;
  align-items: center;
  justify-content: center;
  margin-top: 18px;
}

.form-links .dot {
  color: #cfdae6;
}

.form-copyright {
  margin: 24px 0 0;
  font-size: 11.5px;
  text-align: center;
  color: #a3b4c6;
}

/* 开发期演示账号入口 */
.demo-card {
  padding: 14px 16px;
  margin-top: 22px;
  background: #f6f9fd;
  border: 1px dashed #d6e2ef;
  border-radius: 12px;
}

.demo-head {
  display: flex;
  gap: 6px;
  align-items: center;
  font-size: 12px;
  line-height: 1.6;
  color: #7b90a6;
}

.demo-list {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 10px;
}

.demo-chip {
  padding: 5px 12px;
  font-size: 12px;
  color: #2f6f9f;
  cursor: pointer;
  background: #fff;
  border: 1px solid #d9e6f2;
  border-radius: 999px;
  transition: all 0.2s ease;
}

.demo-chip:hover {
  color: #fff;
  background: #2f7fd0;
  border-color: #2f7fd0;
}

/* 验证码：输入框自适应剩余宽度，图片按钮固定宽度 */
.captcha-row {
  display: flex;
  gap: 10px;
  align-items: stretch;
  width: 100%;
}

.captcha-row .el-input {
  flex: 1 1 auto;
  min-width: 0;
}

.captcha-image {
  display: flex;
  flex: 0 0 128px;
  align-items: center;
  justify-content: center;
  width: 128px;
  height: 46px;
  padding: 0;
  overflow: hidden;
  font-size: 12px;
  color: #93a7ba;
  cursor: pointer;
  background: #f6f8fc;
  border: 1px solid #e3eaf3;
  border-radius: 10px;
  transition: border-color 0.2s ease;
}

.captcha-image:hover:not(:disabled) {
  border-color: #2f7fd0;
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
  color: #8597a9;
}

/* ---------------------------------------------------------------- 响应式 */
@media (max-width: 1180px) {
  .brand-panel {
    flex-basis: 45%;
    padding: 46px 34px 84px;
  }

  .brand-logo {
    width: 76px;
    height: 76px;
  }

  .brand-name {
    width: 172px;
  }

  .brand-name-en {
    font-size: 9.5px;
    letter-spacing: 0.08em;
  }

  .brand-title {
    font-size: 24px;
  }

  .brand-footer {
    left: 34px;
  }
}

@media (max-width: 860px) {
  .login-page {
    display: block;
    padding: 0;
    background: #f4f7fb;
  }

  .login-shell {
    flex-direction: column;
    min-height: 100vh;
    max-width: none;
    border-radius: 0;
    box-shadow: none;
  }

  .brand-panel {
    flex: none;
    justify-content: flex-start;
    padding: 26px 22px 46px;
    background: linear-gradient(140deg, #12324f 0%, #1b4a76 60%, #2a669b 100%);
  }

  /* 单列布局下左右过渡带无意义，隐藏避免边缘发白 */
  .brand-panel::after,
  .form-panel::before {
    display: none;
  }

  .brand-grid {
    opacity: 0.35;
    mask-image: linear-gradient(180deg, #000, transparent);
  }

  .brand-orbit {
    top: -220px;
    right: -180px;
    width: 420px;
    height: 420px;
  }

  .brand-campus {
    display: none;
  }

  .brand-content {
    max-width: none;
  }

  .brand-mark {
    gap: 12px;
  }

  .brand-logo {
    width: 56px;
    height: 56px;
    padding: 3px;
  }

  .brand-name {
    width: 144px;
  }

  .brand-name-en {
    font-size: 8.5px;
    letter-spacing: 0.07em;
  }

  .brand-title {
    padding-top: 13px;
    margin-top: 14px;
    font-size: 19px;
    letter-spacing: 0.05em;
  }

  .brand-title::before {
    width: 26px;
    margin-bottom: 12px;
  }

  .brand-subtitle {
    margin-top: 6px;
    font-size: 12px;
    line-height: 1.7;
  }

  .brand-points,
  .brand-footer {
    display: none;
  }

  .form-panel {
    align-items: flex-start;
    padding: 0 16px 40px;
    background: transparent;
  }

  .form-card {
    position: relative;
    z-index: 3;
    max-width: 460px;
    padding: 26px 22px 24px;
    margin-top: -22px;
    background: #fff;
    border: 1px solid #e8eff7;
    border-radius: 16px;
    box-shadow: 0 16px 36px rgba(23, 74, 120, 0.08);
  }

  .form-desc {
    margin-bottom: 20px;
  }
}

@media (max-width: 420px) {
  .brand-name {
    width: 128px;
  }

  .brand-name-en {
    font-size: 7.5px;
    letter-spacing: 0.06em;
  }

  .form-card {
    padding: 24px 18px 22px;
  }

  .form-eyebrow {
    font-size: 9.5px;
    letter-spacing: 0.2em;
  }

  .form-head h1 {
    font-size: 21px;
  }

  .captcha-image {
    flex-basis: 108px;
    width: 108px;
  }
}
</style>
