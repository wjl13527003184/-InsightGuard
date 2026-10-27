/**
 * 后端接口统一出口（与 `specs/yuqing-analysis-platform.specs.md` 第 6 章接口契约一一对应）。
 */
import { download, request, saveBlob } from '@/api/request'
import type { CursorData, PageData, TokenPayload } from '@/api/request'

export type Dict = Record<string, unknown>

// ---------------------------------------------------------------- 认证

export interface CurrentUser {
  id: number
  username: string
  nickname: string
  dept: string | null
  email: string | null
  phone: string | null
  roles: string[]
  permissions: string[]
  lastLoginAt: string | null
  menu: MenuNode[]
}

export interface MenuNode {
  id: number
  code: string
  name: string
  path: string | null
  icon: string | null
  sort: number
  parentId: number | null
  children: MenuNode[]
}

export interface CaptchaData {
  /** 后端是否启用验证码；false 时前端隐藏验证码输入项（测试/应急停用场景） */
  enabled: boolean
  captchaId: string
  /** PNG data URI，形如 data:image/png;base64,... */
  image: string
  /** 有效期（秒） */
  expiresIn: number
  /** 单张验证码允许的错误次数 */
  maxAttempts: number
}

export interface LoginPayload {
  username: string
  password: string
  captchaId?: string
  captchaCode?: string
}

export const authApi = {
  captcha: (username?: string) =>
    request<CaptchaData>({ url: '/auth/captcha', method: 'GET', params: username ? { username } : undefined }),
  login: (payload: LoginPayload) =>
    request<TokenPayload & { user: Dict }>({
      url: '/auth/login',
      method: 'POST',
      data: payload,
    }),
  refresh: (refreshToken: string) =>
    request<TokenPayload>({ url: '/auth/refresh', method: 'POST', data: { refreshToken } }),
  me: () => request<CurrentUser>({ url: '/auth/me' }),
  logout: () => request<Dict>({ url: '/auth/logout', method: 'POST' }),
}

// ---------------------------------------------------------------- 关键词

export const keywordApi = {
  listSubjects: (params: Dict) => request<PageData<Dict>>({ url: '/keywords/subjects', params }),
  createSubject: (data: Dict) => request<Dict>({ url: '/keywords/subjects', method: 'POST', data }),
  updateSubject: (id: number, data: Dict) =>
    request<Dict>({ url: `/keywords/subjects/${id}`, method: 'PUT', data }),
  deleteSubject: (id: number) => request<Dict>({ url: `/keywords/subjects/${id}`, method: 'DELETE' }),

  listWords: (params: Dict) => request<PageData<Dict>>({ url: '/keywords/negative-words', params }),
  createWord: (data: Dict) => request<Dict>({ url: '/keywords/negative-words', method: 'POST', data }),
  updateWord: (id: number, data: Dict) =>
    request<Dict>({ url: `/keywords/negative-words/${id}`, method: 'PUT', data }),
  deleteWord: (id: number) => request<Dict>({ url: `/keywords/negative-words/${id}`, method: 'DELETE' }),

  listRules: (params: Dict) => request<PageData<Dict>>({ url: '/keywords/rules', params }),
  createRule: (data: Dict) => request<Dict>({ url: '/keywords/rules', method: 'POST', data }),
  updateRule: (id: number, data: Dict) => request<Dict>({ url: `/keywords/rules/${id}`, method: 'PUT', data }),
  deleteRule: (id: number) => request<Dict>({ url: `/keywords/rules/${id}`, method: 'DELETE' }),

  listWhitelist: () => request<Dict[]>({ url: '/keywords/whitelist' }),
  createWhitelist: (data: Dict) => request<Dict>({ url: '/keywords/whitelist', method: 'POST', data }),
  deleteWhitelist: (id: number) => request<Dict>({ url: `/keywords/whitelist/${id}`, method: 'DELETE' }),

  stats: (params: Dict) => request<Dict>({ url: '/keywords/stats', params }),
  recommend: (params: Dict) => request<Dict>({ url: '/keywords/recommend', method: 'POST', params }),
  applyRecommend: (words: Dict[]) =>
    request<Dict>({ url: '/keywords/recommend/apply', method: 'POST', data: { words } }),
  matcherStatus: () => request<Dict>({ url: '/keywords/matcher/status' }),
}

