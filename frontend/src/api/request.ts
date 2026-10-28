/**
 * Axios 封装：统一响应体 {code, message, data, traceId}、令牌注入、
 * 访问令牌临期静默续期、401 自动重放、业务错误提示与文件下载（NFR-015 / v1.31）。
 *
 * 续期策略（后端 /api/v1/auth/refresh）：
 *  1. 请求前置：access 剩余时间小于阈值时先续期再发业务请求（用户无感）；
 *  2. 401 兜底：仍拿到「令牌过期」时续期后重放原请求一次（`_retry` 防死循环）；
 *  3. 单飞：并发请求只触发一次 refresh，其余 await 同一个 Promise；
 *  4. 降级：凭据失效 → 清令牌回登录页；网络/5xx → 保留会话并进入 30s 冷却。
 */
import axios, {
  type AxiosError,
  type AxiosInstance,
  type AxiosRequestConfig,
  type AxiosResponse,
} from 'axios'
import { ElMessage } from 'element-plus'

export interface ApiResponse<T = unknown> {
  code: number
  message: string
  data: T
  traceId: string
}

export interface PageData<T> {
  page: number
  pageSize: number
  total: number
  items: T[]
}

export interface CursorData<T> {
  cursor: string | null
  hasMore: boolean
  items: T[]
}

export interface TokenPayload {
  accessToken: string
  refreshToken?: string
  expiresIn?: number
  refreshExpiresIn?: number
}

export class ApiError extends Error {
  code: number
  traceId?: string

  constructor(code: number, message: string, traceId?: string) {
    super(message)
    this.name = 'ApiError'
    this.code = code
    this.traceId = traceId
  }
}

/**
 * 错误提示统一附追踪码。
 *
 * 后端每个响应都带 `traceId`（并写入 `X-Trace-Id` 与结构化日志），但此前只有
 * `ApiError` 里存着、界面从不展示，用户报「保存失败」时无法定位到具体请求。
 */
function withTrace(message: string, traceId?: string): string {
  return traceId ? `${message}（追踪码 ${traceId}）` : message
}

/** 刷新凭证已失效：必须重新登录 */
export class SessionExpiredError extends Error {
  constructor(message = '登录状态已过期，请重新登录') {
    super(message)
    this.name = 'SessionExpiredError'
  }
}

/** 续期暂时不可用（网络/服务端异常）：会话仍保留，稍后自动重试 */
export class RefreshUnavailableError extends Error {
  constructor(message = '自动续期暂不可用，请稍后重试') {
    super(message)
    this.name = 'RefreshUnavailableError'
  }
}

export const TOKEN_KEY = 'yq_access_token'
export const REFRESH_KEY = 'yq_refresh_token'
export const TOKEN_EXP_KEY = 'yq_access_exp'
export const TOKEN_TTL_KEY = 'yq_access_ttl'

/** 提前续期的上限（秒）：剩余不足该值即续期 */
const REFRESH_AHEAD_MAX_SECONDS = 300
/** 续期失败后的冷却时间：避免每个请求都去打 refresh */
const REFRESH_COOLDOWN_MS = 30_000
/** 401 重放标记，防止死循环 */
interface RetriableConfig extends AxiosRequestConfig {
  _retry?: boolean
}

const baseURL = import.meta.env.VITE_API_BASE || '/api/v1'

export function getToken(): string {
  return localStorage.getItem(TOKEN_KEY) || ''
}

export function getRefreshToken(): string {
  return localStorage.getItem(REFRESH_KEY) || ''
}

function base64UrlToJson(part: string): Record<string, unknown> | null {
  try {
    const normalized = part.replace(/-/g, '+').replace(/_/g, '/')
    const padded = normalized.padEnd(normalized.length + ((4 - (normalized.length % 4)) % 4), '=')
    const binary = atob(padded)
    const bytes = Uint8Array.from(binary, (ch) => ch.charCodeAt(0))
    return JSON.parse(new TextDecoder().decode(bytes)) as Record<string, unknown>
  } catch {
    return null
  }
}

/** 解析 JWT 的 exp（秒）；解析失败返回 0（按「不临期」处理，交给 401 兜底） */
export function decodeTokenExp(token: string): number {
  const payload = token.split('.')[1]
  if (!payload) return 0
  const json = base64UrlToJson(payload)
  const exp = Number(json?.exp)
  return Number.isFinite(exp) ? exp : 0
}

