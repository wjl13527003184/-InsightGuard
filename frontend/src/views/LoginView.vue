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
import { reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, type FormInstance, type FormRules } from 'element-plus'

import { useAppStore } from '@/stores/app'
import { useUserStore } from '@/stores/user'

const router = useRouter()
const route = useRoute()
const userStore = useUserStore()
const appStore = useAppStore()

const formRef = ref<FormInstance>()
const loading = ref(false)
// 不在源码中保留任何口令字面量：默认留空，由用户输入或开发期快捷登录填充
const form = reactive({ username: '', password: '' })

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
  loading.value = true
  try {
    await userStore.login(form.username.trim(), form.password)
    ElMessage.success(`欢迎回来，${userStore.displayName}`)
    appStore.refreshUnread().catch(() => undefined)
    const redirect = (route.query.redirect as string) || '/dashboard'
    router.replace(redirect)
  } catch {
    /* 错误提示已在拦截器统一处理 */
  } finally {
    loading.value = false
  }
}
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
</style>
