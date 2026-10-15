<template>
  <el-container class="harness-shell">
    <el-aside width="264px" class="harness-aside">
      <AgentSidebar />
    </el-aside>
    <el-main class="harness-main">
      <router-view />
    </el-main>
  </el-container>
</template>

<script setup lang="ts">
import { onMounted } from 'vue'
import AgentSidebar from '@/components/AgentSidebar.vue'
import { useChatStore } from '@/stores/chat'

const chatStore = useChatStore()
onMounted(() => {
  chatStore.boot()
})
</script>

<style scoped>
.harness-shell {
  height: 100vh;
}
.harness-aside {
  background: linear-gradient(180deg, #123a5f 0%, #0e2c49 100%);
  border-right: 1px solid #0b2238;
  overflow: hidden;
}
.harness-main {
  padding: 0;
  background: #f5f7fa;
  overflow: hidden;
}
</style>
