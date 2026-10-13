import { ref } from 'vue'

import { dashboardApi } from '@/api'

/**
 * 平台编码 → 中文名的展示字典（数据源：后端 `yuqing_source` 表）。
 *
 * 列表、详情、图表多处都要展示「来源」，若各自拉取会重复请求，
 * 故在模块层做全应用单例缓存：首个调用者发起请求，其余复用；
 * 已经自带平台列表的视图可先用 `seed()` 注入，完全避免多余请求。
 */
const platforms = ref<Record<string, any>[]>([])
const nameMap = ref<Record<string, string>>({})
let pending: Promise<void> | null = null

function rebuild() {
  const map: Record<string, string> = {}
  for (const item of platforms.value) {
    if (item?.code) map[String(item.code)] = String(item.name || item.code)
  }
  nameMap.value = map
}

export function usePlatformOptions() {
  /** 用调用方已有的平台列表（如筛选条件下拉的数据）填充缓存。 */
  function seed(list?: Record<string, any>[] | null) {
    if (list?.length && !platforms.value.length) {
      platforms.value = list
      rebuild()
    }
  }

  async function load(): Promise<void> {
    if (platforms.value.length) return
    if (!pending) {
      pending = dashboardApi
        .platforms()
        .then((list) => {
          platforms.value = (list ?? []) as unknown as Record<string, any>[]
          rebuild()
        })
        .catch(() => {
          platforms.value = []
        })
        .finally(() => {
          pending = null
        })
    }
    await pending
  }

  /** 编码 → 中文名；未命中字典时回落为编码本身，避免出现空白。 */
  function platformName(code?: string | number | null): string {
    if (code === null || code === undefined || code === '') return '-'
    return nameMap.value[String(code)] || String(code)
  }

  return { platforms, seed, load, platformName }
}
