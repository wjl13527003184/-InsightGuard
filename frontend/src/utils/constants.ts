/** 枚举字典与配色（与后端 sys_dict / 附录 12.3 保持一致）。 */

export const LEVEL_COLORS: Record<string, string> = {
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
