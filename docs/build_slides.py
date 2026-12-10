"""Build the editable Tech Summit demo deck."""

from io import BytesIO
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.dml import MSO_LINE_DASH_STYLE
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, MSO_AUTO_SIZE, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.oxml.xmlchemy import OxmlElement
from pptx.util import Inches, Pt


NAVY, RED, GREEN, AMBER = "0A2540", "E44144", "1E7D4F", "B7791F"
WHITE, PANEL, BORDER = "FFFFFF", "F4F7F9", "CCD6DF"
GREY, LIGHT, INK = "506579", "BFCCD9", "263B4E"

SOURCES = ("orders.csv", "customers.json", "reviews.jsonl")
GOLD = ("sales", "customer_360", "product_performance", "daily_revenue", "review_insights")
LINEAGE = ("lineage_runs", "lineage_jobs", "lineage_edges", "lineage_columns",
           "lineage_outputs", "data_quality")
TOOLS = ("list_tables", "describe_table", "query", "get_lineage",
         "get_column_lineage", "get_data_quality")


def rgb(value):
    return RGBColor.from_string(value)


def box(s, x, y, w, h, fill, stroke=None, rounded=True, weight=1):
    shape = s.shapes.add_shape(
        MSO_SHAPE.ROUNDED_RECTANGLE if rounded else MSO_SHAPE.RECTANGLE,
        *map(Inches, (x, y, w, h)),
    )
    if rounded:
        shape.adjustments[0] = min(0.13, 0.14 / min(w, h))
    if not stroke:
        shape._element.find(f"{qn('p:style')}/{qn('a:effectRef')}").set("idx", "0")
    shape.fill.solid()
    shape.fill.fore_color.rgb = rgb(fill)
    if stroke:
        shape.line.color.rgb = rgb(stroke)
        shape.line.width = Pt(weight)
    else:
        shape.line.fill.background()
    return shape


def label(s, x, y, w, h, value, size, color=INK, bold=False, align=PP_ALIGN.LEFT,
          font="Arial"):
    frame = s.shapes.add_textbox(*map(Inches, (x, y, w, h))).text_frame
    frame.margin_left = frame.margin_right = frame.margin_top = frame.margin_bottom = 0
    frame.vertical_anchor = MSO_ANCHOR.MIDDLE
    frame.word_wrap = True
    frame.auto_size = MSO_AUTO_SIZE.NONE
    p = frame.paragraphs[0]
    p.alignment = align
    p.text = value
    p.font.name = font
    p.font.size = Pt(size)
    p.font.bold = bold
    p.font.color.rgb = rgb(color)


def flow(s, *points, color=NAVY, dashed=False, arrow=True):
    for i, ((x1, y1), (x2, y2)) in enumerate(zip(points, points[1:]), 1):
        connector = s.shapes.add_connector(MSO_CONNECTOR.STRAIGHT,
                                           *map(Inches, (x1, y1, x2, y2)))
        connector.line.color.rgb = rgb(color)
        connector.line.width = Pt(1.45)
        connector._element.find(f"{qn('p:style')}/{qn('a:effectRef')}").set("idx", "0")
        if dashed:
            connector.line.dash_style = MSO_LINE_DASH_STYLE.DASH
        if arrow and i == len(points) - 1:
            end = OxmlElement("a:tailEnd")
            end.set("type", "triangle")
            connector._element.spPr.get_or_add_ln().append(end)


def tag(s, x, y, w, value, color=NAVY, height=0.29, fill=WHITE, stroke=BORDER):
    shape = box(s, x, y, w, height, fill, stroke)
    shape.adjustments[0] = 0.5
    label(s, x, y, w, height, value, 10, color, True, PP_ALIGN.CENTER)


