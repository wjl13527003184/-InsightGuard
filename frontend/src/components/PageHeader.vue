<template>
  <div class="yq-page-header">
    <div>
      <h2 class="yq-page-title">{{ title }}</h2>
      <p v-if="desc" class="yq-page-desc">{{ desc }}</p>
    </div>
    <div class="yq-toolbar">
      <slot />
    </div>
  </div>
</template>

<script setup lang="ts">
/**
 * 页面头部通用组件：标题 + 描述 + 右侧操作区（默认插槽）。
 *
 * 抽离原因：19 个视图此前各自复制同一套页头脚手架（`yq-page-header` /
 * `yq-page-title` / `yq-page-desc` / `yq-toolbar`），样式虽在全局，结构仍逐处重写。
 * 统一为组件后，标题与描述变更只需改一处。
 */
defineProps<{
  /** 页面标题 */
  title: string
  /** 标题下方的灰色说明文案，可为空 */
  desc?: string
}>()
</script>
