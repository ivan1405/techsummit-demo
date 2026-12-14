import { useEffect, useState } from "react";
import { api } from "../api.js";
import Contracts from "./Contract.jsx";

function ExpenseReview({ data, role, refresh }) {
  const [suggestions, setSuggestions] = useState({});
  const [busy, setBusy] = useState("");
  const [message, setMessage] = useState("");
  const reference = data.expense_reconciliation[0];
  const analyst = role === "analyst";
  const open = data.expense_exceptions.filter(row => row.issue === "Local account not in mapping" && row.status === "Open");
  async function act(key, fn) {
    setBusy(key);
    setMessage("");
    try { await fn(); } catch (error) { setMessage(error.message); }
    finally { setBusy(""); }
  }
  function change(action, local, account) {
    return act(action, async () => {
      const run = await api.changeExpenseMapping(action, reference.local_mapping_version, local, account);
      setSuggestions({});
      await refresh();
      setMessage(`Scoped rerun complete · ${run.run_id.slice(0, 8)}. See mapping_rule_id and mapping_version in Lineage.`);
    });
  }
  return <>
    <h3>Review suspense mappings</h3>
    <p>{open.reduce((n, row) => n + row.records, 0)} local account records remain in suspense. Active local chart version:{" "}
      <code title={reference.local_mapping_version}>{reference.local_mapping_version.slice(0, 12)}</code>.</p>
    {!analyst && <p className="muted">Switch to Analyst to approve or restore a rule. Suggestions never change data.</p>}
    <div className="table-wrap"><table>
      <thead><tr><th>Local account</th><th>Dataset suggests</th><th>AI suggestion</th><th>Review action</th></tr></thead>
      <tbody>{open.map(row => {
        const code = row.local_account;
        const suggestion = suggestions[code];
        return <tr key={code}>
          <td>{code} {row.local_account_name} · {row.records} records</td>
          <td>{row.suggested_account}</td>
          <td>{suggestion ? <>
            <strong>{suggestion.account} {suggestion.account_name}</strong> · {Math.round(suggestion.confidence * 100)}% confidence ({suggestion.source})
            <div>{suggestion.rationale}</div>
          </> : <button disabled={!!busy} onClick={() => act(code, async () => {
            const result = await api.suggestExpenseMapping(code);
            setSuggestions(current => ({ ...current, [code]: result }));
          })}>{busy === code ? "Getting suggestion…" : "Suggest mapping with AI"}</button>}</td>
          <td><button disabled={!analyst || !!busy || !suggestion}
            onClick={() => change("approve", code, suggestion.account)}>Approve {code}{suggestion ? ` → ${suggestion.account}` : ""} and rerun</button></td>
        </tr>;
      })}</tbody>
    </table></div>
    {!reference.baseline && <button disabled={!analyst || !!busy} onClick={() => change("reset")}>Restore baseline mapping</button>}
    {message && <p role="status">{message}</p>}
  </>;
}

function PayrollReview({ breaks, role, refresh }) {
  const [selected, setSelected] = useState("");
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const id = row => `${row.branch_code} ${row.period}`;
  const branch = breaks.find(row => id(row) === selected) || breaks[0];
  const resolved = branch?.action === "resolve";
  const usd = value => value.toLocaleString("en-US", { style: "currency", currency: "USD" });
  async function submit(e) {
    e.preventDefault();
    setBusy(true);
    setMessage("");
    try {
      await api.reviewExpenseReconciliation(resolved ? "reset" : "resolve", branch.period, branch.branch_code, reason);
      await refresh();
      setReason("");
      setMessage(resolved ? "Reopened. The review history was retained." : "Resolved. The underlying ledger variance is unchanged.");
    } catch (error) { setMessage(error.message); }
    finally { setBusy(false); }
  }
  if (!branch) return null;
  return <form onSubmit={submit}>
    <h3>Review payroll reconciliation</h3>
    <p>{breaks.filter(row => row.action !== "resolve").length} breaks awaiting review.</p>
    <label>Payroll break <select value={id(branch)} onChange={e => { setSelected(e.target.value); setReason(""); setMessage(""); }}>
      {breaks.map(row => <option key={id(row)}>{id(row)}</option>)}
    </select></label>
    <p>{resolved ? "Resolved" : "Open"} · Ledger {usd(branch.ledger_compensation)} · Payroll {usd(branch.payroll_register_compensation)}
      {" · "}Variance {usd(branch.variance)} ({(100 * branch.variance_pct).toFixed(2)}%)</p>
    {resolved ? <p>{branch.reason} · {branch.reviewed_by} · {new Date(branch.reviewed_at).toLocaleString()}</p> :
      <label>Resolution reason <input value={reason} maxLength={500} disabled={role !== "analyst" || busy}
        onChange={e => setReason(e.target.value)} /></label>}
    {" "}<button disabled={role !== "analyst" || busy || (!resolved && !reason.trim())}>
      {resolved ? "Reopen break" : "Mark resolved"}</button>
    {role !== "analyst" && <p className="muted">Switch to Analyst to record a review.</p>}
    {message && <p role="status">{message}</p>}
  </form>;
}

