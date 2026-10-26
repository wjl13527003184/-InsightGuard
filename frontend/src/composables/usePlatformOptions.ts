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
/** 是否已拉过「全量字典」：seed 只填了「有数据」的那部分，名称解析仍需要全量。 */
let loaded = false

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
    // 注意判 `loaded` 而不是 `platforms.length`：`seed()` 注入的是「有数据的平台」子集，
    // 若据此提前返回，来源列遇到回收站/历史编码时就没有中文名可翻译了。
    if (loaded) return
    if (!pending) {
      pending = dashboardApi
        .platforms()
        .then((list) => {
          platforms.value = (list ?? []) as unknown as Record<string, any>[]
          rebuild()
          loaded = true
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
