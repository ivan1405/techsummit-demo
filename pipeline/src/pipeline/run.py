"""Run the full medallion pipeline: sources -> bronze -> silver -> gold, recording lineage."""

import json
import logging
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from . import bronze, contracts, dictionary, gold, insurance, insurance_approval as approval
from . import insurance_rebuild as rebuild, onboarded, ops, silver
from .config import Settings
from .lake import Lake
from .lineage import LineageRecorder

log = logging.getLogger("pipeline")


def _with_metadata(df: pd.DataFrame, run_id: str, processed_at: str, source_uri: str | None = None) -> pd.DataFrame:
    df = df.copy()
    if source_uri:
        df["_source_uri"] = source_uri
    df["_run_id"] = run_id
    df["_processed_at"] = processed_at
    return df


def _last_landed(lake: Lake, source: str, filename: str) -> tuple[str, int] | None:
    """The newest bronze file of a core source and its record count, if one was landed before."""
    try:
        key = lake.latest_key(lake.settings.bronze_bucket, f"{source}/")
    except FileNotFoundError:
        return None
    return key, bronze.count_records(filename, lake.get_bytes(lake.settings.bronze_bucket, key))


def run(settings: Settings | None = None, lake: Lake | None = None, trigger: str = "manual",
        carrier_csv: bytes | None = None) -> dict:
    settings = settings or Settings()
    lake = lake or Lake(settings)
    if settings.abry_dir:
        from .abry import run_abry
        return run_abry(lake, trigger)
    if settings.expense_dir:
        from .expense import run_expense
        return run_expense(lake, trigger)
    lake.ensure_buckets()
    rec = LineageRecorder(emit_url=settings.openlineage_url, trigger=trigger)
    run_ts = datetime.now(timezone.utc)
    freshness = ops.arrivals(lake, rec.run_id, run_ts)
    late = {f["source"] for f in freshness if f["status"] == "late"}
    processed_at = run_ts.isoformat()
    scoped = carrier_csv is not None
    if scoped:
        try:
            previous_run = json.loads(lake.get_bytes(settings.gold_bucket, "_manifest.json"))
        except lake.s3.exceptions.NoSuchKey as exc:
            raise approval.ApprovalError("Complete a full rebuild before changing a mapping.") from exc
        if "mapping_versions" not in previous_run:
            raise approval.ApprovalError("Complete a full rebuild before changing a mapping.")
    log.info("Run %s started", rec.run_id)

    log.info("BRONZE: landing raw sources")
    landed: dict[str, str] = dict(previous_run["bronze"]) if scoped else {}
    dictionary_rows: list[dict] = []
    contract_rows: list[dict] = []
    source_files = insurance.SOURCES if settings.insurance_dir else bronze.SOURCES
    source_rows = {}
    insurance_raw = {}
    for source, filename in source_files.items():
        if scoped and source != approval.MAPPING:
            if source in {*insurance.AUDIT_SOURCES, *rebuild.CODEBOOKS, f"{rebuild.REVENUE}_snapshot"}:
                insurance_raw[source] = lake.get_bytes(settings.bronze_bucket, landed[source])
                source_rows[f"bronze.{source}"] = bronze.count_records(filename, insurance_raw[source])
            continue
        previous = _last_landed(lake, source, filename) if source in late else None
        source_id = f"source.{f'insurance/{filename}' if settings.insurance_dir else Path(filename).name}"
        mapping_data = None
        if settings.insurance_dir and source in rebuild.CODEBOOKS:
            mapping_data = ((carrier_csv if scoped else approval.active_csv(lake)) if source == approval.MAPPING
                            else (Path(settings.insurance_dir) / filename).read_bytes())
            mapping_hash = rebuild.version(mapping_data)
            source_id += f"@{mapping_hash}"
        description = (f"No new {filename} delivery: reuse the last landed file" if previous
                       else f"Land raw {filename} as-is in the bronze bucket")
        with rec.job(f"bronze_{source}", "bronze", description) as job:
            if mapping_data is not None:
                key = f"{source}/versions/{mapping_hash}.csv"
                lake.put_bytes(settings.bronze_bucket, key, mapping_data)
                rows = bronze.count_records(filename, mapping_data)
            else:
                key, rows = previous or bronze.ingest_one(
                    lake, settings.insurance_dir or settings.sources_dir, source, run_ts, filename)
            job.input(source_id, rows)
            job.output(f"bronze.{source}", rows=rows)
            landed[source] = key
            source_rows[f"bronze.{source}"] = rows
        raw = lake.get_bytes(settings.bronze_bucket, key)
        if settings.insurance_dir:
            insurance_raw[source] = raw
        raw_df = bronze.read_frame(filename, raw)
        if source == "ezlynx_commissions" and settings.insurance_dir:
            raw_df["carrier"] = raw_df["carrier"].astype(str)
        dictionary_rows += dictionary.profile(
            f"bronze.{source}", raw_df,
            {c: [(source_id, c, "landed as-is")] for c in raw_df.columns}, rec.run_id)

    specs = [s for s in onboarded.load(lake) if not scoped or s["feed"] == f"gold.{rebuild.REVENUE}"]
    errors: dict[str, str] = {}
    raw_onboarded: dict[str, pd.DataFrame] = {}
    for spec in specs:
        if scoped:
            continue
        name, src = spec["name"], f"source.{onboarded.label(spec)}"
        try:
            with rec.job(f"bronze_{name}", "bronze", f"Land onboarded {onboarded.label(spec)} as delivered") as job:
                filename, data = onboarded.extract(lake, spec)
                key = f"{name}/ingested_at={run_ts:%Y%m%dT%H%M%SZ}/{filename}"
                lake.put_bytes(settings.bronze_bucket, key, data)
                raw_df = onboarded.raw_frame(filename, data)
                job.input(src, len(raw_df))
                job.output(f"bronze.{name}", rows=len(raw_df))
                landed[name] = key
        except Exception as exc:  # noqa: BLE001 - an onboarded source must not break the core pipeline
            log.exception("Onboarded source %s failed in bronze", name)
            errors[name] = str(exc)
            continue
        raw_onboarded[name] = raw_df
        dictionary_rows += dictionary.profile(f"bronze.{name}", raw_df, {c: [(src, c, "landed as-is")] for c in raw_df.columns},
                                              rec.run_id, onboarded.descriptions(spec, list(raw_df.columns)))

    silver_tables: dict[str, pd.DataFrame] = {}
    mappings = {}
    versions = {}
    if settings.insurance_dir:
        for name in rebuild.CODEBOOKS:
            data = insurance_raw[name]
            versions[name] = rebuild.version(data)
            mappings[name] = rebuild.codebook(name, data)
        for source in rebuild.DELIVERIES:
            if scoped:
                if source in rebuild.AMS:
                    silver_tables[source] = lake.read_parquet(settings.silver_bucket, source)
                continue
            columns = rebuild.silver_columns(source)
            with rec.job(f"silver_{source}", "silver", "Normalize delivered rows and remove exact duplicates") as job:
                job.input(f"bronze.{source}", source_rows[f"bronze.{source}"])
                df, drops = rebuild.parse(source, insurance_raw[source])
                job.dropped({"exact_duplicate": drops})
                stored = _with_metadata(df, rec.run_id, processed_at, f"s3://{settings.bronze_bucket}/{landed[source]}")
                lake.write_parquet(settings.silver_bucket, source, stored)
                job.output(f"silver.{source}", df, columns=columns)
                silver_tables[source] = df
            dictionary_rows += dictionary.profile(f"silver.{source}", stored, columns, rec.run_id)
        table = insurance.EXCEPTION_TABLE
        with rec.job(f"audit_{table}", "lineage", "Surface unresolved raw source records without assigning mappings") as job:
            for source in insurance.AUDIT_SOURCES:
                job.input(f"bronze.{source}", source_rows[f"bronze.{source}"])

            df = insurance.mapping_exceptions(insurance_raw.__getitem__)
            stored = _with_metadata(df, rec.run_id, processed_at)
            lake.append_parquet(settings.lineage_bucket, table, stored)
            job.output(f"lineage.{table}", df)
        dictionary_rows += dictionary.profile(f"lineage.{table}", stored, {}, rec.run_id)

    log.info("SILVER: filter, clean and AI enrichment (provider=%s)", settings.llm_provider)
    cleaners = {
        "orders": (silver.clean_orders, "Deduplicate, parse dates/prices, drop invalid orders"),
        "customers": (silver.clean_customers, "Deduplicate and normalise names, emails, countries"),
        "reviews": (lambda raw: silver.clean_reviews(raw, settings.llm_provider, settings.llm_model),
                    "Clean reviews and AI-classify sentiment/topic"),
    }
    for name, (clean, description) in ({} if settings.insurance_dir else cleaners).items():
        with rec.job(f"silver_{name}", "silver", description) as job:
            raw = lake.get_bytes(settings.bronze_bucket, landed[name])
            job.input(f"bronze.{name}", bronze.count_records(bronze.SOURCES[name], raw))
            df, dropped = clean(raw)
            job.dropped(dropped)
            source_uri = f"s3://{settings.bronze_bucket}/{landed[name]}"
            stored = _with_metadata(df, rec.run_id, processed_at, source_uri)
            lake.write_parquet(settings.silver_bucket, name, stored)
            job.output(f"silver.{name}", df, columns=silver.COLUMN_LINEAGE[name])
            silver_tables[name] = df
        dictionary_rows += dictionary.profile(f"silver.{name}", stored, silver.COLUMN_LINEAGE[name], rec.run_id)

    onboarded_silver: dict[str, pd.DataFrame] = {}
    for spec in specs:
        name = spec["name"]
        if scoped:
            if name in previous_run["onboarded"]:
                onboarded_silver[name] = lake.read_parquet(settings.silver_bucket, name)
            continue
        if name not in raw_onboarded:
            continue
        try:
            with rec.job(f"silver_{name}", "silver", f"Type, trim and deduplicate onboarded {name}") as job:
                job.input(f"bronze.{name}", len(raw_onboarded[name]))
                df, dropped, lineage = onboarded.clean(raw_onboarded[name], spec)
                job.dropped(dropped)
                stored = _with_metadata(df, rec.run_id, processed_at, f"s3://{settings.bronze_bucket}/{landed[name]}")
                lake.write_parquet(settings.silver_bucket, name, stored)
                job.output(f"silver.{name}", df, columns=lineage)
        except Exception as exc:  # noqa: BLE001
            log.exception("Onboarded source %s failed in silver", name)
            errors[name] = str(exc)
            continue
        onboarded_silver[name] = df
        dictionary_rows += dictionary.profile(f"silver.{name}", stored, lineage, rec.run_id,
                                              onboarded.descriptions(spec, list(df.columns)))

    log.info("GOLD: merge and combine into business datasets")
    def snapshot(name):
        return insurance.read_snapshot(insurance_raw[f"{name}_snapshot"])

    if settings.insurance_dir:
        builders = {name: lambda name=name: snapshot(name) for name in insurance.GRAINS
                    if not scoped and name not in insurance.REBUILT_TYPES}
        builders[rebuild.REVENUE] = lambda: rebuild.rebuild_revenue(silver_tables, mappings, gold_tables["dim_line_of_business"])
        if not scoped:
            builders[rebuild.EXPENSE] = lambda: rebuild.rebuild_expense(silver_tables, mappings)
    else:
        orders, customers, reviews = (silver_tables[k] for k in ("orders", "customers", "reviews"))
        builders = {
            "sales": lambda: gold.build_sales(orders, customers),
            "customer_360": lambda: gold.build_customer_360(gold_tables["sales"], customers, reviews),
            "product_performance": lambda: gold.build_product_performance(gold_tables["sales"], reviews),
            "daily_revenue": lambda: gold.build_daily_revenue(gold_tables["sales"]),
            "review_insights": lambda: gold.build_review_insights(reviews, gold_tables["sales"]),
        }
    available = {f"silver.{k}": v for k, v in {**silver_tables, **onboarded_silver}.items()}
    enrichments: dict[str, list[dict]] = {}
    for spec in specs:
        if spec["name"] in onboarded_silver and spec["feed"].split(".", 1)[1] in builders:
            enrichments.setdefault(spec["feed"], []).append(spec)
    gold_tables: dict[str, pd.DataFrame] = {}
    if scoped:
        gold_tables["dim_line_of_business"] = lake.read_parquet(settings.gold_bucket, "dim_line_of_business")
        available["gold.dim_line_of_business"] = gold_tables["dim_line_of_business"]
    rule_usage = []
    reconciliation = []
    coverage = []
    for name, build in builders.items():
        rebuilt = settings.insurance_dir and name in insurance.REBUILT_TYPES
        if rebuilt:
            columns = rebuild.gold_columns(name, versions)
            inputs = list(dict.fromkeys(src for steps in columns.values() for src, _, _ in steps))
            description = insurance.REBUILT_DESCRIPTION
        elif settings.insurance_dir:
            inputs = [f"bronze.{name}_snapshot"]
            description = insurance.DESCRIPTION
        else:
            inputs = gold.GOLD_INPUTS[name]
            description = (gold.__dict__[f"build_{name}"].__doc__ or name).strip()
        with rec.job(f"gold_{name}", "gold", description) as job:
            for src in inputs:
                job.input(src, source_rows[src] if src in source_rows else len(available[src]))
            if rebuilt:
                df, mapped = build()
                df["_data_origin"] = "reconstructed_from_deliveries"
                rule_usage.extend(rebuild.rule_usage(name, mapped, mappings))
                if name == rebuild.REVENUE:
                    approved = (mappings[approval.MAPPING].source_system.eq(approval.SUGGESTION["source_system"])
                                & mappings[approval.MAPPING].source_carrier.eq(approval.SUGGESTION["source_carrier"])
                                & mappings[approval.MAPPING].carrier_id.eq(approval.SUGGESTION["carrier_id"])).any()
                    coverage = [{**row, "mapping_version": versions[approval.MAPPING], "alias_approved": bool(approved)}
                                for row in rebuild.coverage(mapped)]
                del mapped
                reconciliation.append(rebuild.reconciliation(name, df, snapshot(name)))
                if not reconciliation[-1]["passed"]:
                    raise ValueError(f"Failed financial reconciliation for {name}: {reconciliation[-1]}")
                notes = {**insurance.FINANCIAL_COLUMNS[name], "_data_origin": description}
            elif settings.insurance_dir:
                df = build()
                columns = {c: [(inputs[0], c, "direct copy from synthetic snapshot")]
                           for c in df if not c.startswith("_")}
                notes = {"_data_origin": insurance.DESCRIPTION}
            else:
                df = build()
                columns = dict(gold.COLUMN_LINEAGE[name])
                notes = {}
            for spec in enrichments.get(f"gold.{name}", []):
                try:
                    df, extra = onboarded.enrich_feed(df, onboarded_silver[spec["name"]], spec)
                except onboarded.OnboardError as exc:
                    log.warning("Skipping enrichment of %s by %s: %s", name, spec["name"], exc)
                    errors[spec["name"]] = str(exc)
                    continue
                job.input(f"silver.{spec['name']}", len(onboarded_silver[spec["name"]]))
                columns.update(extra)
                notes.update(onboarded.descriptions(spec, list(extra)))
            stored = _with_metadata(df, rec.run_id, processed_at)
            lake.write_parquet(settings.gold_bucket, name, stored)
            job.output(f"gold.{name}", df, columns=columns)
            gold_tables[name] = df
            available[f"gold.{name}"] = df
        dictionary_rows += dictionary.profile(f"gold.{name}", stored, columns, rec.run_id, notes)
        contract_rows += contracts.evaluate(name, df, rec.run_id,
                                             insurance.contract(name, df) if settings.insurance_dir else None)

    for spec in specs:
        if scoped:
            continue
        name, feed = spec["name"], spec["feed"]
        if name not in onboarded_silver or feed in enrichments:
            continue
        feed_name = feed.split(".", 1)[1]
        try:
            with rec.job(f"gold_{feed_name}", "gold", f"Onboarded {name} joined with its linked datasets") as job:
                df, columns, inputs = onboarded.build_new_feed(onboarded_silver[name], spec, available)
                for src in inputs:
                    job.input(src, len(available.get(src, onboarded_silver[name])))
                stored = _with_metadata(df, rec.run_id, processed_at)
                lake.write_parquet(settings.gold_bucket, feed_name, stored)
                job.output(feed, df, columns=columns)
        except Exception as exc:  # noqa: BLE001
            log.exception("Onboarded source %s failed in gold", name)
            errors[name] = str(exc)
            continue
        gold_tables[feed_name] = df
        available[feed] = df
        notes = onboarded.descriptions(spec, list(onboarded_silver[name].columns))
        notes.update({c: f"From {s[0][0]}.{s[0][1]} ({s[0][2]})." for c, s in columns.items() if not s[0][0].startswith("silver." + name)})
        dictionary_rows += dictionary.profile(feed, stored, columns, rec.run_id, notes)
        contract_rows += contracts.evaluate(feed_name, df, rec.run_id)

    log.info("LINEAGE: persisting OpenLineage events and lineage tables")
    lake.put_bytes(settings.lineage_bucket, f"events/run_id={rec.run_id}/events.jsonl",
                   "\n".join(json.dumps(e) for e in rec.events).encode())
    def carry(table, df, key, changed, run_key="run_id"):
        if scoped:
            prior = lake.read_parquet(settings.lineage_bucket, table)
            prior = prior.loc[prior[run_key].eq(previous_run["run_id"]) & ~prior[key].isin(changed)]
            df = pd.concat([prior.assign(**{run_key: rec.run_id}), df], ignore_index=True)
        return df

    jobs = {job.name for job in rec.jobs}
    for table, df in rec.tables().items():
        if "job_name" in df:
            df = carry(table, df, "job_name", jobs)
        lake.append_parquet(settings.lineage_bucket, table, df)
    if settings.insurance_dir:
        for table, rows in [("insurance_rule_usage", rule_usage), ("insurance_reconciliation", reconciliation)]:
            field, changed = (("target_dataset", [f"gold.{rebuild.REVENUE}"]) if table == "insurance_rule_usage"
                              else ("table", [rebuild.REVENUE]))
            reports = carry(table, _with_metadata(pd.DataFrame(rows), rec.run_id, processed_at), field, changed, "_run_id")
            lake.append_parquet(settings.lineage_bucket, table, reports)
        lake.append_parquet(settings.lineage_bucket, "insurance_mapping_coverage",
                            _with_metadata(pd.DataFrame(coverage), rec.run_id, processed_at))
    if scoped:
        prior = lake.read_parquet(settings.lineage_bucket, "data_dictionary")
        updated = {row["dataset"] for row in dictionary_rows}
        prior = prior.loc[prior.run_id.eq(previous_run["run_id"]) & ~prior.dataset.isin(updated)]
        dictionary_rows = prior.assign(run_id=rec.run_id).to_dict("records") + dictionary_rows
    lake.append_parquet(settings.lineage_bucket, "data_dictionary", dictionary.table(dictionary.tag_pii(dictionary_rows)))
    checks = carry("contract_checks", contracts.table(contract_rows), "dataset", [f"gold.{rebuild.REVENUE}"])
    lake.append_parquet(settings.lineage_bucket, "contract_checks", checks)
    run_alerts = ops.alerts(rec.run_id, freshness, contract_rows, errors)
    lake.append_parquet(settings.lineage_bucket, "source_freshness", ops.table(freshness, ops.FRESHNESS_COLUMNS))
    lake.append_parquet(settings.lineage_bucket, "alerts", ops.table(run_alerts, ops.ALERT_COLUMNS))
    ops.notify(settings.alert_webhook_url, run_alerts)

    summary = {
        "run_id": rec.run_id,
        "run_at": processed_at,
        "bronze": landed,
        "silver": {**{name: len(df) for name, df in silver_tables.items()},
                   **{name: len(df) for name, df in onboarded_silver.items()}},
        "gold": {name: len(df) for name, df in gold_tables.items()},
        "dropped": {j.name: j.quality for j in rec.jobs if j.quality},
        "enrichment": ({} if settings.insurance_dir else reviews["enrichment_method"].value_counts().to_dict()),
        "onboarded": {s["name"]: s["feed"] for s in specs if s["name"] in onboarded_silver and s["name"] not in errors},
        "onboarding_errors": errors,
        "contracts_failed": sorted({r["dataset"] for r in contract_rows if r["status"] == "fail"}),
        "trigger": trigger,
        "alerts": [{k: a[k] for k in ("severity", "kind", "dataset", "message")} for a in run_alerts],
    }
    if settings.insurance_dir:
        summary.update({"mapping_versions": versions, "reconciliation": reports.to_dict("records"), "coverage": coverage,
                        "scope": "carrier_mapping" if scoped else "full"})
    if scoped:
        for name in ("silver", "gold", "onboarded", "onboarding_errors"):
            summary[name] = {**previous_run[name], **summary[name]}
    lake.put_bytes(settings.gold_bucket, "_manifest.json", json.dumps(summary, indent=2).encode())
    return summary


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    log.info("Pipeline finished:\n%s", json.dumps(run(), indent=2))


if __name__ == "__main__":
    main()
