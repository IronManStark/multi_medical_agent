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
        v-for="agent in chatStore.agents"
        :key="agent.agent_id"
        class="agent-card"
        :class="{ active: agent.agent_id === chatStore.activeAgentId, disabled: !agent.enabled }"
        @click="chatStore.switchAgent(agent.agent_id)"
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
      <router-link to="/chat" class="footer-link">
        <el-icon><ChatDotRound /></el-icon>
        <span>对话工作台</span>
      </router-link>
      <router-link to="/knowledge" class="footer-link">
        <el-icon><Collection /></el-icon>
        <span>质控规范知识库</span>
      </router-link>
      <router-link to="/reports" class="footer-link">
        <el-icon><Tickets /></el-icon>
        <span>质检报告台账</span>
      </router-link>
      <router-link to="/health" class="footer-link">
        <el-icon><Connection /></el-icon>
        <span>基础设施状态</span>
      </router-link>
    </div>
  </div>
</template>

<script setup lang="ts">
import { useChatStore } from '@/stores/chat'

const chatStore = useChatStore()

const ICON_MAP: Record<string, string> = {
  record_qc: 'DocumentChecked',
  smart_consultation: 'ChatDotRound',
  medication_advisor: 'Box',
  physical_report: 'TrendCharts',
}
const iconOf = (id: string) => ICON_MAP[id] ?? 'Cpu'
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
</style>
