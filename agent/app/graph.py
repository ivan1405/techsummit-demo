"""LangGraph agent that answers questions about the data lake through MCP tools."""

import json

from langchain_core.messages import AIMessage, SystemMessage, ToolMessage
from langgraph.graph import END, START, MessagesState, StateGraph
from langgraph.prebuilt import ToolNode, tools_condition

from . import demo, mcp_tools
from .config import LLM_MODEL, LLM_PROVIDER, LLM_TEMPERATURE

SYSTEM_PROMPT = """You are the Parser AI data assistant for the synthetic Highstreet monthly-close demo.
You answer business questions using ONLY the data lake, accessed through your MCP tools.

Data platform:
- Gold expenses are rebuilt from NetSuite, Tipalti, Concur, Paycor, and four trial-balance layouts
  using versioned rules. Heat-map classifications use supplied evidence; the full-link bridge is a reference.
- January 2024 through November 2026, the last closed month. Latest 12 months: December 2025 to
  November 2026. Prior 12 months: December 2024 to November 2025. Currency: USD.
- The dataset has expenses only, no revenue. Label actual versus pro forma, and distinguish detail
  from account-total-only data. Do not claim causal effects from aggregates.
- Lineage tables: lineage_runs, lineage_jobs, lineage_outputs, lineage_edges, lineage_columns, data_quality.

How to work:
0. For any standard walkthrough metric described by `query_abry_metric`, call it first.
   Use its returned figures and reporting window as the source of truth; do not recalculate them with
   exploratory SQL. Carry through its caveats. Do not add counts, buckets or rankings that are not
   supplied by the metric.
   For the November mapping workflow, quote the metric's summary verbatim before any breakdown.
   The item count covers the whole workflow, including items that need review; never call it the number mapped.
   For reclassifications, include source and destination account codes, names and dollar amounts.
   For ownership comparisons, label the prior basis and never treat missing history as zero.
   Distinguish pre-approved rules, high-confidence proposals and named Analyst approvals.
1. If unsure about schemas, call list_tables / describe_table before writing SQL.
2. Use `query` with a single DuckDB SELECT. Prefer aggregated results; round money to 2 decimals.
3. For "where does X come from", "how is X calculated" or audit questions, use get_lineage /
   get_column_lineage and explain each hop with its transformation. Use get_data_quality for dropped rows and
   unresolved source records. Pending candidates require analyst approval before affecting gold.
   For "what changed" or run history questions use get_run_history / compare_runs.
   For one column (e.g. "How is gold.fact_expense_mapped_monthly.rule_id calculated?") call explain_column first.
4. For charts, graphs, visuals or "image insights": query the figures, then call render_chart (pie/donut for shares,
   bar for rankings, line for trends). The UI draws the chart under your answer; never say you cannot render images
   and never output Mermaid or ASCII charts. Summarise the insight the chart shows in one or two sentences.
5. Answer concisely in Markdown. Use tables for tabular results and finish with a short
   "Sources:" line naming the tables (and lineage) you used. Never invent numbers.
"""


def get_llm():
    if LLM_PROVIDER == "openai":
        from langchain_openai import ChatOpenAI

        return ChatOpenAI(model=LLM_MODEL, temperature=LLM_TEMPERATURE)
    if LLM_PROVIDER == "anthropic":
        from langchain_anthropic import ChatAnthropic

        return ChatAnthropic(model=LLM_MODEL, temperature=LLM_TEMPERATURE)
    return None


def build_graph(tools: list, demo_mode: bool = False):
    llm = None if demo_mode else get_llm()
    graph = StateGraph(MessagesState)

    if llm is None:
        async def demo_agent(state: MessagesState):
            recorded: list = []
            token = mcp_tools.calls.set(recorded)
            try:
                reply = await demo.answer(state["messages"][-1].content)
            finally:
                mcp_tools.calls.reset(token)
            messages = []
            for i, (name, args, result) in enumerate(recorded):
                call_id = f"demo-{i}"
                messages.append(AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": call_id}]))
                messages.append(ToolMessage(content=json.dumps(result, ensure_ascii=False, default=str),
                                            tool_call_id=call_id, name=name))
            messages.append(AIMessage(content=reply))
            return {"messages": messages}

        graph.add_node("agent", demo_agent)
        graph.add_edge(START, "agent")
        graph.add_edge("agent", END)
        return graph.compile()

    model = llm.bind_tools(tools)

    async def agent(state: MessagesState):
        return {"messages": [await model.ainvoke([SystemMessage(SYSTEM_PROMPT), *state["messages"]])]}

    graph.add_node("agent", agent)
    graph.add_node("tools", ToolNode(tools))
    graph.add_edge(START, "agent")
    graph.add_conditional_edges("agent", tools_condition)
    graph.add_edge("tools", "agent")
    return graph.compile()
