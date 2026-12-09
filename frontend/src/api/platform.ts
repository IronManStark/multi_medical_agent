import http from './http'

export interface AgentInfo {
  agent_id: string
  name: string
  description: string
  enabled: boolean
}

export interface ModelInfo {
  name: string
  model: string
  base_url: string
  configured: boolean
  has_key?: boolean
  is_default?: boolean
}

// ========== LLM 配置管理 ==========
export interface LlmModelConfig {
  name: string
  model: string
  base_url: string
  api_key?: string
  temperature: number
}

export interface LlmModelConfigView {
  name: string
  model: string
  base_url: string
  api_key_masked: string
  has_key: boolean
  temperature: number
}

export interface LlmConfig {
  default_model: string
  models: LlmModelConfigView[]
}

export interface LlmTestResult {
  ok: boolean
  reply?: string
  error?: string
}

export const fetchLlmConfig = () =>
  http.get<unknown, LlmConfig>('/meta/llm-config')

export const updateLlmConfig = (payload: { default_model: string; models: LlmModelConfig[] }) =>
  http.put<unknown, LlmConfig>('/meta/llm-config', payload)

export const testLlmConnection = (payload: LlmModelConfig) =>
  http.post<unknown, LlmTestResult>('/meta/llm-config/test', payload)

export interface HealthReport {
  app: string
  components: Record<
    string,
    {
      status: string
      version?: string
      detail?: string
      database?: string
      admissions?: number
      medicines?: number
      [k: string]: unknown
    }
  >
}

export interface ChatEvent {
  type: 'token' | 'done' | 'error'
  data: unknown
}

export interface RuleItem {
  id: number
  rule_code: string
  source: string
  source_label: string
  version: string
  chapter: string | null
  title: string
  content: string
  severity: string | null
  score_weight: number | null
  check_dimension: string | null
  need_confirm: boolean
  active: boolean
  embedded: boolean
}

export interface RulePage {
  total: number
  page: number
  page_size: number
  items: RuleItem[]
}

export interface SourceGroup {
  source: string
  label: string
  versions: { version: string; count: number }[]
}

export interface RagHit {
  rule_id: string
  source: string
  version: string
  title: string
  content: string
  score: number
}

export const fetchAgents = () => http.get<unknown, AgentInfo[]>('/meta/agents')
export const fetchModels = () => http.get<unknown, ModelInfo[]>('/meta/models')
export const fetchHealth = () => http.get<unknown, HealthReport>('/health')

// ========== 药品知识库向量同步（medicine_kb / Milvus） ==========
export interface MedicineKbStatus {
  mysql_total: number
  milvus_total: number
  embed_ready: boolean
  sync: {
    running: boolean
    total: number
    done: number
    started_at: string | null
    finished_at: string | null
    elapsed_seconds: number | null
    error: string | null
  }
}

export const fetchMedicineKbStatus = () =>
  http.get<unknown, MedicineKbStatus>('/medicine-kb/status')
export const triggerMedicineKbSync = () =>
  http.post<unknown, { started: boolean; reason?: string }>('/medicine-kb/sync')

// ========== 智能问诊诊疗知识库（clin_* 表 / clin_disease_kb / clin_guideline_kb） ==========
export interface ConsultKbStatus {
  mysql: {
    departments: number
    red_flags: number
    symptom_routes: number
    templates: number
    diseases: number
  }
  milvus_disease_total: number
  milvus_guideline_total: number
  disease_sync: {
    running: boolean
    total: number
    done: number
    started_at: string | null
    finished_at: string | null
    elapsed_seconds: number | null
    error: string | null
  }
}

export const fetchConsultKbStatus = () =>
  http.get<unknown, ConsultKbStatus>('/consult-kb/status')
export const triggerConsultDiseaseSync = () =>
  http.post<unknown, { started: boolean; reason?: string }>('/consult-kb/disease-sync')
export const reloadConsultRules = () =>
  http.post<unknown, { ok: boolean }>('/consult-kb/reload-rules')

