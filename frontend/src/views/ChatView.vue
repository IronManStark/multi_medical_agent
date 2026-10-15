<template>
  <div class="chat-page">
    <header class="chat-header">
      <div>
        <div class="chat-title">
          <el-icon><DocumentChecked /></el-icon>
          <span>{{ chatStore.activeAgent?.name ?? '对话工作台' }}</span>
        </div>
        <div class="chat-sub">{{ chatStore.activeAgent?.description }}</div>
      </div>
      <div class="chat-tools">
        <AdmissionPicker v-if="chatStore.needsVisitBinding" />
        <ReportUploader v-if="chatStore.activeAgentId === 'physical_report'" />
        <ModelSelector />
        <el-button text @click="chatStore.startFreshSession()">
          <el-icon><Plus /></el-icon>
          新会话
        </el-button>
      </div>
    </header>

    <div ref="scrollerRef" class="message-stream">
      <MessageBubble v-for="(m, i) in chatStore.messages" :key="i" :message="m" />
    </div>

    <div class="input-dock">
      <ChatInput
        :disabled="chatStore.sending"
        :placeholder="chatStore.inputPlaceholder"
        @send="onSend"
      />
    </div>
  </div>
</template>

<script setup lang="ts">
import { nextTick, onMounted, ref, watch } from 'vue'
import AdmissionPicker from '@/components/AdmissionPicker.vue'
import ChatInput from '@/components/ChatInput.vue'
import MessageBubble from '@/components/MessageBubble.vue'
import ModelSelector from '@/components/ModelSelector.vue'
import ReportUploader from '@/components/ReportUploader.vue'
import { useChatStore } from '@/stores/chat'

const chatStore = useChatStore()
const scrollerRef = ref<HTMLElement>()

// 每次进入对话页：确保已初始化，并刷新模型清单
// （在「基础设施状态」页新增/修改/删除 LLM 配置后，切换器即时反映最新列表）
onMounted(async () => {
  await chatStore.boot()
  await chatStore.refreshModels()
})

async function scrollToBottom() {
  await nextTick()
  if (scrollerRef.value) scrollerRef.value.scrollTop = scrollerRef.value.scrollHeight
}

watch(
  () => chatStore.messages.map((m) => m.content).join('|'),
  scrollToBottom,
)

async function onSend(text: string) {
  await chatStore.dispatchQuestion(text)
  scrollToBottom()
}
</script>

<style scoped>
.chat-page {
  display: flex;
  flex-direction: column;
  height: 100vh;
  max-width: 1040px;
  margin: 0 auto;
  padding: 0 24px;
}
.chat-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 16px 4px;
  border-bottom: 1px solid #e8eef4;
  background: #f5f7fa;
}
.chat-title {
  font-size: 17px;
  font-weight: 700;
  color: #1f344d;
  display: flex;
  align-items: center;
  gap: 8px;
}
.chat-sub {
  font-size: 12px;
  color: #8a97a6;
  margin-top: 4px;
  max-width: 640px;
}
.chat-tools {
  display: flex;
  align-items: center;
  gap: 10px;
}
.message-stream {
  flex: 1;
  overflow-y: auto;
  padding: 24px 8px 8px;
}
.input-dock {
  padding: 10px 0 20px;
}
</style>
