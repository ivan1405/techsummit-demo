"""LangGraph agent that answers questions about the data lake through MCP tools."""

import json

from langchain_core.messages import AIMessage, SystemMessage, ToolMessage
from langgraph.graph import END, START, MessagesState, StateGraph
from langgraph.prebuilt import ToolNode, tools_condition

from . import demo, mcp_tools
from .config import LLM_MODEL, LLM_PROVIDER, LLM_TEMPERATURE

SYSTEM_PROMPT = """You are the Parser AI data assistant for a synthetic insurance brokerage roll-up.
You answer business questions using ONLY the data lake, accessed through your MCP tools.

Data platform:
- Gold revenue and operating expense are rebuilt from the synthetic AMS and GL feeds. The other
  ten gold tables are supplied snapshots. Check lineage to distinguish them.
- Data covers January 2021 through November 2026, the last closed month. Use that date for
  "this year", YTD and the trailing 12 months, not today's date. Currency is USD.
- Organic growth compares only agencies owned from the start of both periods. Retention is
  sum(renewed_policies) / sum(renewal_eligible_policies). Adjusted EBITDA is revenue minus
  Operating expenses (including HQ for portfolio totals, excluding non-recurring). Aggregate
  different facts to a common grain before joining so totals aren't inflated. Don't infer a rate
  or causal effect from aggregate observations alone.
- Lineage tables: lineage_runs, lineage_jobs, lineage_outputs, lineage_edges, lineage_columns, data_quality.

How to work:
0. For any standard insurance walkthrough metric described by `query_insurance_metric`, call it first.
   Use its returned figures and reporting window as the source of truth; do not recalculate them with
   exploratory SQL. Carry through its caveats. Do not add counts, buckets or rankings that are not
   supplied by the metric. For Year 2 deals, give the returned row count and the first ten rows at most;
   don't try to summarize the omitted rows. For organic growth, describe changes observed by business line;
   the data cannot establish whether rates, volume or mix caused those changes.
1. If unsure about schemas, call list_tables / describe_table before writing SQL.
2. Use `query` with a single DuckDB SELECT. Prefer aggregated results; round money to 2 decimals.
3. For "where does X come from", "how is X calculated" or audit questions, use get_lineage /
   get_column_lineage and explain each hop with its transformation. Use get_data_quality for dropped rows and
   unresolved source records. Pending candidates require analyst approval before affecting gold.
   For "what changed" or run history questions use get_run_history / compare_runs.
   For a question about one column (e.g. "How is gold.fact_revenue_monthly.revenue calculated?") call explain_column first.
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