def card(s, x, y, w, h, title, role, description, details=(), *,
         accent=NAVY, title_size=20, code=False):
    box(s, x, y, w, h, WHITE, BORDER)
    box(s, x + 0.06, y + 0.12, 0.045, h - 0.24, accent, rounded=False)
    left = x + 0.20
    label(s, left, y + 0.12, w - 0.39, 0.28, title, title_size, NAVY, True)
    label(s, left, y + 0.43, w - 0.39, 0.20, f"[{role}]", 12, GREY)
    label(s, left, y + 0.69, w - 0.39, 0.21, description, 13)
    if details:
        box(s, left, y + 1.01, w - 0.4, 0.015, BORDER, rounded=False)
    for i, text in enumerate(details):
        line_y = y + 1.15 + i * 0.28
        box(s, left + 0.01, line_y + 0.08, 0.048, 0.048, accent, rounded=False)
        label(s, left + 0.15, line_y, w - 0.52, 0.21, text, 12, GREY,
              font="Courier New" if code else "Arial")


def slide(deck, title, subtitle, section):
    s = deck.slides.add_slide(deck.slide_layouts[6])
    box(s, 0, 0, 16, 1.04, NAVY, rounded=False)
    box(s, 0, 1.04, 16, 0.055, RED, rounded=False)
    label(s, 0.40, 0.125, 12.55, 0.48, title, 34, WHITE, True)
    label(s, 0.41, 0.66, 12.50, 0.23, subtitle, 15, LIGHT)
    for x, ys in ((13.44, (0.31,)), (13.56, (0.31, 0.54)), (13.68, (0.31, 0.425, 0.54))):
        for y in ys:
            h = 0.30 if x == 13.44 else (0.17 if x == 13.56 and y == 0.31 else 0.07)
            mark = box(s, x, y, 0.07, h, RED)
            mark.adjustments[0] = 0.5
    label(s, 13.86, 0.25, 1.73, 0.41, "PARSER", 29, WHITE, True, PP_ALIGN.RIGHT)
    box(s, 0.35, 1.25, 15.30, 6.96, PANEL, BORDER)
    label(s, 0.58, 1.36, 14.83, 0.22, section, 11, GREY, True)

    box(s, 0.35, 8.38, 15.30, 0.44, PANEL, BORDER)
    box(s, 0.55, 8.50, 0.27, 0.19, WHITE, RED, weight=1.5)
    label(s, 0.91, 8.49, 1.10, 0.21, "In scope", 10, NAVY, True)
    for x, value, color, dashed in (
        (2.02, "Data flow", NAVY, False), (3.60, "Secondary flow", GREY, True),
        (5.63, "Feedback loop", GREEN, True), (7.54, "Alert", AMBER, False),
    ):
        flow(s, (x, 8.60), (x + 0.38, 8.60), color=color, dashed=dashed)
        label(s, x + 0.47, 8.49, 1.49, 0.21, value, 10, color, True)
    label(s, 10.40, 8.485, 5.06, 0.23, "Parser internal · Draft · 10 Dec 2026",
          11, GREY, align=PP_ALIGN.RIGHT)
    return s


def title_slide(deck):
    s = slide(deck, "Tech Summit Demo — Devin + Parser AI",
              "medallion pipeline · S3 data lake with lineage · MCP · LangGraph chatbot",
              "DEMO OVERVIEW")
    box(s, 0.69, 1.90, 14.62, 2.48, NAVY)
    box(s, 0.91, 2.22, 0.065, 1.82, RED, rounded=False)
    label(s, 1.17, 2.28, 13.5, 0.24, "THE DEMO IN ONE QUESTION", 13, LIGHT, True)
    label(s, 1.17, 2.73, 13.5, 0.54,
          "Where does customer revenue come from?", 38, WHITE, True)
    label(s, 1.17, 3.52, 13.5, 0.32,
          "Ask in chat, query the gold tables, and trace the answer back to the raw file.",
          19, LIGHT)
    for i, (title, role, description, details) in enumerate((
        ("Medallion pipeline", "Data Engineering", "Land, clean and aggregate.", ("Bronze → Silver → Gold",)),
        ("S3 lake + lineage", "Storage & Metadata", "Trace datasets and columns.", ("SeaweedFS · OpenLineage",)),
        ("MCP", "Query Layer", "Serve trusted tables to the agent.", ("DuckDB · Read-only SQL",)),
        ("LangGraph chatbot", "Analyst Experience", "Ask questions and trace answers.", ("FastAPI · React",)),
    )):
        card(s, 0.69 + i * 3.72, 5.24, 3.46, 1.88, title, role, description, details,
             accent=RED if i == 0 else NAVY)


