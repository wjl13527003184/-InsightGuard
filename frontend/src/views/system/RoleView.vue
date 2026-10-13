<template>
  <div class="yq-page">
    <div class="yq-page-header">
      <div>
        <h2 class="yq-page-title">角色管理</h2>
        <p class="yq-page-desc">角色与权限矩阵 · 内置角色不可删除，超级管理员默认拥有全部权限（FR-040）</p>
      </div>
      <div class="yq-toolbar">
        <el-button :icon="Refresh" :loading="loading.roles" @click="loadRoles">刷新</el-button>
        <el-button v-if="canEdit" type="primary" :icon="Plus" @click="openRoleDialog()">新增角色</el-button>
      </div>
    </div>

    <div class="yq-panel table-scroll">
      <el-table v-loading="loading.roles" :data="roleRows" size="small" border style="width: 100%">
        <el-table-column prop="code" label="角色编码" min-width="130" />
        <el-table-column prop="name" label="角色名称" min-width="130" />
        <el-table-column prop="description" label="描述" min-width="200" show-overflow-tooltip />
        <el-table-column label="类型" width="100">
          <template #default="{ row }">
            <el-tag size="small" :type="row.isBuiltin ? 'info' : 'success'" effect="plain">
              {{ row.isBuiltin ? '内置' : '自定义' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="userCount" label="用户数" width="90" />
        <el-table-column prop="permissionCount" label="权限数" width="90" />
        <el-table-column v-if="canEdit" label="操作" width="170" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" @click="openRoleDialog(row)">编辑权限</el-button>
            <el-button link type="danger" :disabled="row.isBuiltin" @click="removeRole(row)">删除</el-button>
          </template>
        </el-table-column>
        <template #empty><div class="yq-empty">暂无角色</div></template>
      </el-table>
    </div>

    <el-dialog v-model="roleDialog.visible" :title="roleDialog.editing ? '编辑角色与权限' : '新增角色'" width="580px">
      <el-form label-width="90px">
        <el-form-item label="角色编码" required>
          <el-input v-model="roleDialog.form.code" :disabled="roleDialog.editing" placeholder="如 analyst" />
          <span class="yq-muted">编码用于后端鉴权常量，创建后不可修改</span>
        </el-form-item>
        <el-form-item label="角色名称" required><el-input v-model="roleDialog.form.name" /></el-form-item>
        <el-form-item label="描述"><el-input v-model="roleDialog.form.description" type="textarea" :rows="2" /></el-form-item>
        <el-form-item label="权限">
          <div class="tree-box" v-loading="loading.permissions">
            <el-tree
              ref="treeRef"
              :data="permissionTree"
              show-checkbox
              node-key="code"
              :props="{ label: 'name', children: 'children' }"
              default-expand-all
            />
          </div>
          <div class="yq-muted">勾选父节点会同时勾选其子权限</div>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="roleDialog.visible = false">取消</el-button>
        <el-button type="primary" :loading="loading.saving" @click="submitRole">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Plus, Refresh } from '@element-plus/icons-vue'

import { systemApi } from '@/api'
import { useUserStore } from '@/stores/user'

const userStore = useUserStore()
const canEdit = computed(() => userStore.can('system:role'))

const loading = reactive({ roles: false, permissions: false, saving: false })
const roleRows = ref<Record<string, any>[]>([])
const permissionTree = ref<Record<string, any>[]>([])
const treeRef = ref<any>(null)
const roleDialog = reactive({ visible: false, editing: false, id: 0, form: {} as Record<string, any> })

async function loadRoles() {
  loading.roles = true
  try {
    roleRows.value = (await systemApi.roles()) as unknown as Record<string, any>[]
  } finally {
    loading.roles = false
  }
}

async function loadPermissions() {
  loading.permissions = true
  try {
    permissionTree.value = (await systemApi.permissions()) as unknown as Record<string, any>[]
  } catch {
    permissionTree.value = []
  } finally {
    loading.permissions = false
  }
}

async function openRoleDialog(row?: Record<string, any>) {
  roleDialog.editing = Boolean(row)
  roleDialog.id = row?.id ?? 0
  roleDialog.form = row
    ? { code: row.code, name: row.name, description: row.description, version: row.version }
    : { code: '', name: '', description: '' }
  roleDialog.visible = true
  if (!permissionTree.value.length) await loadPermissions()
  await nextTick()
  treeRef.value?.setCheckedKeys((row?.permissions as string[]) ?? [])
}

async function submitRole() {
  if (!roleDialog.form.code || !roleDialog.form.name) {
    ElMessage.warning('请填写角色编码与名称')
    return
  }
  const permissions = [
    ...((treeRef.value?.getCheckedKeys() as string[]) ?? []),
    ...((treeRef.value?.getHalfCheckedKeys() as string[]) ?? []),
  ]
  loading.saving = true
  try {
    if (roleDialog.editing) {
      await systemApi.updateRole(roleDialog.id, { ...roleDialog.form, permissions })
      ElMessage.success('角色已更新')
    } else {
      await systemApi.createRole({ ...roleDialog.form, permissions })
      ElMessage.success('角色已创建')
    }
    roleDialog.visible = false
    await loadRoles()
  } finally {
    loading.saving = false
  }
}

async function removeRole(row: Record<string, any>) {
  await ElMessageBox.confirm(`确认删除角色「${row.name}」？`, '删除确认', { type: 'warning' })
  await systemApi.deleteRole(row.id)
  ElMessage.success('已删除')
  await loadRoles()
}

onMounted(async () => {
  await Promise.all([loadRoles(), loadPermissions()])
})
</script>

<style scoped>
.table-scroll {
  overflow-x: auto;
}

.tree-box {
  width: 100%;
  max-height: 320px;
  overflow: auto;
  padding: 6px;
  border: 1px solid var(--yq-border);
  border-radius: 6px;
}
</style>
