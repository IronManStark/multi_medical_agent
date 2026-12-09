<template>
  <el-container class="main-shell">
    <el-aside width="264px" class="main-aside">
      <AgentSidebar />
    </el-aside>
    <el-main class="main-body">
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
.main-shell {
  height: 100vh;
}
.main-aside {
  background: linear-gradient(180deg, #123a5f 0%, #0e2c49 100%);
  border-right: 1px solid #0b2238;
  overflow: hidden;
}
.main-body {
  padding: 0;
  background: #f5f7fa;
  overflow: hidden;
}
</style>
