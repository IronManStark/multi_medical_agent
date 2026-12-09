import { defineStore } from 'pinia'
import { ElMessage } from 'element-plus'
import {
  fetchAgents,
  fetchModels,
  openChatSession,
  streamChat,
  type AdmissionInfo,
  type AgentInfo,
  type ModelInfo,
  type PhysicalReportMeta,
} from '@/api/platform'
import { useAuthStore } from '@/stores/auth'

export interface ChatMessage {
  role: 'user' | 'assistant'
  content: string
  streaming?: boolean
  error?: boolean
  meta?: ChatDoneMeta
}

/** done 事件回传的结构化元信息（各 Agent 字段不同，全部可选） */
export interface ChatDoneMeta {
  agent_id?: string
  intent?: string
  model_used?: string
  medicine_refs?: { entity_id: string; medicine: string; match?: string; score?: number }[]
  // 智能问诊
  consult_stage?: 'emergency' | 'followup' | 'assessment'
  urgency?: 'emergency' | 'urgent' | 'outpatient' | 'observe' | null
  red_flags?: { rule_code: string; title: string; level: string; advice?: string; dept_hint?: string }[]
  departments?: { dept_code?: string; name: string; reason?: string }[]
  differential?: { disease: string; likelihood: string; basis?: string; dept?: string }[]
  profile_summary?: { field: string; label: string; value: string }[]
  follow_up_question?: string | null
  // 体检报告
  report_uuid?: string
  report_name?: string
  report_summary?: {
    file_name: string
    parser: string
    total: number
    abnormal_count: number
    abnormal: unknown[]
    indicators: unknown[]
  }
  [key: string]: unknown
}

const AGENT_GREETING: Record<string, string> = {
  medication_advisor:
    '我是用药咨询助手，答案严格依据药品说明书知识库。可以这样问我：\n' +
    '· 指定药品怎么用：「阿莫西林胶囊怎么吃？一天几次？」「达芙通有什么禁忌？」\n' +
    '· 按疾病问药：「急性咽炎可以用什么药？」「幽门螺杆菌感染吃什么药？」\n' +
    '· 多轮追问：「那它有什么副作用？」（自动承接上一轮的药品）',
  smart_consultation:
    '我是智能问诊助手，会像门诊医生一样先简单问你几个问题，再给出可能方向、就诊科室和检查建议。\n' +
    '请直接描述你的不舒服，例如：「拉肚子两天了，肚子一阵一阵疼」「发烧三天反复不退」。\n' +
    '提示：我不能替代医生面诊、不开处方；若出现胸痛、呼吸困难、意识不清等急症信号请立即拨打 120。',
  physical_report:
    '我是体检报告解读助手。请点击上方「上传体检报告」，支持 PDF、Word(.docx)、Excel(.xlsx)、' +
    'JPG/PNG 照片和 TXT 文本。\n上传成功后点击「解读这份报告」，我会逐项标注异常指标并给出通俗解释、' +
    '复查与就医建议；解读完后你还可以针对报告继续提问。\n提示：解读仅供健康参考，不能替代医生面诊。',
}

const AGENT_PLACEHOLDER: Record<string, string> = {
  medication_advisor: '输入药品名咨询用法用量/禁忌/副作用，或描述疾病症状询问可用药品…',
  smart_consultation: '描述你的症状、持续时间和伴随情况，开始智能问诊…',
  physical_report: '先在上方上传报告，解读后可继续追问，例如「甘油三酯偏高要注意什么？」',
}

interface ChatState {
  agents: AgentInfo[]
  models: ModelInfo[]
  activeAgentId: string
  activeModelName: string
  sessionUuid: string
  messages: ChatMessage[]
  sending: boolean
  booted: boolean
  boundVisit: AdmissionInfo | null
  boundReport: PhysicalReportMeta | null
}