// ---------------------------------------------------------------- 采集

export const collectApi = {
  import: (file: File, options: { fieldMapping?: string; dryRun?: boolean } = {}) => {
    const form = new FormData()
    form.append('file', file)
    if (options.fieldMapping) form.append('fieldMapping', options.fieldMapping)
    form.append('dryRun', String(Boolean(options.dryRun)))
    return request<Dict>({ url: '/posts/import', method: 'POST', data: form, timeout: 300000 })
  },
  generate: (data: Dict) => request<Dict>({ url: '/posts/generate', method: 'POST', data }),
  listTasks: (params: Dict) => request<PageData<Dict>>({ url: '/collect/tasks', params }),
  getTask: (id: number) => request<Dict>({ url: `/collect/tasks/${id}` }),
  downloadErrors: async (id: number) => {
    const { blob, filename } = await download(`/collect/tasks/${id}/errors`)
    saveBlob(blob, filename)
  },
  adapters: () => request<Dict[]>({ url: '/collect/adapters' }),
  runAdapter: (code: string) => request<Dict>({ url: `/collect/adapters/${code}/run`, method: 'POST' }),
  scheduleAdapter: (code: string, isEnabled: boolean) =>
    request<Dict>({ url: `/collect/adapters/${code}/schedule`, method: 'PUT', data: { isEnabled } }),
  /** 采集凭据（第三方 Cookie）健康状态（v1.31） */
  credentials: () => request<Dict[]>({ url: '/collect/credentials' }),
  probeCredentials: () => request<Dict[]>({ url: '/collect/credentials/probe', method: 'POST' }),
  templates: () => request<Dict>({ url: '/collect/templates' }),
}

// ---------------------------------------------------------------- Cookie 库（v1.32）

export interface CookieItem {
  id: number
  platformCode: string
  name: string
  /** 掩码值（仅 includeValues 导出时才是真实值） */
  value: string
  valueLength: number
  domain: string
  path: string
  expiresAt: string | null
  expiryStatus: 'ok' | 'soon' | 'expired' | 'session'
  source: string
  updatedAt: string | null
}

export interface CookiePlatformMeta {
  code: string
  name: string
  envKey: string
  domainHint: string
  description: string
  count: number
  envConfigured: boolean
  usingEnvFallback: boolean
}

export const cookieApi = {
  list: (platform?: string) =>
    request<{ platforms: CookiePlatformMeta[]; items: CookieItem[] }>({
      url: '/collect/cookies',
      params: platform ? { platform } : undefined,
    }),
  save: (data: Dict) => request<CookieItem>({ url: '/collect/cookies', method: 'POST', data }),
  update: (id: number, data: Dict) =>
    request<CookieItem>({ url: `/collect/cookies/${id}`, method: 'PUT', data }),
  remove: (id: number) => request<{ deleted: number }>({ url: `/collect/cookies/${id}`, method: 'DELETE' }),
  clear: (platform?: string) =>
    request<{ removed: number }>({
      url: '/collect/cookies',
      method: 'DELETE',
      params: platform ? { platform } : undefined,
    }),
  import: (data: Dict) =>
    request<{ platformCode: string; created: number; updated: number; removed: number }>({
      url: '/collect/cookies/import',
      method: 'POST',
      data,
    }),
  export: (platform?: string, includeValues = false) =>
    request<{ content: string; includeValues: boolean }>({
      url: '/collect/cookies/export',
      params: { ...(platform ? { platform } : {}), includeValues },
    }),
}

// ---------------------------------------------------------------- 舆情

