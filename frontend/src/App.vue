<template>
  <router-view v-slot="{ Component }">
    <transition name="fade" mode="out-in">
      <component :is="Component" />
    </transition>
  </router-view>
</template>

<script setup lang="ts">
import { onMounted, watch } from 'vue'

import { useTokenHeartbeat } from '@/composables/useTokenHeartbeat'
import { useAppStore } from '@/stores/app'

const appStore = useAppStore()
// v1.31：登录令牌心跳（页面可见时每分钟检查一次，临期静默续期）
useTokenHeartbeat()

onMounted(() => {
  appStore.applyTheme()
})

watch(() => appStore.dark, () => appStore.applyTheme())
</script>

<style scoped>
.fade-enter-active,
.fade-leave-active {
  transition: opacity 0.18s ease;
}

.fade-enter-from,
.fade-leave-to {
  opacity: 0;
}
</style>