export function setTokens(access: string, refresh?: string, expiresIn?: number): void {
  localStorage.setItem(TOKEN_KEY, access)
  if (refresh) localStorage.setItem(REFRESH_KEY, refresh)
  const exp = decodeTokenExp(access)
  if (exp > 0) localStorage.setItem(TOKEN_EXP_KEY, String(exp))
  if (expiresIn && expiresIn > 0) localStorage.setItem(TOKEN_TTL_KEY, String(expiresIn))
  window.dispatchEvent(new CustomEvent('yq:token-refreshed'))
}

export function clearTokens(): void {
  localStorage.removeItem(TOKEN_KEY)
  localStorage.removeItem(REFRESH_KEY)
  localStorage.removeItem(TOKEN_EXP_KEY)
  localStorage.removeItem(TOKEN_TTL_KEY)
}

export function getExpiresAt(): number {
  const stored = Number(localStorage.getItem(TOKEN_EXP_KEY) || '0')
  if (stored > 0) return stored
  const exp = decodeTokenExp(getToken())
  if (exp > 0) localStorage.setItem(TOKEN_EXP_KEY, String(exp))
  return exp
}

/** 续期阈值：有效期 10% 与 300s 取小，30s 兜底（短效令牌也能提前续） */
export function refreshAheadSeconds(): number {
  const ttl = Number(localStorage.getItem(TOKEN_TTL_KEY) || '0')
  const exp = getExpiresAt()
  const total = ttl > 0 ? ttl : Math.max(0, exp - Math.floor(Date.now() / 1000))
  return Math.min(REFRESH_AHEAD_MAX_SECONDS, Math.max(30, Math.floor(total * 0.1)))
}

export function isExpiringSoon(): boolean {
  const exp = getExpiresAt()
  if (!exp) return false
  return exp - Math.floor(Date.now() / 1000) <= refreshAheadSeconds()
}

const service: AxiosInstance = axios.create({
  baseURL,
  timeout: 120000,
})

/** 续期专用的裸实例：不经过拦截器，避免「刷新请求自己又触发刷新」 */
const authClient: AxiosInstance = axios.create({ baseURL, timeout: 15000 })

let refreshing: Promise<string> | null = null
let refreshBlockedUntil = 0

/**
 * 续期并写回新令牌；并发调用共享同一个 Promise。
 * @param force 忽略失败冷却（收到服务端明确的「令牌过期」时使用）
 */
export function refreshTokens(force = false): Promise<string> {
  if (refreshing) return refreshing
  const refreshToken = getRefreshToken()
  if (!refreshToken) return Promise.reject(new SessionExpiredError('缺少刷新凭证，请重新登录'))
  if (!force && Date.now() < refreshBlockedUntil) {
    return Promise.reject(new RefreshUnavailableError())
  }

  refreshing = (async () => {
    try {
      const response = await authClient.post<ApiResponse<TokenPayload>>('/auth/refresh', { refreshToken })
      const body = response.data
      if (!body || body.code !== 0 || !body.data?.accessToken) {
        // 业务码非 0 说明凭证本身不可用（类型错误/被撤销），直接判定需重新登录
        throw new SessionExpiredError(body?.message || '登录状态已过期，请重新登录')
      }
      setTokens(body.data.accessToken, body.data.refreshToken, body.data.expiresIn)
      refreshBlockedUntil = 0
      return body.data.accessToken
    } catch (error) {
      const status = (error as AxiosError)?.response?.status
      const code = (error as AxiosError<ApiResponse>)?.response?.data?.code
      if (status === 401 || status === 403) {
        refreshBlockedUntil = 0
        const message = (error as AxiosError<ApiResponse>)?.response?.data?.message
        throw new SessionExpiredError(message || '登录状态已过期，请重新登录')
      }
      if (code && code !== 0) {
        throw new SessionExpiredError()
      }
      // 网络异常 / 5xx：保留会话，进入冷却，稍后由后续请求重试
      refreshBlockedUntil = Date.now() + REFRESH_COOLDOWN_MS
      throw new RefreshUnavailableError()
    } finally {
      refreshing = null
    }
  })()

  return refreshing
}

/** 供路由守卫与心跳调用：必要时续期，失败按类型抛出 */
export async function ensureFreshToken(force = false): Promise<void> {
  if (!getToken() || !getRefreshToken()) return
  if (!force && !isExpiringSoon()) return
  await refreshTokens(force)
}

let redirecting = false