export const fetchRules = (params: {
  source?: string
  keyword?: string
  need_confirm?: boolean
  page?: number
  page_size?: number
}) => http.get<unknown, RulePage>('/knowledge/rules', { params })

export const fetchRuleSources = () => http.get<unknown, SourceGroup[]>('/knowledge/sources')

export const searchKnowledge = (q: string, top_k = 5) =>
  http.get<unknown, { query: string; total: number; hits: RagHit[] }>('/knowledge/search', {
    params: { q, top_k },
  })

// ========== 质控引擎机器规则（qc_rule / qc_engine_rules 集合） ==========
export interface EngineRuleItem {
  rule_code: string
  rule_name: string
  rule_type: number
  rule_type_label: string
  doc_type: string | null
  use_case: number | null
  category: number | null
  hit_desc: string | null
  rule_description: string | null
  negative: boolean
  custom_flag: boolean
  index_score: number
  composite_score: number
  version: string | null
}

export interface EngineRuleStats {
  total: number
  by_type: { rule_type: number; label: string; count: number }[]
  negative_count: number
  custom_count: number
  doc_types: { doc_type: string; count: number }[]
  milvus_entities: number
}

export interface EngineRuleHit extends EngineRuleItem {
  content: string
  score: number
}

export const fetchEngineRules = (params: {
  keyword?: string
  rule_type?: number
  doc_type?: string
  negative?: boolean
  custom_flag?: boolean
  page?: number
  page_size?: number
}) => http.get<unknown, { total: number; items: EngineRuleItem[] }>('/engine-rules', { params })

export const fetchEngineRuleStats = () =>
  http.get<unknown, EngineRuleStats>('/engine-rules/stats')

export const searchEngineRules = (q: string, top_k = 5, rule_type?: number) =>
  http.get<unknown, { query: string; total: number; hits: EngineRuleHit[] }>(
    '/engine-rules/search',
    { params: { q, top_k, rule_type } },
  )

export interface AdmissionInfo {
  visit_no: string
  chart_no: string | null
  patient_name: string | null
  sex: string | null
  age: string | null
  in_times: number | null
  admit_time: string | null
  discharge_time: string | null
  department: string | null
  ward: string | null
  bed: string | null
  attending_doctor: string | null
  inhospital_status: string | null
  surgical_patient: boolean | null
  document_count: number
}

export interface DeadlineFinding {
  severity: string
  rule_code: string | null
  type: string
  doc_name: string
  case_time: string | null
  message: string
}

export interface VisitBundle {
  found?: boolean
  visit: AdmissionInfo
  document_total: number
  category_summary: Record<string, number>
  deadline_findings: DeadlineFinding[]
}

export const searchAdmissions = (keyword: string) =>
  http.get<unknown, { total: number; items: AdmissionInfo[] }>('/his/search', {
    params: { keyword },
  })

export const fetchVisitBundle = (visitNo: string) =>
  http.get<unknown, VisitBundle>(`/his/visit/${visitNo}/bundle`)

export interface QcReportSummary {
  id: number
  report_uuid: string
  visit_no: string
  patient_name: string | null
  department: string | null
  document_total: number | null
  score: number
  grade: string
  veto: boolean
  summary: string | null
  model_used: string | null
  created_at: string | null
}

export interface QcReportDetail extends QcReportSummary {
  chart_no: string | null
  admit_time: string | null
  discharge_time: string | null
  report_md: string
  plan: { dimensions?: { name: string }[]; case_flags?: string[] } | null
  findings: {
    source: string
    severity: string
    rule_code: string | null
    dimension: string | null
    doc_name: string | null
    title: string | null
    detail: string | null
    suggestion: string | null
    deduction: number
    veto: boolean
  }[]
}

export const fetchReports = (params: { visit_no?: string; page?: number; page_size?: number }) =>
  http.get<unknown, { total: number; items: QcReportSummary[] }>('/qc-reports', { params })

export const fetchReportDetail = (uuid: string) =>
  http.get<unknown, QcReportDetail>(`/qc-reports/${uuid}`)

