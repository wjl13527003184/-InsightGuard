/**
 * 登录令牌心跳（v1.31）。
 *
 * 请求拦截器只在「发请求时」判断临期，用户长时间停在看板不发请求时不会续期；
 * 这里补一个 60s 的心跳，页面可见时检查一次，页面隐藏时暂停（省电、省请求）。
 *
 * 失败处理与拦截器一致：
 *  - 刷新凭证失效 → 统一走 handleSessionExpired（清令牌 + 提示 + 回登录页）；
 *  - 续期暂不可用 → 只提示一次，会话保留，网络恢复后自动接上。
 */
import { ElMessage } from 'element-plus'
import { onBeforeUnmount, onMounted } from 'vue'

import {
  RefreshUnavailableError,
  SessionExpiredError,
  TOKEN_KEY,
  ensureFreshToken,
  getRefreshToken,
  getToken,
  handleSessionExpired,
} from '@/api/request'
import { useUserStore } from '@/stores/user'

const CHECK_INTERVAL_MS = 60_000

export function useTokenHeartbeat() {
  const userStore = useUserStore()
  let timer: number | undefined
  let warned = false

  function syncToken() {
    userStore.syncToken()
  }

  async function tick() {
    if (document.visibilityState === 'hidden') return
    if (!getToken() || !getRefreshToken()) return
    try {
      await ensureFreshToken()
      warned = false
    } catch (error) {
      if (error instanceof SessionExpiredError) {
        handleSessionExpired(error.message)
        return
      }
      if (error instanceof RefreshUnavailableError && !warned) {
        warned = true
        ElMessage.warning('登录续期暂不可用，网络恢复后会自动重试')
      }
    }
  }

  function stop() {
    if (timer) {
      window.clearInterval(timer)
      timer = undefined
    }
  }

  function start() {
    stop()
    timer = window.setInterval(() => void tick(), CHECK_INTERVAL_MS)
    void tick()
  }

  function onVisibilityChange() {
    if (document.visibilityState === 'visible') start()
    else stop()
  }

  /** 其它标签页续期后同步内存令牌，避免各 tab 各刷一份 */
  function onStorage(event: StorageEvent) {
    if (event.key === TOKEN_KEY) syncToken()
  }

  onMounted(() => {
    start()
    document.addEventListener('visibilitychange', onVisibilityChange)
    window.addEventListener('yq:token-refreshed', syncToken)
    window.addEventListener('storage', onStorage)
  })

  onBeforeUnmount(() => {
    stop()
    document.removeEventListener('visibilitychange', onVisibilityChange)
    window.removeEventListener('yq:token-refreshed', syncToken)
    window.removeEventListener('storage', onStorage)
  })

  return { tick }
}
