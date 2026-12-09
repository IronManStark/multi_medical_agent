<template>
  <div class="rp-page">
    <header class="rp-header">
      <div>
        <div class="rp-title">
          <el-icon><Tickets /></el-icon>
          <span>质检报告台账</span>
        </div>
        <div class="rp-sub">住院级质检结构化报告 · 评分评级 · 缺陷明细（评分口径待浙江评分表官方分值校准）</div>
      </div>
      <el-input
        v-model="visitFilter"
        size="small"
        style="width: 220px"
        placeholder="按住院号过滤"
        clearable
        @keyup.enter="reload(1)"
        @clear="reload(1)"
      />
    </header>

    <el-table :data="reports" v-loading="loading" size="default" stripe class="rp-table">
      <el-table-column label="评级" width="84">
        <template #default="{ row }">
          <el-tag :type="gradeType(row.grade)" effect="dark" size="small">{{ row.grade }}</el-tag>
          <el-tag v-if="row.veto" type="danger" size="small" effect="plain" style="margin-left: 4px">否决</el-tag>
        </template>
      </el-table-column>
      <el-table-column prop="score" label="参考评分" width="90">
        <template #default="{ row }">
          <span :class="['score', row.score >= 90 ? 's-a' : row.score >= 75 ? 's-b' : 's-c']">
            {{ row.score }}
          </span>
        </template>
      </el-table-column>
      <el-table-column label="患者 / 住院号" min-width="180">
        <template #default="{ row }">
          <div><b>{{ row.patient_name }}</b>（{{ row.visit_no }}）</div>
          <div class="muted">{{ row.department }} · {{ row.document_total }}份文书</div>
        </template>
      </el-table-column>
      <el-table-column prop="summary" label="结论摘要" min-width="280" show-overflow-tooltip />
      <el-table-column label="生成时间" width="170">
        <template #default="{ row }">{{ fmt(row.created_at) }}</template>
      </el-table-column>
      <el-table-column label="操作" width="90">
        <template #default="{ row }">
          <el-button link type="primary" size="small" @click="openDetail(row.report_uuid)">查看</el-button>
        </template>
      </el-table-column>
    </el-table>

    <div class="pager">
      <el-pagination
        size="small"
        background
        layout="total, prev, pager, next"
        :total="total"
        :page-size="pageSize"
        :current-page="page"
        @current-change="reload"
      />
    </div>

    <el-drawer v-model="drawer" size="62%" :title="detailTitle" destroy-on-close>
      <div v-if="detail" v-loading="detailLoading" class="detail-wrap">
        <div class="meta-bar">
          <el-tag :type="gradeType(detail.grade)" effect="dark">{{ detail.grade }} · {{ detail.score }}分</el-tag>
          <span class="muted">
            {{ detail.department }} · 入院 {{ fmt(detail.admit_time) }} ·
            出院 {{ fmt(detail.discharge_time) }}
          </span>
        </div>
        <div v-if="detail.plan" class="plan-box">
          <div class="box-title">本次质检计划</div>
          <el-tag
            v-for="d in detail.plan.dimensions"
            :key="d.name"
            size="small"
            class="plan-tag"
          >
            {{ d.name }}
          </el-tag>
        </div>
        <div class="finding-box">
          <div class="box-title">缺陷台账（{{ detail.findings.length }}）</div>
          <el-table :data="detail.findings" size="small" border max-height="320">
            <el-table-column label="来源" width="92">
              <template #default="{ row }">
                <el-tag size="small" :type="row.source === 'deterministic' ? 'success' : 'warning'">
                  {{ row.source === 'deterministic' ? '系统预检' : '语义检查' }}
                </el-tag>
              </template>
            </el-table-column>
            <el-table-column prop="severity" label="级别" width="56" />
            <el-table-column prop="rule_code" label="规则码" width="150">
              <template #default="{ row }">
                <span v-if="row.rule_code" class="rule-code">{{ row.rule_code }}</span>
                <span v-else class="muted">—</span>
              </template>
            </el-table-column>
            <el-table-column prop="doc_name" label="文书" min-width="120" show-overflow-tooltip />
            <el-table-column prop="detail" label="问题" min-width="200" show-overflow-tooltip />
            <el-table-column prop="deduction" label="扣分" width="70" />
          </el-table>
        </div>
        <div class="markdown-body report-md" v-html="renderedMd" />
      </div>
    </el-drawer>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import {
  fetchReportDetail,
  fetchReports,
  type QcReportDetail,
  type QcReportSummary,
} from '@/api/platform'
import { renderMarkdown } from '@/utils/markdown'

const reports = ref<QcReportSummary[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = 10
const visitFilter = ref('')
const loading = ref(false)

const drawer = ref(false)
const detail = ref<QcReportDetail | null>(null)
const detailLoading = ref(false)

const detailTitle = computed(() =>
  detail.value ? `质检报告 · ${detail.value.patient_name} ${detail.value.visit_no}` : '质检报告',
)
const renderedMd = computed(() => renderMarkdown(detail.value?.report_md ?? ''))

function gradeType(grade: string) {
  return grade === '甲级' ? 'success' : grade === '乙级' ? 'warning' : 'danger'
}
function fmt(s: string | null) {
  return s ? s.replace('T', ' ').slice(0, 16) : ''
}

async function reload(p = page.value) {
  loading.value = true
  try {
    const data = await fetchReports({
      visit_no: visitFilter.value || undefined,
      page: p,
      page_size: pageSize,
    })
    reports.value = data.items
    total.value = data.total
    page.value = p
  } finally {
    loading.value = false
  }
}

async function openDetail(uuid: string) {
  drawer.value = true
  detailLoading.value = true
  detail.value = null
  try {
    detail.value = await fetchReportDetail(uuid)
  } finally {
    detailLoading.value = false
  }
}

onMounted(() => reload(1))
</script>

<style scoped>
.rp-page {
  height: 100vh;
  padding: 20px 28px;
  overflow-y: auto;
}
.rp-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 16px;
}
.rp-title {
  font-size: 18px;
  font-weight: 700;
  color: #1f344d;
  display: flex;
  gap: 8px;
  align-items: center;
}
.rp-sub {
  font-size: 12px;
  color: #8a97a6;
  margin-top: 4px;
}
.score {
  font-weight: 700;
  font-size: 15px;
}
.s-a { color: #67c23a; }
.s-b { color: #e6a23c; }
.s-c { color: #f56c6c; }
.muted {
  color: #9aa7b5;
  font-size: 12px;
}
.rule-code {
  font-family: ui-monospace, Menlo, monospace;
  font-size: 11.5px;
  color: #2b6cb0;
}
.pager {
  display: flex;
  justify-content: flex-end;
  margin-top: 12px;
}
.meta-bar {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-bottom: 14px;
}
.box-title {
  font-weight: 600;
  font-size: 13.5px;
  margin-bottom: 8px;
  color: #1f344d;
}
.plan-box {
  background: #f8fbff;
  border: 1px solid #e8eef4;
  border-radius: 8px;
  padding: 10px 12px;
  margin-bottom: 14px;
}
.plan-tag {
  margin: 0 6px 6px 0;
}
.finding-box {
  margin-bottom: 18px;
}
.report-md {
  border-top: 1px solid #eef2f6;
  padding-top: 14px;
}
</style>
