import { describe, expect, it } from 'vitest'

import { usePagedList } from './usePagedList'

interface Row {
  id: number
}

/** 可手动控制 resolve 顺序的 fetcher，用来制造「先发后到」 */
function deferredFetcher() {
  const resolvers: Array<(value: { items: Row[]; total?: number }) => void> = []
  const fetcher = () =>
    new Promise<{ items: Row[]; total?: number }>((resolve) => {
      resolvers.push(resolve)
    })
  return { fetcher, resolvers }
}

describe('usePagedList', () => {
  it('丢弃先发后到的旧响应，保留最后一次请求的结果', async () => {
    const { fetcher, resolvers } = deferredFetcher()
    const list = usePagedList<Row>({ fetcher })

    const first = list.load()
    const second = list.load()

    // 后发的先回：应被采纳
    resolvers[1]({ items: [{ id: 2 }], total: 1 })
    await second
    // 先发的后回：必须被丢弃，否则用户会看到「筛选没生效」
    resolvers[0]({ items: [{ id: 1 }], total: 99 })
    await first

    expect(list.rows.value).toEqual([{ id: 2 }])
    expect(list.total.value).toBe(1)
    expect(list.loading.value).toBe(false)
  })

  it('后端未返回 total 时回落到行数', async () => {
    const list = usePagedList<Row>({ fetcher: async () => ({ items: [{ id: 1 }, { id: 2 }] }) })

    await list.load()

    expect(list.total.value).toBe(2)
  })

  it('reload 会把页码重置到第 1 页', async () => {
    const pages: number[] = []
    const list = usePagedList<Row>({
      fetcher: async (params) => {
        pages.push(Number(params.page))
        return { items: [], total: 0 }
      },
    })

    list.page.value = 4
    await list.load()
    list.reload()
    await Promise.resolve()

    expect(pages[0]).toBe(4)
    expect(pages[1]).toBe(1)
  })
})
