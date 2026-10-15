<template>
  <div class="kb-page">
    <header class="kb-header">
      <div>
        <div class="kb-title">
          <el-icon><Collection /></el-icon>
          <span>质控知识库</span>
        </div>
        <div class="kb-sub">
          人工规范条文 + 引擎预置机器规则 · Milvus 双集合向量检索（bge-small-zh / 512 维）
        </div>
      </div>
    </header>

    <el-tabs v-model="activeTab" class="kb-tabs">
      <el-tab-pane name="regulations">
        <template #label>
          <span class="tab-label"><el-icon><Document /></el-icon>规范条文（人工规范）</span>
        </template>

        <div class="tab-toolbar">
          <el-button-group>
            <el-button v-for="g in sources" :key="g.source" size="small" round>
              {{ g.label }}：{{ g.versions.reduce((s, v) => s + v.count, 0) }}
            </el-button>
          </el-button-group>
        </div>

    <!-- RAG 语义检索 -->
    <el-card shadow="never" class="rag-card">
      <div class="rag-bar">
        <el-input
          v-model="query"
          placeholder="用自然语言检索规范，例如：抢救记录多长时间内补记？"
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
            <el-tag size="small" :type="severityType(hit.rule_id)" effect="plain">
              {{ sourceLabel(hit.source) }}
            </el-tag>
            <span class="hit-title">{{ hit.title }}</span>
            <span class="hit-score">相似度 {{ (hit.score * 100).toFixed(1) }}%</span>
          </div>
          <div class="hit-content">{{ hit.content }}</div>
          <div class="hit-version">版本：{{ hit.version }}</div>
        </div>
      </div>
      <el-empty v-else-if="searched" description="未检索到相关条文" :image-size="60" />
    </el-card>

    <!-- 条文库列表 -->
    <el-card shadow="never" class="table-card">
      <div class="table-bar">
        <el-radio-group v-model="sourceFilter" size="small" @change="reload(1)">
          <el-radio-button value="">全部来源</el-radio-button>
          <el-radio-button value="writing_basic">病历书写基本规范</el-radio-button>
          <el-radio-button value="zhejiang_score">浙江评分表</el-radio-button>
          <el-radio-button value="national_emr">国家电子病历规范</el-radio-button>
          <el-radio-button value="hospital_internal">院内规则</el-radio-button>
        </el-radio-group>
        <el-input
          v-model="keyword"
          size="small"
          style="width: 240px"
          placeholder="标题/内容关键词"
          clearable
          @keyup.enter="reload(1)"
          @clear="reload(1)"
        />
        <el-button size="small" @click="reload(1)">查询</el-button>
      </div>

      <el-table :data="rules" v-loading="loading" size="small" stripe>
        <el-table-column prop="rule_code" label="编码" width="120" />
        <el-table-column label="来源/版本" width="200">
          <template #default="{ row }">
            <div>{{ row.source_label }}</div>
            <div class="muted">{{ row.version }}</div>
          </template>
        </el-table-column>
        <el-table-column label="条文" min-width="320">
          <template #default="{ row }">
            <div class="rule-title">
              {{ row.title }}
              <el-tag v-if="row.need_confirm" size="small" type="warning">待核对</el-tag>
              <el-tag v-if="!row.embedded" size="small" type="info">未向量化</el-tag>
            </div>
            <div class="rule-content">{{ row.content }}</div>
          </template>
        </el-table-column>
        <el-table-column label="等级" width="70">
          <template #default="{ row }">
            <el-tag :type="row.severity === 'A' ? 'danger' : row.severity === 'B' ? 'warning' : 'info'" size="small">
              {{ row.severity }}
            </el-tag>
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
      </el-tab-pane>

      <el-tab-pane name="engine_rules" lazy>
        <template #label>
          <span class="tab-label"><el-icon><Cpu /></el-icon>引擎规则（机器判定）</span>
        </template>
        <EngineRulesPanel />
      </el-tab-pane>
    </el-tabs>
  </div>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import {
  fetchRules,
  fetchRuleSources,
  searchKnowledge,
  type RagHit,
  type RuleItem,
  type SourceGroup,
} from '@/api/platform'
import EngineRulesPanel from '@/components/EngineRulesPanel.vue'

const activeTab = ref('regulations')

const SOURCE_LABELS: Record<string, string> = {
  writing_basic: '病历书写基本规范',
  zhejiang_score: '浙江省评分表',
  national_emr: '国家电子病历规范',
  hospital_internal: '院内规则',
}
const sourceLabel = (s: string) => SOURCE_LABELS[s] ?? s
const severityType = (ruleId: string) =>
  ruleId.startsWith('writing_basic') || ruleId.startsWith('national') ? 'success' : 'warning'

const sources = ref<SourceGroup[]>([])
const rules = ref<RuleItem[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = 10
const sourceFilter = ref('')
const keyword = ref('')
const loading = ref(false)

const query = ref('')
const searching = ref(false)
const searched = ref(false)
const hits = ref<RagHit[]>([])

async function reload(p = page.value) {
  loading.value = true
  try {
    const data = await fetchRules({
      source: sourceFilter.value || undefined,
      keyword: keyword.value || undefined,
      page: p,
      page_size: pageSize,
    })
    rules.value = data.items
    total.value = data.total
    page.value = data.page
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
    const data = await searchKnowledge(q, 8)
    hits.value = data.hits
    searched.value = true
    if (!data.hits.length) ElMessage.info('未命中，可换个问法试试')
  } finally {
    searching.value = false
  }
}

onMounted(async () => {
  sources.value = await fetchRuleSources()
  await reload(1)
})
</script>

<style scoped>
.kb-page {
  height: 100vh;
  padding: 20px 28px;
  overflow-y: auto;
}
.kb-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 16px;
}
.kb-title {
  font-size: 18px;
  font-weight: 700;
  color: #1f344d;
  display: flex;
  align-items: center;
  gap: 8px;
}
.kb-sub {
  font-size: 12px;
  color: #8a97a6;
  margin-top: 4px;
}
.kb-tabs {
  margin-top: -4px;
}
.tab-label {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  font-size: 14px;
}
.tab-toolbar {
  margin-bottom: 12px;
}
.rag-card {
  border-radius: 12px;
  margin-bottom: 16px;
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
  padding: 12px 14px;
  margin-bottom: 10px;
  background: #f8fbff;
}
.hit-head {
  display: flex;
  align-items: center;
  gap: 10px;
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
  margin-top: 8px;
  font-size: 13px;
  line-height: 1.7;
  color: #40546b;
}
.hit-version {
  margin-top: 6px;
  font-size: 12px;
  color: #9aa7b5;
}
.table-card {
  border-radius: 12px;
}
.table-bar {
  display: flex;
  gap: 10px;
  align-items: center;
  margin-bottom: 12px;
}
.rule-title {
  font-weight: 600;
  font-size: 13px;
  display: flex;
  gap: 6px;
  align-items: center;
}
.rule-content {
  font-size: 12.5px;
  color: #5b6b7d;
  line-height: 1.6;
  margin-top: 4px;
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
</style>