export const openChatSession = (agentId: string, visitNo?: string | null) =>
  http.post<unknown, { session_uuid: string; agent_id: string; visit_no: string | null }>(
    '/chat/sessions',
    {
      agent_id: agentId,
      visit_no: visitNo || null,
    },
  )

// ========== 体检报告上传与解析 ==========
export interface PhysicalReportMeta {
  report_uuid: string
  file_name: string
  file_type: string
  file_size: number
  parser: string
  page_count: number
  ocr_pages: number
  warnings: string[]
  char_count: number
  text_preview: string
  abnormal_count?: number
  indicators?: ReportIndicator[]
  has_analysis?: boolean
}

export interface ReportIndicator {
  name: string
  value: string
  unit?: string
  reference?: string
  group?: string
  status: 'high' | 'low' | 'abnormal' | 'normal' | 'unknown'
  ref_low?: number | null
  ref_high?: number | null
  ref_source?: string | null
  clinical_note?: string | null
}

export interface ReportSummary {
  file_name: string
  parser: string
  total: number
  abnormal_count: number
  abnormal: ReportIndicator[]
  indicators: ReportIndicator[]
}

export async function uploadPhysicalReport(
  file: File,
  onProgress?: (percent: number) => void,
): Promise<PhysicalReportMeta> {
  const form = new FormData()
  form.append('file', file)
  // 上传与 OCR 可能较慢，使用 XHR 以支持进度回调
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest()
    xhr.open('POST', '/api/v1/physical-reports/upload')
    xhr.upload.onprogress = (e) => {
      if (e.lengthComputable && onProgress) onProgress(Math.round((e.loaded / e.total) * 80))
    }
    xhr.onload = () => {
      onProgress?.(100)
      try {
        const body = JSON.parse(xhr.responseText)
        if (xhr.status >= 200 && xhr.status < 300 && body.code === 0) resolve(body.data)
        else reject(new Error(body.detail || body.message || `HTTP ${xhr.status}`))
      } catch {
        reject(new Error(`上传响应解析失败（HTTP ${xhr.status}）`))
      }
    }
    xhr.onerror = () => reject(new Error('网络错误，上传失败'))
    xhr.send(form)
  })
}

export const fetchPhysicalReport = (uuid: string) =>
  http.get<unknown, PhysicalReportMeta>(`/physical-reports/${uuid}`)

/**
 * SSE 流式对话：fetch + ReadableStream 逐块解析 text/event-stream。
 */
export async function streamChat(
  params: {
    session_uuid: string
    message: string
    model_name?: string | null
    visit_no?: string | null
    report_id?: string | null
  },
  handlers: {
    onToken: (chunk: string) => void
    onDone: (meta: unknown) => void
    onError: (msg: string) => void
  },
  signal?: AbortSignal,
) {
  const token = localStorage.getItem('auth_token')
  const headers: Record<string, string> = { 'Content-Type': 'application/json' }
  if (token) headers['Authorization'] = `Bearer ${token}`

  const resp = await fetch('/api/v1/chat/stream', {
    method: 'POST',
    headers,
    body: JSON.stringify(params),
    signal,
  })
  if (resp.status === 401) {
    localStorage.removeItem('auth_token')
    handlers.onError('登录已过期，请重新登录')
    window.location.href = '/login'
    return
  }
  if (!resp.ok || !resp.body) {
    handlers.onError(`HTTP ${resp.status}`)
    return
  }

  const reader = resp.body.getReader()
  const decoder = new TextDecoder('utf-8')
  let buffer = ''

  while (true) {
    const { done, value } = await reader.read()
    if (done) break
    buffer += decoder.decode(value, { stream: true })
    const parts = buffer.split('\n\n')
    buffer = parts.pop() ?? ''
    for (const part of parts) {
      const line = part.trim()
      if (!line.startsWith('data:')) continue
      const payload = line.slice(5).trim()
      if (!payload) continue
      const evt = JSON.parse(payload) as ChatEvent
      if (evt.type === 'token') handlers.onToken(evt.data as string)
      else if (evt.type === 'done') handlers.onDone(evt.data)
      else if (evt.type === 'error') handlers.onError(evt.data as string)
    }
  }
}
