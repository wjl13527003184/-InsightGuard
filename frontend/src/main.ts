import { createApp } from 'vue'
import { createPinia } from 'pinia'
import ElementPlus from 'element-plus'
import zhCn from 'element-plus/es/locale/lang/zh-cn'
import * as ElementPlusIcons from '@element-plus/icons-vue'

import 'element-plus/dist/index.css'
// 官方暗色变量（html.dark 下的 --el-* 调色板），修复深色模式下组件文字/底色不可读
import 'element-plus/theme-chalk/dark/css-vars.css'
import '@/styles/index.css'

import App from '@/App.vue'
import router from '@/router'
import { useUserStore } from '@/stores/user'
import { useAppStore } from '@/stores/app'

const app = createApp(App)

app.use(createPinia())
app.use(router)
app.use(ElementPlus, { locale: zhCn, size: 'default' })

Object.entries(ElementPlusIcons).forEach(([name, component]) => {
  app.component(name, component)
})

// 启动前恢复本地偏好（主题 / 侧边栏折叠）
useAppStore().restore()

const userStore = useUserStore()
if (userStore.token) {
  userStore.loadProfile().catch(() => userStore.logout())
}

app.mount('#app')
