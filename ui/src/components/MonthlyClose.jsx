import { useState } from "react";
import { api } from "../api.js";

const number = n => n.toLocaleString("en-US");
const money = n => n == null ? "Unavailable" : n.toLocaleString("en-US", { style: "currency", currency: "USD" });
const when = value => new Date(value).toLocaleString();

export function MappingAudit({ rows, role }) {
  if (!rows?.length) return null;
  return <details><summary>Mapping approval audit</summary><ul>{rows.map(row =>
    <li key={row.approved_at}>{row.action} · {row.rule_id || row.mapping} · {role === "analyst" ? row.approver : "Named reviewer"}
      {" · "}{row.approver_role} · {when(row.approved_at)} · <code title={row.mapping_version}>{row.mapping_version.slice(0, 12)}</code></li>
  )}</ul></details>;
}

export function MonthlyClose({ data, role }) {
  const [error, setError] = useState("");
  const [downloading, setDownloading] = useState(false);
  if (!data.hs_detail) return null;
  const counts = Object.fromEntries(data.hs_workflow.map(row => [row.status, row.items]));
  const rules = counts["Auto: approved rule"] || 0;
  const proposals = counts["Auto: AI proposal >= 90% confidence, logged"] || 0;
  const review = counts["Proposed - needs review"] || 0;
  const manual = counts["Analyst approved"] || 0;
  const total = rules + proposals + review + manual;
  const real = data.hs_real_change[0], adobe = data.hs_adobe[0];
  async function download() {
    setError("");
    setDownloading(true);
    try {
      const url = URL.createObjectURL(await api.historyPackage());
      const link = Object.assign(document.createElement("a"), { href: url, download: "highstreet-mapping-history.zip" });
      link.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (e) { setError(e.message); }
    finally { setDownloading(false); }
  }
  return <>
    <h3>November 2026 monthly close</h3>
    <p>Expense detail coverage by spend · December 2025–November 2026 actuals</p>
    <ul>{data.hs_detail.map(row => <li key={row.stage}>{row.stage}: <strong>{Math.round(row.detail_pct)}% detail</strong>
      {" · "}{Math.round(row.account_total_pct)}% {row.stage.startsWith("NetSuite") ? "trial-balance-only" : "account totals only"}</li>)}</ul>
    <p><strong>{((rules + proposals) * 100 / total).toFixed(1)}% automatic</strong> against a 90% target · {number(total)} total items.
      High-confidence proposals are not approvals.</p>
    <ul><li>{number(rules)} approved-rule matches</li><li>{number(proposals)} high-confidence proposals</li>
      <li>{number(review)} need review</li>{manual > 0 && <li>{number(manual)} manually approved</li>}</ul>
    {real && adobe && <>
      <h3>Real spend change vs. reclassification</h3>
      <div className="table-wrap"><table><thead><tr><th>Real spend change</th><th>Reclassification</th></tr></thead>
        <tbody><tr><td><strong>{real.agency_name}</strong> · {real.gl_name}<br />{money(real.variance)} actual vs budget</td>
          <td><strong>Bellamy · Adobe</strong> · {adobe.period}<br />
            {adobe.from_gl} Supplies → {adobe.to_gl} Other Software · {money(adobe.amount)} moved; total expense unchanged.</td></tr></tbody></table></div>
    </>}
    <h3>Ownership-aware prior-year comparison</h3>
    <p>Use prior-year actuals while owned, pro forma before acquisition. Missing history is not zero.</p>
    <div className="table-wrap"><table><thead><tr><th>Prior basis</th><th>Agency-months</th><th>Acquisition months</th>
      <th>Current actual</th><th>Prior year</th><th>Change</th></tr></thead><tbody>{data.hs_ownership.map(row =>
      <tr key={row.prior_basis}><td>{row.prior_basis}</td><td>{number(row.agency_months)}</td>
        <td>{row.first_acquisition} – {row.last_acquisition}</td><td>{money(row.current_amount)}</td>
        <td>{money(row.prior_amount)}</td><td>{money(row.change)}</td></tr>)}</tbody></table></div>
    <h3>Mapping history package</h3>
    <p>Versioned mappings, supplied change log and exceptions, and live Analyst decisions.</p>
    <button disabled={role !== "analyst" || downloading} onClick={download}>Download mapping history ZIP</button>
    {error && <p role="alert">{error}</p>}
  </>;
}

export function DepartmentReview({ rows, role, approver, refresh }) {
  const [selection, setSelection] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const key = row => `${row.agency_id} ${row.department_rule}`;
  const pending = rows.filter(row => row.status === "Awaiting review");
  const selected = pending.find(row => key(row) === selection) || pending[0];
  async function decide(action) {
    setBusy(true);
    setError("");
    try {
      await api.departmentDecision(action, rows[0].department_version, selected?.agency_id, selected?.department_rule, approver);
      await refresh();
    } catch (e) { setError(e.message); }
    finally { setBusy(false); }
  }
  if (!rows.length) return null;
  return <>
    <h3>Stale SVC department postings</h3>
    <p>{pending.length} agency routing proposals await review. The baseline hierarchy suggests a successor; approval records an agency-specific version.</p>
    {selected && <><label>Department proposal <select value={key(selected)} onChange={e => setSelection(e.target.value)}>
      {pending.map(row => <option key={key(row)} value={key(row)}>{row.agency_id} · {row.department_code} → {row.department}</option>)}
    </select></label>
      <p>{number(selected.postings)} postings from {number(selected.people)} employees · Rule {selected.department_rule}</p>
      <button disabled={role !== "analyst" || busy || !approver.trim()} onClick={() => decide("approve")}>
        Approve department routing and rerun</button></>}
    {!rows[0].department_baseline && <button disabled={role !== "analyst" || busy} onClick={() => decide("reset")}>
      Restore baseline departments</button>}
    {error && <p role="alert">{error}</p>}
  </>;
}

export function Commentary({ flag, events, role, approver, refresh }) {
  const [draft, setDraft] = useState("");
  const [source, setSource] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const history = events.filter(row => row.agency_id === flag.agency_id && row.gl_account === flag.gl_account);
  const approved = history[0]?.action === "approve" ? history[0] : null;
  async function act(action) {
    setBusy(true);
    setError("");
    try {
      if (action === "draft") {
        const result = await api.draftCommentary(flag.agency_id, flag.gl_account);
        setDraft(result.commentary);
        setSource(result.source);
      } else {
        await api.saveCommentary(action, flag.agency_id, flag.gl_account, approver, draft);
        await refresh();
        setDraft("");
        setSource("");
      }
    } catch (e) { setError(e.message); }
    finally { setBusy(false); }
  }
  return <section>
    <h4>Variance commentary</h4>
    {approved && <p><strong>Approved:</strong> {approved.commentary}</p>}
    <button type="button" disabled={role !== "analyst" || busy} onClick={() => act("draft")}>Draft commentary with AI</button>
    {source && <p>First draft · {source}</p>}
    {(source || draft) && <><label>Commentary draft <textarea value={draft} maxLength={1200}
      onChange={e => setDraft(e.target.value)} disabled={busy || role !== "analyst"} /></label>
      <button type="button" disabled={busy || role !== "analyst" || !draft.trim() || !approver.trim()}
        onClick={() => act("approve")}>Approve commentary</button></>}
    {approved && <button type="button" disabled={busy || role !== "analyst" || !approver.trim()} onClick={() => act("reset")}>Reset commentary</button>}
    {!!history.length && <details><summary>Commentary audit</summary><ul>{history.map(row =>
      <li key={row.approved_at}>{row.action} · {role === "analyst" ? row.approver : "Named reviewer"} · {row.approver_role}
        {" · "}{when(row.approved_at)}{row.commentary && ` · ${row.commentary}`}</li>)}</ul></details>}
    {error && <p role="alert">{error}</p>}
  </section>;
}