function TrialBalanceUpload({ uploaded, role, refresh }) {
  const [file, setFile] = useState(null);
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState("");
  async function submit(e) {
    e.preventDefault();
    setBusy(true);
    setStatus("");
    try {
      if (file?.size > 50000) throw new Error("Choose a CSV smaller than 50 KB.");
      await api.expenseTrialBalance(uploaded ? "reset" : "upload", uploaded ? "" : await file.text());
      setFile(null);
      await refresh();
      setStatus(uploaded ? "Baseline estimate restored." : "Submission rebuilt from YTD balances; the branch estimate was replaced.");
    } catch (error) { setStatus(error.message); }
    finally { setBusy(false); }
  }
  return <form onSubmit={submit}>
    <h3>November 2026 trial-balance delivery</h3>
    <p>{uploaded ? "A late branch submission is active." : "Submit a CSV for one missing branch to replace its estimate."}</p>
    {!uploaded && <label>Trial-balance CSV <input key={String(uploaded)} type="file" accept=".csv,text/csv"
      disabled={busy || role !== "analyst"} onChange={e => setFile(e.target.files[0])} /></label>}
    {" "}<button disabled={busy || role !== "analyst" || (!uploaded && !file)}>
      {busy ? "Rebuilding…" : uploaded ? "Reset trial-balance upload" : "Upload trial balance and rerun"}</button>
    {status && <p role="status">{status}</p>}
  </form>;
}

