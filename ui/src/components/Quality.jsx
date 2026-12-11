import { useEffect, useState } from "react";
import { api } from "../api.js";
import Contracts from "./Contract.jsx";

export default function Quality() {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [contracts, setContracts] = useState(null);

  useEffect(() => {
    api.quality().then(setData).catch((e) => setError(e.message));
    api.contracts().then(setContracts).catch(() => setContracts(null));
  }, []);

  if (error) return <p className="error-text">{error}</p>;
  if (!data) return <p className="muted">Loading…</p>;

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
          <p className="muted">Candidate mappings are suggestions only. None are applied to the synthetic gold snapshots.</p>
          {data.mapping_exceptions.length === 0 ? <p>No unresolved records were found.</p> : (
            <table>
              <thead>
                <tr><th>Source</th><th>Issue</th><th>Status</th><th>Records</th><th>Candidates</th><th>Integration path</th></tr>
              </thead>
              <tbody>
                {data.mapping_exceptions.map((item) => (
                  <tr key={`${item.source_dataset}:${item.issue}:${item.source_code}`}>
                    <td>{item.source_dataset}</td>
                    <td>{item.issue}{item.source_code && <> (<code>{item.source_code}</code>)</>}</td>
                    <td>{item.mapping_status}</td>
                    <td className="num">{item.rows_affected}</td>
                    <td>{item.candidate_mappings || "—"}</td>
                    <td>{item.integration_suggestion}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </>
      )}
      {contracts && <Contracts data={contracts} />}
    </section>
  );
}
