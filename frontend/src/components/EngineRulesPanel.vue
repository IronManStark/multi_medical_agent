<template>
  <div class="er-panel">
    <!-- 概览 -->
    <div class="stat-row" v-loading="statsLoading">
      <div class="stat-card stat-main">
        <div class="stat-num">{{ stats?.total ?? '-' }}</div>
        <div class="stat-label">预置机器规则</div>
      </div>
      <div
        v-for="t in stats?.by_type ?? []"
        :key="t.rule_type"
        class="stat-card"
        :class="{ active: typeFilter === t.rule_type }"
        @click="toggleType(t.rule_type)"
      >
        <div class="stat-num">{{ t.count }}</div>
        <div class="stat-label">{{ t.label }}</div>
      </div>
      <div class="stat-card">
        <div class="stat-num veto">{{ stats?.negative_count ?? '-' }}</div>
        <div class="stat-label">单项否决</div>
      </div>
      <div class="stat-card">
        <div class="stat-num">{{ stats?.custom_count ?? '-' }}</div>
        <div class="stat-label">自定义标记规则</div>
      </div>
      <div class="stat-card">
        <div class="stat-num">{{ stats?.milvus_entities ?? '-' }}</div>
        <div class="stat-label">Milvus 已向量化</div>
      </div>
    </div>

    <!-- 语义检索 -->
    <el-card shadow="never" class="rag-card">
      <div class="rag-bar">
        <el-input
          v-model="query"
          placeholder="用自然语言检索机器规则，例如：检验危急值没有处理记录 / 术后首程与手术记录部位"
          clearable
          @keyup.enter="doSearch"
        />
        <el-button type="primary" :loading="searching" @click="doSearch">
          <el-icon style="margin-right: 4px"><Search /></el-icon>
          语义检索
        </el-button>
      </div>

      <div v-if="hits.length" class="hit-list">
        <div v-for="(hit, idx) in hits" :key="idx" class="hit-item">
          <div class="hit-head">
            <el-tag size="small" :type="typeTagType(hit.rule_type)">{{ hit.rule_type_label }}</el-tag>
            <el-tag v-if="hit.negative" size="small" type="danger" effect="dark">单项否决</el-tag>
            <span class="hit-code">{{ hit.rule_code }}</span>
            <span class="hit-title">{{ hit.rule_name }}</span>
            <span class="hit-score">{{ (hit.score * 100).toFixed(1) }}%</span>
          </div>
          <div class="hit-content">{{ hit.hit_desc }}</div>
        </div>
      </div>
      <el-empty v-else-if="searched" description="未检索到相关机器规则" :image-size="60" />
    </el-card>

    <!-- 规则列表 -->
    <el-card shadow="never" class="table-card">
      <div class="table-bar">
        <el-radio-group v-model="typeFilter" size="small" @change="reload(1)">
          <el-radio-button :value="undefined">全部类型</el-radio-button>
          <el-radio-button v-for="t in stats?.by_type ?? []" :key="t.rule_type" :value="t.rule_type">
            {{ t.label }}
          </el-radio-button>
        </el-radio-group>
        <el-checkbox v-model="onlyNegative" @change="reload(1)" size="small">只看单项否决</el-checkbox>
        <el-input
          v-model="keyword"
          size="small"
          style="width: 240px"
          placeholder="规则名/编码/击中描述"
          clearable
          @keyup.enter="reload(1)"
          @clear="reload(1)"
        />
        <el-button size="small" @click="reload(1)">查询</el-button>
      </div>

      <el-table :data="rules" v-loading="loading" size="small" stripe>
        <el-table-column prop="rule_code" label="规则编码" width="150">
          <template #default="{ row }">
            <span class="code">{{ row.rule_code }}</span>
          </template>
        </el-table-column>
        <el-table-column label="类型" width="86">
          <template #default="{ row }">
            <el-tag size="small" :type="typeTagType(row.rule_type)">{{ row.rule_type_label }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="规则 / 击中描述" min-width="360">
          <template #default="{ row }">
            <div class="rule-name">
              {{ row.rule_name }}
              <el-tag v-if="row.negative" size="small" type="danger" effect="dark">否决</el-tag>
              <el-tag v-if="row.custom_flag" size="small" type="info">自定义</el-tag>
            </div>
            <div class="rule-hit">{{ row.hit_desc }}</div>
          </template>
        </el-table-column>
        <el-table-column prop="doc_type" label="文书类型编码" width="100" />
        <el-table-column label="建议分" width="120">
          <template #default="{ row }">
            <span class="muted">首页 {{ row.index_score }} / 综合 {{ row.composite_score }}</span>
          </template>
        </el-table-column>
        <el-table-column label="详情" width="70">
          <template #default="{ row }">
            <el-button link type="primary" size="small" @click="openDetail(row)">查看</el-button>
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
    </el-card>

    <el-drawer v-model="detailVisible" size="52%" :title="current?.rule_name ?? '规则详情'" destroy-on-close>
      <div v-if="current" class="detail">
        <el-descriptions :column="2" border size="small">
          <el-descriptions-item label="规则编码">
            <span class="code">{{ current.rule_code }}</span>
          </el-descriptions-item>
          <el-descriptions-item label="规则类型">{{ current.rule_type_label }}</el-descriptions-item>
          <el-descriptions-item label="文书类型编码">{{ current.doc_type ?? '—' }}</el-descriptions-item>
          <el-descriptions-item label="版本">{{ current.version ?? '—' }}</el-descriptions-item>
          <el-descriptions-item label="单项否决">
            <el-tag v-if="current.negative" size="small" type="danger">是</el-tag>
            <span v-else>否</span>
          </el-descriptions-item>
          <el-descriptions-item label="自定义规则">
            <el-tag v-if="current.custom_flag" size="small" type="info">是</el-tag>
            <span v-else>否</span>
          </el-descriptions-item>
          <el-descriptions-item label="建议首页得分">{{ current.index_score }}</el-descriptions-item>
          <el-descriptions-item label="建议综合得分">{{ current.composite_score }}</el-descriptions-item>
        </el-descriptions>
        <div class="sec-title">击中描述</div>
        <div class="sec-body">{{ current.hit_desc ?? '—' }}</div>
        <div class="sec-title">判定逻辑（前提条件 / 命中条件）</div>
        <div class="sec-body logic">{{ current.rule_description ?? '—' }}</div>
      </div>
    </el-drawer>
  </div>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import {
  fetchEngineRules,
  fetchEngineRuleStats,
  searchEngineRules,
  type EngineRuleItem,
  type EngineRuleStats,
  type EngineRuleHit,
} from '@/api/platform'

const stats = ref<EngineRuleStats | null>(null)
const statsLoading = ref(false)
const rules = ref<EngineRuleItem[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = 15
const typeFilter = ref<number | undefined>(undefined)
const onlyNegative = ref(false)
const keyword = ref('')
const loading = ref(false)

const query = ref('')
const searching = ref(false)
const searched = ref(false)
const hits = ref<EngineRuleHit[]>([])

const detailVisible = ref(false)
const current = ref<EngineRuleItem | null>(null)

const TYPE_TAG: Record<number, '' | 'success' | 'warning' | 'info' | 'danger' | 'primary'> = {
  1: 'danger',
  2: 'warning',
  3: 'success',
  4: 'primary',
  5: '',
  0: 'info',
  [-1]: 'info',
}
const typeTagType = (t: number) => TYPE_TAG[t] ?? 'info'

function toggleType(t: number) {
  typeFilter.value = typeFilter.value === t ? undefined : t
  reload(1)
}

async function loadStats() {
  statsLoading.value = true
  try {
    stats.value = await fetchEngineRuleStats()
  } finally {
    statsLoading.value = false
  }
}

async function reload(p = page.value) {
  loading.value = true
  try {
    const data = await fetchEngineRules({
      keyword: keyword.value || undefined,
      rule_type: typeFilter.value,
      negative: onlyNegative.value || undefined,
      page: p,
      page_size: pageSize,
    })
    rules.value = data.items
    total.value = data.total
    page.value = p
  } finally {
    loading.value = false
  }
}

async function doSearch() {
  const q = query.value.trim()
  if (!q) {
    ElMessage.warning('请输入检索问题')
    return
  }
  searching.value = true
  try {
    const data = await searchEngineRules(q, 8, typeFilter.value)
    hits.value = data.hits
    searched.value = true
    if (!data.hits.length) ElMessage.info('未命中，可换个问法试试')
  } finally {
    searching.value = false
  }
}

function openDetail(row: EngineRuleItem) {
  // 先置数据再开抽屉（避免表格横向滚动区点击时序导致抽屉内容空白）
  current.value = { ...row }
  detailVisible.value = true
}

onMounted(async () => {
  await Promise.all([loadStats(), reload(1)])
})
</script>

<style scoped>
.stat-row {
  display: flex;
  gap: 10px;
  margin-bottom: 14px;
  flex-wrap: wrap;
}
.stat-card {
  flex: 1;
  min-width: 100px;
  border: 1px solid #e8eef4;
  border-radius: 10px;
  padding: 10px 14px;
  text-align: center;
  background: #fff;
  cursor: pointer;
  transition: all 0.15s;
}
.stat-card:hover {
  border-color: #409eff;
}
.stat-card.active {
  border-color: #409eff;
  background: #ecf5ff;
}
.stat-card.stat-main {
  background: linear-gradient(135deg, #409eff, #2b6cb0);
  cursor: default;
}
.stat-card.stat-main .stat-num,
.stat-card.stat-main .stat-label {
  color: #fff;
}
.stat-num {
  font-size: 22px;
  font-weight: 700;
  color: #1f344d;
}
.stat-num.veto {
  color: #f56c6c;
}
.stat-label {
  font-size: 12px;
  color: #8a97a6;
  margin-top: 2px;
}
.rag-card {
  border-radius: 12px;
  margin-bottom: 14px;
}
.rag-bar {
  display: flex;
  gap: 10px;
}
.hit-list {
  margin-top: 14px;
}
.hit-item {
  border: 1px solid #e8eef4;
  border-radius: 10px;
  padding: 10px 14px;
  margin-bottom: 10px;
  background: #f8fbff;
}
.hit-head {
  display: flex;
  align-items: center;
  gap: 8px;
}
.hit-code {
  font-family: ui-monospace, Menlo, monospace;
  font-size: 12px;
  color: #2b6cb0;
  font-weight: 600;
}
.hit-title {
  font-weight: 600;
  font-size: 13.5px;
  color: #1f344d;
  flex: 1;
}
.hit-score {
  font-size: 12px;
  color: #13c2a8;
  font-weight: 600;
}
.hit-content {
  margin-top: 6px;
  font-size: 13px;
  color: #40546b;
  line-height: 1.6;
}
.table-card {
  border-radius: 12px;
}
.table-bar {
  display: flex;
  gap: 10px;
  align-items: center;
  margin-bottom: 12px;
  flex-wrap: wrap;
}
.code {
  font-family: ui-monospace, Menlo, monospace;
  font-size: 12px;
  color: #2b6cb0;
}
.rule-name {
  font-weight: 600;
  font-size: 13px;
  display: flex;
  gap: 6px;
  align-items: center;
}
.rule-hit {
  font-size: 12.5px;
  color: #5b6b7d;
  line-height: 1.6;
  margin-top: 3px;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}
.muted {
  color: #9aa7b5;
  font-size: 12px;
}
.pager {
  display: flex;
  justify-content: flex-end;
  margin-top: 12px;
}
.sec-title {
  font-weight: 600;
  font-size: 13.5px;
  color: #1f344d;
  margin: 16px 0 8px;
}
.sec-body {
  font-size: 13px;
  color: #40546b;
  line-height: 1.8;
  background: #f8fbff;
  border-radius: 8px;
  padding: 10px 12px;
}
.sec-body.logic {
  white-space: pre-wrap;
}
</style>
