<template>
  <div class="manage-page">
    <header class="page-header">
      <div>
        <div class="page-title">
          <el-icon><User /></el-icon>
          <span>人员管理</span>
        </div>
        <div class="page-sub">系统用户的增删改查、启用/禁用</div>
      </div>
      <el-button type="primary" @click="openCreate">
        <el-icon style="margin-right: 4px"><Plus /></el-icon>新增用户
      </el-button>
    </header>

    <el-card shadow="never" class="table-card">
      <el-table :data="users" v-loading="loading" stripe>
        <el-table-column prop="id" label="ID" width="70" />
        <el-table-column prop="username" label="用户名" min-width="120" />
        <el-table-column prop="display_name" label="姓名" min-width="110" />
        <el-table-column label="角色" width="110">
          <template #default="{ row }">
            <el-tag :type="row.is_admin ? 'danger' : 'info'" size="small">
              {{ row.is_admin ? '管理员' : '普通用户' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="状态" width="100">
          <template #default="{ row }">
            <el-switch
              :model-value="row.enabled"
              :disabled="row.id === auth.user?.id"
              @change="(v: boolean) => onToggleEnabled(row, v)"
            />
          </template>
        </el-table-column>
        <el-table-column prop="created_at" label="创建时间" width="170">
          <template #default="{ row }">{{ (row.created_at || '').slice(0, 19).replace('T', ' ') }}</template>
        </el-table-column>
        <el-table-column label="操作" width="160" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" @click="openEdit(row)">编辑</el-button>
            <el-button
              link
              type="danger"
              :disabled="row.id === auth.user?.id"
              @click="onDelete(row)"
            >删除</el-button>
          </template>
        </el-table-column>
      </el-table>
    </el-card>

    <el-dialog
      v-model="dialogVisible"
      :title="editingId ? '编辑用户' : '新增用户'"
      width="440px"
      destroy-on-close
    >
      <el-form :model="form" label-width="80px">
        <el-form-item label="用户名">
          <el-input v-model="form.username" :disabled="!!editingId" placeholder="登录账号" />
        </el-form-item>
        <el-form-item label="姓名">
          <el-input v-model="form.display_name" placeholder="显示姓名" />
        </el-form-item>
        <el-form-item :label="editingId ? '重置密码' : '密码'">
          <el-input
            v-model="form.password"
            type="password"
            show-password
            :placeholder="editingId ? '留空则不修改' : '初始密码'"
          />
        </el-form-item>
        <el-form-item label="管理员">
          <el-switch v-model="form.is_admin" />
          <span class="form-hint">管理员拥有全部菜单权限，并可进入人员/权限管理</span>
        </el-form-item>
        <el-form-item label="启用">
          <el-switch v-model="form.enabled" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="onSave">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  createUser,
  deleteUser,
  fetchUsers,
  updateUser,
  type UserInfo,
} from '@/api/auth'
import { useAuthStore } from '@/stores/auth'

const auth = useAuthStore()
const users = ref<UserInfo[]>([])
const loading = ref(false)
const saving = ref(false)
const dialogVisible = ref(false)
const editingId = ref<number | null>(null)
const form = reactive({
  username: '',
  display_name: '',
  password: '',
  is_admin: false,
  enabled: true,
})

async function load() {
  loading.value = true
  try {
    users.value = await fetchUsers()
  } finally {
    loading.value = false
  }
}

function openCreate() {
  editingId.value = null
  Object.assign(form, {
    username: '',
    display_name: '',
    password: '',
    is_admin: false,
    enabled: true,
  })
  dialogVisible.value = true
}

function openEdit(row: UserInfo) {
  editingId.value = row.id
  Object.assign(form, {
    username: row.username,
    display_name: row.display_name,
    password: '',
    is_admin: row.is_admin,
    enabled: row.enabled,
  })
  dialogVisible.value = true
}

async function onSave() {
  if (!form.username || (!editingId.value && !form.password)) {
    ElMessage.warning('请填写用户名和密码')
    return
  }
  saving.value = true
  try {
    if (editingId.value) {
      const payload: { display_name?: string; password?: string; is_admin?: boolean; enabled?: boolean } = {
        display_name: form.display_name,
        is_admin: form.is_admin,
        enabled: form.enabled,
      }
      if (form.password) payload.password = form.password
      await updateUser(editingId.value, payload)
      ElMessage.success('已更新')
    } else {
      await createUser({
        username: form.username,
        password: form.password,
        display_name: form.display_name,
        is_admin: form.is_admin,
        enabled: form.enabled,
      })
      ElMessage.success('已创建')
    }
    dialogVisible.value = false
    await load()
  } catch {
    // 错误信息由拦截器提示
  } finally {
    saving.value = false
  }
}

async function onToggleEnabled(row: UserInfo, enabled: boolean) {
  try {
    await updateUser(row.id, { enabled })
    ElMessage.success(enabled ? '已启用' : '已禁用')
    await load()
  } catch {
    // 拦截器提示
  }
}

async function onDelete(row: UserInfo) {
  try {
    await ElMessageBox.confirm(`确认删除用户「${row.username}」？`, '删除确认', { type: 'warning' })
  } catch {
    return
  }
  try {
    await deleteUser(row.id)
    ElMessage.success('已删除')
    await load()
  } catch {
    // 拦截器提示
  }
}

onMounted(load)
</script>

<style scoped>
.manage-page {
  height: 100vh;
  padding: 20px 28px;
  overflow-y: auto;
}
.page-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 20px;
}
.page-title {
  font-size: 18px;
  font-weight: 700;
  color: #1f344d;
  display: flex;
  align-items: center;
  gap: 8px;
}
.page-sub {
  font-size: 12px;
  color: #8a97a6;
  margin-top: 4px;
}
.table-card {
  border-radius: 12px;
}
.form-hint {
  margin-left: 10px;
  font-size: 12px;
  color: #8a97a6;
}
</style>
