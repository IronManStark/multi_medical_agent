<template>
  <el-dialog
    v-model="visible"
    title="大模型配置"
    width="780px"
    :close-on-click-modal="false"
    @closed="onClosed"
  >
    <div v-loading="loading">
      <el-alert type="info" :closable="false" class="tip">
        <template #title>
          所有模型均通过 OpenAI 兼容协议接入。正式环境可在此添加院内私有化部署的大模型
          （vLLM / Ollama / Qwen 等），保存后立即生效并写入后端 .env，无需重启服务。
          API Key 留空表示不修改原密钥。
        </template>
      </el-alert>

      <div class="form-row default-row">
        <span class="lbl">默认模型</span>
        <el-select v-model="defaultModel" placeholder="选择默认模型" style="width: 280px">
          <el-option v-for="r in rows" :key="r.name" :label="`${r.name}（${r.model}）`" :value="r.name" />
        </el-select>
      </div>

      <div v-for="(r, idx) in rows" :key="idx" class="model-block">
        <div class="block-head">
          <el-tag size="small" :type="r._hasKey ? 'success' : 'info'">
            {{ r._hasKey ? `密钥已配置 ${r._masked}` : '未配置密钥' }}
          </el-tag>
          <el-radio v-model="defaultModel" :value="r.name" size="small">设为默认</el-radio>
          <el-button
            link
            type="danger"
            size="small"
            :disabled="rows.length <= 1"
            @click="removeRow(idx)"
          >
            删除
          </el-button>
        </div>
        <el-form label-width="92px" size="small" class="model-form">
          <el-form-item label="显示名称" required>
            <el-input v-model="r.name" placeholder="如 deepseek-chat / qwen-local，同一列表内唯一" />
          </el-form-item>
          <el-form-item label="模型名称" required>
            <el-input v-model="r.model" placeholder="如 deepseek-chat / qwen3-32b / qwen2.5:7b" />
          </el-form-item>
          <el-form-item label="Base URL" required>
            <el-input v-model="r.base_url" placeholder="https://api.deepseek.com 或 http://院内IP:端口/v1" />
          </el-form-item>
          <el-form-item label="API Key">
            <el-input
              v-model="r.api_key"
              type="password"
              show-password
              :placeholder="r._hasKey ? `留空则保持 ${r._masked} 不变` : '输入 API Key（无鉴权的内网服务可留空）'"
            />
          </el-form-item>
          <el-form-item label="温度">
            <el-input-number v-model="r.temperature" :min="0" :max="2" :step="0.1" :precision="2" />
          </el-form-item>
          <el-form-item>
            <el-button :loading="r._testing" @click="testRow(idx)">
              <el-icon style="margin-right: 4px"><Connection /></el-icon>
              测试连接
            </el-button>
            <el-tag
              v-if="r._testOk === true"
              type="success"
              size="small"
            >连通成功{{ r._reply ? `：${r._reply}` : '' }}</el-tag>
            <el-tag v-else-if="r._testOk === false" type="danger" size="small" class="err-tag">
              {{ r._testErr }}
            </el-tag>
          </el-form-item>
        </el-form>
      </div>

      <el-button class="add-btn" size="small" @click="addRow('custom')">
        <el-icon style="margin-right: 4px"><Plus /></el-icon>添加模型
      </el-button>
      <el-dropdown trigger="click" @command="addRow" class="add-tpl">
        <el-button size="small" type="primary" plain>
          从模板添加<el-icon style="margin-left: 4px"><ArrowDown /></el-icon>
        </el-button>
        <template #dropdown>
          <el-dropdown-menu>
            <el-dropdown-item command="deepseek">DeepSeek 云端</el-dropdown-item>
            <el-dropdown-item command="private">院内私有化（OpenAI 兼容）</el-dropdown-item>
            <el-dropdown-item command="custom">空白模型</el-dropdown-item>
          </el-dropdown-menu>
        </template>
      </el-dropdown>
    </div>

    <template #footer>
      <el-button @click="visible = false">取消</el-button>
      <el-button type="primary" :loading="saving" @click="save">保存并生效</el-button>
    </template>
  </el-dialog>
</template>

<script setup lang="ts">
import { ref } from 'vue'
import { ElMessage } from 'element-plus'
import {
  fetchLlmConfig,
  testLlmConnection,
  updateLlmConfig,
  type LlmModelConfig,
} from '@/api/platform'

interface ModelRow extends LlmModelConfig {
  _hasKey: boolean
  _masked: string
  _testing?: boolean
  _testOk?: boolean
  _reply?: string
  _testErr?: string
}

const emit = defineEmits<{ saved: [] }>()