/** 会话彻底失效时的统一出口：清令牌 → 提示 → 回登录页（守卫/心跳/拦截器共用） */
export function handleSessionExpired(message?: string): void {
  clearTokens()
  if (!redirecting && !window.location.hash.includes('/login')) {
    redirecting = true
    ElMessage.error(message || '登录状态已过期，请重新登录')
    setTimeout(() => {
      window.location.hash = '#/login'
      redirecting = false
    }, 300)
  }
}

function isAuthEndpoint(url?: string): boolean {
  const target = String(url || '')
  return ['/auth/login', '/auth/refresh', '/auth/captcha', '/auth/logout'].some((path) =>
    target.includes(path),
  )
}

service.interceptors.request.use(async (config) => {
  if (!isAuthEndpoint(config.url) && getToken() && getRefreshToken() && isExpiringSoon()) {
    try {
      await refreshTokens()
    } catch (error) {
      if (error instanceof SessionExpiredError) {
        handleSessionExpired(error.message)
      } else {
        // 续期暂不可用：不拦截本次请求（旧令牌可能还没过期），只提示
        ElMessage.warning('自动续期失败，稍后将重试')
      }
    }
  }
  const token = getToken()
  if (token) {
    config.headers = config.headers || {}
    config.headers.Authorization = `Bearer ${token}`
  }
  return config
})

service.interceptors.response.use(
  (response: AxiosResponse) => {
    // 文件下载（blob）直接返回原始响应
    if (response.config.responseType === 'blob') return response
    const body = response.data as ApiResponse
    if (body && typeof body.code === 'number' && body.code !== 0) {
      ElMessage.error(withTrace(body.message || '请求失败', body.traceId))
      return Promise.reject(new ApiError(body.code, body.message, body.traceId))
    }
    return response
  },
  async (error: AxiosError<ApiResponse>) => {
    const status = error?.response?.status
    const body = error?.response?.data
    const message = body?.message || error.message || '网络异常，请稍后重试'
    const config = error.config as RetriableConfig | undefined

    if (status === 401) {
      const code = body?.code
      // 只有「过期/无效」才值得重放；账号被禁用（40104）重试没有意义
      const recoverable = code === undefined || code === 40102 || code === 40103
      if (recoverable && config && !config._retry && !isAuthEndpoint(config.url) && getRefreshToken()) {
        config._retry = true
        try {
          await refreshTokens(true)
          return await service.request(config)
        } catch (refreshError) {
          if (refreshError instanceof SessionExpiredError) {
            handleSessionExpired(refreshError.message)
            return Promise.reject(new ApiError(40103, refreshError.message, body?.traceId))
          }
          ElMessage.error('续期失败，请检查网络后重试')
          return Promise.reject(new ApiError(body?.code ?? 40100, '续期失败，请稍后重试', body?.traceId))
        }
      }
      handleSessionExpired(message)
      return Promise.reject(new ApiError(body?.code ?? 40100, message, body?.traceId))
    }
    if (status === 403) {
      ElMessage.error(withTrace(message || '无权限执行该操作', body?.traceId))
      return Promise.reject(new ApiError(body?.code ?? 40301, message, body?.traceId))
    }
    if (status && status >= 500) {
      ElMessage.error(withTrace(message || '服务异常，请稍后重试', body?.traceId))
    } else if (status) {
      ElMessage.error(withTrace(message, body?.traceId))
    } else {
      ElMessage.error('网络连接失败，请检查后端服务是否已启动')
    }
    return Promise.reject(new ApiError(body?.code ?? status ?? 0, message, body?.traceId))
  },
)

/** 发起请求并直接返回 data 字段 */
export async function request<T = unknown>(config: AxiosRequestConfig): Promise<T> {
  const response = await service.request<ApiResponse<T>>(config)
  return response.data.data
}

/** 下载文件（返回 Blob 与建议文件名） */
export async function download(
  url: string,
  params?: Record<string, unknown>,
): Promise<{ blob: Blob; filename: string }> {
  const response = await service.request<Blob>({ url, method: 'GET', params, responseType: 'blob' })
  const disposition = String(response.headers['content-disposition'] || '')
  const matched = /filename="?([^";]+)"?/.exec(disposition)
  let filename = matched ? decodeURIComponent(matched[1]) : 'download'
  if (!filename.includes('.')) filename += '.bin'
  return { blob: response.data, filename }
}

export function saveBlob(blob: Blob, filename: string): void {
  const link = document.createElement('a')
  link.href = URL.createObjectURL(blob)
  link.download = filename
  document.body.appendChild(link)
  link.click()
  document.body.removeChild(link)
  URL.revokeObjectURL(link.href)
}

export default service