def architecture(deck):
    s = slide(deck, "Solution architecture",
              "Medallion data lake · OpenLineage · MCP tools · LangGraph and React",
              "SYSTEM CONTEXT  ·  FROM RAW FILES TO CHAT")
    box(s, 3.64, 1.86, 11.68, 3.81, WHITE, RED, weight=2)
    box(s, 3.70, 1.92, 11.56, 0.42, NAVY)
    label(s, 3.88, 1.96, 8, 0.33, "Data Platform  ·  SeaweedFS S3 data lake", 17, WHITE, True)
    tag(s, 13.29, 1.979, 1.76, "IN SCOPE", WHITE, fill=RED, stroke=RED)

    card(s, 0.69, 2.89, 2.61, 1.26, "Raw Sources", "Upstream Data",
         "orders.csv · customers.json", title_size=18)
    label(s, 0.89, 3.84, 2.16, 0.19, "reviews.jsonl", 13)
    for x, title, role, desc in (
        (4.01, "Bronze", "Storage Layer", "Raw files as delivered"),
        (7.61, "Silver", "Transform Layer", "Cleaned and enriched"),
        (11.22, "Gold", "Serving Layer", "Business-ready tables"),
    ):
        card(s, x, 2.89, 3.14, 1.02, title, role, desc, title_size=18)
    card(s, 7.61, 4.46, 3.14, 1.01, "Lineage", "Metadata Layer",
         "OpenLineage events and tables", title_size=18)
    card(s, 0.69, 4.46, 2.55, 1.01, "Marquez", "Optional System",
         "OpenLineage UI", title_size=18)
    flow(s, (3.30, 3.42), (4.01, 3.42))
    tag(s, 3.34, 3.10, 0.63, "Files")
    for x, end, value in ((7.15, 7.61, "Clean"), (10.75, 11.22, "Build")):
        flow(s, (x, 3.42), (end, 3.42))
        tag(s, x - 0.14, 3.10, 0.75, value)
    flow(s, (8.13, 2.89), (8.13, 2.62), (10.23, 2.62), (10.23, 2.89),
         color=GREEN, dashed=True)
    tag(s, 8.33, 2.46, 1.70, "Review enrichment", GREEN, fill="EEF8F1", stroke="BADAC8")
    for x in (5.58, 9.18, 12.79):
        flow(s, (x, 3.91), (x, 4.16), color=GREY, dashed=True, arrow=False)
    flow(s, (5.58, 4.16), (12.79, 4.16), color=GREY, dashed=True, arrow=False)
    flow(s, (9.18, 4.16), (9.18, 4.46), color=GREY, dashed=True)
    tag(s, 5.90, 4.01, 1.54, "Job events", GREY)
    flow(s, (5.58, 4.16), (5.58, 4.97), (3.24, 4.97), color=GREY, dashed=True)
    tag(s, 3.66, 4.63, 1.73, "Optional export", GREY)

    flow(s, (14.36, 3.42), (14.87, 3.42), (14.87, 6.17), (2.73, 6.17), (2.73, 6.77))
    flow(s, (9.18, 5.47), (9.18, 6.17), arrow=False)
    tag(s, 4.09, 6.02, 2.24, "Gold + lineage tables")
    for x, title, role, desc in (
        (0.69, "MCP Server", "Software System", "DuckDB · read-only SQL"),
        (5.96, "LangGraph Agent (FastAPI)", "Software System", "Calls MCP tools to answer questions"),
        (11.23, "React Chat UI", "Web Application", "Chat, lineage and data quality"),
    ):
        card(s, x, 6.77, 4.08, 1.08, title, role, desc, title_size=18)
    flow(s, (4.77, 7.35), (5.96, 7.35))
    tag(s, 4.79, 7.02, 1.15, "MCP tools")
    flow(s, (10.04, 7.35), (11.23, 7.35))
    tag(s, 10.06, 7.02, 1.15, "API")


