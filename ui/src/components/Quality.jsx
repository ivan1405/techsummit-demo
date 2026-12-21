import { useEffect, useState } from "react";
import { api } from "../api.js";
import Contracts from "./Contract.jsx";
import { Commentary, DepartmentReview, MappingAudit, MonthlyClose } from "./MonthlyClose.jsx";

function AbryMappingReview({ data, role, refresh, approver }) {
  const [suggestions, setSuggestions] = useState({});
  const [busy, setBusy] = useState("");
  const [message, setMessage] = useState("");
  const reference = data.abry_reconciliation[0];
  const analyst = role === "analyst";
  const open = data.abry_mapping_review;
  async function act(key, fn) {
    setBusy(key);
    setMessage("");
    try { await fn(); } catch (error) { setMessage(error.message); }
    finally { setBusy(""); }
  }
  function change(action, row, account) {
    return act(action, async () => {
      const run = await api.changeAbryMapping(action, reference.mapping_version, row?.agency_id, row?.earnings_code, account, approver);
      setSuggestions({});
      await refresh();
      setMessage(`Scoped rerun complete · ${run.run_id.slice(0, 8)}. See rule_id and mapping_version in Lineage.`);
    });
  }
  return <>
    <h3>Review November Paycor mappings</h3>
    <p>{open.length} Paycor earnings-code items await review. Active version:{" "}
      <code title={reference.mapping_version}>{reference.mapping_version.slice(0, 12)}</code>.</p>
    {!analyst && <p className="muted">Switch to Analyst to approve or restore a rule. Suggestions never change data.</p>}
    <div className="table-wrap"><table>
      <thead><tr><th>Local account</th><th>Dataset suggests</th><th>AI suggestion</th><th>Review action</th></tr></thead>
      <tbody>{open.map(row => {
        const code = row.earnings_code;
        const key = `${row.agency_id} ${code}`;
        const suggestion = suggestions[key];
        return <tr key={key}>
          <td>{key} · ${row.amount.toLocaleString()}</td>
          <td>{row.proposed_mapping}</td>
          <td>{suggestion ? <>
            <strong>{suggestion.account} {suggestion.account_name}</strong> · {Math.round(suggestion.confidence * 100)}% confidence ({suggestion.source})
            <div>{suggestion.rationale}</div>
          </> : <button disabled={!!busy} onClick={() => act(key, async () => {
            const result = await api.suggestAbryMapping(row.agency_id, code);
            setSuggestions(current => ({ ...current, [key]: result }));
          })}>{busy === key ? "Getting suggestion…" : "Suggest mapping with AI"}</button>}</td>
          <td><button disabled={!analyst || !!busy || !suggestion || !approver.trim()}
            onClick={() => change("approve", row, suggestion.account)}>Approve {code}{suggestion ? ` → ${suggestion.account}` : ""} and rerun</button></td>
        </tr>;
      })}</tbody>
    </table></div>
    {!reference.mapping_baseline && <button disabled={!analyst || !!busy} onClick={() => change("reset")}>Restore baseline mapping</button>}
    {message && <p role="status">{message}</p>}
  </>;
}

function HeatmapReview({ breaks, role, refresh, approver, commentary }) {
  const [selected, setSelected] = useState("");
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const id = row => `${row.agency_id} ${row.gl_account}`;
  const branch = breaks.find(row => id(row) === selected) || breaks[0];
  const resolved = branch?.action === "resolve";
  const usd = value => value.toLocaleString("en-US", { style: "currency", currency: "USD" });
  async function submit(e) {
    e.preventDefault();
    setBusy(true);
    setMessage("");
    try {
      await api.reviewAbryHeatmap(resolved ? "reopen" : "resolve", branch.agency_id, branch.gl_account, reason);
      await refresh();
      setReason("");
      setMessage(resolved ? "Reopened. The review history was retained." : "Resolved. The underlying ledger variance is unchanged.");
    } catch (error) { setMessage(error.message); }
    finally { setBusy(false); }
  }
  if (!branch) return null;
  return <form onSubmit={submit}>
    <h3>Review November OpEx heat-map flags</h3>
    <p>{breaks.filter(row => row.action !== "resolve").length} flags awaiting review.</p>
    <label>Heat-map flag <select value={id(branch)} onChange={e => { setSelected(e.target.value); setReason(""); setMessage(""); }}>
      {breaks.map(row => <option key={id(row)} value={id(row)}>{row.agency_name} · {row.gl_name}</option>)}
    </select></label>
    <p>{resolved ? "Resolved" : "Open"} · Variance {usd(branch.variance)} · {branch.draft_commentary}</p>
    {resolved ? <p>{branch.reason} · {branch.reviewed_by} · {new Date(branch.reviewed_at).toLocaleString()}</p> :
      <label>Resolution reason <input value={reason} maxLength={500} disabled={role !== "analyst" || busy}
        onChange={e => setReason(e.target.value)} /></label>}
    {" "}<button disabled={role !== "analyst" || busy || (!resolved && !reason.trim())}>
      {resolved ? "Reopen flag" : "Mark resolved"}</button>
    {role !== "analyst" && <p className="muted">Switch to Analyst to record a review.</p>}
    {message && <p role="status">{message}</p>}
    <Commentary key={id(branch)} flag={branch} events={commentary} role={role} approver={approver} refresh={refresh} />
  </form>;
}

