"""Aggregates the synthetic expense-mapping gold tables into the datasets the demo dashboard draws."""
import pandas as pd, numpy as np, json, os

G = "/home/claude/expense_demo_data/gold"
OUT = "/home/claude/dash2_data"
os.makedirs(OUT, exist_ok=True)
SRC = open(__file__).read()

g = pd.read_csv(f"{G}/fact_pnl_mapped_monthly.csv", dtype={"account": str})
acc = pd.read_csv(f"{G}/dim_account.csv", dtype={"account": str})
br = pd.read_csv(f"{G}/dim_branch.csv")
exc = pd.read_csv(f"{G}/fact_mapping_exceptions.csv", dtype=str)
rec = pd.read_csv(f"{G}/fact_reconciliation_monthly.csv")
drv = pd.read_csv(f"{G}/fact_payroll_drivers_monthly.csv")
g = g.merge(acc[["account", "pl_group", "pl_line", "in_adjusted_ebitda"]], on="account")
g = g.merge(br[["branch_code", "region", "erp_integrated", "central_payroll", "acquisition_date"]], on="branch_code", how="left")

L12 = ("2025-12", "2026-11"); P12 = ("2024-12", "2025-11")
w = lambda d, a: d[(d.period >= a[0]) & (d.period <= a[1])]
REV = g.pl_group == "Revenue"
EXP = (~REV) & (g.pl_group != "Suspense")

def write(name, rows, desc):
    with open(f"{OUT}/{name}.json", "w") as f:
        json.dump({"rows": rows, "meta": [{"label": "build_dash2.py", "value": SRC, "type": "code", "lang": "python"},
                                          {"label": "Input", "value": "Synthetic gold tables: fact_pnl_mapped_monthly, fact_mapping_exceptions, fact_reconciliation_monthly, fact_payroll_drivers_monthly, dim_branch, dim_account"},
                                          {"label": "What", "value": desc}]}, f)
r4 = lambda x: None if x is None or (isinstance(x, float) and np.isnan(x)) else round(float(x), 4)

def src_cat(row_src, central, integrated):
    return {"ERP": "ERP transactions", "Payroll register": "Payroll register", "ERP conversion summary": "ERP conversion summary (pre-cutover)",
            "Trial balance": "Trial balance (summary)", "Estimate (TB not received)": "Estimate (TB not received)"}[row_src]
g["source_group"] = [src_cat(s, c, i) for s, c, i in zip(g.source, g.central_payroll, g.erp_integrated)]

# ---------------- KPIs
gl = w(g, L12); gp = w(g, P12)
adj = lambda d: d[EXP.loc[d.index] & d.in_adjusted_ebitda].amount.sum()
rev_l, rev_p = gl[REV.loc[gl.index]].amount.sum(), gp[REV.loc[gp.index]].amount.sum()
opx_l, opx_p = adj(gl), adj(gp)
e_l = gl[EXP.loc[gl.index]]
detail = e_l[e_l.detail_level == "Transaction detail"].amount.sum() / e_l.amount.sum()
direct = e_l[e_l.mapping_rule_id.str.startswith(("PR-", "ERP-GL", "VR-")) | (e_l.mapping_rule_id.str.startswith("CM-") & ~e_l.mapping_rule_id.isin(
    pd.read_csv("/home/claude/expense_demo_data/mapping/local_coa_mapping.csv").query("rule_type=='Allocation'").rule_id))].amount.sum() / e_l.amount.sum()