def pipeline(deck):
    s = slide(deck, "Medallion pipeline",
              "Land raw files unchanged, validate and enrich, then publish analytics tables",
              "DATA PLATFORM  ·  S3 MEDALLION LAYERS")
    for i, (title, role, desc, details, code) in enumerate((
        ("Sources", "Upstream Files", "Messy sample data.", SOURCES, True),
        ("Bronze", "Raw Layer", "Keep files unchanged.", ("<source>/ingested_at=<ts>/",), True),
        ("Silver", "Clean Layer", "Deduplicate, type and normalize.", (
            "Drop invalid rows", "Keywords by default; LLM optional", "Add sentiment and topic",
        ), False),
        ("Gold", "Analytics Layer", "Publish business tables.", GOLD, True),
    )):
        x = 0.69 + i * 3.76
        card(s, x, 3.21, 3.34, 3.24, title, role, desc, details, code=code,
             accent=RED if i == 3 else NAVY)
        if i:
            flow(s, (x - 0.42, 3.99), (x, 3.99))
            tag(s, x - 0.58, 3.54, 0.74, ("Land", "Clean", "Build")[i - 1])
    flow(s, (8.69, 3.21), (8.69, 2.77), (10.89, 2.77), (10.89, 3.21),
         color=GREEN, dashed=True)
    tag(s, 8.93, 2.62, 1.72, "Review enrichment", GREEN,
        fill="EEF8F1", stroke="BADAC8")


def lineage(deck):
    s = slide(deck, "Data lineage",
              "Trace a gold result through jobs, datasets and columns back to source files",
              "OBSERVABILITY  ·  OPENLINEAGE EVENTS AND QUERYABLE TABLES")
    flow(s, (3.74, 3.00), (4.44, 3.00))
    tag(s, 3.68, 2.57, 0.82, "Emit")
    flow(s, (4.09, 3.00), (4.09, 2.05), (9.87, 2.05), (9.87, 2.28))
    tag(s, 5.17, 1.91, 1.49, "Flatten jobs")
    flow(s, (11.52, 3.00), (12.22, 3.00))
    tag(s, 11.46, 2.57, 0.82, "Query")
    flow(s, (2.22, 4.61), (2.22, 5.66), color=GREY, dashed=True)
    tag(s, 1.46, 4.98, 1.52, "Optional export", GREY)
    card(s, 0.69, 2.28, 3.05, 2.33, "Pipeline jobs", "OpenLineage Producer",
         "Bronze, silver and gold steps.", ("START / COMPLETE / FAIL", "Schema, columns and row counts"))
    card(s, 4.44, 2.28, 3.07, 2.33, "Event storage", "S3 Prefix",
         "s3://lineage/events/", ("run_id=<id>/events.jsonl",), code=True)
    card(s, 8.21, 2.28, 3.31, 3.08, "Reporting tables", "Lineage Bucket",
         "Append run history and quality.", LINEAGE, code=True, accent=RED)
    card(s, 12.22, 2.28, 3.09, 2.33, "MCP / SQL", "Read-only Query",
         "Query lineage and data quality.", ("Job and dataset provenance", "Column-to-column tracing"))
    card(s, 0.69, 5.66, 3.05, 1.08, "Marquez", "Optional System", "OpenLineage UI")
    card(s, 4.44, 5.66, 10.87, 1.53, "Row-level provenance", "Trace Keys",
         "Silver and gold carry _run_id and _processed_at; silver also carries _source_uri.")


