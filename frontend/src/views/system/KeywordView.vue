<template>
  <div class="yq-page">
    <div class="yq-page-header">
      <div>
        <h2 class="yq-page-title">关键词设置</h2>
        <p class="yq-page-desc">
          仅「主体词 + 负面触发词」组合命中才入库 · 当前组合规则 {{ matcher.ruleCount ?? 0 }} 条 ·
          灵敏度：{{ matcher.senseLabel || '-' }}
        </p>
      </div>
      <div class="yq-toolbar">
        <el-tag size="small" type="info" effect="plain">白名单可屏蔽误报短语</el-tag>
        <el-button :icon="Refresh" @click="reloadActive">刷新</el-button>
      </div>
    </div>

    <div class="yq-panel">
      <div class="yq-panel-body">
        <el-tabs v-model="activeTab" @tab-change="onTabChange">
          <!-- 主体词 -->
          <el-tab-pane label="主体词" name="subjects">
            <div class="yq-toolbar mb10">
              <el-input v-model="subjectQuery.keyword" placeholder="主体词 / 别名" clearable style="width: 200px" @keyup.enter="reloadSubjects" />
              <el-select v-model="subjectQuery.isEnabled" placeholder="启用状态" clearable style="width: 130px">
                <el-option label="已启用" :value="1" />
                <el-option label="已停用" :value="0" />
              </el-select>
              <el-button type="primary" :icon="Search" @click="reloadSubjects">查询</el-button>
              <el-button v-if="canEdit" type="primary" plain :icon="Plus" @click="openSubjectDialog()">新增主体词</el-button>
            </div>
            <div class="table-scroll">
              <el-table v-loading="loading.subjects" :data="subjectRows" size="small" border style="width: 100%">
                <el-table-column prop="word" label="主体词" min-width="140" show-overflow-tooltip />
                <el-table-column prop="alias" label="别名" min-width="160" show-overflow-tooltip />
                <el-table-column prop="category" label="分类" width="100" />
                <el-table-column prop="ownerDept" label="责任部门" width="110" />
                <el-table-column label="灵敏度" width="100">
                  <template #default="{ row }"><el-tag size="small" effect="plain">{{ senseLabel(row.senseLevel) }}</el-tag></template>
                </el-table-column>
                <el-table-column prop="hitCount" label="命中次数" width="100" />
                <el-table-column label="启用" width="90">
                  <template #default="{ row }">
                    <el-switch v-model="row.isEnabled" :disabled="!canEdit" @change="toggleSubject(row)" />
                  </template>
                </el-table-column>
                <el-table-column label="最近命中" width="150">
                  <template #default="{ row }">{{ formatDateTime(row.lastHitAt) }}</template>
                </el-table-column>
                <el-table-column v-if="canEdit" label="操作" width="130" fixed="right">
                  <template #default="{ row }">
                    <el-button link type="primary" @click="openSubjectDialog(row)">编辑</el-button>
                    <el-button link type="danger" @click="removeSubject(row)">删除</el-button>
                  </template>
                </el-table-column>
                <template #empty><div class="yq-empty">暂无主体词</div></template>
              </el-table>
            </div>
            <div class="pager">
              <el-pagination
                v-model:current-page="subjectPage.page"
                v-model:page-size="subjectPage.pageSize"
                :total="subjectPage.total"
                :page-sizes="[10, 20, 50]"
                layout="total, sizes, prev, pager, next"
                background
                @size-change="reloadSubjects"
                @current-change="loadSubjects"
              />
            </div>
          </el-tab-pane>

          <!-- 负面触发词 -->
          <el-tab-pane label="负面触发词" name="words">
            <div class="yq-toolbar mb10">
              <el-input v-model="wordQuery.keyword" placeholder="负面词" clearable style="width: 200px" @keyup.enter="reloadWords" />
              <el-button type="primary" :icon="Search" @click="reloadWords">查询</el-button>
              <el-button v-if="canEdit" type="primary" plain :icon="Plus" @click="openWordDialog()">新增负面词</el-button>
            </div>
            <div class="table-scroll">
              <el-table v-loading="loading.words" :data="wordRows" size="small" border style="width: 100%">
                <el-table-column prop="word" label="负面词" min-width="140" show-overflow-tooltip />
                <el-table-column prop="weight" label="权重(0~9.99)" width="130" />
                <el-table-column prop="category" label="分类" width="120" />
                <el-table-column prop="hitCount" label="命中次数" width="100" />
                <el-table-column label="来源" width="120">
                  <template #default="{ row }">
                    <el-tag size="small" :type="row.source === 'ai_recommend' ? 'warning' : 'info'" effect="plain">
                      {{ row.source === 'ai_recommend' ? 'AI 推荐' : '人工维护' }}
                    </el-tag>
                  </template>
                </el-table-column>
                <el-table-column label="启用" width="90">
                  <template #default="{ row }">
                    <el-switch v-model="row.isEnabled" :disabled="!canEdit" @change="toggleWord(row)" />
                  </template>
                </el-table-column>
                <el-table-column v-if="canEdit" label="操作" width="130" fixed="right">
                  <template #default="{ row }">
                    <el-button link type="primary" @click="openWordDialog(row)">编辑</el-button>
                    <el-button link type="danger" @click="removeWord(row)">删除</el-button>
                  </template>
                </el-table-column>
                <template #empty><div class="yq-empty">暂无负面触发词</div></template>
              </el-table>
            </div>
            <div class="pager">
              <el-pagination
                v-model:current-page="wordPage.page"
                v-model:page-size="wordPage.pageSize"
                :total="wordPage.total"
                :page-sizes="[10, 20, 50]"
                layout="total, sizes, prev, pager, next"
                background
                @size-change="reloadWords"
                @current-change="loadWords"
              />
            </div>
          </el-tab-pane>

          <!-- 组合规则 -->
          <el-tab-pane label="组合规则" name="rules">
            <div class="yq-toolbar mb10">
              <el-select v-model="ruleQuery.subjectId" placeholder="选择主体词" clearable filterable style="width: 200px">
                <el-option v-for="item in subjectOptions" :key="item.id" :label="item.word" :value="item.id" />
              </el-select>
              <el-button type="primary" :icon="Search" @click="reloadRules">查询</el-button>
              <el-button v-if="canEdit" type="primary" plain :icon="Plus" @click="openRuleDialog()">新增规则</el-button>
            </div>
            <div class="table-scroll">
              <el-table v-loading="loading.rules" :data="ruleRows" size="small" border style="width: 100%">
                <el-table-column prop="subjectWord" label="主体词" min-width="130" />
                <el-table-column prop="negativeWord" label="负面词" min-width="130" />
                <el-table-column prop="matchWindow" label="匹配窗口(字)" width="130" />
                <el-table-column label="否定抑制" width="110">
                  <template #default="{ row }">
                    <el-tag size="small" :type="row.enableNegation ? 'success' : 'info'" effect="plain">
                      {{ row.enableNegation ? '已启用' : '已关闭' }}
                    </el-tag>
                  </template>
                </el-table-column>
                <el-table-column prop="minWeight" label="最小权重" width="100" />
                <el-table-column prop="hitCount" label="命中次数" width="100" />
                <el-table-column v-if="canEdit" label="操作" width="130" fixed="right">
                  <template #default="{ row }">
                    <el-button link type="primary" @click="openRuleDialog(row)">编辑</el-button>
                    <el-button link type="danger" @click="removeRule(row)">删除</el-button>
                  </template>
                </el-table-column>
                <template #empty><div class="yq-empty">暂无组合规则</div></template>
              </el-table>
            </div>
            <div class="pager">
              <el-pagination
                v-model:current-page="rulePage.page"
                v-model:page-size="rulePage.pageSize"
                :total="rulePage.total"
                :page-sizes="[10, 20, 50]"
                layout="total, sizes, prev, pager, next"
                background
                @size-change="reloadRules"
                @current-change="loadRules"
              />
            </div>
          </el-tab-pane>

          <!-- 白名单与 AI 推荐 -->
          <el-tab-pane label="白名单与 AI 推荐" name="whitelist">
            <div class="yq-grid yq-grid-2">
              <div class="sub-panel">
                <div class="sub-title">
                  <span>白名单短语（命中即豁免入库）</span>
                  <el-button v-if="canEdit" size="small" type="primary" plain :icon="Plus" @click="whitelistDialog.visible = true">
                    新增
                  </el-button>
                </div>
                <el-table v-loading="loading.whitelist" :data="whitelistRows" size="small" border style="width: 100%">
                  <el-table-column prop="phrase" label="短语" min-width="150" show-overflow-tooltip />
                  <el-table-column prop="reason" label="理由" min-width="150" show-overflow-tooltip />
                  <el-table-column v-if="canEdit" label="操作" width="80">
                    <template #default="{ row }">
                      <el-button link type="danger" @click="removeWhitelist(row)">删除</el-button>
                    </template>
                  </el-table-column>
                  <template #empty><div class="yq-empty">暂无白名单</div></template>
                </el-table>
              </div>

              <div class="sub-panel">
                <div class="sub-title">
                  <span>AI 推荐关联负面词</span>
                  <div class="yq-toolbar">
                    <el-select v-model="aiSubjectId" placeholder="选择主体词" clearable filterable size="small" style="width: 170px">
                      <el-option v-for="item in subjectOptions" :key="item.id" :label="item.word" :value="item.id" />
                    </el-select>
                    <el-button v-if="canEdit" size="small" type="primary" :loading="loading.candidates" @click="loadCandidates">
                      开始推荐
                    </el-button>
                  </div>
                </div>
                <el-table
                  v-loading="loading.candidates"
                  :data="candidateRows"
                  size="small"
                  border
                  style="width: 100%"
                  @selection-change="(rows: any[]) => (selectedCandidates = rows)"
                >
                  <el-table-column type="selection" width="42" />
                  <el-table-column prop="word" label="推荐词" min-width="120" />
                  <el-table-column prop="weight" label="权重" width="90" />
                  <el-table-column prop="category" label="分类" width="100" />
                  <el-table-column prop="count" label="出现次数" width="100" />
                  <template #empty><div class="yq-empty">选择主体词后点击「开始推荐」</div></template>
                </el-table>
                <div v-if="recommendSource" class="yq-muted mt10">推荐来源：{{ recommendSource }} · {{ recommendNote }}</div>
                <div class="yq-toolbar mt10">
                  <span class="yq-muted">已选 {{ selectedCandidates.length }} 个</span>
                  <el-button
                    v-if="canEdit"
                    size="small"
                    type="primary"
                    :disabled="!selectedCandidates.length"
                    :loading="loading.applying"
                    @click="applyCandidates"
                  >
                    采纳选中词
                  </el-button>
                </div>
              </div>
            </div>
          </el-tab-pane>
        </el-tabs>
      </div>
    </div>

    <el-dialog v-model="subjectDialog.visible" :title="subjectDialog.editing ? '编辑主体词' : '新增主体词'" width="480px">
      <el-form label-width="90px">
        <el-form-item label="主体词" required><el-input v-model="subjectDialog.form.word" placeholder="如：深大食堂" /></el-form-item>
        <el-form-item label="别名"><el-input v-model="subjectDialog.form.alias" placeholder="多个别名用英文逗号分隔" /></el-form-item>
        <el-form-item label="分类"><el-input v-model="subjectDialog.form.category" /></el-form-item>
        <el-form-item label="责任部门">
          <el-select v-model="subjectDialog.form.ownerDept" clearable style="width: 100%">
            <el-option v-for="dept in DEPT_OPTIONS" :key="dept" :label="dept" :value="dept" />
          </el-select>
        </el-form-item>
        <el-form-item label="灵敏度">
          <el-radio-group v-model="subjectDialog.form.senseLevel">
            <el-radio v-for="item in SENSE_LEVELS" :key="item.value" :value="item.value">{{ item.label }}</el-radio>
          </el-radio-group>
          <div class="yq-muted">留空表示继承全局灵敏度</div>
        </el-form-item>
        <el-form-item label="启用"><el-switch v-model="subjectDialog.form.isEnabled" /></el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="subjectDialog.visible = false">取消</el-button>
        <el-button type="primary" :loading="loading.saving" @click="submitSubject">保存</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="wordDialog.visible" :title="wordDialog.editing ? '编辑负面触发词' : '新增负面触发词'" width="460px">
      <el-form label-width="90px">
        <el-form-item label="负面词" required><el-input v-model="wordDialog.form.word" placeholder="如：难吃" /></el-form-item>
        <el-form-item label="权重" required>
          <el-input-number v-model="wordDialog.form.weight" :min="0" :max="9.99" :step="0.1" :precision="2" />
          <span class="yq-muted">越高越容易被判定为负面</span>
        </el-form-item>
        <el-form-item label="分类"><el-input v-model="wordDialog.form.category" /></el-form-item>
        <el-form-item label="启用"><el-switch v-model="wordDialog.form.isEnabled" /></el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="wordDialog.visible = false">取消</el-button>
        <el-button type="primary" :loading="loading.saving" @click="submitWord">保存</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="ruleDialog.visible" :title="ruleDialog.editing ? '编辑组合规则' : '新增组合规则'" width="500px">
      <el-form label-width="110px">
        <el-form-item label="主体词" required>
          <el-select v-model="ruleDialog.form.subjectId" filterable style="width: 100%">
            <el-option v-for="item in subjectOptions" :key="item.id" :label="item.word" :value="item.id" />
          </el-select>
        </el-form-item>
        <el-form-item label="负面词" required>
          <el-select v-model="ruleDialog.form.negativeWordId" filterable style="width: 100%">
            <el-option v-for="item in wordOptions" :key="item.id" :label="item.word" :value="item.id" />
          </el-select>
        </el-form-item>
        <el-form-item label="匹配窗口">
          <el-input-number v-model="ruleDialog.form.matchWindow" :min="0" :max="500" />
          <span class="yq-muted">同句或该字数窗口内命中即触发</span>
        </el-form-item>
        <el-form-item label="否定抑制">
          <el-switch v-model="ruleDialog.form.enableNegation" />
          <span class="yq-muted">开启后「不难吃」等否定表达不计为负面</span>
        </el-form-item>
        <el-form-item label="最小权重">
          <el-input-number v-model="ruleDialog.form.minWeight" :min="0" :max="9.99" :step="0.1" :precision="2" />
        </el-form-item>
        <el-form-item label="启用"><el-switch v-model="ruleDialog.form.isEnabled" /></el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="ruleDialog.visible = false">取消</el-button>
        <el-button type="primary" :loading="loading.saving" @click="submitRule">保存</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="whitelistDialog.visible" title="新增白名单短语" width="440px">
      <el-form label-width="80px">
        <el-form-item label="短语" required><el-input v-model="whitelistDialog.form.phrase" /></el-form-item>
        <el-form-item label="理由"><el-input v-model="whitelistDialog.form.reason" type="textarea" :rows="3" /></el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="whitelistDialog.visible = false">取消</el-button>
        <el-button type="primary" :loading="loading.saving" @click="submitWhitelist">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Plus, Refresh, Search } from '@element-plus/icons-vue'

