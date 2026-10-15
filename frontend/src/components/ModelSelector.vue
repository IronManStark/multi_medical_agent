<template>
  <el-select
    :model-value="chatStore.activeModelName"
    size="small"
    style="width: 250px"
    :disabled="chatStore.sending"
    @update:model-value="(v: string) => (chatStore.activeModelName = v)"
  >
    <el-option
      v-for="m in chatStore.models"
      :key="m.name"
      :label="`${m.name} · ${m.model}`"
      :value="m.name"
      :disabled="!m.configured"
    >
      <div class="model-option" :class="{ disabled: !m.configured }">
        <div class="model-main">
          <span class="model-name">{{ m.name }}</span>
          <span class="model-id">{{ m.model }}</span>
          <el-tag v-if="m.is_default" size="small" type="success" effect="plain">默认</el-tag>
        </div>
        <el-tag :type="m.configured ? 'success' : 'info'" size="small">
          {{ m.configured ? (m.has_key ? '可用' : '可用·无鉴权') : '不可用' }}
        </el-tag>
      </div>
    </el-option>
    <template #empty>
      <div class="empty-tip">暂未配置模型，请先到「基础设施状态」编辑 LLM 配置</div>
    </template>
  </el-select>
</template>

<script setup lang="ts">
import { useChatStore } from '@/stores/chat'
const chatStore = useChatStore()
</script>

<style scoped>
.model-option {
  display: flex;
  align-items: center;
  justify-content: space-between;
  width: 100%;
  gap: 8px;
}
.model-option.disabled {
  opacity: 0.55;
}
.model-main {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}
.model-name {
  font-weight: 600;
}
.model-id {
  font-size: 12px;
  color: #9aa7b5;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.empty-tip {
  padding: 8px 12px;
  font-size: 12.5px;
  color: #909399;
  line-height: 1.6;
}
</style>
