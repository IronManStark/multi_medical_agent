<template>
  <div class="bubble-row" :class="message.role">
    <el-avatar :size="34" class="avatar">
      <el-icon v-if="message.role === 'user'"><User /></el-icon>
      <el-icon v-else><Monitor /></el-icon>
    </el-avatar>
    <div class="bubble-wrap">
      <div class="bubble-name">{{ message.role === 'user' ? '我' : agentName }}</div>
      <div class="bubble" :class="{ error: message.error }">
        <div
          v-if="message.role === 'assistant'"
          class="markdown-body"
          v-html="rendered"
        />
        <span v-else class="bubble-text">{{ message.content }}</span>
        <span v-if="message.streaming" class="typing-cursor">▍</span>
      </div>
      <div v-if="medicineRefs.length" class="ref-tags">
        <span class="ref-label">参考药品：</span>
        <el-tag
          v-for="ref in medicineRefs"
          :key="ref.entity_id"
          size="small"
          effect="plain"
          class="ref-tag"
        >
          {{ ref.medicine }}
          <span v-if="ref.score" class="ref-score">{{ ref.score.toFixed(2) }}</span>
        </el-tag>
      </div>

      <!-- 智能问诊结构化信息 -->
      <div v-if="consult" class="consult-panel">
        <el-alert
          v-if="consult.consult_stage === 'emergency' || consult.urgency === 'emergency'"
          title="急症提醒：请立即急诊或拨打 120"
          type="error"
          :closable="false"
          show-icon
          class="consult-alert"
        />
        <div v-if="deptTags.length" class="ref-tags">
          <span class="ref-label">建议科室：</span>
          <el-tag
            v-for="(d, i) in deptTags"
            :key="i"
            size="small"
            :type="urgencyTagType"
            effect="dark"
            class="ref-tag"
          >{{ d }}</el-tag>
          <el-tag
            v-if="urgencyLabel"
            size="small"
            :type="urgencyTagType"
            effect="plain"
            class="ref-tag"
          >{{ urgencyLabel }}</el-tag>
        </div>
        <div v-if="differential.length" class="diff-list">
          <span class="ref-label">可能方向：</span>
          <el-tag
            v-for="(d, i) in differential"
            :key="i"
            size="small"
            :type="likelihoodType(d.likelihood)"
            effect="plain"
            class="ref-tag"
          >
            {{ d.disease }}
            <span class="ref-score">{{ d.likelihood }}</span>
          </el-tag>
        </div>
        <el-collapse v-if="profileChips.length" class="profile-collapse">
          <el-collapse-item :title="`已采集病史（${profileChips.length} 项）`" name="p">
            <div class="profile-chips">
              <el-tag
                v-for="p in profileChips"
                :key="p.field"
                size="small"
                type="info"
                effect="plain"
                class="ref-tag"
              >
                {{ p.label }}：{{ p.value }}
              </el-tag>
            </div>
          </el-collapse-item>
        </el-collapse>
      </div>

      <!-- 体检报告指标面板 -->
      <div v-if="reportSummary" class="consult-panel">
        <div class="report-bar">
          <el-icon><Document /></el-icon>
          <span class="ref-label">{{ reportSummary.file_name }}</span>
          <el-tag size="small" type="info" effect="plain">{{ parserText }}</el-tag>
          <el-tag size="small" :type="reportSummary.abnormal_count ? 'danger' : 'success'">
            共 {{ reportSummary.total }} 项 / 异常 {{ reportSummary.abnormal_count }} 项
          </el-tag>
        </div>
        <div v-if="abnormalIndicators.length" class="abnormal-list">
          <el-tag
            v-for="ind in abnormalIndicators"
            :key="ind.name"
            size="small"
            :type="ind.status === 'low' ? 'warning' : 'danger'"
            effect="dark"
            class="ref-tag"
          >
            {{ ind.name }} {{ ind.value }}{{ ind.unit ? ' ' + ind.unit : '' }}
            <span class="ref-score">{{ statusText(ind.status) }}</span>
          </el-tag>
        </div>
        <el-collapse class="profile-collapse">
          <el-collapse-item :title="`全部指标（${reportSummary.total} 项）`" name="r">
            <el-table :data="reportIndicators" size="small" stripe class="indicator-table">
              <el-table-column prop="group" label="分组" width="92" />
              <el-table-column prop="name" label="项目" min-width="120" />
              <el-table-column label="结果" width="120">
                <template #default="{ row }">
                  <span :class="['ind-value', `is-${row.status}`]">
                    {{ row.value }} {{ row.unit }}
                  </span>
                </template>
              </el-table-column>
              <el-table-column label="参考" min-width="110">
                <template #default="{ row }">{{ referenceText(row) }}</template>
              </el-table-column>
              <el-table-column label="判读" width="72">
                <template #default="{ row }">
                  <el-tag size="small" :type="indicatorTagType(row.status)" effect="plain">
                    {{ statusText(row.status) }}
                  </el-tag>
                </template>
              </el-table-column>
            </el-table>
          </el-collapse-item>
        </el-collapse>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { useChatStore } from '@/stores/chat'
import type { ChatMessage } from '@/stores/chat'
import type { ReportIndicator } from '@/api/platform'
import { renderMarkdown } from '@/utils/markdown'

const props = defineProps<{ message: ChatMessage }>()
const chatStore = useChatStore()
const agentName = computed(() => chatStore.activeAgent?.name ?? '智能体')

// 用药咨询 Agent：回答引用的药品来源标签（done 事件 meta.medicine_refs）
const medicineRefs = computed(() => props.message.meta?.medicine_refs ?? [])