export default function Quality({ role }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [contracts, setContracts] = useState(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");

  useEffect(() => {
    api.quality().then(setData).catch((e) => setError(e.message));
    api.contracts().then(setContracts).catch(() => setContracts(null));
  }, []);

  if (error) return <p className="error-text">{error}</p>;
  if (!data) return <p className="muted">Loading…</p>;

  const hawksoft = data.mapping_coverage?.find((item) => item.source_system === "HawkSoft");
  const pending = data.mapping_exceptions?.some((item) =>
    item.source_code === "Grt Lakes Mutual" && item.candidate_mappings === "C002");
  async function changeMapping() {
    setBusy(true);
    setMessage("");
    try {
      const action = hawksoft.alias_approved ? "reset" : "approve";
      const run = await api.changeMapping(action, hawksoft.mapping_version);
      setData(await api.quality());
      setContracts(await api.contracts());
      setMessage(`Revenue rerun complete: ${run.run_id.slice(0, 8)}. Open Lineage and select carrier_id to see the active rule version.`);
    } catch (e) {
      setMessage(e.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="panel">
      <h2>Data quality</h2>
      <p className="muted">
        Run <code>{data.run_id}</code>: <strong>{data.total_rows_dropped}</strong> rows dropped by pipeline rules.
      </p>
      {data.expense_reconciliation?.length > 0 && <>
        <h3>Rebuild vs. supplied Gold</h3>
        <ul>{data.expense_reconciliation.map(item => <li key={item.table}><code>{item.table}</code>: {item.passed ? "Exact match" : item.tb_uploaded ? "Differs after late submission" : item.baseline ? "Different" : "Differs from baseline after approval"}
          {" · "}{item.actual_rows.toLocaleString()} rebuilt / {item.expected_rows.toLocaleString()} reference rows</li>)}</ul>
        <ExpenseReview data={data} role={role} refresh={async () => { setData(await api.quality()); setContracts(await api.contracts()); }} />
      </>}
      {data.expense_exceptions?.length > 0 && <>
        <h3>Mapping and reconciliation exceptions</h3>
        <div className="table-wrap"><table>
          <thead><tr><th>Issue</th><th>Status</th><th>Local account</th><th>Suggested fix</th><th>Records</th><th>Gross USD</th></tr></thead>
          <tbody>{data.expense_exceptions.map(item => <tr key={JSON.stringify([item.issue, item.status, item.local_account])}>
            <td>{item.issue}</td><td>{item.status}</td><td>{item.local_account} {item.local_account_name}</td>
            <td>{item.suggested_account}</td><td>{item.records}</td><td>{item.gross_usd.toLocaleString()}</td>
          </tr>)}</tbody>
        </table></div>
      </>}
      {data.expense_recon_breaks?.length > 0 &&
        <PayrollReview breaks={data.expense_recon_breaks} role={role} refresh={async () => setData(await api.quality())} />}
      {data.expense_reconciliation?.length > 0 &&
        <TrialBalanceUpload uploaded={data.expense_reconciliation[0].tb_uploaded} role={role} refresh={async () => setData(await api.quality())} />}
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
      {data.mapping_exceptions && (
        <>
          <h3>Unresolved source records</h3>
          <p className="muted">Unapproved mappings stay unresolved. Counts show delivered rows and distinct source records.</p>
          {data.mapping_exceptions.length === 0 ? <p>No unresolved records were found.</p> : (
            <table>
              <thead>
                <tr><th>Source</th><th>Issue</th><th>Status</th><th>Delivered / distinct</th><th>Candidates</th><th>Integration path</th></tr>
              </thead>
              <tbody>
                {data.mapping_exceptions.map((item) => (
                  <tr key={`${item.source_dataset}:${item.issue}:${item.source_code}`}>
                    <td>{item.source_dataset}</td>
                    <td>{item.issue}{item.source_code && <> (<code>{item.source_code}</code>)</>}</td>
                    <td>{item.mapping_status}</td>
                    <td className="num">{item.rows_affected} / {item.distinct_records}</td>
                    <td>{item.candidate_mappings || "—"}</td>
                    <td>{item.integration_suggestion}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </>
      )}
      {hawksoft && (
        <>
          <h3>Carrier mapping coverage</h3>
          <ul>
            {data.mapping_coverage.map(({ source_system, eligible, unresolved }) =>
              <li key={source_system}>{source_system}: {eligible - unresolved} / {eligible} carrier-bearing records mapped</li>)}
          </ul>
          <p>Active carrier mapping: <code title={hawksoft.mapping_version}>{hawksoft.mapping_version.slice(0, 12)}</code></p>
          {(pending || hawksoft.alias_approved) && (
            <>
              <button disabled={busy || role !== "analyst"} onClick={changeMapping}>
                {busy ? "Rerunning revenue…" : hawksoft.alias_approved ? "Restore baseline and rerun revenue"
                  : "Approve Grt Lakes Mutual → C002 and rerun revenue"}
              </button>
              {role !== "analyst" && <p className="muted">Switch to Analyst to approve or restore the mapping.</p>}
              {message && <p role="status">{message}</p>}
            </>
          )}
        </>
      )}
      {data.reconciliation?.length > 0 && (
        <>
          <h3>Financial reconciliation</h3>
          <ul>
            {data.reconciliation.map((item) => (
              <li key={item.table}><code>{item.table}</code>: {item.passed ? "Pass" : "Fail"} · net difference {item.delta_cents}¢
                · largest group difference {item.max_grain_delta_cents}¢ · tolerance {item.tolerance_cents}¢</li>
            ))}
          </ul>
        </>
      )}
      {contracts && <Contracts data={contracts} />}
    </section>
  );
}