const visible = ref(false)
const loading = ref(false)
const saving = ref(false)
const rows = ref<ModelRow[]>([])
const defaultModel = ref('')

const TEMPLATES: Record<string, Partial<LlmModelConfig>> = {
  deepseek: {
    name: 'deepseek-chat',
    model: 'deepseek-chat',
    base_url: 'https://api.deepseek.com',
    temperature: 0.2,
  },
  private: {
    name: 'qwen-local',
    model: 'qwen3-32b',
    base_url: 'http://院内IP:端口/v1',
    temperature: 0.2,
  },
  custom: {
    name: '',
    model: '',
    base_url: '',
    temperature: 0.2,
  },
}

async function open() {
  visible.value = true
  loading.value = true
  try {
    const cfg = await fetchLlmConfig()
    rows.value = cfg.models.map((m) => ({
      name: m.name,
      model: m.model,
      base_url: m.base_url,
      api_key: '',
      temperature: m.temperature,
      _hasKey: m.has_key,
      _masked: m.api_key_masked,
    }))
    defaultModel.value = cfg.default_model
  } finally {
    loading.value = false
  }
}

function addRow(tpl: string) {
  const t = TEMPLATES[tpl] ?? TEMPLATES.custom
  rows.value.push({
    name: t.name ?? '',
    model: t.model ?? '',
    base_url: t.base_url ?? '',
    api_key: '',
    temperature: t.temperature ?? 0.2,
    _hasKey: false,
    _masked: '',
  })
}

function removeRow(idx: number) {
  const removed = rows.value.splice(idx, 1)[0]
  if (defaultModel.value === removed.name) {
    defaultModel.value = rows.value[0]?.name ?? ''
  }
}

async function testRow(idx: number) {
  const r = rows.value[idx]
  if (!r.name || !r.model || !r.base_url) {
    ElMessage.warning('请先填写显示名称、模型名称、Base URL')
    return
  }
  r._testing = true
  r._testOk = undefined
  try {
    const res = await testLlmConnection({
      name: r.name,
      model: r.model,
      base_url: r.base_url,
      api_key: r.api_key,
      temperature: r.temperature,
    })
    r._testOk = res.ok
    r._reply = res.reply
    r._testErr = res.error
  } finally {
    r._testing = false
  }
}

function validate(): string | null {
  if (!rows.value.length) return '至少保留一个模型'
  if (!defaultModel.value) return '请选择默认模型'
  const names = new Set<string>()
  for (const r of rows.value) {
    if (!r.name.trim()) return '存在未填写显示名称的模型'
    if (names.has(r.name.trim())) return `显示名称重复：${r.name}`
    names.add(r.name.trim())
    if (!r.model.trim()) return `[${r.name}] 模型名称不能为空`
    if (!/^https?:\/\//.test(r.base_url.trim()))
      return `[${r.name}] Base URL 必须以 http:// 或 https:// 开头`
  }
  if (!names.has(defaultModel.value)) return '默认模型不在模型列表中'
  return null
}

async function save() {
  const err = validate()
  if (err) {
    ElMessage.warning(err)
    return
  }
  saving.value = true
  try {
    await updateLlmConfig({
      default_model: defaultModel.value,
      models: rows.value.map((r) => ({
        name: r.name.trim(),
        model: r.model.trim(),
        base_url: r.base_url.trim(),
        api_key: r.api_key,
        temperature: r.temperature,
      })),
    })
    ElMessage.success('大模型配置已保存并立即生效')
    visible.value = false
    emit('saved')
  } catch (e: unknown) {
    const detail = (e as { response?: { data?: { detail?: string } } })?.response?.data?.detail
    ElMessage.error(detail || '保存失败')
  } finally {
    saving.value = false
  }
}

function onClosed() {
  rows.value = []
  defaultModel.value = ''
}

defineExpose({ open })
</script>

<style scoped>
.tip {
  margin-bottom: 14px;
  background: #ecf5ff;
  border: 1px solid #d9ecff;
}
.tip :deep(.el-alert__title) {
  color: #3a6ea5;
  line-height: 1.7;
}
.default-row {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-bottom: 14px;
}
.lbl {
  font-size: 13.5px;
  font-weight: 600;
  color: #1f344d;
}
.model-block {
  border: 1px solid #e3eaf2;
  border-radius: 10px;
  padding: 12px 14px 0;
  margin-bottom: 12px;
  background: #fbfdff;
}
.block-head {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-bottom: 8px;
}
.model-form {
  margin-top: 4px;
}
.add-btn {
  margin-right: 10px;
}
.add-tpl {
  vertical-align: middle;
}
.err-tag {
  max-width: 380px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
</style>
