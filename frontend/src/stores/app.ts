import { defineStore } from 'pinia'

import { aiApi } from '@/api'

interface AppState {
  collapsed: boolean
  dark: boolean
  unread: number
  llmEnabled: boolean
  llmMessage: string
  refreshSeconds: number
}

const STORAGE_KEY = 'yq_app_prefs'

export const useAppStore = defineStore('app', {
  state: (): AppState => ({
    collapsed: false,
    dark: false,
    unread: 0,
    llmEnabled: false,
    llmMessage: 'AI 增强状态未知',
    refreshSeconds: 30,
  }),

  getters: {
    isMobile: () => window.innerWidth < 768,
  },

  actions: {
    restore() {
      try {
        const raw = localStorage.getItem(STORAGE_KEY)
        if (raw) {
          const parsed = JSON.parse(raw) as Partial<AppState>
          this.collapsed = Boolean(parsed.collapsed)
          this.dark = Boolean(parsed.dark)
        }
      } catch {
        /* 忽略本地存储异常 */
      }
      this.syncResponsive()
      this.applyTheme()
      window.addEventListener('resize', () => this.syncResponsive())
    },

    persist() {
      localStorage.setItem(
        STORAGE_KEY,
        JSON.stringify({ collapsed: this.collapsed, dark: this.dark }),
      )
    },

    syncResponsive() {
      // 多终端适配：小屏自动收起侧边栏
      if (window.innerWidth < 1024) {
        this.collapsed = true
      }
    },

    toggleCollapse() {
      this.collapsed = !this.collapsed
      this.persist()
    },

    toggleTheme() {
      this.dark = !this.dark
      this.applyTheme()
      this.persist()
    },

    applyTheme() {
      const root = document.documentElement
      if (this.dark) {
        root.classList.add('dark')
      } else {
        root.classList.remove('dark')
      }
    },

    async refreshAiStatus() {
      try {
        const status = await aiApi.status()
        this.llmEnabled = Boolean(status.enabled) && status.circuit === 'closed'
        this.llmMessage = String(status.message ?? '')
      } catch {
        this.llmEnabled = false
        this.llmMessage = 'AI 增强未启用'
      }
    },

    async refreshUnread() {
      try {
        const data = await aiApi.unreadCount()
        this.unread = data.unread
      } catch {
        this.unread = 0
      }
    },
  },
})
