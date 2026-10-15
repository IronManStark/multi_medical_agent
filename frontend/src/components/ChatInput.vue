<template>
  <div class="chat-input">
    <el-input
      v-model="draft"
      type="textarea"
      :rows="3"
      resize="none"
      :placeholder="placeholder"
      :disabled="disabled"
      @keydown.enter.exact.prevent="emitSend"
    />
    <div class="input-bar">
      <span class="hint">Enter 发送 · Shift + Enter 换行</span>
      <el-button type="primary" :loading="disabled" @click="emitSend">
        <el-icon style="margin-right: 4px"><Promotion /></el-icon>
        发送
      </el-button>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref } from 'vue'

const props = defineProps<{ disabled: boolean; placeholder?: string }>()
const emit = defineEmits<{ send: [text: string] }>()

const draft = ref('')

function emitSend() {
  const text = draft.value.trim()
  if (!text || props.disabled) return
  emit('send', text)
  draft.value = ''
}
</script>

<style scoped>
.chat-input {
  background: #fff;
  border: 1px solid #e2eaf2;
  border-radius: 12px;
  padding: 12px;
  box-shadow: 0 2px 10px rgba(20, 60, 100, 0.06);
}
.input-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-top: 8px;
}
.hint {
  font-size: 12px;
  color: #9aa7b5;
}
</style>