export const postApi = {
  list: (params: Dict) => request<CursorData<Dict> & { total: number }>({ url: '/posts', params }),
  detail: (id: number) => request<Dict>({ url: `/posts/${id}` }),
  filterOptions: () => request<Dict>({ url: '/posts/filter-options' }),
  updateStatus: (id: number, data: Dict) => request<Dict>({ url: `/posts/${id}/status`, method: 'PUT', data }),
  batch: (data: Dict) => request<Dict>({ url: '/posts/batch', method: 'POST', data }),
  remove: (id: number) => request<Dict>({ url: `/posts/${id}`, method: 'DELETE' }),
  restore: (id: number) => request<Dict>({ url: `/posts/${id}/restore`, method: 'POST' }),
  markFalsePositive: (id: number, reason?: string) =>
    request<Dict>({ url: `/posts/${id}/false-positive`, method: 'PUT', data: { reason } }),
  revokeFalsePositive: (id: number) =>
    request<Dict>({ url: `/posts/${id}/false-positive`, method: 'DELETE' }),
  reanalyze: (id: number, useLlm = true) =>
    request<Dict>({ url: `/posts/${id}/reanalyze`, method: 'POST', params: { useLlm } }),
  recycle: (params: Dict) => request<PageData<Dict>>({ url: '/posts/recycle', params }),
  exportPosts: (data: Dict) => request<Dict>({ url: '/posts/export', method: 'POST', data }),
  orders: (id: number, params: Dict) => request<PageData<Dict>>({ url: `/posts/${id}/orders`, params }),
}

// ---------------------------------------------------------------- 分析

export const analysisApi = {
  status: () => request<Dict>({ url: '/analysis/status' }),
  emotionSummary: (params: Dict) => request<Dict>({ url: '/analysis/emotion/summary', params }),
  overview: (params: Dict) => request<Dict>({ url: '/analysis/overview', params }),
  runCluster: (data: Dict) => request<Dict>({ url: '/analysis/cluster/run', method: 'POST', data }),
  listTasks: (params: Dict) => request<PageData<Dict>>({ url: '/analysis/tasks', params }),
  getTask: (id: number) => request<Dict>({ url: `/analysis/tasks/${id}` }),
  listClusters: (params: Dict) => request<PageData<Dict>>({ url: '/clusters', params }),
  clusterDetail: (id: number, params: Dict) => request<Dict>({ url: `/clusters/${id}`, params }),
  propagation: (postId: number, params: Dict) =>
    request<Dict>({ url: `/posts/${postId}/propagation`, params }),
  embedPost: (postId: number) => request<Dict>({ url: `/posts/${postId}/embedding`, method: 'POST' }),
  runEmbedding: (data: Dict) => request<Dict>({ url: '/analysis/embedding/run', method: 'POST', data }),
  embeddingStatus: () => request<Dict>({ url: '/analysis/embedding/status' }),
  batchReanalyze: (params: Dict) =>
    request<Dict>({ url: '/analysis/reanalyze/batch', method: 'POST', params }),
  review: (eventId: string) => request<Dict>({ url: `/analysis/review/${eventId}` }),
}

// ---------------------------------------------------------------- 内容审核

export const moderationApi = {
  logs: (params: Dict) => request<PageData<Dict>>({ url: '/moderation/logs', params }),
  stats: (params: Dict) => request<Dict>({ url: '/moderation/stats', params }),
  pending: (params: Dict) => request<PageData<Dict>>({ url: '/moderation/pending', params }),
  review: (postId: number, data: Dict) =>
    request<Dict>({ url: `/moderation/${postId}/review`, method: 'POST', data }),
}

// ---------------------------------------------------------------- 看板

