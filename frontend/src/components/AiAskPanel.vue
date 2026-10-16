<template>
  <div class="ai-panel">
    <div class="quick-row">
      <el-button
        v-for="item in templates"
        :key="item.key"
        size="small"
        :type="activeTemplate === item.key ? 'primary' : 'default'"
        plain
        @click="askWithTemplate(item.key)"
      >
        {{ item.name }}
      </el-button>
      <el-tag v-if="!llmEnabled" size="small" type="info" effect="plain">规则模式</el-tag>
    </div>

    <el-input
      v-model="question"
      type="textarea"
      :rows="2"
      maxlength="300"
      show-word-limit
      placeholder="例如：今天深大食堂的负面舆情主要集中在哪几个方面？"
      @keydown.enter.exact.prevent="submit()"
    />

    <div class="action-row">
      <span class="yq-muted">回车发送，Shift+回车换行</span>
      <el-button type="primary" size="small" :loading="loading" @click="submit()">提问</el-button>
    </div>

    <div v-if="answer" class="answer">
      <div class="answer-head">
        <el-tag size="small" :type="isLlmAnswer ? 'success' : 'info'" effect="plain">
          {{ isLlmAnswer ? `DeepSeek 增强（${answer.modelVersion}）` : '规则模式' }}
        </el-tag>
        <span class="yq-muted">{{ answer.answeredAt }}</span>
      </div>
      <div class="answer-body">{{ answer.answer }}</div>
      <div v-if="answer.references?.length" class="refs">
        <div class="yq-muted">参考舆情：</div>
        <el-link
          v-for="item in answer.references"
          :key="item.postId"
          type="primary"
          class="ref-item"
          @click="emit('openPost', item.postId)"
        >
          [{{ item.riskScore }}] {{ item.title }}
        </el-link>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'

import { aiApi } from '@/api'
import { useAppStore } from '@/stores/app'

const emit = defineEmits<{ (event: 'openPost', id: number): void }>()

const appStore = useAppStore()
const templates = ref<Record<string, any>[]>([])
const question = ref('')
const activeTemplate = ref('')
const loading = ref(false)
const answer = ref<Record<string, any> | null>(null)
const llmEnabled = ref(false)

/** `modelVersion` 为 rule / rule-fallback 时是规则侧结果，其余为 LLM 实际模型名。 */
const isLlmAnswer = computed(() => {
  const version = String(answer.value?.modelVersion ?? '')
  return version !== '' && version !== 'rule' && version !== 'rule-fallback'
})

async function loadTemplates() {
  try {
    templates.value = (await aiApi.templates()) as unknown as Record<string, any>[]
    const status = await aiApi.status()
    llmEnabled.value = Boolean(status.enabled) && status.circuit === 'closed'
  } catch {
    templates.value = []
  }
}

async function submit(payload?: Record<string, unknown>) {
  const content = (payload?.question as string) || question.value
  if (!content && !payload?.template) {
    ElMessage.warning('请输入问题内容')
    return
  }
  loading.value = true
  try {
    answer.value = await aiApi.ask({
      question: content,
      template: (payload?.template as string) || activeTemplate.value || undefined,
    })
    if (payload?.question) question.value = payload.question as string
  } finally {
    loading.value = false
  }
}

function askWithTemplate(key: string) {
  activeTemplate.value = activeTemplate.value === key ? '' : key
  submit({ template: activeTemplate.value || undefined, question: '' })
}

onMounted(() => {
  loadTemplates()
  appStore.refreshAiStatus().catch(() => undefined)
})
</script>

<style scoped>
.ai-panel {
  display: grid;
  gap: 10px;
}

.quick-row {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
}

.action-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.answer {
  padding: 10px 12px;
  background: var(--yq-bg);
  border-radius: 6px;
  border: 1px solid var(--yq-border);
}

.answer-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 6px;
}

.answer-body {
  white-space: pre-wrap;
  line-height: 1.7;
  font-size: 13px;
}

.refs {
  margin-top: 8px;
  display: grid;
  gap: 2px;
}

.ref-item {
  font-size: 12px;
  text-align: left;
}
</style>
