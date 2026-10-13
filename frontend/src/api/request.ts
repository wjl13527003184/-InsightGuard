/**
 * Axios 封装：统一响应体 {code, message, data, traceId}、令牌注入、
 * 401 自动登出、业务错误提示与文件下载（NFR-015）。
 */
import axios, { type AxiosInstance, type AxiosRequestConfig, type AxiosResponse } from 'axios'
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

export const TOKEN_KEY = 'yq_access_token'
export const REFRESH_KEY = 'yq_refresh_token'

export function getToken(): string {
  return localStorage.getItem(TOKEN_KEY) || ''
}

export function setTokens(access: string, refresh?: string): void {
  localStorage.setItem(TOKEN_KEY, access)
  if (refresh) localStorage.setItem(REFRESH_KEY, refresh)
}

export function clearTokens(): void {
  localStorage.removeItem(TOKEN_KEY)
  localStorage.removeItem(REFRESH_KEY)
}

const service: AxiosInstance = axios.create({
  baseURL: import.meta.env.VITE_API_BASE || '/api/v1',
  timeout: 120000,
})

service.interceptors.request.use((config) => {
  const token = getToken()
  if (token) {
    config.headers = config.headers || {}
    config.headers.Authorization = `Bearer ${token}`
  }
  return config
})

let redirecting = false

function handleUnauthorized(message: string): void {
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

service.interceptors.response.use(
  (response: AxiosResponse) => {
    // 文件下载（blob）直接返回原始响应
    if (response.config.responseType === 'blob') return response
    const body = response.data as ApiResponse
    if (body && typeof body.code === 'number' && body.code !== 0) {
      ElMessage.error(body.message || '请求失败')
      return Promise.reject(new ApiError(body.code, body.message, body.traceId))
    }
    return response
  },
  (error) => {
    const status = error?.response?.status
    const body = error?.response?.data as ApiResponse | undefined
    const message = body?.message || error.message || '网络异常，请稍后重试'

    if (status === 401) {
      handleUnauthorized(message)
      return Promise.reject(new ApiError(body?.code ?? 40100, message, body?.traceId))
    }
    if (status === 403) {
      ElMessage.error(message || '无权限执行该操作')
      return Promise.reject(new ApiError(body?.code ?? 40301, message, body?.traceId))
    }
    if (status && status >= 500) {
      ElMessage.error(message || '服务异常，请稍后重试')
    } else if (status) {
      ElMessage.error(message)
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
  URL.revokeObjectURL(link.href)
  document.body.removeChild(link)
}

export default service
