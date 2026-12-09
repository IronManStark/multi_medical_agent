"""ReAct 节点：让 LLM 通过 function calling 自主调用 HIS 工具。

循环（经典 Reason+Act）：
  Thought（模型判断缺什么信息）
    → Action（tool_calls：检索住院/取住院概况/列文书/取文书正文）
    → Observation（函数返回 JSON，以 ToolMessage 回填）
    → 再 Thought … 直到信息足够或达到步数上限
退出后产出：自然语言小结 react_summary、结构化轨迹 react_trace、解析出的 visit_no。
"""
import json
import logging

from langchain_core.messages import HumanMessage, SystemMessage, ToolMessage

from app.agents.record_qc.state import QcGraphState
from app.llm.factory import build_chat_model
from app.tools.registry import invoke_tool, langchain_tool_specs

logger = logging.getLogger(__name__)

MAX_TOOL_STEPS = 4

REACT_SYSTEM_PROMPT = """你是病历质检 Agent 的"信息收集"环节，采用 ReAct 方式工作：
先判断完成用户任务还缺什么临床信息，再决定调用哪个函数获取，
拿到结果后继续判断，信息足够即停止调用。

可用函数（HIS 只读）：
- search_his_admission(keyword)：用户给出住院号/病案号/姓名但上下文没有绑定住院时，用它检索候选住院；
- fetch_admission_overview(visit_no)：获取一次住院基本信息；
- list_admission_documents(visit_no)：获取该次住院全部文书清单（类别、书写时间、提交状态、正文字数）；
- get_document_content(visit_no, med_record_id)：仅当需要查看某份文书原文时调用。

规则（严格遵守）：
1. 【已绑定住院号】时：禁止调用任何函数，直接用一句话确认
   "已绑定该住院，将基于其全部文书质检"并结束；后续数据由系统自动聚合；
2. 未绑定住院号、且用户消息里给出了住院号/姓名时：最多调用 search_his_admission 一次；
   恰好 1 个候选时再调用 list_admission_documents 一次确认文书数即可，不要逐个 get_document_content（正文由系统加载）；
   多个候选时不要猜测，列出候选让用户确认；
3. 上下文已有的信息绝不重复查询；单轮工具调用总次数不超过 3 次；
4. 用户只问规范条文、无需临床数据时，不调用任何函数；
5. 最终用一段简短中文小结：解析到的住院号、患者、文书概况，或需要用户补充什么。不要编造数据。"""


def _tool_specs():
    # 仅暴露临床/HIS 类函数
    return [s for s in langchain_tool_specs()]


async def react_tools_node(state: QcGraphState) -> dict:
    # 已显式绑定住院：无需 ReAct 调数（bundle 由后续聚合节点统一加载）
    if state.get("visit_no"):
        return {
            "react_trace": [],
            "react_summary": f"已绑定住院号 {state['visit_no']}，跳过工具调用",
            "resolved_visit_no": state["visit_no"],
        }

    model_name = state.get("model_name")
    llm = build_chat_model(model_name, temperature=0)
    if llm is None:
        return {"react_trace": [], "react_summary": None, "resolved_visit_no": None}

    history = state.get("history_messages") or []
    scratch: list = []
    trace: list[dict] = []
    final_text: str | None = None
    resolved_visit_no: str | None = None

    messages = [
        SystemMessage(content=REACT_SYSTEM_PROMPT),
        *history[-6:],
        HumanMessage(
            content=(
                f"用户请求：{state.get('user_input', '')}\n"
                f"已绑定住院号(visit_no)：{state.get('visit_no') or '无'}"
            )
        ),
    ]

    for step in range(MAX_TOOL_STEPS):
        try:
            ai = await llm.bind_tools(_tool_specs()).ainvoke(messages + scratch)
        except Exception as exc:  # noqa: BLE001
            logger.warning("ReAct 模型调用失败: %s", exc)
            break

        tool_calls = getattr(ai, "tool_calls", None) or []
        scratch.append(ai)
        if not tool_calls:
            final_text = (ai.content or "").strip() or None
            break

        for call in tool_calls:
            name = call.get("name")
            args = call.get("args", {}) or {}
            call_id = call.get("id") or f"call_{step}"
            observation: str
            try:
                result = await invoke_tool(name, **args)
                observation = json.dumps(result, ensure_ascii=False, default=str)
            except Exception as exc:  # noqa: BLE001
                result = {"error": f"{type(exc).__name__}: {exc}"}
                observation = json.dumps(result, ensure_ascii=False)
            trace.append({"step": step + 1, "tool": name, "args": args, "result": result})
            scratch.append(
                ToolMessage(content=observation[:6000], tool_call_id=call_id, name=name)
            )
            # 从函数参数/结果中提取 visit_no
            resolved_visit_no = _extract_visit_no(name, args, result) or resolved_visit_no

    # 显式绑定优先于 ReAct 解析结果
    resolved_visit_no = state.get("visit_no") or resolved_visit_no
    return {
        "react_trace": trace,
        "react_summary": final_text,
        "resolved_visit_no": resolved_visit_no,
    }


def _extract_visit_no(tool_name: str, args: dict, result: dict) -> str | None:
    if tool_name in ("fetch_admission_overview", "list_admission_documents", "get_document_content"):
        v = args.get("visit_no")
        return str(v) if v else None
    if tool_name == "search_his_admission":
        items = result.get("admissions", []) if isinstance(result, dict) else []
        if len(items) == 1:
            return items[0].get("visit_no")
    return None
