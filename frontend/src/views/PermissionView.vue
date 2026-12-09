<template>
  <div class="manage-page">
    <header class="page-header">
      <div>
        <div class="page-title">
          <el-icon><Lock /></el-icon>
          <span>功能菜单权限管理</span>
        </div>
        <div class="page-sub">为每个用户勾选可访问的功能菜单与专业 Agent</div>
      </div>
    </header>

    <el-row :gutter="16">
      <el-col :span="9">
        <el-card shadow="never" class="panel-card">
          <template #header>用户列表</template>
          <el-table
            :data="users"
            v-loading="loading"
            highlight-current-row
            @current-change="onSelectUser"
            height="520"
          >
            <el-table-column prop="username" label="用户名" min-width="100" />
            <el-table-column label="角色" width="80">
              <template #default="{ row }">
                <el-tag :type="row.is_admin ? 'danger' : 'info'" size="small">
                  {{ row.is_admin ? '管理员' : '普通' }}
                </el-tag>
              </template>
            </el-table-column>
          </el-table>
        </el-card>
      </el-col>

      <el-col :span="15">
        <el-card shadow="never" class="panel-card">
          <template #header>
            <div class="perm-head">
              <span>权限配置</span>
              <span v-if="current" class="perm-user">
                {{ current.display_name }}（{{ current.username }}）
                <el-tag v-if="current.is_admin" type="danger" size="small">管理员拥有全部权限</el-tag>
              </span>
            </div>
          </template>

          <el-empty v-if="!current" description="请先在左侧选择一个用户" />
          <template v-else>
            <div class="group-title">功能菜单</div>
            <el-checkbox-group
              v-model="checkedCodes"
              :disabled="current.is_admin"
              class="check-group"
            >
              <el-checkbox
                v-for="m in functionMenus"
                :key="m.code"
                :value="m.code"
                :disabled="current.is_admin"
              >
                {{ m.name }}
              </el-checkbox>
            </el-checkbox-group>

            <div class="group-title">专业 Agent</div>
            <el-checkbox-group
              v-model="checkedCodes"
              :disabled="current.is_admin"
              class="check-group"
            >
              <el-checkbox
                v-for="m in agentMenus"
                :key="m.code"
                :value="m.code"
                :disabled="current.is_admin"
              >
                {{ m.name }}
              </el-checkbox>
            </el-checkbox-group>

            <div class="perm-footer">
              <el-button type="primary" :loading="saving" :disabled="current.is_admin" @click="onSave">
                保存权限
              </el-button>
            </div>
          </template>
        </el-card>
      </el-col>
    </el-row>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { fetchMenus, fetchUsers, setUserMenus, type MenuItem, type UserInfo } from '@/api/auth'

const users = ref<UserInfo[]>([])
const menuCatalog = ref<MenuItem[]>([])
const current = ref<UserInfo | null>(null)
const checkedCodes = ref<string[]>([])
const loading = ref(false)
const saving = ref(false)

const functionMenus = computed(() => menuCatalog.value.filter((m) => m.kind === 'function'))
const agentMenus = computed(() => menuCatalog.value.filter((m) => m.kind === 'agent'))

async function load() {
  loading.value = true
  try {
    const [u, m] = await Promise.all([fetchUsers(), fetchMenus()])
    users.value = u
    menuCatalog.value = m
  } finally {
    loading.value = false
  }
}

function onSelectUser(row: UserInfo | null) {
  current.value = row
  checkedCodes.value = row ? [...row.menus] : []
}

async function onSave() {
  if (!current.value) return
  saving.value = true
  try {
    await setUserMenus(current.value.id, checkedCodes.value)
    ElMessage.success('权限已保存')
    await load()
    // 重新选中该用户
    const target = users.value.find((u) => u.id === current.value!.id)
    if (target) onSelectUser(target)
  } catch {
    // 拦截器提示
  } finally {
    saving.value = false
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
.panel-card {
  border-radius: 12px;
}
.perm-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
}
.perm-user {
  font-size: 13px;
  color: #5b6b7d;
  display: flex;
  align-items: center;
  gap: 6px;
}
.group-title {
  font-size: 13px;
  font-weight: 600;
  color: #1f344d;
  margin: 16px 0 10px;
}
.group-title:first-of-type {
  margin-top: 0;
}
.check-group {
  display: flex;
  flex-wrap: wrap;
  gap: 8px 20px;
}
.perm-footer {
  margin-top: 24px;
  padding-top: 16px;
  border-top: 1px solid #eef1f5;
}
</style>
