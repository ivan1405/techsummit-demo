import { useEffect, useState } from "react";
import { api } from "../api.js";

const PREVIEW_ROWS = 50;
const identifier = (name) => /^[a-z_][a-z0-9_]*$/.test(name) ? name : `"${name.replaceAll('"', '""')}"`;

function Results({ result, total }) {
  const count = result.rows.length;
  return (
    <>
      <p className="muted" role="status">
        {total != null ? `Showing ${count} of ${total} rows` :
          result.truncated ? `Showing ${count} of ${count}+ rows (result capped)` :
          `${count} ${count === 1 ? "row" : "rows"}`} · {result.elapsed_ms} ms
      </p>
      {count > 0 && (
        <div className="dict-query-results" tabIndex={0} aria-label="Query results">
          <table>
            <thead><tr>{result.columns.map((name, i) => <th key={i} scope="col">{name}</th>)}</tr></thead>
            <tbody>
              {result.rows.map((row, i) => (
                <tr key={i}>{row.map((value, j) => (
                  <td key={j}>{value == null ? <span className="muted">NULL</span> :
                    typeof value === "object" ? JSON.stringify(value) : String(value)}</td>
                ))}</tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}

export default function TableData({ dataset, mode }) {
  const defaultSql = `SELECT * FROM ${dataset.dataset.split(".").map(identifier).join(".")} LIMIT ${PREVIEW_ROWS}`;
  const [sql, setSql] = useState(defaultSql);
  const [request, setRequest] = useState(() => mode === "preview" ? { sql: defaultSql } : null);
  const [outcome, setOutcome] = useState(null);
  const current = outcome?.request === request ? outcome : null;
  const busy = Boolean(request && !current);
  const canRun = !busy && sql.trim();

  useEffect(() => {
    if (!request) return;
    let active = true;
    api.query(request.sql, mode === "preview" ? PREVIEW_ROWS : undefined)
      .then((result) => { if (active) setOutcome({ request, result }); })
      .catch((error) => { if (active) setOutcome({ request, error: error.message }); });
    return () => { active = false; };
  }, [request, mode]);

  const run = () => { if (canRun) setRequest({ sql }); };
  const reset = () => {
    setSql(defaultSql);
    setRequest(null);
    setOutcome(null);
  };

  return (
    <div className="dict-query">
      {mode === "query" && (
        <form onSubmit={(event) => { event.preventDefault(); run(); }}>
          <label>
            SQL query
            <textarea value={sql} rows={4} spellCheck={false} onChange={(event) => setSql(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) {
                  event.preventDefault();
                  run();
                }
              }} />
          </label>
          <div className="dict-query-actions">
            <button type="submit" className="primary" disabled={!canRun}>Run query</button>
            <button type="button" className="button-link" onClick={reset}>Reset</button>
            <span className="muted">Read-only · up to 500 rows · Ctrl/Cmd+Enter</span>
          </div>
        </form>
      )}
      {busy && <p className="muted" role="status">{mode === "preview" ? "Loading preview…" : "Running query…"}</p>}
      {current?.error && <p className="warning" role="alert">{current.error}</p>}
      {current?.result && <Results result={current.result}
        total={mode === "preview" && dataset.rows >= current.result.rows.length ? dataset.rows : null} />}
    </div>
  );
}
