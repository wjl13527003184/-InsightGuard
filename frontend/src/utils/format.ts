import dayjs from 'dayjs'
import relativeTime from 'dayjs/plugin/relativeTime'
import 'dayjs/locale/zh-cn'

import { RISK_COLOR_STOPS, RISK_COLOR_UNKNOWN } from '@/utils/constants'

dayjs.extend(relativeTime)
dayjs.locale('zh-cn')

export function formatDateTime(value?: string | number | Date | null, pattern = 'YYYY-MM-DD HH:mm'): string {
  if (!value) return '-'
  const moment = dayjs(value)
  return moment.isValid() ? moment.format(pattern) : String(value)
}

export function formatDate(value?: string | number | Date | null): string {
  return formatDateTime(value, 'YYYY-MM-DD')
}

export function fromNow(value?: string | number | Date | null): string {
  if (!value) return '-'
  const moment = dayjs(value)
  return moment.isValid() ? moment.fromNow() : String(value)
}

export function formatNumber(value?: number | null): string {
  if (value === null || value === undefined) return '-'
  if (Math.abs(value) >= 10000) return `${(value / 10000).toFixed(1)}万`
  return String(value)
}

export function formatFileSize(bytes?: number | null): string {
  if (!bytes) return '-'
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / 1024 / 1024).toFixed(2)} MB`
}

export function truncate(text?: string | null, length = 60): string {
  if (!text) return '-'
  return text.length > length ? `${text.slice(0, length)}…` : text
}

/** 简单高亮：把命中词包成 <mark> */
export function highlight(text: string, terms: string[]): string {
  if (!text || !terms?.length) return text
  const escaped = terms
    .filter(Boolean)
    .map((term) => term.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'))
    .join('|')
  if (!escaped) return text
  return text.replace(new RegExp(`(${escaped})`, 'g'), '<mark class="yq-mark">$1</mark>')
}

export function toDateRange(days: number): [string, string] {
  const end = dayjs().add(1, 'day').startOf('day')
  const start = end.subtract(days, 'day')
  return [start.format('YYYY-MM-DD HH:mm:ss'), end.format('YYYY-MM-DD HH:mm:ss')]
}

export function riskColor(score?: number | null): string {
  if (score === null || score === undefined) return RISK_COLOR_UNKNOWN
  const stop = RISK_COLOR_STOPS.find((item) => score >= item.min)
  return stop ? stop.color : RISK_COLOR_UNKNOWN
}

/**
 * 字典标签渲染：`dictLabel(DISPATCH_STATUS, row.status)`。
 *
 * 抽自 `MyTodoView`、`AlertCenterView`、`ReportCenterView` 中各自实现的
 * `statusLabel()`（`dict[code]?.label || code`），避免缺省值与兜底行为不一致。
 */
export function dictLabel<T extends { label: string }>(
  dict: Record<string, T>,
  code?: string | null,
  fallback = '-',
): string {
  if (!code) return fallback
  return dict[code]?.label || code
}

/**
 * 配置值的布尔归一化：后端配置项以字符串存储（`"true"` / `"1"` / `"yes"` / 真值）。
 *
 * 原先在 `system/ModelView.vue`、`system/ConfigView.vue`、`system/ChannelView.vue`
 * 三处逐字复制，现统一到此处。
 */
export function toBool(value: unknown): boolean {
  return ['true', '1', 'yes', true].includes(value as never)
}

/** 字典标签配色：`dictType(ALERT_STATUS, row.status)`，未命中回落到 `info`。 */
export function dictType(
  dict: Record<string, { type?: string }>,
  code?: string | null,
  fallback = 'info',
): string {
  if (!code) return fallback
  return dict[code]?.type || fallback
}
