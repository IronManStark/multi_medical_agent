<template>
  <div class="visit-picker">
    <template v-if="chatStore.boundVisit">
      <el-tag size="large" type="success" closable @close="chatStore.clearVisitBinding()">
        <el-icon style="vertical-align: -2px; margin-right: 4px"><User /></el-icon>
        {{ chatStore.boundVisit.patient_name }}
        （{{ chatStore.boundVisit.sex }} {{ chatStore.boundVisit.age }}）
        住院号 {{ chatStore.boundVisit.visit_no }} ·
        {{ chatStore.boundVisit.department }} · {{ chatStore.boundVisit.document_count }}份文书
      </el-tag>
    </template>
    <el-select
      v-else
      v-model="selectedNo"
      size="small"
      filterable
      remote
      clearable
      reserve-keyword
      placeholder="检索住院：住院号 / 病案号 / 姓名"
      :remote-method="onSearch"
      :loading="loading"
      style="width: 320px"
      @change="onPick"
    >
      <el-option
        v-for="v in candidates"
        :key="v.visit_no"
        :label="`${v.patient_name} ${v.visit_no} ${v.department ?? ''}`"
        :value="v.visit_no"
      >
        <div class="opt-line">
          <span><b>{{ v.patient_name }}</b> {{ v.sex }} {{ v.age }}</span>
          <el-tag size="small" :type="v.inhospital_status === '已出院' ? 'info' : 'success'">
            {{ v.inhospital_status }}
          </el-tag>
        </div>
        <div class="opt-sub">
          住院号 {{ v.visit_no }} · {{ v.department }} ·
          {{ fmt(v.admit_time) }} ~ {{ v.discharge_time ? fmt(v.discharge_time) : '在院' }}
          · {{ v.document_count }}份
        </div>
      </el-option>
      <template #empty>
        <div class="opt-empty">{{ loading ? '检索中…' : '输入住院号/姓名检索 HIS' }}</div>
      </template>
    </el-select>
  </div>
</template>

<script setup lang="ts">
import { ref } from 'vue'
import { searchAdmissions, type AdmissionInfo } from '@/api/platform'
import { useChatStore } from '@/stores/chat'

const chatStore = useChatStore()
const candidates = ref<AdmissionInfo[]>([])
const loading = ref(false)
const selectedNo = ref('')
let timer: ReturnType<typeof setTimeout> | null = null

function onSearch(kw: string) {
  if (timer) clearTimeout(timer)
  const keyword = kw.trim()
  if (!keyword) {
    candidates.value = []
    return
  }
  loading.value = true
  timer = setTimeout(async () => {
    try {
      const data = await searchAdmissions(keyword)
      candidates.value = data.items
    } finally {
      loading.value = false
    }
  }, 300)
}

function onPick(visitNo: string) {
  const v = candidates.value.find((x) => x.visit_no === visitNo)
  if (v) chatStore.bindVisit(v)
  selectedNo.value = ''
}

function fmt(s: string | null) {
  return s ? s.slice(0, 10) : ''
}
</script>

<style scoped>
.visit-picker {
  display: inline-flex;
  align-items: center;
}
.opt-line {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: 13px;
}
.opt-sub {
  font-size: 11.5px;
  color: #8a97a6;
  margin-top: 2px;
}
.opt-empty {
  padding: 10px;
  font-size: 12px;
  color: #9aa7b5;
}
</style>
