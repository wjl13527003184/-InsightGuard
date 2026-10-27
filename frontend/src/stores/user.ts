import { defineStore } from 'pinia'

import { authApi, type CurrentUser, type MenuNode } from '@/api'
import { clearTokens, getToken, setTokens } from '@/api/request'

interface UserState {
  token: string
  profile: CurrentUser | null
  loading: boolean
}

export const useUserStore = defineStore('user', {
  state: (): UserState => ({
    token: getToken(),
    profile: null,
    loading: false,
  }),

  getters: {
    isLogin: (state) => Boolean(state.token),
    roles: (state) => state.profile?.roles ?? [],
    permissions: (state) => new Set(state.profile?.permissions ?? []),
    menu: (state) => state.profile?.menu ?? [],
    displayName: (state) => state.profile?.nickname || state.profile?.username || '',
    roleLabel: (state) => {
      const map: Record<string, string> = {
        super_admin: '超级管理员',
        analyst: '舆情分析员',
        operator: '处置/值班人员',
        viewer: '只读访客',
      }
      return (state.profile?.roles ?? []).map((code) => map[code] ?? code).join(' / ')
    },
  },

  actions: {
    /** 是否具备权限（超级管理员拥有全部权限） */
    can(code?: string | string[]): boolean {
      if (!code) return true
      if (this.roles.includes('super_admin')) return true
      const codes = Array.isArray(code) ? code : [code]
      return codes.some((item) => this.permissions.has(item))
    },

    /** 登录：验证码由页面获取并随账号密码一并提交（v1.20） */
    async login(
      username: string,
      password: string,
      captcha?: { captchaId?: string; captchaCode?: string },
    ) {
      const data = await authApi.login({ username, password, ...captcha })
      // v1.31：一并记录有效期，供请求拦截器判断「是否临期」并静默续期
      setTokens(data.accessToken, data.refreshToken, data.expiresIn)
      this.token = data.accessToken
      await this.loadProfile()
      return data
    },

    /** 令牌被静默续期后同步内存值（request.ts 会广播 yq:token-refreshed） */
    syncToken() {
      const token = getToken()
      if (token) this.token = token
    },

    async loadProfile() {
      if (!this.token) return null
      this.loading = true
      try {
        this.profile = await authApi.me()
        return this.profile
      } finally {
        this.loading = false
      }
    },

    async logout() {
      try {
        if (this.token) await authApi.logout()
      } catch {
        /* 忽略登出接口异常 */
      }
      clearTokens()
      this.token = ''
      this.profile = null
    },

    findMenu(menu: MenuNode[], code: string): MenuNode | undefined {
      return menu.find((item) => item.code === code)
    },
  },
})