function CrosswalkUpload({ uploaded, role, bridge, refresh }) {
  const [file, setFile] = useState(null);
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState("");
  async function submit(e) {
    e.preventDefault();
    setBusy(true);
    setStatus("");
    try {
      if (file?.size > 50000) throw new Error("Choose a CSV smaller than 50 KB.");
      await api.abryCrosswalk(uploaded ? "reset" : "upload", uploaded ? "" : await file.text());
      setFile(null);
      await refresh();
      setStatus(uploaded ? "Baseline crosswalk restored." : "Kendrick identity links applied to the Q3 bridge.");
    } catch (error) { setStatus(error.message); }
    finally { setBusy(false); }
  }
  return <form onSubmit={submit}>
    <h3>Kendrick employee ID crosswalk</h3>
    <p>{uploaded ? "Kendrick identity links are active." : "Upload the missing Kendrick CSV to link legacy and branch employee IDs."}</p>
    <ul>{bridge.map(row => <li key={`${row.version} ${row.bucket}`}>{row.version} · {row.bucket}: ${row.change.toLocaleString()}</li>)}</ul>
    {!uploaded && <label>Employee crosswalk CSV <input key={String(uploaded)} type="file" accept=".csv,text/csv"
      disabled={busy || role !== "analyst"} onChange={e => setFile(e.target.files[0])} /></label>}
    {" "}<button disabled={busy || role !== "analyst" || (!uploaded && !file)}>
      {busy ? "Rebuilding…" : uploaded ? "Reset crosswalk upload" : "Upload crosswalk and rerun"}</button>
    {status && <p role="status">{status}</p>}
  </form>;
}

export default function Quality({ role }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [contracts, setContracts] = useState(null);
  const [approver, setApprover] = useState("Demo Reviewer");
  const refresh = async () => setData(await api.quality());

  useEffect(() => {
    api.quality().then(setData).catch((e) => setError(e.message));
  }, [role]);
  useEffect(() => {
    api.contracts().then(setContracts).catch(() => setContracts(null));
  }, []);

  if (error) return <p className="error-text">{error}</p>;
  if (!data) return <p className="muted">Loading…</p>;

  return (
    <section className="panel">
      <h2>Data quality</h2>
      <MonthlyClose data={data} role={role} />
      <p className="muted">
        Run <code>{data.run_id}</code>: <strong>{data.total_rows_dropped}</strong> rows dropped by pipeline rules.
      </p>
      {data.abry_reconciliation?.length > 0 && <>
        <h3>Rebuild vs. supplied Gold</h3>
        <ul>{data.abry_reconciliation.map(item => <li key={item.table}><code>{item.table}</code>: {item.passed ? `Matches at ${item.comparison_grain} grain` : "Differs from reference"}
          {" · "}{item.actual_rows.toLocaleString()} rebuilt / {item.expected_rows.toLocaleString()} reference rows</li>)}</ul>
        {role === "analyst" && <label>Approver name <input value={approver} maxLength={80}
          onChange={e => setApprover(e.target.value)} /></label>}
        <AbryMappingReview data={data} role={role} approver={approver}
          refresh={async () => { await refresh(); setContracts(await api.contracts()); }} />
        <DepartmentReview rows={data.hs_departments || []} role={role} approver={approver} refresh={refresh} />
        <MappingAudit rows={data.hs_mapping_audit} role={role} />
      </>}
      {data.abry_heatmap_review?.length > 0 &&
        <HeatmapReview breaks={data.abry_heatmap_review} role={role} approver={approver}
          commentary={data.hs_commentary || []} refresh={refresh} />}
      {data.abry_reconciliation?.length > 0 &&
        <CrosswalkUpload uploaded={!data.abry_reconciliation[0].crosswalk_baseline} bridge={data.abry_kendrick_bridge}
          role={role} refresh={async () => setData(await api.quality())} />}
      {!!data.hs_structure?.length && <><h3>Live Q3 structure changes</h3>
        <p>Observed department transfers do not move portfolio compensation. Branch-only transfers are not identified in the delivered payroll.</p>
        <ul>{data.hs_structure.map(row => <li key={row.version}>{row.version}: {row.people} detected, {row.reference_people}
          {" "}in the supplied reference · {row.people - row.reference_people} count gap · ${row.change} expense change</li>)}</ul></>}
      <table>
        <thead>
          <tr>
            <th>Job</th>
            <th>Input dataset</th>
            <th>Rule</th>
            <th>Rows dropped</th>
          </tr>
        </thead>
        <tbody>
          {data.rules.map((r, i) => (
            <tr key={i}>
              <td>{r.job_name}</td>
              <td>{r.dataset}</td>
              <td>{r.rule}</td>
              <td className="num">{r.rows_affected}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {contracts && <Contracts data={contracts} />}
    </section>
  );
}