import { keywordApi } from '@/api'
import { useUserStore } from '@/stores/user'
import { DEPT_OPTIONS, SENSE_LEVELS } from '@/utils/constants'
import { formatDateTime } from '@/utils/format'

const userStore = useUserStore()
const canEdit = computed(() => userStore.can('system:keyword'))

const activeTab = ref('subjects')
const loading = reactive({ subjects: false, words: false, rules: false, whitelist: false, candidates: false, applying: false, saving: false })

const matcher = ref<Record<string, any>>({})
const subjectOptions = ref<Record<string, any>[]>([])
const wordOptions = ref<Record<string, any>[]>([])

function senseLabel(level?: number | null) {
  if (!level) return '继承全局'
  return SENSE_LEVELS.find((item) => item.value === level)?.label.split('（')[0] ?? `等级 ${level}`
}

// ---------------------------------------------------------------- 主体词
const subjectQuery = reactive<{ keyword: string; isEnabled: number | '' }>({ keyword: '', isEnabled: '' })
const subjectPage = reactive({ page: 1, pageSize: 10, total: 0 })
const subjectRows = ref<Record<string, any>[]>([])
const subjectDialog = reactive({ visible: false, editing: false, id: 0, form: {} as Record<string, any> })

function emptySubjectForm() {
  return { word: '', alias: '', category: '', ownerDept: '', senseLevel: null, isEnabled: true }
}

