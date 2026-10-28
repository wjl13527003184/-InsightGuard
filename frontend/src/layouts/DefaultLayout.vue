<template>
  <el-container class="layout">
    <!-- 侧边导航：小屏自动收起，375px 下通过抽屉展示 -->
    <el-aside v-if="!isMobile" :width="appStore.collapsed ? '64px' : '220px'" class="layout-aside">
      <div class="brand" :class="{ 'brand-collapsed': appStore.collapsed }">
        <el-icon class="brand-icon"><Monitor /></el-icon>
        <span v-if="!appStore.collapsed" class="brand-text">舆情分析平台</span>
      </div>
      <el-scrollbar class="menu-scroll">
        <el-menu
          :default-active="activeMenu"
          :collapse="appStore.collapsed"
          :collapse-transition="false"
          router
          class="layout-menu"
        >
          <template v-for="item in visibleMenu" :key="item.code">
            <el-sub-menu v-if="item.children?.length" :index="item.code">
              <template #title>
                <el-icon><component :is="resolveIcon(item.icon)" /></el-icon>
                <span>{{ item.title }}</span>
              </template>
              <el-menu-item v-for="child in item.children" :key="child.code" :index="child.path!">
                <el-icon><component :is="resolveIcon(child.icon)" /></el-icon>
                <span>{{ child.title }}</span>
              </el-menu-item>
            </el-sub-menu>
            <el-menu-item v-else :index="item.path!">
              <el-icon><component :is="resolveIcon(item.icon)" /></el-icon>
              <template #title>{{ item.title }}</template>
            </el-menu-item>
          </template>
        </el-menu>
      </el-scrollbar>
    </el-aside>

    <el-container class="layout-main">
      <el-header class="layout-header">
        <div class="header-left">
          <el-icon class="header-action" @click="toggleMenu">
            <component :is="resolveIcon(appStore.collapsed ? 'Expand' : 'Fold')" />
          </el-icon>
          <span class="header-title">{{ currentTitle }}</span>
        </div>

        <div class="header-right">
          <el-tag v-if="!appStore.llmEnabled" type="info" size="small" effect="plain">
            {{ appStore.llmMessage || 'AI 增强未启用' }}
          </el-tag>
          <el-tag v-else type="success" size="small" effect="plain">AI 增强已启用</el-tag>

          <el-tooltip content="知识：实时性口径为入库后 5 分钟内可见" placement="bottom">
            <span class="yq-muted hide-sm">{{ serverTime }}</span>
          </el-tooltip>

          <el-popover :width="340" trigger="click" @show="loadMessages">
            <template #reference>
              <el-badge :value="appStore.unread" :hidden="!appStore.unread" class="header-action">
                <el-icon><Bell /></el-icon>
              </el-badge>
            </template>
            <div class="msg-header">
              <span>站内消息</span>
              <el-button link type="primary" size="small" @click="readAll">全部已读</el-button>
            </div>
            <el-scrollbar max-height="300px">
              <div v-if="!messages.length" class="yq-empty">暂无消息</div>
              <div v-for="item in messages" :key="item.id" class="msg-item" @click="openMessage(item)">
                <div class="msg-title">
                  <span :class="{ 'msg-unread': !item.isRead }">{{ item.title }}</span>
                  <span class="yq-muted">{{ fromNow(item.createdAt) }}</span>
                </div>
                <div class="yq-muted">{{ truncate(item.content, 70) }}</div>
              </div>
            </el-scrollbar>
          </el-popover>

          <el-icon class="header-action" @click="appStore.toggleTheme()">
            <component :is="resolveIcon(appStore.dark ? 'Sunny' : 'Moon')" />
          </el-icon>

          <el-dropdown @command="onUserCommand">
            <span class="user-entry">
              <el-avatar :size="26">{{ avatarText }}</el-avatar>
              <span class="hide-sm">{{ userStore.displayName }}</span>
            </span>
            <template #dropdown>
              <el-dropdown-menu>
                <el-dropdown-item disabled>{{ userStore.roleLabel }}</el-dropdown-item>
                <el-dropdown-item command="profile" divided>个人中心</el-dropdown-item>
                <el-dropdown-item command="logout">退出登录</el-dropdown-item>
              </el-dropdown-menu>
            </template>
          </el-dropdown>
        </div>
      </el-header>

      <el-main class="layout-content">
        <router-view v-slot="{ Component }">
          <!-- key 用路由名而非 fullPath：带 query 变化时不新建实例，
               否则同一页面会各占一份 keep-alive 名额（:max="6" 很快被挤满） -->
          <keep-alive :max="6">
            <component :is="Component" :key="String(route.name ?? route.path)" />
          </keep-alive>
        </router-view>
      </el-main>
    </el-container>

    <!-- 移动端菜单抽屉 -->
    <el-drawer v-model="drawerVisible" direction="ltr" size="240px" :with-header="false">
      <div class="brand">
        <el-icon class="brand-icon"><Monitor /></el-icon>
        <span class="brand-text">舆情分析平台</span>
      </div>
      <el-menu :default-active="activeMenu" router @select="drawerVisible = false">
        <template v-for="item in visibleMenu" :key="item.code">
          <el-sub-menu v-if="item.children?.length" :index="item.code">
            <template #title>
              <el-icon><component :is="resolveIcon(item.icon)" /></el-icon>
              <span>{{ item.title }}</span>
            </template>
            <el-menu-item v-for="child in item.children" :key="child.code" :index="child.path!">
              {{ child.title }}
            </el-menu-item>
          </el-sub-menu>
          <el-menu-item v-else :index="item.path!">{{ item.title }}</el-menu-item>
        </template>
      </el-menu>
    </el-drawer>
  </el-container>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'

