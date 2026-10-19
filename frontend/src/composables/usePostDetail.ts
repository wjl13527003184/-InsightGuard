import { ref } from 'vue'

/**
 * 舆情详情抽屉的统一状态与打开入口。
 *
 * 此前 6 个视图（监控列表 / 看板 / 分析 / 我的待办 / 搜索结果 / 归档）各自声明
 * `detailVisible` + `currentPostId` + 一份几乎相同的 `openPost`，此处收敛为组合式函数。
 */
export function usePostDetail() {
  const detailVisible = ref(false)
  const currentPostId = ref<number | null>(null)

  /** 打开详情抽屉；id 无效时忽略（避免空数据行触发空白抽屉）。 */
  function openPost(id?: number | string | null) {
    const postId = Number(id)
    if (!postId) return
    currentPostId.value = postId
    detailVisible.value = true
  }

  return { detailVisible, currentPostId, openPost }
}
