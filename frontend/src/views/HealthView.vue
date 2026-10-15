<template>
  <div class="health-page">
    <header class="health-header">
      <div>
        <div class="health-title">
          <el-icon><Connection /></el-icon>
          <span>基础设施状态</span>
        </div>
        <div class="health-sub">MySQL · Elasticsearch · Redis · Milvus · LLM 连接探活</div>
      </div>
      <el-button type="primary" :loading="loading" @click="load">
        <el-icon style="margin-right: 4px"><Refresh /></el-icon>
        刷新
      </el-button>
    </header>

    <el-row :gutter="16" v-loading="loading">
      <el-col v-for="item in cards" :key="item.key" :span="8">
        <el-card shadow="never" class="status-card">
          <div class="card-head">
            <el-icon :size="22" :color="statusColor(item.report?.status)">
              <component :is="item.iconName" />
            </el-icon>
            <span class="card-title">{{ item.title }}</span>
            <el-button
              v-if="item.key === 'llm'"
              link
              type="primary"
              size="small"
              class="edit-btn"
              @click="openLlmConfig"
            >
              <el-icon style="margin-right: 2px"><Edit /></el-icon>编辑配置
            </el-button>
            <el-tag :type="statusTagType(item.report?.status)" size="small">
              {{ statusLabel(item.report?.status) }}
            </el-tag>
          </div>
          <div class="card-body">
            <template v-if="item.report">
              <div v-if="item.report.version" class="kv">
                <span>版本</span><b>{{ item.report.version }}</b>
              </div>
              <div v-if="item.report.database" class="kv">
                <span>数据库</span><b>{{ item.report.database }}</b>
              </div>
              <div v-if="item.report.admissions !== undefined" class="kv">
                <span>住院记录</span><b>{{ item.report.admissions.toLocaleString() }} 次</b>
              </div>
              <div v-if="item.report.medicines !== undefined" class="kv">
                <span>药品实体</span><b>{{ item.report.medicines.toLocaleString() }} 个</b>
              </div>
              <div v-if="cluster" class="kv">
                <span>集群</span><b>{{ cluster }}</b>
              </div>
              <div v-if="item.report.detail" class="kv detail">
                <span>说明</span><b>{{ item.report.detail }}</b>
              </div>
              <template v-if="item.key === 'llm'">
                <div v-if="item.report.default_model" class="kv">
                  <span>默认模型</span><b>{{ item.report.default_model }}</b>
                </div>
                <div v-for="m in models" :key="m.name" class="kv model-kv">
                  <span>
                    <el-tag
                      v-if="m.name === item.report.default_model"
                      size="small"
                      type="success"
                      effect="plain"
                      class="default-tag"
                    >默认</el-tag>
                    {{ m.name }}
                  </span>
                  <b>
                    {{ m.model }} · {{ m.base_url }} ·
                    {{ m.configured ? (m.has_key ? '密钥鉴权' : '无鉴权内网端点') : '端点未配置完整' }}
                  </b>
                </div>
              </template>
            </template>
            <el-skeleton v-else-if="loading" :rows="2" animated />
            <span v-else class="muted">未检测</span>
          </div>
        </el-card>
      </el-col>
    </el-row>

    <el-card shadow="never" class="status-card sync-card">
      <div class="card-head">
        <el-icon :size="22" color="#7c3aed"><MagicStick /></el-icon>
        <span class="card-title">用药咨询药品向量库（medicine_kb）</span>
        <el-tag :type="kbStatus?.embed_ready ? 'success' : 'info'" size="small">
          嵌入模型{{ kbStatus?.embed_ready ? '就绪' : '未就绪' }}
        </el-tag>
      </div>
      <div class="card-body">
        <div v-if="kbStatus" class="kv">
          <span>知识库药品 / 已向量化</span>
          <b>{{ kbStatus.mysql_total.toLocaleString() }} / {{ kbStatus.milvus_total.toLocaleString() }}</b>
        </div>
        <el-progress
          v-if="kbStatus?.sync.running"
          :percentage="syncPercent"
          :stroke-width="14"
          text-inside
          striped
          striped-flow
        />
        <div v-if="kbStatus?.sync.finished_at" class="kv">
          <span>最近同步</span>
          <b>{{ kbStatus.sync.finished_at }}（用时 {{ kbStatus.sync.elapsed_seconds }}s）</b>
        </div>
        <div v-if="kbStatus?.sync.error" class="kv detail">
          <span>错误</span><b>{{ kbStatus.sync.error }}</b>
        </div>
        <el-button
          type="primary"
          plain
          size="small"
          :loading="kbStatus?.sync.running"
          @click="onTriggerSync"
        >
          {{ kbStatus?.sync.running ? '全量同步进行中…' : '全量重建药品向量' }}
        </el-button>
        <span class="muted sync-hint">仅索引含说明书正文的药品（约 5 千余条），幂等可重复执行</span>
      </div>
    </el-card>

    <el-card shadow="never" class="status-card sync-card">
      <div class="card-head">
        <el-icon :size="22" color="#0ea5e9"><ChatDotRound /></el-icon>
        <span class="card-title">智能问诊诊疗知识库（clin_* / 疾病·指南向量）</span>
      </div>
      <div class="card-body">
        <template v-if="consultStatus">
          <div class="kv">
            <span>科室 / 红旗规则 / 症状路由 / 问诊字段</span>
            <b>
              {{ consultStatus.mysql.departments }} / {{ consultStatus.mysql.red_flags }}
              / {{ consultStatus.mysql.symptom_routes }} / {{ consultStatus.mysql.templates }}
            </b>
          </div>
          <div class="kv">
            <span>疾病知识 / 疾病向量 / 指南块向量</span>
            <b>
              {{ consultStatus.mysql.diseases }} / {{ consultStatus.milvus_disease_total }}
              / {{ consultStatus.milvus_guideline_total }}
            </b>
          </div>
          <el-progress
            v-if="consultStatus.disease_sync.running"
            :percentage="consultDiseasePercent"
            :stroke-width="14"
            text-inside
            striped
            striped-flow
          />
          <div v-if="consultStatus.disease_sync.error" class="kv detail">
            <span>错误</span><b>{{ consultStatus.disease_sync.error }}</b>
          </div>
          <div class="sync-actions">
            <el-button
              type="primary"
              plain
              size="small"
              :loading="consultStatus.disease_sync.running"
              @click="onTriggerDiseaseSync"
            >
              {{ consultStatus.disease_sync.running ? '疾病向量同步中…' : '全量重建疾病向量' }}
            </el-button>
            <el-button plain size="small" @click="onReloadRules">刷新规则缓存</el-button>
            <span class="muted sync-hint">疾病改 clin_disease 表后重建向量；红旗/科室/路由改表后点刷新缓存</span>
          </div>
        </template>
        <el-skeleton v-else :rows="2" animated />
      </div>
    </el-card>

    <LlmConfigDialog ref="llmDialogRef" @saved="load" />
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import {
  fetchConsultKbStatus,
  fetchHealth,
  fetchMedicineKbStatus,
  reloadConsultRules,
  triggerConsultDiseaseSync,
  triggerMedicineKbSync,
  type ConsultKbStatus,
  type HealthReport,
  type MedicineKbStatus,
  type ModelInfo,
} from '@/api/platform'
import LlmConfigDialog from '@/components/LlmConfigDialog.vue'