async function loadSubjects() {
  loading.subjects = true
  try {
    const data = await keywordApi.listSubjects({
      keyword: subjectQuery.keyword || undefined,
      isEnabled: subjectQuery.isEnabled === '' ? undefined : subjectQuery.isEnabled,
      page: subjectPage.page,
      pageSize: subjectPage.pageSize,
    })
    subjectRows.value = (data.items ?? []) as Record<string, any>[]
    subjectPage.total = Number(data.total ?? 0)
  } finally {
    loading.subjects = false
  }
}

function reloadSubjects() {
  subjectPage.page = 1
  loadSubjects()
}

function openSubjectDialog(row?: Record<string, any>) {
  subjectDialog.editing = Boolean(row)
  subjectDialog.id = row?.id ?? 0
  subjectDialog.form = row ? { ...row, isEnabled: Boolean(row.isEnabled) } : emptySubjectForm()
  subjectDialog.visible = true
}

async function submitSubject() {
  if (!subjectDialog.form.word) {
    ElMessage.warning('请填写主体词')
    return
  }
  loading.saving = true
  try {
    if (subjectDialog.editing) {
      await keywordApi.updateSubject(subjectDialog.id, { ...subjectDialog.form })
      ElMessage.success('主体词已更新')
    } else {
      await keywordApi.createSubject({ ...subjectDialog.form })
      ElMessage.success('主体词已新增')
    }
    subjectDialog.visible = false
    await Promise.all([loadSubjects(), loadSubjectOptions()])
  } finally {
    loading.saving = false
  }
}

