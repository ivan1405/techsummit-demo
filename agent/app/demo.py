"""Keyword-routed answers used when no LLM is configured (LLM_PROVIDER=none).

Still goes through the MCP server, so the whole stack can be demoed without an API key.
"""

import json
import re

from .charts import render_chart
from .insurance import INTENTS, QUERIES
from .mcp_tools import call, calls

COLUMN_REF = re.compile(r"\b((?:bronze|silver|gold)\.[a-z0-9_]+)\.([a-z0-9_]+)\b", re.I)

HELP = """I'm running in **demo mode** (no LLM configured), so I understand a fixed set of questions:

- *How did organic growth change between 2024 and 2025?*
- *Which region had the worst personal-lines retention in 2024?*
- *Why did Southeast contingent income fall in 2025?*
- *Which acquisitions are below their Year 2 deal model?*
- *How has captive-conversion EBITDA margin changed?*
- *Are we ahead of budget? Which regions are behind?*
- *Who are the top five carriers by revenue?*
- *Show revenue per FTE by region* or *Rank agencies by margin and growth*
- *Did agencies migrating to Applied Epic reduce technology spend?*
- *How is gold.fact_revenue_monthly.revenue calculated?* (or use **?** in the dictionary)
- *Show the pipeline lineage*
- *What data quality issues were found?*
- *Which mappings are unresolved?*
- *What changed since the last run?*
- *Are there any alerts? Is any data late?*
- *What tables are available?*
- *Show me insights as charts*

Set `LLM_PROVIDER` and an API key in `.env` to ask anything."""

KEYWORDS = [
    (("alert", "data late", "late data", "late source", "on time", "deliver"), "alerts"),
    (("changed", "last run", "previous run", "run history", "diff"), "changes"),
    (("come from", "origin", "calculated", "column lineage"), "column_lineage"),
    (("lineage", "pipeline", "flow"), "lineage"),
    (("quality", "dropped", "invalid", "clean", "unresolved", "mapping exception"), "quality"),
    (("table", "dataset", "available"), "tables"),
    (("chart", "graph", "plot", "pie", "visual", "image", "insight"), "insights"),
]


def md_table(columns: list[str], rows: list[list]) -> str:
    def fmt(v):
        return "" if v is None else f"{v:,.2f}" if isinstance(v, float) else str(v).replace("|", "\\|")

    lines = ["| " + " | ".join(columns) + " |", "|" + "---|" * len(columns)]
    lines += ["| " + " | ".join(fmt(v) for v in row) + " |" for row in rows]
    return "\n".join(lines)


def chart(kind: str, title: str, labels: list, values: list, value_label: str = "") -> None:
    """Run render_chart like the LLM would, recorded as a tool call so the UI draws it."""
    args = {"kind": kind, "title": title, "labels": labels, "values": values, "value_label": value_label}
    result = json.loads(render_chart.invoke(args))
    recorder = calls.get()
    if recorder is not None:
        recorder.append(("render_chart", args, result))


def column_chart(res: dict, kind: str, title: str, label_col: str, value_col: str) -> None:
    li, vi = res["columns"].index(label_col), res["columns"].index(value_col)
    chart(kind, title, [str(r[li]) for r in res["rows"]], [r[vi] for r in res["rows"]], value_col)


async def answer_query(intent: str) -> str:
    answer = QUERIES[intent]
    sql = answer.sql.strip()
    res = await call("query", sql=sql)
    if "error" in res:
        return f"Error: {res['error']}"
    if res["rows"] and answer.chart:
        kind, label_col, value_col = answer.chart
        if all(row[res["columns"].index(value_col)] is not None for row in res["rows"]):
            column_chart(res, kind, answer.title, label_col, value_col)
    tables = ", ".join(f"`gold.{name}`" for name in answer.sources)
    result = md_table(res["columns"], res["rows"]) if res["rows"] else "No matching records."
    return f"**{answer.title}**\n\n{result}\n\n{answer.note}\n\nSources: {tables}\n\n```sql\n{sql}\n```"


async def explain(dataset: str, column: str) -> str:
    res = await call("explain_column", dataset=dataset, column=column)
    if "error" in res:
        return f"Error: {res['error']}"
    ref = f"{dataset}.{column}"
    out = [f"**`{ref}`** ({res['data_type']}): {res.get('description') or '_undocumented_'}",
           f"Profile: {res['null_pct']}% nulls, {res['distinct_count']} distinct, e.g. {res['sample_values']}."]
    if res["steps"]:
        out.append("**How it is calculated**\n\n" + md_table(
            ["column", "derived from", "transformation"],
            [[f'{s["target_dataset"]}.{s["target_column"]}', f'{s["source_dataset"]}.{s["source_column"]}',
              s["transformation"]] for s in res["steps"]]))
    if res["origins"]:
        out.append("Original source columns: " + ", ".join(f"`{o}`" for o in res["origins"]))
    if res["downstream"]:
        out.append("**Used by**: " + ", ".join(f'`{d["dataset"]}.{d["column"]}`' for d in res["downstream"]))
    if res["quality"]:
        out.append("**Data quality** (job " + ", ".join(res["built_by"]) + "): "
                   + ", ".join(f'{q["rule"]} dropped {q["rows_affected"]}' for q in res["quality"]))
    if c := res.get("contract"):
        out.append(f"**Contract**: {c['status']} (owner {c['owner']}, {c['freshness']}, {c['failed']} failed check(s))")
    out.append(f"Sources: `data_dictionary`, `lineage_columns` (run `{res['run_id'][:8]}`)")
    return "\n\n".join(out)