export const useChatStore = defineStore('chat', {
  state: (): ChatState => ({
    agents: [],
    models: [],
    activeAgentId: 'record_qc',
    activeModelName: 'main',
    sessionUuid: '',
    messages: [],
    sending: false,
    booted: false,
    boundVisit: null,
    boundReport: null,
  }),

  getters: {
    activeAgent(state): AgentInfo | undefined {
      return state.agents.find((a) => a.agent_id === state.activeAgentId)
    },
    /** 当前 Agent 的输入框占位提示 */
    inputPlaceholder(): string {
      return (
        AGENT_PLACEHOLDER[this.activeAgentId]
        ?? '描述本次质检需求，或输入住院号发起住院级整份病历质检…'
      )
    },
    /** 用药咨询等非质检 Agent 不需要绑定 HIS 住院 */
    needsVisitBinding(): boolean {
      return this.activeAgentId === 'record_qc'
    },
  },
  actions: {
    /** 拉取 Agent / 模型清单，并建立首个会话 */
    async boot() {
      if (this.booted) return
      const [agents, models] = await Promise.all([fetchAgents(), fetchModels()])
      this.agents = agents
      this.models = models
      // 默认选中「第一个当前用户有权限的 enabled Agent」（admin 拥有全部权限）
      const auth = useAuthStore()
      const allowed = agents.filter(
        (a) => a.enabled && auth.hasMenu(`agent_${a.agent_id}`),
      )
      const first = allowed[0] ?? agents.find((a) => a.enabled) ?? agents[0]
      if (first) this.activeAgentId = first.agent_id
      this._applyDefaultModel(models)
      await this.startFreshSession()
      this.booted = true
    },

    /**
     * 重新拉取模型清单（在「基础设施状态」页修改 LLM 配置后进入对话页时调用）。
     * - 当前选中模型仍存在：保留用户选择；
     * - 当前模型已被删除：回落到后端配置的默认模型（或第一个可用模型）。
     */
    async refreshModels() {
      const models = await fetchModels()
      this.models = models
      const stillExists = models.some((m) => m.name === this.activeModelName)
      if (!stillExists) this._applyDefaultModel(models)
    },

    /** 按后端默认模型（is_default）选择，其次第一个已配置模型 */
    _applyDefaultModel(models: ModelInfo[]) {
      const target = models.find((m) => m.is_default && m.configured)
        ?? models.find((m) => m.is_default)
        ?? models.find((m) => m.configured)
        ?? models[0]
      if (target) this.activeModelName = target.name
    },

    async switchAgent(agentId: string): Promise<boolean> {
      const target = this.agents.find((a) => a.agent_id === agentId)
      if (!target) return false
      if (!target.enabled) {
        ElMessage.warning(`「${target.name}」尚未上线，敬请期待`)
        return false
      }
      if (this.sending) return false
      this.activeAgentId = agentId
      // 切换 Agent 时清空住院/报告绑定
      this.boundVisit = null
      this.boundReport = null
      await this.startFreshSession()
      return true
    },

    /** 绑定一次住院（患者+一次住院），并以该上下文新建会话 */
    async bindVisit(visit: AdmissionInfo) {
      if (this.sending) return
      this.boundVisit = visit
      await this.startFreshSession()
      ElMessage.success(`已绑定住院：${visit.patient_name} ${visit.visit_no}`)
    },

    clearVisitBinding() {
      if (this.sending) return
      this.boundVisit = null
      this.startFreshSession()
    },

    /** 绑定已上传的体检报告（不自动开会话，等用户点"解读这份报告"） */
    bindReport(report: PhysicalReportMeta) {
      this.boundReport = report
      ElMessage.success(`报告上传解析成功：${report.file_name}（${report.char_count} 字）`)
    },

    clearReportBinding() {
      if (this.sending) return
      this.boundReport = null
    },

    async startFreshSession() {
      const agentId = this.activeAgentId
      const session = await openChatSession(
        agentId,
        this.needsVisitBinding ? this.boundVisit?.visit_no : undefined,
      )
      this.sessionUuid = session.session_uuid
      const customGreeting = AGENT_GREETING[agentId]
      const greeting = this.boundVisit && this.needsVisitBinding
        ? `已绑定住院质检对象：${this.boundVisit.patient_name}（${this.boundVisit.sex}，${this.boundVisit.age}），` +
          `住院号 ${this.boundVisit.visit_no}，${this.boundVisit.department}，` +
          `共 ${this.boundVisit.document_count} 份文书。\n请直接下达质检指令，例如：对整份病历做质量检查。`
        : (customGreeting
          ?? (this.activeAgent?.description ?? '') +
            '\n\n可先在上方检索并绑定一次住院（住院号/姓名），再以「患者+一次住院」为范围发起质检。')
      this.messages = [{ role: 'assistant', content: greeting }]
    },

    /** 发送用户问题并消费 SSE 流 */
    async dispatchQuestion(text: string) {
      const content = text.trim()
      if (!content || this.sending) return
      const active = this.models.find((m) => m.name === this.activeModelName)
      if (active && !active.configured) {
        ElMessage.warning(`模型「${this.activeModelName}」未配置 API Key，请切换其他模型或先到基础设施状态页配置`)
        return
      }
      this.sending = true
      this.messages.push({ role: 'user', content })
      this.messages.push({ role: 'assistant', content: '', streaming: true })
      const replyIndex = this.messages.length - 1

      const touch = () => this.messages[replyIndex]
      try {
        await streamChat(
          {
            session_uuid: this.sessionUuid,
            message: content,
            model_name: this.activeModelName,
            visit_no: this.needsVisitBinding ? this.boundVisit?.visit_no : undefined,
            report_id: this.activeAgentId === 'physical_report'
              ? this.boundReport?.report_uuid
              : undefined,
          },
          {
            onToken: (chunk) => {
              touch().content += chunk
            },
            onDone: (meta) => {
              touch().meta = meta as ChatDoneMeta
            },
            onError: (msg) => {
              touch().error = true
              touch().content = `处理出错：${msg}`
            },
          },
        )
      } catch (err) {
        touch().error = true
        touch().content = `请求失败：${(err as Error).message}`
      } finally {
        touch().streaming = false
        this.sending = false
      }
    },
  },
})