async function toggleSubject(row: Record<string, any>) {
  try {
    await keywordApi.updateSubject(row.id, { isEnabled: row.isEnabled, version: row.version })
    ElMessage.success(row.isEnabled ? '已启用' : '已停用')
  } catch {
    row.isEnabled = !row.isEnabled
  }
}

async function removeSubject(row: Record<string, any>) {
  await ElMessageBox.confirm(`确认删除主体词「${row.word}」？`, '删除确认', { type: 'warning' })
  await keywordApi.deleteSubject(row.id)
  ElMessage.success('已删除')
  await Promise.all([loadSubjects(), loadSubjectOptions()])
}

async function loadSubjectOptions() {
  const data = await keywordApi.listSubjects({ pageSize: 200 })
  subjectOptions.value = (data.items ?? []) as Record<string, any>[]
}

// ---------------------------------------------------------------- 负面词
const wordQuery = reactive({ keyword: '' })
const wordPage = reactive({ page: 1, pageSize: 10, total: 0 })
const wordRows = ref<Record<string, any>[]>([])
const wordDialog = reactive({ visible: false, editing: false, id: 0, form: {} as Record<string, any> })

function emptyWordForm() {
  return { word: '', weight: 1, category: '', isEnabled: true }
}

async function loadWords() {
  loading.words = true
  try {
    const data = await keywordApi.listWords({ keyword: wordQuery.keyword || undefined, page: wordPage.page, pageSize: wordPage.pageSize })
    wordRows.value = (data.items ?? []) as Record<string, any>[]
    wordPage.total = Number(data.total ?? 0)
  } finally {
    loading.words = false
  }
}