const loading = ref(false)
const report = ref<HealthReport>()
const models = ref<ModelInfo[]>([])
const kbStatus = ref<MedicineKbStatus>()
const consultStatus = ref<ConsultKbStatus>()
const llmDialogRef = ref<InstanceType<typeof LlmConfigDialog>>()
let pollTimer: ReturnType<typeof setInterval> | null = null
let consultPollTimer: ReturnType<typeof setInterval> | null = null

const syncPercent = computed(() => {
  const s = kbStatus.value?.sync
  if (!s || !s.total) return 0
  return Math.min(100, Math.round((s.done / s.total) * 100))
})

const consultDiseasePercent = computed(() => {
  const s = consultStatus.value?.disease_sync
  if (!s || !s.total) return 0
  return Math.min(100, Math.round((s.done / s.total) * 100))
})

async function loadKbStatus() {
  try {
    kbStatus.value = await fetchMedicineKbStatus()
    if (kbStatus.value.sync.running && !pollTimer) {
      pollTimer = setInterval(loadKbStatus, 4000)
    }
    if (pollTimer && !kbStatus.value.sync.running) {
      clearInterval(pollTimer)
      pollTimer = null
    }
  } catch {
    // 药品知识库不可达时静默（卡片保持无数据）
  }
}

async function onTriggerSync() {
  const res = await triggerMedicineKbSync()
  if (res.started) ElMessage.success('已开始后台全量同步，可在本卡片查看进度')
  else ElMessage.info('同步任务已在运行中')
  await loadKbStatus()
  if (!pollTimer) pollTimer = setInterval(loadKbStatus, 4000)
}