def serving(deck):
    s = slide(deck, "Serving path",
              "DuckDB exposes read-only analytics and lineage through MCP to the LangGraph chatbot",
              "QUERY AND PRESENTATION  ·  FROM S3 TO THE ANALYST")
    flow(s, (3.39, 3.09), (3.72, 3.09), (3.72, 4.13), (4.20, 4.13))
    flow(s, (3.39, 5.19), (3.72, 5.19), (3.72, 4.13), arrow=False)
    tag(s, 3.23, 3.70, 0.92, "Read")
    flow(s, (7.42, 4.13), (8.22, 4.13))
    tag(s, 7.41, 3.70, 0.82, "Tools")
    flow(s, (11.00, 4.13), (11.80, 4.13))
    tag(s, 10.99, 3.70, 0.82, "API")
    card(s, 0.69, 2.48, 2.70, 1.23, "Gold", "Analytics Tables", "Business measures in S3.")
    card(s, 0.69, 4.57, 2.70, 1.23, "Lineage", "Metadata Tables", "Provenance and quality.")
    card(s, 4.20, 3.04, 3.22, 3.16, "MCP tools", "Read-only Server",
         "DuckDB SQL over the lake.", TOOLS, code=True, accent=RED)
    card(s, 8.22, 3.04, 2.78, 2.27, "LangGraph agent", "FastAPI Service",
         "Chooses and calls tools.", ("Interprets the question", "Synthesizes an answer"),
         title_size=18)
    card(s, 11.80, 3.04, 3.51, 2.27, "React UI", "Analyst Interface",
         "Presents answers and evidence.", ("Chat", "Lineage graph", "Data quality report"))


def features(deck):
    s = slide(deck, "Feature map",
              "Explore data, manage governance, onboard sources and operate the pipeline",
              "DEMO CAPABILITIES  ·  DISCOVERY, GOVERNANCE AND OPERATIONS")
    for i, (title, role, desc, details) in enumerate((
        ("Data dictionary + impact analysis", "Discovery",
         "Profile columns and preview schema changes.",
         ("Types, samples and upstream columns", "Preview downstream impact before building")),
        ("Data contracts & freshness", "Data Quality",
         "Check that gold datasets meet expectations.",
         ("Schema, row counts, nulls and unique keys", "Fresh, stale or expired status")),
        ("PII tagging / masking", "Data Governance",
         "Propagate PII tags through column lineage.",
         ("Reader: tagged values masked", "Analyst: raw values (demo role, no SSO)")),
        ("Scheduled runs & late-source alerts", "Operations",
         "Run on a schedule and watch source SLAs.",
         ("Reuse the last delivery when a source is late",)),
        ("Source onboarding wizard", "Data Engineering",
         "Profile and validate a new source before approval.",
         ("Review suggested joins and map columns", "Approve the plan, then run the pipeline")),
        ("Run history & diff", "Operations",
         "Compare any two pipeline runs.",
         ("Rows, columns and type changes", "Data quality and contract check deltas")),
    )):
        x, y = 0.69 + (i % 3) * 4.96, 1.96 + (i // 3) * 2.97
        card(s, x, y, 4.70, 2.46, title, role, desc, details, title_size=17 if i == 3 else 19,
             accent=AMBER if i == 3 else NAVY)
        if i == 3:
            flow(s, (x + 0.22, y + 1.70), (x + 0.62, y + 1.70), color=AMBER)
            label(s, x + 0.72, y + 1.59, 3.70, 0.22,
                  "Late-source alert in UI, chat or webhook", 12, AMBER, True)


def save_deck(deck, output):
    payload = BytesIO()
    deck.save(payload)
    with ZipFile(payload) as generated, ZipFile(output, "w") as archive:
        for name in generated.namelist():
            archive.writestr(ZipInfo(name), generated.read(name), compress_type=ZIP_DEFLATED)


def main():
    deck = Presentation()
    deck.slide_width, deck.slide_height = Inches(16), Inches(9)
    deck.core_properties.title = "Tech Summit Demo — Devin + Parser AI"
    deck.core_properties.subject = "Parser internal · Draft · 10 Dec 2026"
    for build in (title_slide, architecture, pipeline, lineage, serving, features):
        build(deck)
    output = Path(__file__).with_name("techsummit-demo.pptx")
    save_deck(deck, output)
    print(f"Wrote {output}")


if __name__ == "__main__":
    main()
