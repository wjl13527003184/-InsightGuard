<template>
  <div class="yq-panel-body yq-toolbar">
    <template v-for="field in fields" :key="field.key">
      <el-select
        v-if="field.type === 'select'"
        v-model="model[field.key]"
        :placeholder="field.placeholder || field.label || '请选择'"
        clearable
        :style="{ width: field.width || '140px' }"
      >
        <el-option
          v-for="option in normalizeOptions(field.options)"
          :key="option.value"
          :label="option.label"
          :value="option.value"
        />
      </el-select>
      <el-input
        v-else
        v-model="model[field.key]"
        :placeholder="field.placeholder || field.label || '输入关键词'"
        clearable
        :style="{ width: field.width || '200px' }"
        @keyup.enter="emit('search')"
      >
        <template #prefix>
          <el-icon><Search /></el-icon>
        </template>
      </el-input>
    </template>

    <el-date-picker
      v-if="showDateRange"
      v-model="dateRangeModel"
      type="datetimerange"
      range-separator="至"
      start-placeholder="开始时间"
      end-placeholder="结束时间"
      value-format="YYYY-MM-DD HH:mm:ss"
      :style="{ width: dateRangeWidth }"
    />

    <el-button type="primary" :icon="Search" @click="emit('search')">查询</el-button>
    <el-button :icon="RefreshLeft" @click="emit('reset')">重置</el-button>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { RefreshLeft, Search } from '@element-plus/icons-vue'

/**
 * 通用筛选栏：按字段 schema 渲染「输入框 / 下拉 / 时间范围 + 查询 / 重置」。
 *
 * 抽自 `ArchiveView` 与 `system/LogView` 里两份结构同构、逐字复制的筛选区
 * （每个新列表页都要再抄一遍 20 行模板 + 一份 `resetFilters`）。
 *
 * 设计取舍：不做过度抽象——字段只用 `input` / `select` 两种类型，
 * 复杂筛选（如监控列表的风险区间滑块、多选）仍由页面通过默认插槽自定义。
 */
export interface FilterOption {
  label: string
  value: string | number
}

export interface FilterField {
  key: string
  type?: 'input' | 'select'
  label?: string
  placeholder?: string
  width?: string
  options?: FilterOption[] | string[]
}

const props = withDefaults(
  defineProps<{
    fields: FilterField[]
    showDateRange?: boolean
    dateRangeWidth?: string
  }>(),
  { showDateRange: true, dateRangeWidth: '340px' },
)

const model = defineModel<Record<string, any>>({ required: true })
const dateRangeModel = defineModel<[string, string] | null>('dateRange', { default: null })

const emit = defineEmits<{ (event: 'search'): void; (event: 'reset'): void }>()

const fields = computed(() => props.fields)

/** 允许直接传字符串数组（如 `DEPT_OPTIONS`），避免每个页面都手工映射一次 */
function normalizeOptions(options?: FilterOption[] | string[]): FilterOption[] {
  if (!options?.length) return []
  return options.map((item) =>
    typeof item === 'string' ? { label: item, value: item } : item,
  )
}
</script>