import { aiApi } from '@/api'
import { resolveIcon } from '@/config/icons'
import { MENU, MODULE_TITLES, type MenuItem } from '@/config/menu'
import { useAppStore } from '@/stores/app'
import { useUserStore } from '@/stores/user'
import { formatDateTime, fromNow, truncate } from '@/utils/format'

const route = useRoute()
const router = useRouter()
const appStore = useAppStore()
const userStore = useUserStore()

/** 顶栏时钟刷新间隔（FR-025：看板与预警中心 30 秒自动刷新口径）。 */
const SERVER_TIME_REFRESH_MS = 30_000

const drawerVisible = ref(false)
const messages = ref<Record<string, any>[]>([])
const serverTime = ref(formatDateTime(new Date(), 'YYYY-MM-DD HH:mm'))
let serverTimeTimer: ReturnType<typeof setInterval> | undefined

const activeMenu = computed(() => route.path)
const isMobile = ref(window.innerWidth < 768)
const avatarText = computed(() => (userStore.displayName || 'U').slice(0, 1).toUpperCase())
const currentTitle = computed(
  () => (route.meta.title as string) || MODULE_TITLES[String(route.name ?? '')] || '舆情分析后台平台',
)

function filterMenu(items: MenuItem[]): MenuItem[] {
  return items
    .filter((item) => userStore.can(item.permission))
    .map((item) => ({ ...item, children: item.children ? filterMenu(item.children) : undefined }))
    .filter((item) => item.path || item.children?.length)
}

const visibleMenu = computed(() => filterMenu(MENU))

function toggleMenu() {
  if (isMobile.value) {
    drawerVisible.value = true
    return
  }
  appStore.toggleCollapse()
}

async function loadMessages() {
  try {
    const data = await aiApi.messages({ pageSize: 10 })
    messages.value = data.items as Record<string, any>[]
  } catch {
    messages.value = []
  }
}

async function readAll() {
  await aiApi.markRead([])
  await appStore.refreshUnread()
  await loadMessages()
  ElMessage.success('已全部标记为已读')
}

async function openMessage(item: Record<string, any>) {
  if (!item.isRead) {
    await aiApi.markRead([item.id as number])
    await appStore.refreshUnread()
    item.isRead = true
  }
  if (item.bizType === 'alert' && item.bizId) {
    router.push({ name: 'alert', query: { highlight: String(item.bizId) } })
  } else if (item.bizType === 'dispatch' && item.bizId) {
    router.push({ name: 'monitor-todo' })
  }
}

async function onUserCommand(command: string) {
  if (command === 'profile') {
    router.push({ name: 'profile' })
    return
  }
  if (command === 'logout') {
    await ElMessageBox.confirm('确认退出登录？', '提示', { type: 'warning' })
    await userStore.logout()
    router.push({ name: 'login' })
  }
}

function syncViewport() {
  isMobile.value = window.innerWidth < 768
}

onMounted(async () => {
  window.addEventListener('resize', syncViewport)
  appStore.refreshAiStatus().catch(() => undefined)
  appStore.refreshUnread().catch(() => undefined)
  serverTimeTimer = setInterval(() => {
    serverTime.value = formatDateTime(new Date(), 'YYYY-MM-DD HH:mm')
  }, SERVER_TIME_REFRESH_MS)
})

// 退出登录 / 路由切换会卸载本布局，必须回收定时器与监听，否则每轮登录都会累积一个心跳
onBeforeUnmount(() => {
  if (serverTimeTimer !== undefined) {
    clearInterval(serverTimeTimer)
    serverTimeTimer = undefined
  }
  window.removeEventListener('resize', syncViewport)
})
</script>

<style scoped>
.layout {
  height: 100vh;
}

.layout-aside {
  background: var(--yq-panel);
  border-right: 1px solid var(--yq-border);
  transition: width 0.2s ease;
  overflow: hidden;
}

.brand {
  display: flex;
  align-items: center;
  gap: 8px;
  height: 56px;
  padding: 0 16px;
  border-bottom: 1px solid var(--yq-border);
  font-weight: 600;
  white-space: nowrap;
}

.brand-collapsed {
  justify-content: center;
  padding: 0;
}

.brand-icon {
  font-size: 20px;
  color: var(--yq-primary);
}

.menu-scroll {
  height: calc(100vh - 56px);
}

.layout-menu {
  border-right: none;
}

.layout-main {
  display: flex;
  flex-direction: column;
  min-width: 0;
}

.layout-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  height: 56px;
  padding: 0 16px;
  background: var(--yq-panel);
  border-bottom: 1px solid var(--yq-border);
}

.header-left,
.header-right {
  display: flex;
  align-items: center;
  gap: 14px;
  min-width: 0;
}

.header-title {
  font-size: 15px;
  font-weight: 600;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.header-action {
  cursor: pointer;
  font-size: 18px;
  color: var(--yq-text-sub);
}

.header-action:hover {
  color: var(--yq-primary);
}

.user-entry {
  display: flex;
  align-items: center;
  gap: 6px;
  cursor: pointer;
  color: var(--yq-text);
}

.layout-content {
  flex: 1;
  padding: 0;
  overflow: auto;
  background: var(--yq-bg);
}

.msg-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding-bottom: 8px;
  border-bottom: 1px solid var(--yq-border);
  font-weight: 600;
}

.msg-item {
  padding: 8px 4px;
  border-bottom: 1px dashed var(--yq-border);
  cursor: pointer;
}

.msg-item:hover {
  background: var(--yq-bg);
}

.msg-title {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  font-size: 13px;
}

.msg-unread {
  font-weight: 600;
  color: var(--yq-primary);
}

@media (max-width: 768px) {
  .hide-sm {
    display: none;
  }

  .layout-header {
    padding: 0 10px;
  }
}
</style>
