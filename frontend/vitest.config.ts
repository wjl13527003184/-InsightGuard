import { fileURLToPath, URL } from 'node:url'

import vue from '@vitejs/plugin-vue'
import { defineConfig } from 'vitest/config'

/**
 * 单元测试只覆盖「纯逻辑」：composables、utils、请求层的错误分支。
 * 页面组件不写单测（交互断言成本高于收益，留给端到端/人工验收）。
 */
export default defineConfig({
  plugins: [vue()],
  resolve: {
    alias: { '@': fileURLToPath(new URL('./src', import.meta.url)) },
  },
  test: {
    environment: 'jsdom',
    include: ['src/**/*.spec.ts'],
    reporters: 'dot',
  },
})