// 智能问诊 Agent：结构化分诊信息（done 事件 meta.consult_*）
const consult = computed(() =>
  props.message.meta?.consult_stage
    ? (props.message.meta as NonNullable<ChatMessage['meta']>)
    : null,
)
const deptTags = computed(() =>
  (consult.value?.departments ?? []).map((d) => d.name).filter(Boolean),
)
const differential = computed(() => consult.value?.differential ?? [])
const profileChips = computed(() => consult.value?.profile_summary ?? [])

const URGENCY_LABEL: Record<string, string> = {
  emergency: '立即急诊',
  urgent: '24h 内尽快就医',
  outpatient: '建议门诊',
  observe: '居家观察',
}
const urgencyLabel = computed(() =>
  consult.value?.urgency ? URGENCY_LABEL[consult.value.urgency] ?? '' : '',
)
const urgencyTagType = computed(() => {
  switch (consult.value?.urgency) {
    case 'emergency': return 'danger'
    case 'urgent': return 'warning'
    case 'observe': return 'info'
    default: return 'primary'
  }
})
const likelihoodType = (l: string) =>
  l === '较可能' ? 'danger' : l === '需排除' ? 'info' : 'warning'

// 体检报告：指标面板（done 事件 meta.report_summary）
const reportSummary = computed(() => props.message.meta?.report_summary ?? null)
const reportIndicators = computed<ReportIndicator[]>(
  () => (reportSummary.value?.indicators as ReportIndicator[]) ?? [],
)
const abnormalIndicators = computed<ReportIndicator[]>(
  () => (reportSummary.value?.abnormal as ReportIndicator[]) ?? [],
)
const parserText = computed(() => {
  const map: Record<string, string> = {
    pdf_text: 'PDF文字版', pdf_ocr: '扫描件OCR', docx: 'Word', xlsx: 'Excel',
    image_ocr: '图片OCR', text: '文本',
  }
  return map[reportSummary.value?.parser ?? ''] ?? reportSummary.value?.parser ?? ''
})
const STATUS_TEXT: Record<string, string> = {
  high: '偏高', low: '偏低', abnormal: '异常', normal: '正常', unknown: '待核对',
}
const statusText = (s: string) => STATUS_TEXT[s] ?? s
const indicatorTagType = (s: string) => {
  if (s === 'high') return 'danger'
  if (s === 'low') return 'warning'
  if (s === 'abnormal') return 'danger'
  if (s === 'normal') return 'success'
  return 'info'
}
function referenceText(row: ReportIndicator) {
  if (row.reference) return row.reference
  if (row.ref_low != null && row.ref_high != null) return `${row.ref_low}~${row.ref_high}`
  if (row.ref_high != null) return `<${row.ref_high}`
  if (row.ref_low != null) return `>${row.ref_low}`
  return '—'
}

// 流式过程中也实时渲染（marked 对不完整 markdown 容错良好）
const rendered = computed(() => renderMarkdown(props.message.content || ''))
</script>

<style scoped>
.bubble-row {
  display: flex;
  gap: 10px;
  margin-bottom: 18px;
}
.bubble-row.user {
  flex-direction: row-reverse;
}
.avatar {
  flex-shrink: 0;
}
.bubble-row.user .avatar {
  background: #409eff;
}
.bubble-row.assistant .avatar {
  background: #13c2a8;
}
.bubble-wrap {
  max-width: 820px;
}
.bubble-row.user .bubble-wrap {
  display: flex;
  flex-direction: column;
  align-items: flex-end;
}
.bubble-name {
  font-size: 12px;
  color: #8a97a6;
  margin: 0 4px 4px;
}
.bubble {
  padding: 12px 16px;
  border-radius: 10px;
  background: #fff;
  border: 1px solid #e8eef4;
  font-size: 14px;
  line-height: 1.75;
  color: #2c3a4b;
  word-break: break-word;
  box-shadow: 0 1px 3px rgba(20, 60, 100, 0.05);
}
.bubble-row.user .bubble {
  background: #409eff;
  color: #fff;
  border-color: #409eff;
}
.bubble.error {
  border-color: #f56c6c;
  color: #f56c6c;
}
.typing-cursor {
  animation: blink 0.9s steps(2) infinite;
  color: #409eff;
  margin-left: 2px;
}
@keyframes blink {
  0%,
  50% {
    opacity: 1;
  }
  51%,
  100% {
    opacity: 0;
  }
}
/* Markdown 排版统一定义在 src/styles/markdown.css（全局） */
.ref-tags {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
  margin: 6px 4px 0;
}
.ref-label {
  font-size: 12px;
  color: #8a97a6;
}
.ref-tag {
  border-radius: 6px;
}
.ref-score {
  margin-left: 4px;
  color: #a0abb8;
  font-size: 11px;
}
.consult-panel {
  margin: 6px 4px 0;
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.consult-alert {
  border-radius: 8px;
}
.diff-list {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
}
.profile-collapse {
  margin-left: 2px;
}
.profile-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}
.report-bar {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}
.abnormal-list {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}
.indicator-table {
  width: 100%;
}
.ind-value.is-high {
  color: #e44a4a;
  font-weight: 700;
}
.ind-value.is-low {
  color: #c97a12;
  font-weight: 700;
}
.ind-value.is-abnormal {
  color: #e44a4a;
  font-weight: 700;
}
.ind-value.is-normal {
  color: #2c3a4b;
}
.ind-value.is-unknown {
  color: #8a97a6;
}
</style>