export const dashboardApi = {
  overview: (params: Dict) => request<Dict>({ url: '/dashboard/overview', params }),
  trend: (params: Dict) => request<Dict>({ url: '/dashboard/trend', params }),
  emotionIndex: (params: Dict) => request<Dict>({ url: '/dashboard/emotion-index', params }),
  hotRanking: (params: Dict) => request<Dict[]>({ url: '/dashboard/hot-ranking', params }),
  recentPosts: (params: Dict) => request<Dict[]>({ url: '/dashboard/recent-posts', params }),
  distribution: (params: Dict) => request<Dict[]>({ url: '/dashboard/distribution', params }),
  kpi: (params: Dict) => request<Dict>({ url: '/dashboard/kpi', params }),
  platforms: () => request<Dict[]>({ url: '/dashboard/platforms' }),
  meta: () => request<Dict>({ url: '/dashboard/meta' }),
  materialize: (params: Dict) => request<Dict>({ url: '/dashboard/materialize', method: 'POST', params }),
}

// ---------------------------------------------------------------- 检索

export const searchApi = {
  search: (params: Dict) => request<Dict>({ url: '/search', params }),
  suggest: (params: Dict) => request<string[]>({ url: '/search/suggest', params }),
  indexStats: () => request<Dict>({ url: '/search/index-stats' }),
  rebuildIndex: (params: Dict) =>
    request<Dict>({ url: '/search/rebuild-index', method: 'POST', params }),
  tokenize: (params: Dict) => request<Dict>({ url: '/search/tokenize', method: 'POST', params }),
  semanticStatus: () => request<Dict>({ url: '/search/semantic-status' }),
}

// ---------------------------------------------------------------- 预警

export const alertApi = {
  list: (params: Dict) => request<PageData<Dict>>({ url: '/alerts', params }),
  detail: (id: number) => request<Dict>({ url: `/alerts/${id}` }),
  rules: () => request<Dict[]>({ url: '/alerts/rules' }),
  updateRules: (items: Dict[]) => request<Dict[]>({ url: '/alerts/rules', method: 'PUT', data: { items } }),
  overview: (params: Dict) => request<Dict>({ url: '/alerts/overview', params }),
  duty: (params: Dict) => request<Dict>({ url: '/alerts/duty', params }),
  upsertDuty: (data: Dict) => request<Dict>({ url: '/alerts/duty', method: 'POST', data }),
  deleteDuty: (id: number) => request<Dict>({ url: `/alerts/duty/${id}`, method: 'DELETE' }),
  ack: (id: number, data: Dict) => request<Dict>({ url: `/alerts/${id}/ack`, method: 'PUT', data }),
  notifications: (id: number) => request<Dict[]>({ url: `/alerts/${id}/notifications` }),
  retry: (id: number, channel: string) =>
    request<Dict>({ url: `/alerts/${id}/notifications/retry`, method: 'POST', params: { channel } }),
  testNotify: (data: Dict) => request<Dict[]>({ url: '/alerts/test-notify', method: 'POST', data }),
}

// ---------------------------------------------------------------- 派单

export const dispatchApi = {
  list: (params: Dict) => request<PageData<Dict>>({ url: '/dispatch-orders', params }),
  myTodo: () => request<Dict>({ url: '/dispatch-orders/my-todo' }),
  create: (data: Dict) => request<Dict>({ url: '/dispatch-orders', method: 'POST', data }),
  updateStatus: (id: number, data: Dict) =>
    request<Dict>({ url: `/dispatch-orders/${id}/status`, method: 'PUT', data }),
  timeline: (id: number) => request<Dict[]>({ url: `/dispatch-orders/${id}/timeline` }),
  archive: (id: number, remark?: string) =>
    request<Dict>({ url: `/dispatch-orders/${id}/archive`, method: 'POST', params: { remark } }),
  archives: (params: Dict) => request<PageData<Dict>>({ url: '/archives', params }),
  review: (eventId: string) => request<Dict>({ url: `/reviews/${eventId}` }),
}

// ---------------------------------------------------------------- 报表

