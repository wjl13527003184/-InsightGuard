<template>
  <div class="yq-page">
    <div class="yq-page-header">
      <div>
        <h2 class="yq-page-title">用户管理</h2>
        <p class="yq-page-desc">账号、角色与启用状态维护 · 共 {{ pageState.total }} 个账号</p>
      </div>
      <div class="yq-toolbar">
        <el-button :icon="Refresh" @click="reload">刷新</el-button>
        <el-button v-if="canEdit" type="primary" :icon="Plus" @click="openDialog()">新增用户</el-button>
      </div>
    </div>

    <div class="yq-panel">
      <div class="yq-panel-body yq-toolbar">
        <el-input v-model="filters.keyword" placeholder="账号 / 昵称" clearable style="width: 190px" @keyup.enter="reload" />
        <el-select v-model="filters.status" placeholder="状态" clearable style="width: 120px">
          <el-option label="启用" :value="1" />
          <el-option label="停用" :value="0" />
        </el-select>
        <el-select v-model="filters.dept" placeholder="部门" clearable style="width: 140px">
          <el-option v-for="dept in DEPT_OPTIONS" :key="dept" :label="dept" :value="dept" />
        </el-select>
        <el-select v-model="filters.roleCode" placeholder="角色" clearable style="width: 160px">
          <el-option v-for="role in roleOptions" :key="role.id" :label="role.name" :value="role.code" />
        </el-select>
        <el-button type="primary" :icon="Search" @click="reload">查询</el-button>
        <el-button :icon="RefreshLeft" @click="resetFilters">重置</el-button>
      </div>
    </div>

    <div class="yq-panel table-scroll">
      <el-table v-loading="loading.rows" :data="rows" size="small" border style="width: 100%">
        <el-table-column prop="username" label="账号" min-width="130" />
        <el-table-column prop="nickname" label="昵称" min-width="120" />
        <el-table-column prop="dept" label="部门" width="110" />
        <el-table-column label="角色" min-width="180">
          <template #default="{ row }">
            <el-tag v-for="role in row.roles || []" :key="role.code" size="small" effect="plain" class="mr4">
              {{ role.name }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="email" label="邮箱" min-width="180" show-overflow-tooltip />
        <el-table-column prop="phone" label="手机号" width="130" />
        <el-table-column label="状态" width="90">
          <template #default="{ row }">
            <el-tag size="small" :type="row.status === 1 ? 'success' : 'info'">{{ row.status === 1 ? '启用' : '停用' }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="最近登录" width="150">
          <template #default="{ row }">{{ formatDateTime(row.lastLoginAt) }}</template>
        </el-table-column>
        <el-table-column v-if="canEdit" label="操作" width="240" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" @click="openDialog(row)">编辑</el-button>
            <el-button link type="warning" @click="toggleStatus(row)">{{ row.status === 1 ? '禁用' : '启用' }}</el-button>
            <el-button link type="info" @click="openReset(row)">重置密码</el-button>
            <el-button link type="danger" @click="removeUser(row)">删除</el-button>
          </template>
        </el-table-column>
        <template #empty><div class="yq-empty">暂无用户</div></template>
      </el-table>

      <div class="pager">
        <el-pagination
          v-model:current-page="pageState.page"
          v-model:page-size="pageState.pageSize"
          :total="pageState.total"
          :page-sizes="[10, 20, 50]"
          layout="total, sizes, prev, pager, next"
          background
          @size-change="reload"
          @current-change="loadRows"
        />
      </div>
    </div>

    <el-dialog v-model="dialog.visible" :title="dialog.editing ? '编辑用户' : '新增用户'" width="500px">
      <el-form label-width="90px">
        <el-form-item label="账号" required>
          <el-input v-model="dialog.form.username" :disabled="dialog.editing" placeholder="登录账号，创建后不可修改" />
        </el-form-item>
        <el-form-item label="昵称"><el-input v-model="dialog.form.nickname" /></el-form-item>
        <el-form-item v-if="!dialog.editing" label="初始密码" required>
          <el-input v-model="dialog.form.password" type="password" show-password placeholder="至少 6 位且不能为纯数字" />
        </el-form-item>
        <el-form-item label="邮箱"><el-input v-model="dialog.form.email" /></el-form-item>
        <el-form-item label="手机号"><el-input v-model="dialog.form.phone" /></el-form-item>
        <el-form-item label="部门">
          <el-select v-model="dialog.form.dept" clearable style="width: 100%">
            <el-option v-for="dept in DEPT_OPTIONS" :key="dept" :label="dept" :value="dept" />
          </el-select>
        </el-form-item>
        <el-form-item label="角色" required>
          <el-select v-model="dialog.form.roleIds" multiple style="width: 100%">
            <el-option v-for="role in roleOptions" :key="role.id" :label="`${role.name}（${role.code}）`" :value="role.id" />
          </el-select>
        </el-form-item>
        <el-form-item label="备注"><el-input v-model="dialog.form.remark" type="textarea" :rows="2" /></el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialog.visible = false">取消</el-button>
        <el-button type="primary" :loading="loading.saving" @click="submitDialog">保存</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="resetDialog.visible" title="重置密码" width="420px">
      <el-form label-width="90px">
        <el-form-item label="新密码" required>
          <el-input v-model="resetDialog.password" type="password" show-password placeholder="至少 6 位且不能为纯数字" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="resetDialog.visible = false">取消</el-button>
        <el-button type="primary" :loading="loading.saving" @click="submitReset">确认重置</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Plus, Refresh, RefreshLeft, Search } from '@element-plus/icons-vue'

import { systemApi } from '@/api'
import { useUserStore } from '@/stores/user'
import { DEPT_OPTIONS } from '@/utils/constants'
import { formatDateTime } from '@/utils/format'

const userStore = useUserStore()
const canEdit = computed(() => userStore.can('system:user'))

const loading = reactive({ rows: false, saving: false })
const filters = reactive<{ keyword: string; status: number | ''; dept: string; roleCode: string }>({
  keyword: '',
  status: '',
  dept: '',
  roleCode: '',
})
const pageState = reactive({ page: 1, pageSize: 10, total: 0 })
const rows = ref<Record<string, any>[]>([])
const roleOptions = ref<Record<string, any>[]>([])

const dialog = reactive({ visible: false, editing: false, id: 0, form: {} as Record<string, any> })
const resetDialog = reactive({ visible: false, id: 0, password: '' })

async function loadRows() {
  loading.rows = true
  try {
    const data = await systemApi.users({
      keyword: filters.keyword || undefined,
      status: filters.status === '' ? undefined : filters.status,
      dept: filters.dept || undefined,
      roleCode: filters.roleCode || undefined,
      page: pageState.page,
      pageSize: pageState.pageSize,
    })
    rows.value = (data.items ?? []) as Record<string, any>[]
    pageState.total = Number(data.total ?? 0)
  } finally {
    loading.rows = false
  }
}

function reload() {
  pageState.page = 1
  loadRows()
}

function resetFilters() {
  filters.keyword = ''
  filters.status = ''
  filters.dept = ''
  filters.roleCode = ''
  reload()
}

async function loadRoles() {
  roleOptions.value = (await systemApi.roles()) as unknown as Record<string, any>[]
}

function openDialog(row?: Record<string, any>) {
  dialog.editing = Boolean(row)
  dialog.id = row?.id ?? 0
  dialog.form = row
    ? {
        username: row.username,
        nickname: row.nickname,
        email: row.email,
        phone: row.phone,
        dept: row.dept,
        remark: row.remark,
        // 后端返回 roles 为对象数组，需转换为 roleIds 才能正确回填
        roleIds: (row.roles ?? []).map((item: Record<string, any>) => item.id),
        version: row.version,
      }
    : { username: '', nickname: '', password: '', email: '', phone: '', dept: '', remark: '', roleIds: [] }
  dialog.visible = true
}

async function submitDialog() {
  if (!dialog.form.username) {
    ElMessage.warning('请填写账号')
    return
  }
  if (!dialog.editing && !dialog.form.password) {
    ElMessage.warning('请填写初始密码')
    return
  }
  if (!dialog.form.roleIds?.length) {
    ElMessage.warning('请至少分配一个角色')
    return
  }
  loading.saving = true
  try {
    if (dialog.editing) {
      await systemApi.updateUser(dialog.id, { ...dialog.form })
      ElMessage.success('用户已更新')
    } else {
      await systemApi.createUser({ ...dialog.form })
      ElMessage.success('用户已创建')
    }
    dialog.visible = false
    await loadRows()
  } finally {
    loading.saving = false
  }
}

async function toggleStatus(row: Record<string, any>) {
  const next = row.status === 1 ? 0 : 1
  await systemApi.changeStatus(row.id, next)
  ElMessage.success(next === 1 ? '已启用' : '已禁用（在途令牌将立即失效）')
  await loadRows()
}

function openReset(row: Record<string, any>) {
  resetDialog.id = row.id
  resetDialog.password = ''
  resetDialog.visible = true
}

async function submitReset() {
  if (!resetDialog.password || resetDialog.password.length < 6) {
    ElMessage.warning('新密码至少 6 位')
    return
  }
  loading.saving = true
  try {
    await systemApi.resetPassword(resetDialog.id, resetDialog.password)
    ElMessage.success('密码已重置')
    resetDialog.visible = false
  } finally {
    loading.saving = false
  }
}

async function removeUser(row: Record<string, any>) {
  await ElMessageBox.confirm(`确认删除用户「${row.username}」？删除后该账号将无法登录。`, '删除确认', { type: 'warning' })
  await systemApi.deleteUser(row.id)
  ElMessage.success('已删除')
  await loadRows()
}

onMounted(async () => {
  await Promise.all([loadRoles(), loadRows()])
})
</script>

<style scoped>
.mr4 {
  margin-right: 4px;
}

.table-scroll {
  overflow-x: auto;
}

.pager {
  display: flex;
  justify-content: flex-end;
  padding: 12px 14px;
}
</style>
