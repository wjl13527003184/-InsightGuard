/**
 * 菜单配置：与规约附录 12.1「菜单树与基线映射」一一对应。
 * 通过 `permission` 与后端返回的权限码联动，无权限项不渲染（FR-002 / AC-006）。
 */
export interface MenuItem {
  code: string
  title: string
  icon: string
  path?: string
  permission?: string
  children?: MenuItem[]
}

export const MENU: MenuItem[] = [
  {
    code: 'dashboard',
    title: '数据看板',
    icon: 'DataLine',
    path: '/dashboard',
    permission: 'dashboard:view',
  },
  {
    code: 'monitor',
    title: '监控列表',
    icon: 'List',
    permission: 'monitor:list',
    children: [
      { code: 'monitor:list', title: '舆情列表', icon: 'Document', path: '/monitor', permission: 'monitor:list' },
      { code: 'monitor:task', title: '我的待办', icon: 'Tickets', path: '/monitor/todo', permission: 'monitor:task' },
      { code: 'monitor:archive', title: '归档中心', icon: 'FolderOpened', path: '/monitor/archive', permission: 'monitor:archive' },
      { code: 'monitor:recycle', title: '回收站', icon: 'Delete', path: '/monitor/recycle', permission: 'post:delete' },
    ],
  },
  {
    code: 'analysis',
    title: '分析详情',
    icon: 'TrendCharts',
    permission: 'analysis:view',
    children: [
      { code: 'analysis:overview', title: '情感与聚类', icon: 'PieChart', path: '/analysis', permission: 'analysis:view' },
      { code: 'search', title: '检索中心', icon: 'Search', path: '/search', permission: 'monitor:list' },
    ],
  },
  {
    code: 'alert',
    title: '预警中心',
    icon: 'Bell',
    path: '/alert',
    permission: 'alert:view',
  },
  {
    code: 'report',
    title: '报表中心',
    icon: 'Document',
    path: '/report',
    permission: 'report:view',
  },
  {
    code: 'moderation',
    title: '内容审核',
    icon: 'Checked',
    path: '/moderation',
    permission: 'moderation:log',
  },
  {
    code: 'system',
    title: '系统管理',
    icon: 'Setting',
    permission: 'system:keyword',
    children: [
      { code: 'system:keyword', title: '关键词设置', icon: 'Key', path: '/system/keyword', permission: 'system:keyword' },
      { code: 'system:model', title: '模型与灵敏度', icon: 'MagicStick', path: '/system/model', permission: 'system:model' },
      { code: 'system:model-config', title: '模型配置', icon: 'Cpu', path: '/system/model-config', permission: 'system:model' },
      { code: 'system:channel', title: '通知通道', icon: 'Message', path: '/system/channel', permission: 'system:channel' },
      { code: 'system:user', title: '用户管理', icon: 'User', path: '/system/user', permission: 'system:user' },
      { code: 'system:role', title: '角色管理', icon: 'Avatar', path: '/system/role', permission: 'system:role' },
      { code: 'system:log', title: '操作日志', icon: 'DocumentCopy', path: '/system/log', permission: 'system:log' },
      { code: 'system:config', title: '系统参数', icon: 'SetUp', path: '/system/config', permission: 'system:config' },
    ],
  },
]

export const MODULE_TITLES: Record<string, string> = {
  dashboard: '数据看板',
  monitor: '监控列表',
  analysis: '分析详情',
  alert: '预警中心',
  moderation: '内容审核',
  report: '报表中心',
  system: '系统管理',
  search: '检索中心',
  profile: '个人中心',
}
