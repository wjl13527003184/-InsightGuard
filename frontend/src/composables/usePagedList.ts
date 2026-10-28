import { ref, type Ref } from 'vue'

import { PAGE_SIZE_DEFAULT } from '@/utils/constants'

/** 后端统一分页响应（`data.items` + `data.total`）。 */
export interface PagedPayload<T> {
  items?: T[]
  total?: number | string
}

export interface UsePagedListOptions<T> {
  /** 分页请求：接收 `{ ...params(), page, pageSize }`，返回 `{ items, total }`。 */
  fetcher: (params: Record<string, unknown>) => Promise<PagedPayload<T>>
  /** 额外的筛选参数（每次请求时求值，因此可直接引用响应式状态）。 */
  params?: () => Record<string, unknown>
  /** 初始每页条数，默认取 `PAGE_SIZE_DEFAULT`。 */
  pageSize?: number
  /** 外部已存在的 loading 引用（如页面还有其他 loading 标记时复用），不传则内部创建。 */
  loading?: Ref<boolean>
  /** 每次加载成功后的回调（如报表页需要按最新数据决定是否继续轮询）。 */
  onLoaded?: () => void
}

/**
 * 列表页通用分页逻辑：行数据 / 总数 / 页码 / 每页条数 / loading / load / reload。
 *
 * 抽自 `ArchiveView`、`RecycleView`、`MyTodoView`、`MonitorListView`、`AlertCenterView`、
 * `system/LogView`、`system/UserView` 等 10+ 个页面中逐字重复的 `load()/reload()` 骨架，
 * 避免分页默认值、总数兜底与重置页码的行为在各页面间漂移。
 */
export function usePagedList<T extends Record<string, any> = Record<string, any>>(
  options: UsePagedListOptions<T>,
) {
  const rows = ref<T[]>([]) as Ref<T[]>
  const total = ref(0)
  const page = ref(1)
  const pageSize = ref(options.pageSize ?? PAGE_SIZE_DEFAULT)
  const loading = options.loading ?? ref(false)
  // 请求序号：快速切页 / 连续改筛选时，先发后到的响应不能覆盖后发的正确结果
  let seq = 0

  async function load(): Promise<void> {
    const current = ++seq
    loading.value = true
    try {
      const data = await options.fetcher({
        ...(options.params?.() ?? {}),
        page: page.value,
        pageSize: pageSize.value,
      })
      if (current !== seq) return
      rows.value = (data.items ?? []) as T[]
      total.value = Number(data.total ?? rows.value.length)
      options.onLoaded?.()
    } finally {
      if (current === seq) loading.value = false
    }
  }

  /** 条件变化后重新查询：页码回到第 1 页再请求。 */
  function reload(): void {
    page.value = 1
    void load()
  }

  return { rows, total, page, pageSize, loading, load, reload }
}
