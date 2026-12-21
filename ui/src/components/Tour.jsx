import { useState } from "react";

const STEPS = [
  { tab: "quality", title: "November monthly close",
    text: "Start with NetSuite and Paycor coverage, the automation funnel, and a real change beside an Adobe reclassification." },
  { tab: "chat", title: "Highstreet expense mix", ask: "What was the operating expense mix in the last 12 months?",
    text: "Compare compensation, other operating expense and non-recurring expense. Expand the SQL under the answer." },
  { tab: "chat", title: "November variance flags", ask: "What did the November 2026 Other OpEx heat map flag?",
    text: "Separate reclassifications and timing from genuine changes and items still awaiting review." },
  { tab: "lineage", title: "Trace a number",
    text: "Trace gold.fact_expense_mapped_monthly.amount through NetSuite, Tipalti, Concur, Paycor and trial balances. Select rule_id to see mapping versions." },
  { tab: "quality", title: "Review unresolved source records",
    text: "Review Paycor earnings codes and the November heat map. Suggested mappings are never applied automatically. Upload the Kendrick crosswalk to see the compensation bridge change." },
  { tab: "dictionary", title: "Data dictionary and PII",
    text: "Inspect profiles and lineage, then preview or query Gold. Readers see masked employee IDs in bridge detail." },
  { tab: "chat", title: "Restate producer draws", ask: "How would McAllister's SAL2 producer draws look under current rules?",
    text: "Compare the delivered and approved earnings-code mappings. Reclassification does not change total spend." },
  { tab: "impact", title: "What-if impact",
    text: "Try dropping source_amount from bronze.trial_balances. Preview which downstream columns would break." },
  { tab: "quality", title: "Quality and contracts",
    text: "Rows dropped per rule in the last run, and the data contract of each gold table: schema, row counts and freshness." },
  { tab: "runs", title: "Schedules and alerts",
    text: "Simulate a late trial-balance delivery in Run history." },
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
