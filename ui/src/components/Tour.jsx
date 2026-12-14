import { useState } from "react";

const STEPS = [
  { tab: "chat", title: "Expense performance", ask: "Why did operating expenses grow faster than revenue in the last 12 months?",
    text: "Compare the two trailing-year windows through November 2026. Expand the SQL and MCP calls under the answer." },
  { tab: "chat", title: "Separate acquisitions from same-store growth", ask: "Split the cost increase between acquired branches and same-store.",
    text: "Compare the acquired cohort with the cost drivers of branches owned from the start of both windows." },
  { tab: "lineage", title: "Trace a number",
    text: "Trace gold.fact_pnl_mapped_monthly.amount through normalized ERP, trial balances and payroll. Select mapping_rule_id to see the codebooks and their versions." },
  { tab: "quality", title: "Review unresolved source records",
    text: "Review suspense accounts and baseline reconciliation. Suggested mappings are never applied automatically." },
  { tab: "dictionary", title: "Data dictionary and PII",
    text: "Inspect profiles and lineage, then preview or query Gold. Employee-level payroll IDs are tagged as sensitive; payroll details stay out of the SQL catalog." },
  { tab: "chat", title: "Restate the 2024 P&L", ask: "What would the 2024 P&L look like under today's mapping rules?",
    text: "Compare 2024 effective-dated rules with current rules. Reclassification does not change total spend." },
  { tab: "impact", title: "What-if impact",
    text: "Try dropping ytd_debit from bronze.trial_balance_ytd. Preview which downstream columns would break." },
  { tab: "quality", title: "Quality and contracts",
    text: "Rows dropped per rule in the last run, and the data contract of each gold table: schema, row counts and freshness." },
  { tab: "runs", title: "Schedules and alerts",
    text: "Simulate a late trial balance feed in Run history. Data quality separately shows branches missing their November file." },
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