openx = exc[exc.status == "Open"]
kpi = [dict(metric="l12m", opex_l12m=round(opx_l), opex_prior_l12m=round(opx_p), opex_growth=r4(opx_l / opx_p - 1),
            revenue_l12m=round(rev_l), revenue_growth=r4(rev_l / rev_p - 1), opex_pct_revenue=r4(opx_l / rev_l), opex_pct_revenue_prior=r4(opx_p / rev_p),
            adj_ebitda_margin_l12m=r4(1 - opx_l / rev_l), adj_ebitda_margin_prior=r4(1 - opx_p / rev_p),
            expense_with_detail=r4(detail), expense_summary_only=r4(1 - detail), mapped_by_direct_rule=r4(direct), mapped_by_allocation=r4(1 - direct),
            open_exceptions=int(len(openx)), open_exception_amount=round(openx.amount.astype(float).abs().sum()),
            auto_resolved=int((exc.status.str.startswith("Auto")).sum()),
            branches=int((br.branch_code != "HQ").sum()), branches_erp=int(((br.erp_integrated == True) & (br.branch_code != "HQ")).sum()),
            branches_tb=int((br.erp_integrated == False).sum()), branches_own_payroll=int((br.central_payroll == False).sum()))]
write("kpis", kpi, "Headline figures: last 12 months to Nov 2026 vs the 12 months before, mapping coverage and open exceptions.")

# ---------------- Coverage by month (share of expenses by source)
cov = g[EXP].groupby(["period", "source_group"]).amount.sum().reset_index()
cov_rows = [dict(period=p, source=s, amount=round(a)) for p, s, a in cov.itertuples(index=False)]
write("coverage_monthly", cov_rows, "Monthly expenses by the source that explains them: ERP transactions and payroll register give detail; conversion summaries, trial balances and estimates are summary only.")

# ---------------- Coverage by branch type (L12)
def btype(i, c):
    if i: return "ERP integrated"
    return "Trial balance + central payroll" if c else "Trial balance + own payroll"
e_l = e_l.assign(btype=[btype(i, c) if b != "HQ" else "Corporate HQ" for i, c, b in zip(e_l.erp_integrated, e_l.central_payroll, e_l.branch_code)])
bt = []
for t, d in e_l.groupby("btype"):
    n = br[np.array([btype(i, c) == t for i, c in zip(br.erp_integrated, br.central_payroll)]) & (br.branch_code != "HQ").values].shape[0] if t != "Corporate HQ" else 1
    bt.append(dict(branch_type=t, branches=int(n), expenses=round(d.amount.sum()), share_of_expenses=r4(d.amount.sum() / e_l.amount.sum()),
                   with_detail=r4(d[d.detail_level == "Transaction detail"].amount.sum() / d.amount.sum())))
order = {"ERP integrated": 0, "Trial balance + central payroll": 1, "Trial balance + own payroll": 2, "Corporate HQ": 3}
bt.sort(key=lambda x: order[x["branch_type"]])
write("coverage_by_type", bt, "Last 12 months: expenses and the share with transaction-level detail, by how the branch reports.")

# ---------------- Exceptions
ex = exc.copy(); ex["amount"] = ex.amount.astype(float)
ex = ex.merge(br[["branch_code", "branch_name"]], on="branch_code", how="left")
summ = []
for (issue, status), d in ex.groupby(["issue", "status"]):
    summ.append(dict(issue=issue, status=status, count=int(len(d)), amount=round(d.amount.abs().sum())))
write("exception_summary", summ, "All mapping exceptions by issue and status.")
op = ex[ex.status == "Open"].sort_values("amount", key=lambda s: -s.abs())
oq = [dict(exception_id=r.exception_id, period=r.period, branch=r.branch_name, source=r.source, local_account=(r.local_account if isinstance(r.local_account, str) else "") + (" " + r.local_account_name if isinstance(r.local_account_name, str) else ""),
           issue=r.issue, amount=round(r.amount), suggested=(r.suggested_account if isinstance(r.suggested_account, str) else ""), confidence=(float(r.confidence) if isinstance(r.confidence, str) and r.confidence not in ("", "nan") else None))
      for r in op.itertuples()]
write("open_exceptions", oq, "Open exceptions waiting for an FP&A decision, largest first.")