function reloadWords() {
  wordPage.page = 1
  loadWords()
}

async function loadWordOptions() {
  const data = await keywordApi.listWords({ pageSize: 200 })
  wordOptions.value = (data.items ?? []) as Record<string, any>[]
}

function openWordDialog(row?: Record<string, any>) {
  wordDialog.editing = Boolean(row)
  wordDialog.id = row?.id ?? 0
  wordDialog.form = row ? { ...row, isEnabled: Boolean(row.isEnabled) } : emptyWordForm()
  wordDialog.visible = true
}

async function submitWord() {
  if (!wordDialog.form.word) {
    ElMessage.warning('请填写负面词')
    return
  }
  loading.saving = true
  try {
    if (wordDialog.editing) {
      await keywordApi.updateWord(wordDialog.id, { ...wordDialog.form })
      ElMessage.success('负面词已更新')
    } else {
      await keywordApi.createWord({ ...wordDialog.form })
      ElMessage.success('负面词已新增')
    }
    wordDialog.visible = false
    await Promise.all([loadWords(), loadWordOptions()])
  } finally {
    loading.saving = false
  }
}

async function toggleWord(row: Record<string, any>) {
  try {
    await keywordApi.updateWord(row.id, { isEnabled: row.isEnabled, version: row.version })
    ElMessage.success(row.isEnabled ? '已启用' : '已停用')
  } catch {
    row.isEnabled = !row.isEnabled
  }
}

