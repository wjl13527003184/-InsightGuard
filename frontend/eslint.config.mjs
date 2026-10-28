import js from '@eslint/js'
import pluginVue from 'eslint-plugin-vue'

/**
 * 前端静态检查（ESLint 9 flat config）。
 *
 * 定位：**兜住低级错误**（未定义变量、重复 key、无效指令、空 if 块），
 * 类型层面交给 `vue-tsc`（`npm run type-check`），两者不重叠。
 *
 * 说明：不引入 `typescript-eslint` 的规则集——TypeScript 语义规则需要
 * `@typescript-eslint/eslint-plugin`，而类型检查已由 vue-tsc 覆盖；
 * 这里只用 `@typescript-eslint/parser` 让 ESLint 能解析 TS/Vue 语法。
 */
export default [
  { ignores: ['dist/**', 'node_modules/**', '*.config.ts', 'vite.config.ts'] },
  js.configs.recommended,
  ...pluginVue.configs['flat/recommended'],
  {
    files: ['**/*.{ts,vue}'],
    languageOptions: {
      ecmaVersion: 'latest',
      sourceType: 'module',
      parserOptions: {
        parser: '@typescript-eslint/parser',
        extraFileExtensions: ['.vue'],
      },
      globals: {
        window: 'readonly',
        document: 'readonly',
        navigator: 'readonly',
        localStorage: 'readonly',
        console: 'readonly',
        setTimeout: 'readonly',
        clearTimeout: 'readonly',
        setInterval: 'readonly',
        clearInterval: 'readonly',
        fetch: 'readonly',
        URL: 'readonly',
        Blob: 'readonly',
        FormData: 'readonly',
        ResizeObserver: 'readonly',
        HTMLElement: 'readonly',
      },
    },
    rules: {
      // TS 场景下这两条基础规则会误报类型引用，语义检查交给 vue-tsc
      'no-undef': 'off',
      'no-unused-vars': ['warn', { argsIgnorePattern: '^_' }],
      'no-empty': ['warn', { allowEmptyCatch: true }],
      // 与项目既有排版一致，避免首次接入即产生数百条噪音
      'vue/multi-word-component-names': 'off',
      'vue/max-attributes-per-line': 'off',
      'vue/singleline-html-element-content-newline': 'off',
      'vue/html-self-closing': 'off',
      'vue/attributes-order': 'warn',
      'vue/no-v-html': 'error',
    },
  },
]
