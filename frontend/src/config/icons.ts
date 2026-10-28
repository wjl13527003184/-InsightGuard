import {
  Avatar,
  Bell,
  BellFilled,
  Bottom,
  Checked,
  CircleCheck,
  Clock,
  CloseBold,
  Coin,
  Connection,
  Cpu,
  DataLine,
  Delete,
  Document,
  DocumentAdd,
  DocumentCopy,
  Download,
  Expand,
  Fold,
  FolderOpened,
  Histogram,
  InfoFilled,
  Key,
  List,
  Loading,
  Lock,
  MagicStick,
  Message,
  Monitor,
  Moon,
  Odometer,
  PieChart,
  Plus,
  QuestionFilled,
  Refresh,
  RefreshLeft,
  RemoveFilled,
  Search,
  Select,
  Setting,
  SetUp,
  Sunny,
  Tickets,
  Top,
  TrendCharts,
  Upload,
  UploadFilled,
  User,
  UserFilled,
  Warning,
} from '@element-plus/icons-vue'
import type { App, Component } from 'vue'

/**
 * 图标白名单（按需注册）。
 *
 * 为什么需要它：`main.ts` 原先 `import * as ElementPlusIcons` 后循环注册**全部** 290+
 * 图标，整包无法 tree-shake，全部进入 `element` chunk。
 *
 * 为什么不能直接删掉全局注册：菜单（`config/menu.ts`）、路由 `meta.icon`、`StatCard` 的
 * `icon` 属性都是**字符串**图标名 + `<component :is>`，必须能按名字解析，所以保留
 * 「全局注册 + 白名单」的方式，只是把范围从整包缩到实际用到的集合。
 *
 * 维护约定：新增页面用到新图标时，在这里补一行导入与登记；漏登记会在开发态打出
 * `[icons] 未登记的图标` 警告（见 `resolveIcon`），不会静默变成空白。
 */
export const appIcons: Record<string, Component> = {
  Avatar,
  Bell,
  BellFilled,
  Bottom,
  Checked,
  CircleCheck,
  Clock,
  CloseBold,
  Coin,
  Connection,
  Cpu,
  DataLine,
  Delete,
  Document,
  DocumentAdd,
  DocumentCopy,
  Download,
  Expand,
  Fold,
  FolderOpened,
  Histogram,
  InfoFilled,
  Key,
  List,
  Loading,
  Lock,
  MagicStick,
  Message,
  Monitor,
  Moon,
  Odometer,
  PieChart,
  Plus,
  QuestionFilled,
  Refresh,
  RefreshLeft,
  RemoveFilled,
  Search,
  Select,
  Setting,
  SetUp,
  Sunny,
  Tickets,
  Top,
  TrendCharts,
  Upload,
  UploadFilled,
  User,
  UserFilled,
  Warning,
}

/** 全局注册白名单内的图标（`<el-icon><Search /></el-icon>` 这类模板直用依赖它）。 */
export function installIcons(app: App): void {
  Object.entries(appIcons).forEach(([name, component]) => {
    app.component(name, component)
  })
}

/** 字符串图标名 → 组件；未登记时开发态告警，避免「菜单图标莫名消失」难以定位。 */
export function resolveIcon(name?: string | Component | null): Component | undefined {
  if (!name) return undefined
  if (typeof name !== 'string') return name
  const component = appIcons[name]
  if (!component && import.meta.env.DEV) {
    console.warn(`[icons] 未登记的图标「${name}」，请在 src/config/icons.ts 中补充`)
  }
  return component
}
