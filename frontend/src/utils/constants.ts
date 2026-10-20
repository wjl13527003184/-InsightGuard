/** 枚举字典与配色（与后端 sys_dict / 附录 12.3 保持一致）。 */

/** 分页默认值（原先在 10+ 个视图内各自硬编码 `ref(20)`）。 */
export const PAGE_SIZE_DEFAULT = 20
/** 分页可选项（长列表页传入带 100 的版本，见 PAGE_SIZE_OPTIONS_LARGE）。 */
export const PAGE_SIZE_OPTIONS = [10, 20, 50]
export const PAGE_SIZE_OPTIONS_LARGE = [10, 20, 50, 100]
/** 分页布局：默认与带「跳页」两种。 */
export const PAGE_LAYOUT = 'total, sizes, prev, pager, next'
export const PAGE_LAYOUT_WITH_JUMPER = 'total, sizes, prev, pager, next, jumper'

/**
 * 风险分负面等级分界（唯一口径，对应后端 `app/core/constants.py` 与规约附录 12.3）：
 * 0–49 轻微抱怨 / 50–89 明显投诉 / 90–100 重大危机。
 */
export const RISK_LEVEL_MIN_COMPLAINT = 50
export const RISK_LEVEL_MIN_CRISIS = 90

/**
 * 风险分色阶：仅用于分值的视觉渐变，**不参与等级判定**。
 * 等级标签一律以接口返回的 `negativeLevel` 为准（70–89 与 50–69 同属「明显投诉」）。
 */
export const RISK_COLOR_STOPS: { min: number; color: string }[] = [
  { min: RISK_LEVEL_MIN_CRISIS, color: '#C0302B' },
  { min: 70, color: '#F56C6C' },
  { min: RISK_LEVEL_MIN_COMPLAINT, color: '#E6A23C' },
  { min: 0, color: '#67C23A' },
]

/** 风险分缺失时的兜底色。 */
export const RISK_COLOR_UNKNOWN = '#909399'

export const LEVEL_COLORS: Record<string, string> = {
  非负面: '#67C23A',
  轻微抱怨: '#909399',
  明显投诉: '#E6A23C',
  重大危机: '#F56C6C',
}

export const EMOTION_COLORS: Record<string, string> = {
  愤怒: '#F56C6C',
  不满: '#E6A23C',
  失望: '#909399',
  中性: '#67C23A',
}

export const TREND_LABELS: Record<string, string> = {
  即将爆发: 'danger',
  正在扩散: 'warning',
  趋于平缓: 'success',
  未知: 'info',
}

export const DISPATCH_STATUS: Record<string, { label: string; type: string }> = {
  pending: { label: '待处理', type: 'danger' },
  accepted: { label: '已接单', type: 'warning' },
  processing: { label: '处理中', type: 'primary' },
  replied: { label: '已回复', type: 'success' },
  ignored: { label: '已忽略', type: 'info' },
  closed: { label: '已关闭', type: 'info' },
  archived: { label: '已归档', type: 'success' },
  false_positive: { label: '误报', type: 'info' },
}

/** 工单状态流转动作。 */
export interface FlowAction {
  label: string
  status: string
  type: string
}

/**
 * 工单状态机（与后端 `app/services/dispatch_service.py` 保持一致）：
 * pending → accepted → processing → replied → closed/archived。
 * 原先硬编码在 `MyTodoView.vue` 内，属业务状态机定义，归入常量模块统一维护。
 */
export const DISPATCH_FLOW: Record<string, FlowAction[]> = {
  pending: [
    { label: '接单', status: 'accepted', type: 'primary' },
    { label: '忽略', status: 'ignored', type: 'info' },
  ],
  accepted: [
    { label: '开始处理', status: 'processing', type: 'primary' },
    { label: '忽略', status: 'ignored', type: 'info' },
  ],
  processing: [
    { label: '标记已回复', status: 'replied', type: 'success' },
    { label: '忽略', status: 'ignored', type: 'info' },
  ],
  replied: [
    { label: '关闭', status: 'closed', type: 'info' },
    { label: '重新处理', status: 'processing', type: 'warning' },
  ],
  ignored: [{ label: '重新处理', status: 'processing', type: 'warning' }],
}

/** 允许归档的工单状态。 */
export const ARCHIVABLE_STATUSES = ['replied', 'ignored', 'closed']

/** 报表任务状态（原先硬编码在 `ReportCenterView.vue`，仅含 label 且另配一个 statusType 函数）。 */
export const REPORT_STATUS: Record<string, { label: string; type: string }> = {
  queued: { label: '排队中', type: 'warning' },
  running: { label: '生成中', type: 'primary' },
  success: { label: '已完成', type: 'success' },
  failed: { label: '失败', type: 'danger' },
}

export const ALERT_LEVEL: Record<string, { label: string; color: string }> = {
  low: { label: '低档预警', color: '#E6A23C' },
  mid: { label: '中档预警', color: '#F56C6C' },
  high: { label: '高档预警', color: '#C0302B' },
}

export const ALERT_STATUS: Record<string, { label: string; type: string }> = {
  pending: { label: '待确认', type: 'danger' },
  acking: { label: '确认中', type: 'warning' },
  acked: { label: '已确认', type: 'primary' },
  handled: { label: '已处理', type: 'success' },
  revoked: { label: '已撤回', type: 'info' },
}

/** 通知发送结果（`alert_send_log.status`）：原先两处各写一份三元表达式。 */
export const SEND_STATUS: Record<string, { label: string; type: string }> = {
  success: { label: '成功', type: 'success' },
  failed: { label: '失败', type: 'danger' },
}

export const CHANNEL_LABELS: Record<string, string> = {
  message: '站内信',
  email: '邮件',
  sms: '短信',
  phone: '电话',
}

export const SENSE_LEVELS = [
  { value: 1, label: '低灵敏（精准打击，只入库明确负面）' },
  { value: 2, label: '中灵敏（默认）' },
  { value: 3, label: '高灵敏（宁可错杀，疑似负面都入库）' },
]

export const DIMENSION_OPTIONS = [
  { value: 'time', label: '时间维度' },
  { value: 'platform', label: '来源平台' },
  { value: 'level', label: '负面等级' },
  { value: 'emotion', label: '情绪强度' },
  { value: 'dispatch', label: '处置状态' },
  { value: 'dept', label: '责任部门' },
]

export const PRIORITY_OPTIONS = [
  { value: 'low', label: '低' },
  { value: 'normal', label: '普通' },
  { value: 'high', label: '高' },
]

export const DEPT_OPTIONS = ['后勤部', '宣传部', '教务处', '学工部', '保卫处', '信息中心']
