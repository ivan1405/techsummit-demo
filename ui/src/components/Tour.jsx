import { useState } from "react";

const STEPS = [
  { tab: "chat", title: "Brokerage performance", ask: "Are we ahead of budget this year? Which regions are behind?",
    text: "Compare 2026 actuals with budget through the November close. Expand the SQL and MCP calls under the answer." },
  { tab: "chat", title: "Retention and carrier performance", ask: "Which region had the worst personal lines retention in 2024?",
    text: "Look at the Southeast, then ask why contingent income fell there in 2025." },
  { tab: "lineage", title: "Trace a number",
    text: "Trace revenue to the four AMS extracts, or trace carrier_id to the active version of the mapping CSV." },
  { tab: "quality", title: "Review unresolved source records",
    text: "Leave ambiguous EZLynx fees unresolved. Switch to Analyst to approve the suggested HawkSoft alias, rerun revenue, and compare coverage. Restore the baseline when done." },
  { tab: "dictionary", title: "Data dictionary and PII",
    text: "Every column with type, profile and upstream. Personal data is tagged PII and masked for readers: switch to Analyst in the header to see raw values. Click ? to ask about a column." },
  { tab: "dictionary", title: "Onboard a new source",
    text: "+ Add data source > Saved connection 'brokerage' > agency_service_cases. Review the suggested agency_id link, validate, approve, then Accept & implement." },
  { tab: "impact", title: "What-if impact",
    text: "Try dropping AgencyCommission from bronze.epic_commissions. Preview which downstream columns would break." },
  { tab: "quality", title: "Quality and contracts",
    text: "Rows dropped per rule in the last run, and the data contract of each gold table: schema, row counts and freshness." },
  { tab: "runs", title: "Schedules and alerts",
    text: "Simulate late delivery for hawksoft_commissions or gl_operating_expense and run the pipeline. An alert shows that the last delivery was reused; Deliver now clears the simulation." },
  { tab: "chat", title: "Ask what happened", ask: "Is any data late?",
    text: "The chatbot reads the same alerts. Try also: What changed since the last run?" },
];

export default function Tour({ onClose, onTab, onAsk }) {
  const [i, setI] = useState(0);
  const step = STEPS[i];
  const go = (n) => {
    setI(n);
    onTab(STEPS[n].tab);
  };

  return (
    <aside className="tour" role="dialog" aria-label="Guided tour">
      <div className="tour-head">
        <span className="muted">Guided tour · {i + 1}/{STEPS.length}</span>
        <button className="link-button" onClick={onClose} aria-label="Close tour">Close</button>
      </div>
      <h3>{step.title}</h3>
      <p>{step.text}</p>
      <div className="tour-actions">
        <button className="ghost" disabled={i === 0} onClick={() => go(i - 1)}>Back</button>
        {step.ask && <button className="ghost" onClick={() => onAsk(step.ask)}>Ask "{step.ask}"</button>}
        {i < STEPS.length - 1
          ? <button className="primary" onClick={() => go(i + 1)}>Next</button>
          : <button className="primary" onClick={onClose}>Finish</button>}
      </div>
    </aside>
  );
}
