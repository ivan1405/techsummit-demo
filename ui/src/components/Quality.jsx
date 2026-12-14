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
        <ul>{data.expense_reconciliation.map(item => <li key={item.table}><code>{item.table}</code>: {item.passed ? "Exact match" : item.baseline ? "Different" : "Differs from baseline after approval"}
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