async def answer(question: str) -> str:
    if m := COLUMN_REF.search(question):
        return await explain(m.group(1).lower(), m.group(2).lower())
    q = question.lower()
    intent = next((name for words, name in [*INTENTS, *KEYWORDS] if any(w in q for w in words)), None)

    if intent in QUERIES:
        return await answer_query(intent)

    if intent == "column_lineage":
        res = await call("get_column_lineage", dataset="gold.fact_revenue_monthly", column="revenue")
        if "error" in res:
            return f"Error: {res['error']}"
        rows = [[f'{s["target_dataset"]}.{s["target_column"]}', f'{s["source_dataset"]}.{s["source_column"]}',
                 s["transformation"]] for s in res["steps"]]
        return ("**Lineage of `gold.fact_revenue_monthly.revenue`**\n\n" + md_table(["column", "derived from", "transformation"], rows)
                + "\n\nOriginal source columns: " + ", ".join(f"`{o}`" for o in res["origins"])
                + f"\n\nSources: `lineage_columns` (run `{res['run_id'][:8]}`)")

    if intent == "lineage":
        res = await call("get_lineage")
        rows = [[j["job_name"], j["layer"], j["inputs"], j["outputs"], j["rows_in"], j["rows_out"], j["rows_dropped"]]
                for j in res["jobs"]]
        return (f"**Pipeline lineage (run `{res['run_id'][:8]}`)**\n\n"
                + md_table(["job", "layer", "inputs", "outputs", "rows in", "rows out", "dropped"], rows)
                + "\n\nOpen the **Lineage** tab for the graph.\n\nSources: `lineage_jobs`, `lineage_edges`")

    if intent == "quality":
        res = await call("get_data_quality")
        rows = [[r["job_name"], r["rule"], r["rows_affected"]] for r in res["rules"]]
        out = (f"**Data quality, run `{res['run_id'][:8]}`: {res['total_rows_dropped']} rows dropped**\n\n"
               + md_table(["job", "rule", "rows dropped"], rows) + "\n\nSources: `data_quality`")
        if exceptions := res.get("mapping_exceptions"):
            out += ("\n\n**Unresolved source records** (candidates require approval before they can affect gold)\n\n"
                    + md_table(["source", "issue", "status", "records", "candidates", "integration path"],
                               [[r["source_dataset"], r["issue"], r["mapping_status"], r["rows_affected"],
                                 r["candidate_mappings"], r["integration_suggestion"]] for r in exceptions])
                    + "\n\nSource: `insurance_mapping_exceptions`")
        return out

    if intent == "alerts":
        res = await call("get_alerts")
        if "error" in res:
            return f"Error: {res['error']}"
        head = (f"**{len(res['active'])} active alert(s) in run `{res['run_id'][:8]}`**" if res["active"]
                else f"**No active alerts in run `{res['run_id'][:8]}`**: every source arrived within its SLA.")
        out = [head]
        if res["active"]:
            out.append(md_table(["severity", "dataset", "alert"],
                                [[a["severity"], a["dataset"], a["message"]] for a in res["active"]]))
        out.append("**Source deliveries**\n\n" + md_table(
            ["source", "status", "minutes since delivery", "SLA (min)"],
            [[s["source"], s["status"], s["age_minutes"], s["max_age_minutes"]] for s in res["sources"]]))
        out.append("Sources: `alerts`, `source_freshness`")
        return "\n\n".join(out)

    if intent == "changes":
        res = await call("compare_runs")
        if "error" in res:
            return f"Error: {res['error']}"
        s = res["summary"]
        rows = [[d["dataset"], d["status"], d["rows_base"], d["rows"], d["rows_delta"],
                 ", ".join([f"+{c}" for c in d["columns_added"]] + [f"-{c}" for c in d["columns_removed"]]
                           + [f'{t["column"]}: {t["from"]}→{t["to"]}' for t in d["type_changes"]])]
                for d in res["datasets"] if d["status"] != "unchanged"]
        out = (f"**Run `{res['run']['run_id'][:8]}` vs `{res['base']['run_id'][:8]}`:** "
               f"{s['datasets_added']} dataset(s) added, {s['datasets_removed']} removed, "
               f"{s['row_changes']} row-count change(s), {s['schema_changes']} schema change(s), "
               f"{s['quality_changes']} data-quality and {s['contract_changes']} contract change(s).\n\n")
        out += md_table(["dataset", "status", "rows before", "rows after", "Δ", "schema"], rows) if rows else \
            "No dataset changed.\n"
        if res["quality"]:
            out += "\n\n" + md_table(["job", "rule", "dropped before", "dropped now"],
                                      [[q["job_name"], q["rule"], q["base"], q["current"]] for q in res["quality"]])
        if res["contracts"]:
            out += "\n\n" + md_table(["dataset", "check", "before", "now"],
                                      [[c["dataset"], c["check"], c["base"], c["current"]] for c in res["contracts"]])
        return out + "\n\nOpen the **Run history** tab to compare any two runs.\n\nSources: `lineage_outputs`, " \
            "`data_dictionary`, `data_quality`, `contract_checks`"

    if intent == "insights":
        return "\n\n".join([await answer_query(key) for key in ("retention", "captive", "carrier")])

    if intent == "tables":
        res = await call("list_tables")
        return "**Available tables**\n\n" + md_table(["table", "layer", "rows", "description"],
                                                    [[t["table"], t["layer"], t["rows"], t["description"]] for t in res])

    return HELP