# ---------------- Expense bridge L12 vs prior L12
full_prior = set(br.branch_code[(br.acquisition_date.fillna("2000-01-01") <= "2024-12-01")]) | {"HQ"}
same = lambda d: d[d.branch_code.isin(full_prior)]
def by_line(d): return d[EXP.loc[d.index] & d.in_adjusted_ebitda].groupby("pl_line").amount.sum()
sl, sp = by_line(same(gl)), by_line(same(gp))
acq_delta = (opx_l - sl.sum()) - (opx_p - sp.sum())
groups = [("Producer compensation", ["Producer compensation"]), ("Salaries", ["Salaries", "Temporary labor"]), ("Benefits & payroll taxes", ["Benefits & payroll taxes"]),
          ("Occupancy", ["Occupancy"]), ("Technology", ["Technology"]), ("Other operating", ["Sales & marketing", "Travel & entertainment", "Professional fees", "Insurance & licensing", "Other G&A"])]
bridge = [dict(step="Prior 12 months", kind="total", value=round(opx_p))]
for name, lines in groups:
    bridge.append(dict(step=name, kind="same_store", value=round(sum(sl.get(l, 0) - sp.get(l, 0) for l in lines))))
bridge.append(dict(step="Acquired branches", kind="acquired", value=round(acq_delta)))
bridge.append(dict(step="Last 12 months", kind="total", value=round(opx_l)))
write("bridge", bridge, "Adjusted operating expenses, Dec 2024-Nov 2025 to Dec 2025-Nov 2026. Same-store = branches owned before Dec 2024 plus HQ; acquired = all other branches.")

# ---------------- Cost per FTE (quarterly, payroll register)
drv["q"] = pd.PeriodIndex(drv.period, freq="M").asfreq("Q").astype(str)
qq = drv.groupby("q").agg(base=("base_pay", "sum"), hc=("headcount", "sum"), health=("health_benefits", "sum"), enr=("benefits_enrolled", "sum"),
                          comm=("commission_pay", "sum")).reset_index()
months_in_q = drv.groupby("q").period.nunique()
cpf = []
for r in qq.itertuples():
    m = months_in_q[r.q]
    cpf.append(dict(quarter=r.q.replace("Q", " Q"), headcount=round(r.hc / m), base_salary_per_fte=round(r.base / r.hc * 12), health_cost_per_enrolled=round(r.health / r.enr * 12)))
write("cost_per_fte", cpf, "Quarterly from the payroll register (central-payroll branches and HQ): average headcount, annualised base salary per FTE and annualised health cost per enrolled employee.")

# ---------------- P&L by line
lines = acc[~acc.pl_group.isin(["Suspense"])].drop_duplicates("pl_line")[["pl_line", "pl_group"]]
pnl = []
for r in lines.itertuples():
    a = gl[gl.pl_line == r.pl_line].amount.sum(); b = gp[gp.pl_line == r.pl_line].amount.sum()
    pnl.append(dict(pl_line=r.pl_line, pl_group=r.pl_group, l12m=round(a), prior_l12m=round(b), change=r4(a / b - 1 if b else None), pct_of_revenue=r4(a / rev_l)))
write("pnl_lines", pnl, "Consolidated P&L by reporting line: last 12 months vs the 12 months before, and share of revenue.")

# ---------------- Regions
reg = []
for rname, d in gl[gl.branch_code != "HQ"].groupby("region"):
    rv_ = d[d.pl_group == "Revenue"].amount.sum(); ex_ = d[(d.pl_group != "Revenue") & d.in_adjusted_ebitda & (d.pl_group != "Suspense")]
    ee = d[(d.pl_group != "Revenue") & (d.pl_group != "Suspense")]
    reg.append(dict(region=rname, branches=int((br.region == rname).sum()), revenue=round(rv_), opex=round(ex_.amount.sum()), branch_margin=r4(1 - ex_.amount.sum() / rv_),
                    with_detail=r4(ee[ee.detail_level == "Transaction detail"].amount.sum() / ee.amount.sum())))
write("regions", reg, "Last 12 months by region (branches only, before HQ costs): revenue, operating expenses, branch margin and share of expenses with transaction detail.")
print(kpi, bridge, bt, summ, cpf[-3:], sep="\n")
