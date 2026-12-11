import { useEffect, useState } from "react";
import { api } from "../api.js";
import Contracts from "./Contract.jsx";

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