export const reportApi = {
  types: () => request<Dict[]>({ url: '/reports/types' }),
  create: (data: Dict) => request<Dict>({ url: '/reports', method: 'POST', data }),
  list: (params: Dict) => request<PageData<Dict>>({ url: '/reports', params }),
  get: (id: number) => request<Dict>({ url: `/reports/${id}` }),
  downloadFile: async (id: number) => {
    const { blob, filename } = await download(`/reports/${id}/download`)
    saveBlob(blob, filename)
  },
  retry: (id: number) => request<Dict>({ url: `/reports/${id}/retry`, method: 'POST' }),
  remove: (id: number) => request<Dict>({ url: `/reports/${id}`, method: 'DELETE' }),
}

// ---------------------------------------------------------------- 系统

export const systemApi = {
  status: () => request<Dict>({ url: '/system/status' }),
  users: (params: Dict) => request<PageData<Dict>>({ url: '/system/users', params }),
  createUser: (data: Dict) => request<Dict>({ url: '/system/users', method: 'POST', data }),
  updateUser: (id: number, data: Dict) => request<Dict>({ url: `/system/users/${id}`, method: 'PUT', data }),
  deleteUser: (id: number) => request<Dict>({ url: `/system/users/${id}`, method: 'DELETE' }),
  resetPassword: (id: number, password: string) =>
    request<Dict>({ url: `/system/users/${id}/password`, method: 'PUT', data: { password } }),
  changeStatus: (id: number, status: number) =>
    request<Dict>({ url: `/system/users/${id}/status`, method: 'PUT', data: { status } }),
  changeOwnPassword: (data: Dict) =>
    request<Dict>({ url: '/system/profile/password', method: 'PUT', data }),

  roles: () => request<Dict[]>({ url: '/system/roles' }),
  createRole: (data: Dict) => request<Dict>({ url: '/system/roles', method: 'POST', data }),
  updateRole: (id: number, data: Dict) => request<Dict>({ url: `/system/roles/${id}`, method: 'PUT', data }),
  deleteRole: (id: number) => request<Dict>({ url: `/system/roles/${id}`, method: 'DELETE' }),
  permissions: () => request<Dict[]>({ url: '/system/permissions' }),

  configs: (params: Dict) => request<Dict[]>({ url: '/system/configs', params }),
  updateConfigs: (items: Dict[]) => request<Dict>({ url: '/system/configs', method: 'PUT', data: { items } }),
  dicts: (params: Dict) => request<Dict[]>({ url: '/system/dicts', params }),

  models: (params?: Dict) => request<Dict[]>({ url: '/system/models', params }),
  modelTypes: () => request<Dict[]>({ url: '/system/models/types' }),
  createModel: (data: Dict) => request<Dict>({ url: '/system/models', method: 'POST', data }),
  updateModel: (id: number, data: Dict) =>
    request<Dict>({ url: `/system/models/${id}`, method: 'PUT', data }),
  deleteModel: (id: number) => request<Dict>({ url: `/system/models/${id}`, method: 'DELETE' }),
  changeModelStatus: (id: number, isEnabled: boolean) =>
    request<Dict>({ url: `/system/models/${id}/status`, method: 'PUT', data: { isEnabled } }),
  setDefaultModel: (id: number) =>
    request<Dict>({ url: `/system/models/${id}/default`, method: 'PUT' }),

  logs: (params: Dict) => request<PageData<Dict>>({ url: '/system/logs', params }),
  downloadLogs: async (params: Dict) => {
    const { blob, filename } = await download('/system/logs/export', params)
    saveBlob(blob, filename)
  },
}

// ---------------------------------------------------------------- AI 与消息

export const aiApi = {
  ask: (data: Dict) => request<Dict>({ url: '/ai/ask', method: 'POST', data }),
  templates: () => request<Dict[]>({ url: '/ai/templates' }),
  status: () => request<Dict>({ url: '/ai/status' }),
  messages: (params: Dict) => request<PageData<Dict>>({ url: '/messages', params }),
  unreadCount: () => request<{ unread: number }>({ url: '/messages/unread-count' }),
  markRead: (ids: number[]) => request<Dict>({ url: '/messages/read', method: 'PUT', data: { ids } }),
}
