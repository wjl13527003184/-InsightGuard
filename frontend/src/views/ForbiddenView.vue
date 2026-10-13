<template>
  <div class="yq-page forbidden">
    <el-result icon="warning" title="403 · 无访问权限" sub-title="当前角色无权访问该模块，请联系管理员分配权限后重试（AC-006）">
      <template #extra>
        <el-button type="primary" @click="router.push('/dashboard')">返回数据看板</el-button>
        <el-button @click="relogin">重新登录</el-button>
      </template>
    </el-result>
  </div>
</template>

<script setup lang="ts">
import { useRouter } from 'vue-router'

import { useUserStore } from '@/stores/user'

const router = useRouter()
const userStore = useUserStore()

async function relogin() {
  await userStore.logout()
  router.push('/login')
}
</script>

<style scoped>
.forbidden {
  display: flex;
  align-items: center;
  justify-content: center;
  min-height: 60vh;
}
</style>
