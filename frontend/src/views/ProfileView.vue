<template>
  <div class="yq-page">
    <div class="yq-page-header">
      <div>
        <h2 class="yq-page-title">个人中心</h2>
        <p class="yq-page-desc">账号信息与安全设置 · 当前角色：{{ userStore.roleLabel || '-' }}</p>
      </div>
      <div class="yq-toolbar">
        <el-button :icon="Refresh" :loading="userStore.loading" @click="refresh">刷新</el-button>
      </div>
    </div>

    <div class="yq-grid yq-grid-2">
      <div class="yq-panel">
        <div class="yq-panel-title"><span>基本信息</span></div>
        <div class="yq-panel-body" v-loading="userStore.loading">
          <el-descriptions :column="1" border>
            <el-descriptions-item label="账号">{{ profile?.username || '-' }}</el-descriptions-item>
            <el-descriptions-item label="昵称">{{ profile?.nickname || '-' }}</el-descriptions-item>
            <el-descriptions-item label="部门">{{ profile?.dept || '-' }}</el-descriptions-item>
            <el-descriptions-item label="邮箱">{{ profile?.email || '-' }}</el-descriptions-item>
            <el-descriptions-item label="手机号">{{ profile?.phone || '-' }}</el-descriptions-item>
            <el-descriptions-item label="角色">
              <el-tag v-for="role in profile?.roles ?? []" :key="role" size="small" effect="plain" class="mr4">{{ role }}</el-tag>
              <span v-if="!(profile?.roles ?? []).length">-</span>
            </el-descriptions-item>
            <el-descriptions-item label="权限数量">{{ permissionCount }}</el-descriptions-item>
            <el-descriptions-item label="最近登录">{{ formatDateTime(profile?.lastLoginAt) }}</el-descriptions-item>
          </el-descriptions>
          <div class="yq-muted mt10">
            权限说明：菜单与按钮均按角色权限渲染，接口侧同步做 RBAC 校验（越权返回 403 并记录审计日志）。
          </div>
        </div>
      </div>

      <div class="yq-panel">
        <div class="yq-panel-title"><span>修改密码</span></div>
        <div class="yq-panel-body">
          <el-form ref="formRef" :model="pwdForm" :rules="rules" label-width="90px" style="max-width: 420px">
            <el-form-item label="原密码" prop="oldPassword">
              <el-input v-model="pwdForm.oldPassword" type="password" show-password />
            </el-form-item>
            <el-form-item label="新密码" prop="newPassword">
              <el-input v-model="pwdForm.newPassword" type="password" show-password placeholder="至少 6 位且不能为纯数字" />
            </el-form-item>
            <el-form-item label="确认密码" prop="confirmPassword">
              <el-input v-model="pwdForm.confirmPassword" type="password" show-password />
            </el-form-item>
            <el-form-item>
              <el-button type="primary" :loading="saving" @click="submit">保存并重新登录</el-button>
            </el-form-item>
          </el-form>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, reactive, ref } from 'vue'
import type { FormInstance, FormRules } from 'element-plus'
import { ElMessage } from 'element-plus'
import { Refresh } from '@element-plus/icons-vue'
import { useRouter } from 'vue-router'

import { systemApi } from '@/api'
import { useUserStore } from '@/stores/user'
import { formatDateTime } from '@/utils/format'

const router = useRouter()
const userStore = useUserStore()

const profile = computed(() => userStore.profile)
const permissionCount = computed(() => profile.value?.permissions?.length ?? 0)

const saving = ref(false)
const formRef = ref<FormInstance>()
const pwdForm = reactive({ oldPassword: '', newPassword: '', confirmPassword: '' })

const rules: FormRules = {
  oldPassword: [{ required: true, message: '请输入原密码', trigger: 'blur' }],
  newPassword: [
    { required: true, message: '请输入新密码', trigger: 'blur' },
    { min: 6, message: '新密码至少 6 位', trigger: 'blur' },
  ],
  confirmPassword: [
    { required: true, message: '请再次输入新密码', trigger: 'blur' },
    {
      validator: (_rule, value, callback) => {
        if (value !== pwdForm.newPassword) callback(new Error('两次输入的密码不一致'))
        else callback()
      },
      trigger: 'blur',
    },
  ],
}

async function refresh() {
  await userStore.loadProfile()
}

async function submit() {
  if (!formRef.value) return
  const valid = await formRef.value.validate().catch(() => false)
  if (!valid) return
  saving.value = true
  try {
    await systemApi.changeOwnPassword({ oldPassword: pwdForm.oldPassword, newPassword: pwdForm.newPassword })
    ElMessage.success('密码已修改，请使用新密码重新登录')
    await userStore.logout()
    router.push('/login')
  } finally {
    saving.value = false
  }
}
</script>

<style scoped>
.mr4 {
  margin-right: 4px;
}

.mt10 {
  margin-top: 10px;
}
</style>
