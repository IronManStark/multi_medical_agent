<template>
  <div class="sidebar-inner">
    <div class="brand">
      <el-icon :size="26"><FirstAidKit /></el-icon>
      <div class="brand-text">
        <div class="brand-title">医疗健康智能体平台</div>
        <div class="brand-sub">Multi-Agent · Harness</div>
      </div>
    </div>

    <div class="section-label">专业 Agent</div>
    <div class="agent-list">
      <div
        v-for="agent in filteredAgents"
        :key="agent.agent_id"
        class="agent-card"
        :class="{ active: agent.agent_id === chatStore.activeAgentId, disabled: !agent.enabled }"
        @click="onAgentClick(agent.agent_id)"
      >
        <el-icon class="agent-icon" :size="20">
          <component :is="iconOf(agent.agent_id)" />
        </el-icon>
        <div class="agent-meta">
          <div class="agent-name">
            {{ agent.name }}
            <el-tag v-if="!agent.enabled" size="small" type="info" effect="plain" round>
              即将上线
            </el-tag>
          </div>
          <div class="agent-desc">{{ agent.description }}</div>
        </div>
      </div>
    </div>

    <div class="sidebar-footer">
      <div class="user-row">
        <el-icon><UserFilled /></el-icon>
        <span class="user-name">{{ auth.user?.display_name || auth.user?.username }}</span>
        <el-button link class="logout-btn" @click="handleLogout">退出</el-button>
      </div>

      <router-link
        v-for="m in visibleFooterMenus"
        :key="m.code"
        :to="m.to"
        class="footer-link"
      >
        <el-icon><component :is="m.icon" /></el-icon>
        <span>{{ m.label }}</span>
      </router-link>

      <template v-if="auth.isAdmin">
        <div class="footer-divider"></div>
        <router-link to="/users" class="footer-link">
          <el-icon><User /></el-icon>
          <span>人员管理</span>
        </router-link>
        <router-link to="/permissions" class="footer-link">
          <el-icon><Lock /></el-icon>
          <span>功能菜单权限</span>
        </router-link>
      </template>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { useRouter } from 'vue-router'
import { useAuthStore } from '@/stores/auth'
import { useChatStore } from '@/stores/chat'

const router = useRouter()
const auth = useAuthStore()
const chatStore = useChatStore()

const ICON_MAP: Record<string, string> = {
  record_qc: 'DocumentChecked',
  smart_consultation: 'ChatDotRound',
  medication_advisor: 'Box',
  physical_report: 'TrendCharts',
}
const iconOf = (id: string) => ICON_MAP[id] ?? 'Cpu'

const footerMenus = [
  { to: '/chat', code: 'chat', icon: 'ChatDotRound', label: '对话工作台' },
  { to: '/knowledge', code: 'knowledge', icon: 'Collection', label: '质控规范知识库' },
  { to: '/reports', code: 'reports', icon: 'Tickets', label: '质检报告台账' },
  { to: '/health', code: 'health', icon: 'Connection', label: '基础设施状态' },
]

const filteredAgents = computed(() =>
  chatStore.agents.filter((a) => auth.hasMenu(`agent_${a.agent_id}`)),
)

const visibleFooterMenus = computed(() =>
  footerMenus.filter((m) => auth.hasMenu(m.code)),
)

async function onAgentClick(agentId: string) {
  const switched = await chatStore.switchAgent(agentId)
  if (switched) router.push('/chat')
}

function handleLogout() {
  auth.logout()
  window.location.href = '/login'
}
</script>

<style scoped>
.sidebar-inner {
  display: flex;
  flex-direction: column;
  height: 100%;
  color: #d8e6f2;
}
.brand {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 20px 18px 14px;
  color: #fff;
}
.brand-title {
  font-size: 15px;
  font-weight: 700;
  letter-spacing: 0.5px;
}
.brand-sub {
  font-size: 11px;
  color: #7fa6c6;
  margin-top: 2px;
}
.section-label {
  padding: 8px 20px 6px;
  font-size: 12px;
  color: #7fa6c6;
}
.agent-list {
  flex: 1;
  padding: 0 12px;
  overflow-y: auto;
}
.agent-card {
  display: flex;
  gap: 10px;
  padding: 12px;
  border-radius: 10px;
  cursor: pointer;
  margin-bottom: 8px;
  border: 1px solid transparent;
  transition: background 0.15s;
}
.agent-card:hover {
  background: rgba(255, 255, 255, 0.06);
}
.agent-card.active {
  background: rgba(64, 158, 255, 0.18);
  border-color: rgba(100, 180, 255, 0.5);
}
.agent-card.disabled {
  opacity: 0.55;
}
.agent-icon {
  margin-top: 2px;
  color: #7cc4ff;
  flex-shrink: 0;
}
.agent-name {
  font-size: 13.5px;
  font-weight: 600;
  color: #eef6ff;
  display: flex;
  align-items: center;
  gap: 6px;
}
.agent-desc {
  font-size: 12px;
  color: #9bbcd6;
  margin-top: 4px;
  line-height: 1.5;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}
.sidebar-footer {
  padding: 12px 16px 18px;
  border-top: 1px solid rgba(255, 255, 255, 0.08);
}
.user-row {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 4px 6px 10px;
  font-size: 13px;
  color: #eef6ff;
}
.user-name {
  flex: 1;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.logout-btn {
  color: #9bbcd6;
  font-size: 12px;
  padding: 0;
}
.logout-btn:hover {
  color: #fff;
}
.footer-link {
  display: flex;
  align-items: center;
  gap: 8px;
  color: #9bbcd6;
  text-decoration: none;
  font-size: 13px;
  padding: 8px 6px;
  border-radius: 6px;
}
.footer-link:hover {
  color: #fff;
  background: rgba(255, 255, 255, 0.06);
}
.footer-divider {
  height: 1px;
  background: rgba(255, 255, 255, 0.08);
  margin: 8px 0;
}
</style>
