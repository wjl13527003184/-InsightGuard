import { createRouter, createWebHashHistory, type RouteRecordRaw } from 'vue-router'

import DefaultLayout from '@/layouts/DefaultLayout.vue'
import { SessionExpiredError, ensureFreshToken, handleSessionExpired } from '@/api/request'
import { useUserStore } from '@/stores/user'

const routes: RouteRecordRaw[] = [
  {
    path: '/login',
    name: 'login',
    component: () => import('@/views/LoginView.vue'),
    meta: { title: '登录', public: true },
  },
  {
    path: '/',
    component: DefaultLayout,
    redirect: '/dashboard',
    children: [
      {
        path: 'dashboard',
        name: 'dashboard',
        component: () => import('@/views/DashboardView.vue'),
        meta: { title: '数据看板', permission: 'dashboard:view', icon: 'DataLine' },
      },
      {
        path: 'monitor',
        name: 'monitor',
        component: () => import('@/views/MonitorListView.vue'),
        meta: { title: '监控列表', permission: 'monitor:list', icon: 'List' },
      },
      {
        path: 'monitor/todo',
        name: 'monitor-todo',
        component: () => import('@/views/MyTodoView.vue'),
        meta: { title: '我的待办', permission: 'monitor:task', icon: 'Tickets' },
      },
      {
        path: 'monitor/archive',
        name: 'monitor-archive',
        component: () => import('@/views/ArchiveView.vue'),
        meta: { title: '归档中心', permission: 'monitor:archive', icon: 'FolderOpened' },
      },
      {
        path: 'monitor/recycle',
        name: 'monitor-recycle',
        component: () => import('@/views/RecycleView.vue'),
        meta: { title: '回收站', permission: 'post:delete', icon: 'Delete' },
      },
      {
        path: 'analysis',
        name: 'analysis',
        component: () => import('@/views/AnalysisView.vue'),
        meta: { title: '分析详情', permission: 'analysis:view', icon: 'TrendCharts' },
      },
      {
        path: 'search',
        name: 'search',
        component: () => import('@/views/SearchView.vue'),
        meta: { title: '检索中心', permission: 'monitor:list', icon: 'Search' },
      },
      {
        path: 'alert',
        name: 'alert',
        component: () => import('@/views/AlertCenterView.vue'),
        meta: { title: '预警中心', permission: 'alert:view', icon: 'Bell' },
      },
      {
        path: 'moderation',
        name: 'moderation',
        component: () => import('@/views/ModerationView.vue'),
        meta: { title: '内容审核', permission: 'moderation:log', icon: 'Checked' },
      },
      {
        path: 'report',
        name: 'report',
        component: () => import('@/views/ReportCenterView.vue'),
        meta: { title: '报表中心', permission: 'report:view', icon: 'Document' },
      },
      {
        path: 'system/keyword',
        name: 'system-keyword',
        component: () => import('@/views/system/KeywordView.vue'),
        meta: { title: '关键词设置', permission: 'system:keyword', icon: 'Key' },
      },
      {
        path: 'system/model',
        name: 'system-model',
        component: () => import('@/views/system/ModelView.vue'),
        meta: { title: '模型与灵敏度', permission: 'system:model', icon: 'MagicStick' },
      },
      {
        path: 'system/model-config',
        name: 'system-model-config',
        component: () => import('@/views/system/ModelConfigView.vue'),
        meta: { title: '模型配置', permission: 'system:model', icon: 'Cpu' },
      },
      {
        path: 'system/channel',
        name: 'system-channel',
        component: () => import('@/views/system/ChannelView.vue'),
        meta: { title: '通知通道配置', permission: 'system:channel', icon: 'Message' },
      },
      {
        path: 'system/user',
        name: 'system-user',
        component: () => import('@/views/system/UserView.vue'),
        meta: { title: '用户管理', permission: 'system:user', icon: 'User' },
      },
      {
        path: 'system/role',
        name: 'system-role',
        component: () => import('@/views/system/RoleView.vue'),
        meta: { title: '角色管理', permission: 'system:role', icon: 'Avatar' },
      },
      {
        path: 'system/log',
        name: 'system-log',
        component: () => import('@/views/system/LogView.vue'),
        meta: { title: '操作日志审计', permission: 'system:log', icon: 'DocumentCopy' },
      },
      {
        path: 'system/config',
        name: 'system-config',
        component: () => import('@/views/system/ConfigView.vue'),
        meta: { title: '系统参数', permission: 'system:config', icon: 'SetUp' },
      },
      {
        path: 'profile',
        name: 'profile',
        component: () => import('@/views/ProfileView.vue'),
        meta: { title: '个人中心', icon: 'UserFilled' },
      },
      {
        path: 'forbidden',
        name: 'forbidden',
        component: () => import('@/views/ForbiddenView.vue'),
        meta: { title: '无访问权限', public: true },
      },
    ],
  },
  {
    path: '/:pathMatch(.*)*',
    redirect: '/dashboard',
  },
]

const router = createRouter({
  history: createWebHashHistory(),
  routes,
  scrollBehavior: () => ({ top: 0 }),
})

router.beforeEach(async (to) => {
  const userStore = useUserStore()
  document.title = to.meta.title ? `${to.meta.title} - 舆情分析后台平台` : '舆情分析后台平台'

  if (to.meta.public) return true

  if (!userStore.token) {
    return { name: 'login', query: { redirect: to.fullPath } }
  }

  // v1.31：进入受保护页面前先确保令牌可用，避免「刚好过期」被弹回登录页
  try {
    await ensureFreshToken()
  } catch (error) {
    if (error instanceof SessionExpiredError) {
      handleSessionExpired(error.message)
      return { name: 'login', query: { redirect: to.fullPath } }
    }
    // 续期暂不可用（网络/服务端异常）：带旧令牌继续，由请求拦截器再兜底
  }

  if (!userStore.profile) {
    try {
      await userStore.loadProfile()
    } catch {
      await userStore.logout()
      return { name: 'login', query: { redirect: to.fullPath } }
    }
  }

  const permission = to.meta.permission as string | undefined
  if (permission && !userStore.can(permission)) {
    return { name: 'forbidden' }
  }
  return true
})

export default router
