<template>
  <div class="pager">
    <el-pagination
      :current-page="page"
      :page-size="pageSize"
      :total="total"
      :page-sizes="pageSizes"
      :layout="layout"
      background
      @update:current-page="onPageChange"
      @update:page-size="onSizeChange"
    />
  </div>
</template>

<script setup lang="ts">
import { PAGE_SIZE_OPTIONS } from '@/utils/constants'

/**
 * 列表分页条：统一 10+ 个页面中逐字重复的 `el-pagination` 配置与 `.pager` 样式。
 *
 * 事件契约与 Element Plus 保持一致：
 * - `update:page` 先于 `change` 触发（保证 `change` 处理函数读到的是**新页码**）；
 * - `update:pageSize` 先于 `size-change` 触发（保证 `size-change` 处理函数读到的是**新页大小**）。
 * 这与原 `v-model:current-page` + `@current-change` 的时序完全等价。
 *
 * 约定用法：
 * ```vue
 * <PagerBar v-model:page="page" v-model:page-size="pageSize" :total="total"
 *           @change="load" @size-change="reload" />
 * ```
 */
withDefaults(
  defineProps<{
    page: number
    pageSize: number
    total: number
    pageSizes?: number[]
    layout?: string
  }>(),
  {
    pageSizes: () => PAGE_SIZE_OPTIONS,
    layout: 'total, sizes, prev, pager, next',
  },
)

const emit = defineEmits<{
  (e: 'update:page', value: number): void
  (e: 'update:pageSize', value: number): void
  (e: 'change', value: number): void
  (e: 'size-change', value: number): void
}>()

function onPageChange(value: number) {
  emit('update:page', value)
  emit('change', value)
}

function onSizeChange(value: number) {
  emit('update:pageSize', value)
  emit('size-change', value)
}
</script>

<style scoped>
.pager {
  display: flex;
  justify-content: flex-end;
  padding: 12px 14px;
}
</style>