async function removeWord(row: Record<string, any>) {
  await ElMessageBox.confirm(`确认删除负面词「${row.word}」？`, '删除确认', { type: 'warning' })
  await keywordApi.deleteWord(row.id)
  ElMessage.success('已删除')
  await Promise.all([loadWords(), loadWordOptions()])
}

// ---------------------------------------------------------------- 组合规则
const ruleQuery = reactive<{ subjectId: number | null }>({ subjectId: null })
const rulePage = reactive({ page: 1, pageSize: 10, total: 0 })
const ruleRows = ref<Record<string, any>[]>([])
const ruleDialog = reactive({ visible: false, editing: false, id: 0, form: {} as Record<string, any> })

function emptyRuleForm() {
  return { subjectId: null, negativeWordId: null, matchWindow: 30, enableNegation: true, minWeight: 0, isEnabled: true }
}

async function loadRules() {
  loading.rules = true
  try {
    const data = await keywordApi.listRules({
      subjectId: ruleQuery.subjectId ?? undefined,
      page: rulePage.page,
      pageSize: rulePage.pageSize,
    })
    ruleRows.value = (data.items ?? []) as Record<string, any>[]
    rulePage.total = Number(data.total ?? 0)
  } finally {
    loading.rules = false
  }
}

function reloadRules() {
  rulePage.page = 1
  loadRules()
}

function openRuleDialog(row?: Record<string, any>) {
  ruleDialog.editing = Boolean(row)
  ruleDialog.id = row?.id ?? 0
  ruleDialog.form = row
    ? {
        subjectId: row.subjectId,
        negativeWordId: row.negativeWordId,
        matchWindow: row.matchWindow,
        enableNegation: Boolean(row.enableNegation),
        minWeight: Number(row.minWeight ?? 0),
        isEnabled: row.isEnabled !== false,
        version: row.version,
      }
    : emptyRuleForm()
  ruleDialog.visible = true
}

async function submitRule() {
  if (!ruleDialog.form.subjectId || !ruleDialog.form.negativeWordId) {
    ElMessage.warning('请选择主体词与负面词')
    return
  }
  loading.saving = true
  try {
    if (ruleDialog.editing) {
      await keywordApi.updateRule(ruleDialog.id, { ...ruleDialog.form })
      ElMessage.success('规则已更新')
    } else {
      await keywordApi.createRule({ ...ruleDialog.form })
      ElMessage.success('规则已新增')
    }
    ruleDialog.visible = false
    await Promise.all([loadRules(), loadMatcher()])
  } finally {
    loading.saving = false
  }
}

