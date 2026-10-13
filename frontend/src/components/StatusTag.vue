<template>
  <el-tag size="small" :type="tagType" :effect="effect">{{ label }}</el-tag>
</template>

<script setup lang="ts">
import { computed } from 'vue'

import { dictLabel, dictType } from '@/utils/format'

/**
 * 字典状态标签：统一「按状态码查字典取文案与配色」的渲染方式。
 *
 * 原先 `AlertCenterView`、`ArchiveView`、`ReportCenterView`、`MyTodoView`、
 * `PostDetailDrawer` 各自手写 `dict[code]?.label || code` 与 `dict[code]?.type || 'info'`，
 * 兜底行为（缺状态、字典未命中）容易不一致；本组件把该逻辑收在一处。
 *
 * 用法：
 * ```vue
 * <StatusTag :value="row.status" :dict="DISPATCH_STATUS" effect="plain" />
 * ```
 */
const props = withDefaults(
  defineProps<{
    /** 状态码（后端返回的英文枚举值）。 */
    value?: string | number | null
    /** 状态字典：`{ 状态码: { label, type } }`。 */
    dict?: Record<string, { label: string; type?: string }>
    effect?: 'dark' | 'light' | 'plain'
  }>(),
  { effect: 'light' },
)

const raw = computed(() => (props.value === null || props.value === undefined ? '' : String(props.value)))
/** 字典未命中时回落显示原始状态码，便于定位后端新增了未登记的状态。 */
const label = computed(() => dictLabel(props.dict ?? {}, raw.value, raw.value || '-'))
const tagType = computed(() => dictType(props.dict ?? {}, raw.value))
</script>
