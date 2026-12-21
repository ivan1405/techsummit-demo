import { useCallback, useEffect, useState } from "react";
import { api, getRole, setRole as storeRole } from "./api.js";
import Chat from "./components/Chat.jsx";
import Dictionary from "./components/Dictionary.jsx";
import Impact from "./components/Impact.jsx";
import Lineage from "./components/Lineage.jsx";
import Quality from "./components/Quality.jsx";
import Runs from "./components/Runs.jsx";
import Tour from "./components/Tour.jsx";

const TABS = { chat: "Chat", lineage: "Lineage", dictionary: "Data dictionary", impact: "Impact analysis", quality: "Data quality", runs: "Run history" };

export default function App() {
  const [tab, setTabState] = useState(() => (location.hash.slice(1) in TABS ? location.hash.slice(1) : "chat"));
  const setTab = (id) => {
    setTabState(id);
    history.replaceState(null, "", `#${id}`);
  };
  const [health, setHealth] = useState(null);
  const [role, setRoleState] = useState(getRole);
  const [alerts, setAlerts] = useState([]);
  const refreshAlerts = useCallback(() => api.alerts().then((a) => setAlerts(a.active)).catch(() => setAlerts([])), []);
  useEffect(() => {
    refreshAlerts();
    const id = setInterval(refreshAlerts, 30000);
    return () => clearInterval(id);
  }, [refreshAlerts]);
  const setRole = (next) => {
    storeRole(next);
    setRoleState(next);
  };
  const [touring, setTouring] = useState(() => new URLSearchParams(location.search).has("tour"));
  const closeTour = () => {
    setTouring(false);
    history.replaceState(null, "", location.pathname + location.hash);
  };
  const [question, setQuestion] = useState(null);
  const ask = (text, draft = false) => {
    setQuestion({ text, draft, id: Date.now() });
    setTab("chat");
  };
  const [dark, setDark] = useState(() => document.documentElement.classList.contains("dark"));
  const toggleTheme = () => {
    const next = !dark;
    document.documentElement.classList.toggle("dark", next);
    localStorage.setItem("theme", next ? "dark" : "light");
    setDark(next);
  };

  useEffect(() => {
    const onHash = () => location.hash.slice(1) in TABS && setTabState(location.hash.slice(1));
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);

  useEffect(() => {
    api.health().then((h) => {
      setHealth(current => ({ ...h, llm_status: current?.llm_status || h.llm_status }));
      if (!h.roles?.includes(getRole())) setRole("reader");
    }).catch(() => setHealth({ status: "down" }));
    const updateModel = ({ detail }) => setHealth(current => ({ ...current, llm_status: detail }));
    window.addEventListener("llm-status", updateModel);
    return () => window.removeEventListener("llm-status", updateModel);
  }, []);

  const modelLabel = health?.status !== "ok" ? "Agent offline" : {
    disabled: "Demo mode (no LLM)",
    unchecked: "LLM: not yet checked",
    available: `LLM: ${health.model}`,
    unavailable: "LLM: unavailable — demo mode",
  }[health.llm_status];

  return (
    <div className="app">
      <header>
        <div className="brand">
          <img src="/assets/logo-dark.svg" alt="Parser" />
          <span className="divider" />
          <div>
            <h1>Data Assistant</h1>
            <p>Medallion lakehouse · MCP · LangGraph</p>
          </div>
        </div>
        <nav role="tablist">
          {Object.entries(TABS).map(([id, label]) => (
            <button key={id} role="tab" aria-selected={tab === id} onClick={() => setTab(id)}>
              {label}
            </button>
          ))}
        </nav>
        <div className="header-end">
          {alerts.length > 0 && (
            <button className="badge down alert-badge" onClick={() => setTab("runs")}
                    title={alerts.map((a) => `${a.dataset}: ${a.message}`).join("\n")}>
              {alerts.length} alert{alerts.length > 1 ? "s" : ""}
            </button>
          )}
          <span className={`badge ${health?.status === "ok" && health.llm_status !== "unavailable" ? "ok" : "down"}`}>
            {modelLabel}
          </span>
          <label className="role-select" title="Data role for chat and dictionary: readers see personal data masked">
            <select aria-label="Data role" className={role === "analyst" ? "pii-on" : ""} value={role}
                    onChange={(e) => setRole(e.target.value)}>
              {(health?.roles || ["reader"]).map((r) => (
                <option key={r} value={r}>{r === "analyst" ? "Analyst · PII visible" : "Reader · PII masked"}</option>
              ))}
            </select>
          </label>
          <button className="theme-toggle" onClick={() => setTouring(true)} aria-pressed={touring}>Tour</button>
          <button className="theme-toggle" onClick={toggleTheme} aria-pressed={dark}>
            {dark ? "Light" : "Dark"} mode
          </button>
        </div>
      </header>
      <main>
        <Chat question={question} hidden={tab !== "chat"} />
        {tab === "lineage" && <Lineage onAsk={ask} role={role} />}
        {tab === "dictionary" && <Dictionary onAsk={ask} onDraft={(text) => ask(text, true)} role={role} />}
        {tab === "impact" && <Impact />}
        {tab === "quality" && <Quality role={role} />}
        {tab === "runs" && <Runs onAlerts={refreshAlerts} />}
      </main>
      {touring && <Tour onClose={closeTour} onTab={setTab} onAsk={ask} />}
    </div>
  );
}