async function removeRule(row: Record<string, any>) {
  await ElMessageBox.confirm(`确认删除规则「${row.subjectWord || ''} + ${row.negativeWord || ''}」？`, '删除确认', { type: 'warning' })
  await keywordApi.deleteRule(row.id)
  ElMessage.success('已删除')
  await Promise.all([loadRules(), loadMatcher()])
}

// ---------------------------------------------------------------- 白名单与推荐
const whitelistRows = ref<Record<string, any>[]>([])
const whitelistDialog = reactive({ visible: false, form: { phrase: '', reason: '' } })
const aiSubjectId = ref<number | null>(null)
const candidateRows = ref<Record<string, any>[]>([])
const selectedCandidates = ref<Record<string, any>[]>([])
const recommendSource = ref('')
const recommendNote = ref('')

async function loadWhitelist() {
  loading.whitelist = true
  try {
    whitelistRows.value = (await keywordApi.listWhitelist()) as Record<string, any>[]
  } finally {
    loading.whitelist = false
  }
}

async function submitWhitelist() {
  if (!whitelistDialog.form.phrase) {
    ElMessage.warning('请填写短语')
    return
  }
  loading.saving = true
  try {
    await keywordApi.createWhitelist({ ...whitelistDialog.form })
    ElMessage.success('白名单已新增')
    whitelistDialog.visible = false
    whitelistDialog.form = { phrase: '', reason: '' }
    await loadWhitelist()
  } finally {
    loading.saving = false
  }
}

async function removeWhitelist(row: Record<string, any>) {
  await ElMessageBox.confirm(`确认删除白名单「${row.phrase}」？`, '删除确认', { type: 'warning' })
  await keywordApi.deleteWhitelist(row.id)
  ElMessage.success('已删除')
  await loadWhitelist()
}

async function loadCandidates() {
  if (!aiSubjectId.value) {
    ElMessage.warning('请先选择主体词')
    return
  }
  loading.candidates = true
  try {
    const data = await keywordApi.recommend({ subjectId: aiSubjectId.value, topN: 10 })
    candidateRows.value = (data.candidates ?? []) as Record<string, any>[]
    recommendSource.value = String(data.source ?? '')
    recommendNote.value = String(data.note ?? '')
    selectedCandidates.value = []
    if (!candidateRows.value.length) ElMessage.info('暂未推荐出可用负面词')
  } finally {
    loading.candidates = false
  }
}

async function applyCandidates() {
  if (!selectedCandidates.value.length) return
  loading.applying = true
  try {
    const result = await keywordApi.applyRecommend(selectedCandidates.value)
    ElMessage.success(`已采纳 ${result.count ?? selectedCandidates.value.length} 个负面词`)
    selectedCandidates.value = []
    await Promise.all([loadWords(), loadWordOptions()])
  } finally {
    loading.applying = false
  }
}

async function loadMatcher() {
  matcher.value = await keywordApi.matcherStatus()
}

function onTabChange(name: string | number) {
  reloadActive(String(name))
}

function reloadActive(name?: string) {
  const tab = name ?? activeTab.value
  if (tab === 'subjects') reloadSubjects()
  else if (tab === 'words') reloadWords()
  else if (tab === 'rules') reloadRules()
  else if (tab === 'whitelist') loadWhitelist()
  loadMatcher().catch(() => undefined)
}

onMounted(async () => {
  await Promise.all([loadSubjectOptions(), loadWordOptions(), loadWhitelist(), loadSubjects(), loadMatcher()])
})
</script>

<style scoped>
.mb10 {
  margin-bottom: 10px;
}

.mt10 {
  margin-top: 10px;
}

.table-scroll {
  overflow-x: auto;
}

.pager {
  display: flex;
  justify-content: flex-end;
  padding-top: 12px;
}

.sub-panel {
  padding: 10px;
  border: 1px solid var(--yq-border);
  border-radius: 6px;
}

.sub-title {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 10px;
  font-weight: 600;
}
</style>