async function loadConsultStatus() {
  try {
    consultStatus.value = await fetchConsultKbStatus()
    const running = consultStatus.value.disease_sync.running
    if (running && !consultPollTimer) {
      consultPollTimer = setInterval(loadConsultStatus, 4000)
    }
    if (consultPollTimer && !running) {
      clearInterval(consultPollTimer)
      consultPollTimer = null
    }
  } catch {
    // 问诊知识库不可达时静默
  }
}

async function onTriggerDiseaseSync() {
  const res = await triggerConsultDiseaseSync()
  if (res.started) ElMessage.success('已开始后台重建疾病向量')
  else ElMessage.info('同步任务已在运行中')
  await loadConsultStatus()
  if (!consultPollTimer) consultPollTimer = setInterval(loadConsultStatus, 4000)
}

async function onReloadRules() {
  await reloadConsultRules()
  ElMessage.success('规则缓存已刷新')
  await loadConsultStatus()
}

function openLlmConfig() {
  llmDialogRef.value?.open()
}

const cards = computed(() => {
  const c = report.value?.components ?? {}
  return [
    { key: 'mysql', title: 'MySQL（业务数据）', iconName: 'Coin', report: c.mysql },
    { key: 'his_mysql', title: 'HIS 只读库（患者/文书）', iconName: 'Histogram', report: c.his_mysql },
    { key: 'knowledge_mysql', title: '药品知识库（说明书/只读）', iconName: 'Box', report: c.knowledge_mysql },
    { key: 'elasticsearch', title: 'Elasticsearch（文书正文）', iconName: 'Document', report: c.elasticsearch },
    { key: 'redis', title: 'Redis（会话缓存）', iconName: 'Lightning', report: c.redis },
    { key: 'milvus', title: 'Milvus（规范向量库）', iconName: 'Grid', report: c.milvus },
    { key: 'llm', title: 'LLM 模型配置', iconName: 'Cpu', report: c.llm },
  ]
})

const cluster = computed(() => report.value?.components.elasticsearch?.cluster as string | undefined)

function statusTagType(s?: string) {
  if (s === 'ok') return 'success'
  if (s === 'skipped') return 'info'
  return 'danger'
}
function statusColor(s?: string) {
  if (s === 'ok') return '#22c55e'
  if (s === 'skipped') return '#94a3b8'
  return '#ef4444'
}
function statusLabel(s?: string) {
  return { ok: '正常', error: '异常', skipped: '未启用' }[s ?? ''] ?? '未知'
}

async function load() {
  loading.value = true
  try {
    report.value = await fetchHealth()
    models.value = (report.value.components.llm?.models as ModelInfo[]) ?? []
  } finally {
    loading.value = false
  }
}
onMounted(load)
onMounted(loadKbStatus)
onMounted(loadConsultStatus)
onUnmounted(() => {
  if (pollTimer) clearInterval(pollTimer)
  if (consultPollTimer) clearInterval(consultPollTimer)
})
</script>

<style scoped>
.health-page {
  height: 100vh;
  padding: 20px 28px;
  overflow-y: auto;
}
.health-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 20px;
}
.health-title {
  font-size: 18px;
  font-weight: 700;
  color: #1f344d;
  display: flex;
  align-items: center;
  gap: 8px;
}
.health-sub {
  font-size: 12px;
  color: #8a97a6;
  margin-top: 4px;
}
.status-card {
  margin-bottom: 16px;
  border-radius: 12px;
}
.sync-card .card-body {
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.sync-hint {
  margin-left: 8px;
  font-size: 12px;
}
.sync-actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}
.card-head {
  display: flex;
  align-items: center;
  gap: 10px;
}
.card-title {
  font-size: 14px;
  font-weight: 600;
  color: #1f344d;
  flex: 1;
}
.edit-btn {
  font-size: 12.5px;
  padding: 0;
}
.default-tag {
  margin-right: 4px;
}
.model-kv span {
  display: inline-flex;
  align-items: center;
}
.model-kv b {
  font-size: 11.5px;
  font-weight: 500;
  word-break: break-all;
  text-align: right;
  max-width: 62%;
}
.card-body {
  margin-top: 12px;
}
.kv {
  display: flex;
  justify-content: space-between;
  gap: 12px;
  font-size: 12.5px;
  color: #5b6b7d;
  padding: 4px 0;
}
.kv b {
  color: #2c3a4b;
  font-weight: 600;
  text-align: right;
}
.kv.detail b {
  color: #b56a00;
}
.muted {
  color: #a3afbd;
  font-size: 13px;
}
</style>
