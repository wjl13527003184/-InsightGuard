<template>
  <div class="stat-card yq-panel">
    <div class="stat-icon" :style="{ background: `${color}1a`, color }">
      <el-icon><component :is="resolveIcon(icon)" /></el-icon>
    </div>
    <div class="stat-body">
      <div class="stat-label">{{ label }}</div>
      <div class="stat-value" :style="{ color }">{{ value }}</div>
      <div v-if="delta !== null && delta !== undefined" class="stat-delta">
        <el-icon :class="delta >= 0 ? 'up' : 'down'">
          <component :is="resolveIcon(delta >= 0 ? 'Top' : 'Bottom')" />
        </el-icon>
        <span>较上期 {{ Math.abs(delta) }}%</span>
      </div>
      <div v-else-if="hint" class="stat-delta yq-muted">{{ hint }}</div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { resolveIcon } from '@/config/icons'

withDefaults(
  defineProps<{
    label: string
    value: string | number
    icon?: string
    color?: string
    delta?: number | null
    hint?: string
  }>(),
  {
    icon: 'DataLine',
    color: '#2b6cb0',
    delta: null,
    hint: '',
  },
)
</script>

<style scoped>
.stat-card {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 16px;
}

.stat-icon {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 44px;
  height: 44px;
  border-radius: 10px;
  font-size: 20px;
  flex-shrink: 0;
}

.stat-body {
  min-width: 0;
}

.stat-label {
  color: var(--yq-text-weak);
  font-size: 12px;
}

.stat-value {
  margin-top: 2px;
  font-size: 22px;
  font-weight: 700;
  line-height: 1.2;
}

.stat-delta {
  display: flex;
  align-items: center;
  gap: 3px;
  margin-top: 2px;
  font-size: 12px;
  color: var(--yq-text-weak);
}

.stat-delta .up {
  color: var(--yq-danger);
}

.stat-delta .down {
  color: var(--yq-success);
}
</style>
