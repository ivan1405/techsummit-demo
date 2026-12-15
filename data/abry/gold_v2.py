"""Gold layer for the v2 expense-mapping dataset: approved mappings, mapped expense data, Nov 2026 workflow
(proposals), Other OpEx heat map with classified flags and draft commentary, compensation workbook and
quarterly compensation bridge by person, reconciliation and change log. Seed 12. All synthetic."""
import numpy as np, pandas as pd, os, re
rng = np.random.default_rng(12)
OUT = "/home/claude/expense_v2"; R = f"{OUT}/raw"; M = f"{OUT}/mapping"; G = f"{OUT}/gold"
S = pd.read_pickle("/home/claude/_v2state.pkl")
ag = S["ag"]; agx = ag.set_index("agency_id"); P = lambda s: pd.Period(s, "M")
coa = pd.read_csv(f"{M}/reference/chart_of_accounts.csv", dtype=str)
CAT2GL = dict(zip(coa.standard_category, coa.gl_account)); GL2CAT = dict(zip(coa.gl_account, coa.standard_category))
sub2a = dict(zip(ag.netsuite_subsidiary, ag.agency_id)); pc2a = dict(zip(ag.paycor_company, ag.agency_id)); a2pc = dict(zip(ag.agency_id, ag.paycor_company))
NOV = "2026-11"
APPROVER = {"payroll": "Payroll Manager", "coa": "FP&A Lead", "vendor": "Accounting Manager", "dept": "HR Business Partner", "id": "Payroll Manager"}

# ------------------------------------------------ inject Nov 2026 new items into raw (new vendors, new earnings code)
tip = pd.read_csv(f"{R}/tipalti/bill_lines.csv", dtype={"gl_account": str})
gl = pd.read_csv(f"{R}/netsuite/gl_transaction_lines.csv", dtype={"gl_account": str, "department": str, "location": str}).fillna("")
pay = pd.read_csv(f"{R}/paycor/earnings_detail.csv")
NEWV = [("Canva", "Design subscription", "6200", "Marketing", .93), ("Calendly", "Scheduling software", "6100", "Software", .95), ("Gong", "Call recording licences", "6100", "Software", .9),
        ("ADP Screening", "Background checks", "6900", "Other G&A", .74), ("Uber for Business", "Client visits", "6300", "Travel & meals", .88), ("Local Chamber Gala", "Event sponsorship", "6900", "Marketing", .62)]
integ_now = ag[ag.integrated & ag.conversion.apply(lambda c: c is not None and c <= P(NOV))]
new_tip = []; new_gl = []
for i, a in enumerate(rng.choice(integ_now.agency_id, 26, replace=False)):
    v, d, glc, truth_cat, conf = NEWV[i % len(NEWV)]
    amt = round(float(rng.uniform(120, 1800)), 2); ref = f"TIPN{i:05d}"; sub = agx.loc[a, "netsuite_subsidiary"]; loc = S["BR_OF"][a][0]
    new_tip.append((ref, NOV, sub, loc, v, d, glc, amt)); new_gl.append((f"NSN{i:06d}", NOV, sub, loc, "", glc, amt, "TIPALTI", ref, v))
tip = pd.concat([tip, pd.DataFrame(new_tip, columns=tip.columns)], ignore_index=True)
gl = pd.concat([gl, pd.DataFrame(new_gl, columns=gl.columns)], ignore_index=True)
retro_ag = list(rng.choice(ag.agency_id, 6, replace=False))
m = (pay.period == NOV) & pay.paycor_company.isin([a2pc[a] for a in retro_ag]) & pay.earnings_code.isin(["REG", "SAL", "BASE", "R1"])
idx = pay[m].sample(frac=.15, random_state=1).index
pay.loc[idx, "earnings_code"] = "RETRO"; pay.loc[idx, "earnings_description"] = "Retro Pay Adjustment"
tip.to_csv(f"{R}/tipalti/bill_lines.csv", index=False); gl.to_csv(f"{R}/netsuite/gl_transaction_lines.csv", index=False); pay.to_csv(f"{R}/paycor/earnings_detail.csv", index=False)

# ------------------------------------------------ approved mappings
cur_pay = pd.read_csv(f"{M}/current/paycor_earnings_code_mapping.csv", dtype=str)
cpm = {(r.paycor_company, r.earnings_code): r.gl_account for r in cur_pay.itertuples()}
truth_type = {}
for a, c in S["cat"].items():
    for t, (code, d) in c.items(): truth_type[(a, code)] = t
for (a, t), (_, (code, d)) in S["corr"].items(): truth_type[(a, code)] = t
for a in S["spot"]: truth_type[(a, "SPOT")] = "Bonus"
for a in retro_ag: truth_type[(a, "RETRO")] = "Salary"
codes_seen = pay.groupby(["paycor_company", "earnings_code", "earnings_description"]).agg(first=("period", "min"), last=("period", "max"), rows=("amount", "size"), amount=("amount", "sum")).reset_index()
apm = []; chg = []; rid = 0
for r in codes_seen.itertuples():
    a = pc2a[r.paycor_company]; t = truth_type[(a, r.earnings_code)]; std_gl = CAT2GL[t]; cur = cpm.get((r.paycor_company, r.earnings_code))
    rid += 1; rule = f"PAY-{rid:04d}"
    if r.earnings_code == "RETRO": method, status, appr = "New code in Nov 2026: AI proposal (description match)", "Pending review", ""
    elif cur is None: method, status, appr = "New code: AI proposal approved", "Approved", "2026-12-01"
    elif cur != std_gl: method, status, appr = f"Corrected: was {cur} ({GL2CAT[cur]}); restates history", "Approved", "2026-12-01"
    else: method, status, appr = "Existing mapping confirmed", "Approved", "2026-12-01"
    apm.append((rule, r.paycor_company, a, r.earnings_code, r.earnings_description, t, std_gl, method, status, APPROVER["payroll"] if appr else "", appr, r.first, r.last, round(r.amount, 2)))
    if not method.startswith("Existing"):
        chg.append((rule, "Paycor earnings code", f"{r.paycor_company}/{r.earnings_code}", cur or "(unmapped)", std_gl, "2024-01" if "restates" in method else r.first, "Yes" if "restates" in method else "No", status, APPROVER["payroll"] if appr else "", appr, method))
apm = pd.DataFrame(apm, columns=["rule_id", "paycor_company", "agency_id", "earnings_code", "earnings_description", "earnings_type", "gl_account", "method", "status", "approver", "approved_date", "first_seen", "last_seen", "amount_mapped"])

# entity chart mapping: one standard per local chart, splits for combined accounts (shares from integrated agencies' 2025 mix)
T2L, TPL, NEWACCT = S["T2L"], S["TPL"], S["NEWACCT"]
opx, tc = S["opx"], S["tc"]
mix = pd.concat([opx[opx.period.str[:4] == "2025"].groupby("standard_category").amount.sum(), tc[tc.period.str[:4] == "2025"].groupby("comp_type").amount.sum()])
cur_ent = pd.read_csv(f"{M}/current/entity_coa_mapping.csv", dtype=str)
std_rules = {}; erows = []; rid = 0
for t, accts in TPL.items():
    for la, ln in accts + [NEWACCT[t][:2]]:
        cats = [c for c, l in T2L[t].items() if l == la] if la != NEWACCT[t][0] else [NEWACCT[t][2]]
        if not cats: continue
        sh = np.array([mix.get(c, 1.0) for c in cats]); sh = sh / sh.sum()
        lst = []
        for c, s_ in zip(cats, sh):
            rid += 1; rule = f"COA-{rid:04d}"; lst.append((rule, c, float(s_)))
            erows.append((rule, t, la, ln, c, CAT2GL[c], round(float(s_), 4), "Split" if len(cats) > 1 else "Direct", "New account: AI proposal approved" if la == NEWACCT[t][0] else "Standard rule", "FP&A Lead", "2026-12-01"))
        std_rules[(t, la)] = lst
ent_appr = pd.DataFrame(erows, columns=["rule_id", "local_chart", "local_account", "local_account_name", "standard_category", "gl_account", "split_share", "rule_type", "method", "approver", "approved_date"])
# entities whose current mapping disagrees with the standard
for r in cur_ent.itertuples():
    t = agx.loc[sub2a[r.netsuite_subsidiary], "template"]; lst = std_rules.get((t, r.local_account))
    if not lst: continue
    if len(lst) == 1 and lst[0][1] != GL2CAT[r.gl_account]:
        chg.append((lst[0][0], "Entity chart of accounts", f"{r.netsuite_subsidiary}/{r.local_account} {r.local_account_name}", r.gl_account, CAT2GL[lst[0][1]], "2024-01", "Yes", "Approved", "FP&A Lead", "2026-12-01", "Standardised across entities; restates history"))
    if len(lst) > 1:
        chg.append((lst[0][0], "Entity chart of accounts", f"{r.netsuite_subsidiary}/{r.local_account} {r.local_account_name}", r.gl_account, "split: " + ", ".join(f"{CAT2GL[c]} {s:.0%}" for _, c, s in lst), "2024-01", "Yes", "Approved", "FP&A Lead", "2026-12-01", "Combined local account split by standard shares; restates history"))
VR = pd.DataFrame([("VR-001", "Tipalti", "vendor = Adobe", "Software", "Adobe coded to Supplies at some agencies"),
                   ("VR-002", "Tipalti", "vendor = Zoom", "Telecom", "Zoom coded to Other Software at some agencies"),
                   ("VR-003", "Tipalti", "vendor = Amazon Business and description in (Monitors, Docking stations, Keyboards)", "IT hardware & support", "Amazon Business coded at random between IT and Supplies"),
                   ("VR-004", "Tipalti", "vendor = Amazon Business and description in (Toner, Copy paper, Envelopes)", "Supplies & postage", "As above"),
                   ("VR-005", "Concur", "expense_type = Software subscription", "Software", "Software subscriptions expensed through Concur and coded to T&E"),
                   ("VR-006", "Tipalti", "all other known vendors", "by vendor category", "Vendor master category")] +
                  [(f"VR-N{i + 1:02d}", "Tipalti", f"vendor = {v}", c, f"New vendor in Nov 2026: AI proposal, confidence {cf:.0%}") for i, (v, d, g_, c, cf) in enumerate(NEWV)],
                  columns=["rule_id", "source", "condition", "standard_category", "note"])
VR["status"] = np.where(VR.rule_id.str.startswith("VR-N"), np.where([float(re.findall(r"(\d+)%", n)[0]) >= 90 if "%" in n else True for n in VR.note], "Approved (auto, confidence >= 90%)", "Pending review"), "Approved")
for r in VR.itertuples():
    chg.append((r.rule_id, "Vendor rule", r.condition, "", CAT2GL.get(r.standard_category, ""), "2024-01" if not r.rule_id.startswith("VR-N") else NOV, "Yes" if not r.rule_id.startswith("VR-N") else "No",
                r.status, "Accounting Manager" if r.status.startswith("Approved") else "", "2026-12-01" if r.status.startswith("Approved") else "", r.note))

# ------------------------------------------------ mapped expense dataset
VCAT = {}
VEND = {"Rent & occupancy": ["Front Street Properties", "Harbor Realty Partners", "Main Street Holdings", "Oakridge Commercial RE"], "Utilities": ["Consolidated Power & Light", "City Water Utility"],
        "Software": ["Adobe", "Microsoft 365", "Applied Systems", "Vertafore", "Zywave", "DocuSign"], "IT hardware & support": ["CDW", "NetSure Managed IT"], "Telecom": ["Verizon Business", "RingCentral", "Zoom"],
        "Marketing": ["Google Ads", "Meta Ads", "Local Media Group"], "Lead generation": ["EverQuote", "QuoteWizard"], "Professional fees": ["Whitford & Lane LLP", "Northpoint CPA"],
        "E&O insurance": ["Lighthouse E&O Program"], "Licensing & dues": ["NIPR", "IIABA", "State Dept of Insurance"], "Supplies & postage": ["Staples", "USPS"], "Other G&A": ["Cintas", "Local services"],
        "Temporary labor": ["Robert Half"], "Integration & deal costs": ["Integration project costs", "Diligence advisors LLP"]}
for c, vs in VEND.items():
    for v in vs: VCAT[v] = c
for v, d, g_, c, cf in NEWV: VCAT[v] = c
def tip_cat(v, desc):
    if v == "Amazon Business": return "IT hardware & support" if desc in ("Monitors", "Docking stations", "Keyboards") else "Supplies & postage"
    return VCAT[v]
def tip_rule(v):
    return {"Adobe": "VR-001", "Zoom": "VR-002", "Amazon Business": "VR-003/004"}.get(v, next((r for r, cond in zip(VR.rule_id, VR.condition) if cond == f"vendor = {v}"), "VR-006"))
tip["standard_category"] = [tip_cat(v, d) for v, d in zip(tip.vendor, tip.line_description)]
tip["rule_id"] = [tip_rule(v) for v in tip.vendor]
tip["agency_id"] = tip.subsidiary.map(sub2a)
con = pd.read_csv(f"{R}/concur/expense_lines.csv"); con["agency_id"] = con.subsidiary.map(sub2a)
con["standard_category"] = np.where(con.expense_type == "Software subscription", "Software", "Travel & meals"); con["rule_id"] = np.where(con.expense_type == "Software subscription", "VR-005", "CNQ-T&E")
rows = []
def reg(a, p):
    r = agx.loc[a]; return ("Mid-Atlantic" if r.state in ("MD", "VA") else "Carolinas") if (r.region0 == "Mid-Atlantic & Carolinas" and p >= "2025-01") else r.region0
for (p, a, b, c, rr), v in tip.groupby(["period", "agency_id", "location", "standard_category", "rule_id"]).amount.sum().items():
    rows.append((p, a, b, "", c, v, "Actual", "Tipalti", "Transaction detail", rr))
for (p, a, c, rr), v in con.groupby(["period", "agency_id", "standard_category", "rule_id"]).amount.sum().items():
    rows.append((p, a, "", "", c, v, "Actual", "Concur", "Transaction detail", rr))
bank = gl[gl.source == "MANUAL_JE"]
for (p, s, b), v in bank.groupby(["posting_period", "subsidiary", "location"]).amount.sum().items():
    rows.append((p, sub2a[s], b, "ADMIN", "Bank fees", v, "Actual", "NetSuite journal", "Transaction detail", "GL-6800"))
# compensation from Paycor via approved code mapping (equals truth by person)
apm_key = {(r.paycor_company, r.earnings_code): (r.earnings_type, r.rule_id) for r in apm.itertuples()}
pay["agency_id"] = pay.paycor_company.map(pc2a)
pay["earnings_type"] = [apm_key[(c, e)][0] for c, e in zip(pay.paycor_company, pay.earnings_code)]
pay["rule_id"] = [apm_key[(c, e)][1] for c, e in zip(pay.paycor_company, pay.earnings_code)]
# department standardisation: reorg-stale SVC -> split by person's service line (from job title / book); flagged in Nov proposals
tcd = tc.groupby(["period", "agency_id", "branch_id", "department", "comp_type"]).amount.sum()
for (p, a, b, d, t), v in tcd.items():
    rows.append((p, a, b, d, t, v, "Actual", "Paycor", "Transaction detail", "PAY (approved code map)"))
# trial-balance months: parse the actual TB activity (from NetSuite TB imports' source files) via standard rules
tbact = []
for (a, p), act in S_tb.items() if False else []: pass
fmt_used = S["fmt_used"]
def read_tb(path, f):
    if f == "F1":
        d = pd.read_csv(path, dtype={"Account": str}); return dict(zip(d.Account, d.Debit - d.Credit)), True
    if f == "F2":
        d = pd.read_csv(path, skiprows=3, dtype={"Acct #": str}); return dict(zip(d["Acct #"], d.Balance)), True
    if f == "F3":
        d = pd.read_csv(path, dtype={"GL Code": str}); return dict(zip(d["GL Code"], d["Period Activity"])), False
    d = pd.read_csv(path, sep=";")
    val = lambda s: -float(s.strip("()$").replace(",", "")) if s.startswith("(") else float(s.strip("$").replace(",", ""))
    return {re.findall(r"\[(\w+)\]$", n)[0]: val(x) for n, x in zip(d.Account, d.Amount)}, False
tb_month = {}
for (a, p) in sorted(fmt_used, key=lambda k: (k[0], k[1])):
    r = agx.loc[a]; f = fmt_used[(a, p)]
    path = f"{R}/trial_balances/{p}/{r.tb_submitter}_{p.replace('-', '')}.csv"
    vals, is_ytd = read_tb(path, f)
    if is_ytd:
        prev = tb_month.get((a, "_ytd_" + p[:4]), {})
        act = {k: v - prev.get(k, 0) for k, v in vals.items()}
        tb_month[(a, "_ytd_" + p[:4])] = vals
    else:
        act = vals
        prev = tb_month.get((a, "_ytd_" + p[:4]), {}); tb_month[(a, "_ytd_" + p[:4])] = {k: prev.get(k, 0) + v for k, v in act.items()}
    tb_month[(a, p)] = act
tb_comp = {}
for (a, p), act in tb_month.items():
    if p.startswith("_ytd_"): continue
    t = agx.loc[a, "template"]
    for la, v in act.items():
        if la in ("4000", "40100", "200"): continue
        for rule, c, s_ in std_rules[(t, la)]:
            if c in ("Salary", "Draw", "Commission", "Bonus", "Overtime", "Employer taxes", "Health benefits", "Retirement"):
                tb_comp[(a, p)] = tb_comp.get((a, p), 0) + v * s_; continue      # Paycor is the record for pay
            rows.append((p, a, "", "", c, v * s_, "Actual", "Trial balance", "Account total only", rule))
pf = S["pf"]
for x in pf.itertuples():
    rows.append((x.period, x.agency_id, "", "", x.category, x.amount, "Pro forma", "Pro forma (NetSuite)", "Account total only", "PF"))
fx = pd.DataFrame(rows, columns=["period", "agency_id", "branch_id", "department", "standard_category", "amount", "basis", "source", "detail_level", "rule_id"])
fx["gl_account"] = fx.standard_category.map(CAT2GL)
fx["expense_group"] = fx.gl_account.map(dict(zip(coa.gl_account, coa.expense_group)))
fx["region"] = [reg(a, p) for a, p in zip(fx.agency_id, fx.period)]
fx["amount"] = fx.amount.round(2)
fx = fx[["period", "agency_id", "branch_id", "region", "department", "expense_group", "standard_category", "gl_account", "amount", "basis", "source", "detail_level", "rule_id"]]
print("mapped rows", len(fx))

# ------------------------------------------------ reconciliation vs NetSuite as reported
asr = gl.copy(); asr["agency_id"] = asr.subsidiary.map(sub2a)
ns = asr.groupby(["posting_period", "agency_id"]).amount.sum()
mp = fx.groupby(["period", "agency_id"]).amount.sum()
rec = pd.DataFrame({"netsuite_as_reported": ns, "mapped": mp}).fillna(0).reset_index().rename(columns={"level_0": "period", "level_1": "agency_id", "posting_period": "period"})
rec.columns = ["period", "agency_id", "netsuite_as_reported", "mapped"]
rec["difference"] = (rec.mapped - rec.netsuite_as_reported).round(2); rec["difference_pct"] = (rec.difference / rec.netsuite_as_reported.replace(0, np.nan)).round(4)
rec["status"] = np.where(rec.difference_pct.abs() > .02, "Investigate", "Reconciled")
rec["note"] = np.where(rec.status == "Investigate", "Trial-balance payroll accrual differs from Paycor", "")

# ------------------------------------------------ Nov 2026 monthly workflow: rule applications vs proposals
prop = []
nov_pay = pay[pay.period == NOV]; nov_tip = tip[tip.period == NOV]
for (pc, c), g in nov_pay.groupby(["paycor_company", "earnings_code"]):
    st = apm.set_index(["paycor_company", "earnings_code"]).loc[(pc, c), "status"]
    prop.append(("Paycor earnings code", pc2a[pc], f"{c} {g.earnings_description.iat[0]}", g.amount.sum(), apm_key[(pc, c)][0],
                 .9 if c == "RETRO" else 1.0, "Description and amount pattern match Salary" if c == "RETRO" else "Approved rule", "Proposed - needs review" if st == "Pending review" else "Auto: approved rule"))
for (s, v), g in nov_tip.groupby(["subsidiary", "vendor"]):
    nv = [x for x in NEWV if x[0] == v]
    if nv:
        conf = nv[0][4]; st = "Auto: AI proposal >= 90% confidence, logged" if conf >= .9 else "Proposed - needs review"
        prop.append(("Tipalti vendor", sub2a[s], v, g.amount.sum(), nv[0][3], conf, f"New vendor; description '{nv[0][1]}'", st))
    else:
        prop.append(("Tipalti vendor", sub2a[s], v, g.amount.sum(), tip_cat(v, g.line_description.iat[0]), 1.0, "Approved rule", "Auto: approved rule"))
for a, act in [(k[0], v) for k, v in tb_month.items() if k[1] == NOV]:
    t = agx.loc[a, "template"]
    for la, v in act.items():
        if la in ("4000", "40100", "200"): continue
        prop.append(("Trial-balance account", a, f"{la}", v, "/".join(c for _, c, _ in std_rules[(t, la)]), 1.0, "Approved rule", "Auto: approved rule"))
nov_stale = nov_pay[(nov_pay.department_code == "SVC")]
for (pc, e), g in nov_stale.groupby(["paycor_company", "employee_id"]):
    title = g.job_title.iat[0]
    guess = "SVC-CL" if "Commercial" in title else ("SVC-PL" if "PL" in title or "Personal" in title else "SVC-CL")
    conf = .92 if ("Commercial" in title or "Personal" in title) else (.91 if rng.random() < .8 else .6)
    prop.append(("Department code", pc2a[pc], f"{e} ({title}) posts to retired code SVC", g.amount.sum(), guess, conf, "Job title, or the service line of the employee's book in the agency system", "Auto: AI proposal >= 90% confidence, logged" if conf >= .9 else "Proposed - needs review"))
late = [a for a in ag.agency_id[(ag.template != "") & ~ag.integrated] if (a, NOV) not in fmt_used][:0]
prop = pd.DataFrame(prop, columns=["item_type", "agency_id", "item", "amount", "proposed_mapping", "confidence", "evidence", "status"])
prop["amount"] = prop.amount.round(2)

# ------------------------------------------------ heat map (as reported today vs budget), classified
bud = pd.read_csv(f"{R}/netsuite/planning_budget.csv", dtype={"gl_account": str})
opx_gl = [g_ for g_, e in zip(coa.gl_account, coa.expense_group) if e == "Other OpEx"]
cur = asr[(asr.posting_period == NOV) & asr.gl_account.isin(opx_gl) & (asr.source != "PRO_FORMA")].groupby(["agency_id", "gl_account"]).amount.sum()
b = bud[(bud.period == NOV) & bud.gl_account.isin(opx_gl)].assign(agency_id=lambda d: d.subsidiary.map(sub2a)).groupby(["agency_id", "gl_account"]).budget_amount.sum()
hm = pd.DataFrame({"actual": cur, "budget": b}).fillna(0).reset_index()
hm["variance"] = hm.actual - hm.budget; hm["variance_pct"] = hm.variance / hm.budget.replace(0, np.nan)
fxa = fx[fx.basis == "Actual"]
mapped_nov = fxa[fxa.period == NOV].groupby(["agency_id", "gl_account"]).amount.sum()
prev3 = fxa[fxa.period.isin(["2026-08", "2026-09", "2026-10"])].groupby(["agency_id", "gl_account"]).amount.sum() / 3
asr_prev3 = asr[asr.posting_period.isin(["2026-08", "2026-09", "2026-10"]) & (asr.source != "PRO_FORMA")].groupby(["agency_id", "gl_account"]).amount.sum() / 3
ev = {(a, CAT2GL[c]): (k, d) for a, c, k, d in S["events"]}
flag = hm[(hm.variance.abs() >= 3000) & (hm.variance_pct.abs() >= .30)].copy()
cls = []; com = []
tipn = tip[tip.period == NOV]
for r in flag.itertuples():
    a, g_ = r.agency_id, r.gl_account; name = GL2CAT[g_]
    mn, mp3, ap3 = mapped_nov.get((a, g_), 0), prev3.get((a, g_), 0), asr_prev3.get((a, g_), 0)
    is_tb = not (agx.loc[a, "integrated"] and agx.loc[a, "conversion"] <= P(NOV))
    if (a, g_) in ev and is_tb and ev[(a, g_)][0] == "Real change":
        c = "Needs review"; txt = f"{name} ${r.variance:+,.0f} vs budget ({r.variance_pct:+.0%}). Trial-balance agency: spend appears to have changed but there is no transaction detail; ask the agency."
    elif (a, g_) in ev:
        k, d = ev[(a, g_)]; c = k
        drv = ""
        if not is_tb:
            tv = tipn[(tipn.agency_id == a) & (tipn.standard_category == name)].groupby("vendor").amount.sum().sort_values(ascending=False)
            if len(tv): drv = f" Largest vendor: {tv.index[0]} (${tv.iloc[0]:,.0f})."
        txt = f"{name} ${r.variance:+,.0f} vs budget ({r.variance_pct:+.0%}). {d}.{drv}" if k != "Timing" else f"{name} ${r.variance:+,.0f} vs budget. {d}; the same charge appeared in Nov 2025, so no change in annual cost."
    elif abs(mn - mp3) <= .15 * max(abs(mp3), 1) and abs(r.actual - ap3) > .3 * max(abs(ap3), 1):
        c = "Reclassification"
        why = "Adobe now coded to Other Software (was Supplies)" if a in S["adobe_fix_nov"] else ("'Office Expense' mapping changed in the trial-balance import" if a in S["remap_nov"] else "Amazon Business lines coded between IT and Supplies at random")
        txt = f"{name} ${r.variance:+,.0f} vs budget is a reclassification, not a change in spend: {why}. On the mapped basis spend is in line with the last three months."
    elif is_tb:
        c = "Needs review"; txt = f"{name} ${r.variance:+,.0f} vs budget. Trial-balance agency: no transaction detail, so the agency needs to explain it."
    else:
        c = "Needs review"
        tv = tipn[(tipn.agency_id == a) & (tipn.gl_account == g_)].groupby("vendor").amount.sum().sort_values(ascending=False)
        top = f" Largest vendor this month: {tv.index[0]} (${tv.iloc[0]:,.0f})." if len(tv) else ""
        txt = f"{name} ${r.variance:+,.0f} vs budget ({r.variance_pct:+.0%}); no known cause.{top} Review with the agency."
    cls.append(c); com.append(txt)
flag["classification"] = cls; flag["draft_commentary"] = com
flag["agency_name"] = flag.agency_id.map(dict(zip(ag.agency_id, ag.agency_name))); flag["region"] = [reg(a, NOV) for a in flag.agency_id]
flag["gl_name"] = flag.gl_account.map(dict(zip(coa.gl_account, coa.gl_name)))
flag["detail_available"] = ["Account total only" if not (agx.loc[a, "integrated"] and agx.loc[a, "conversion"] <= P(NOV)) else "Transaction detail" for a in flag.agency_id]
flag = flag[["agency_id", "agency_name", "region", "gl_account", "gl_name", "actual", "budget", "variance", "variance_pct", "classification", "detail_available", "draft_commentary"]].round(2).sort_values("variance", key=abs, ascending=False)
print("heat-map flags", len(flag), flag.classification.value_counts().to_dict())

# ------------------------------------------------ compensation workbook (Nov MTD, Jan-Nov YTD) vs budget
comp_gl = [CAT2GL[t] for t in ["Salary", "Draw", "Commission", "Bonus", "Overtime", "Employer taxes", "Health benefits", "Retirement"]]
cb = bud[bud.gl_account.isin(comp_gl)].assign(agency_id=lambda d: d.subsidiary.map(sub2a))
fc = fxa[fxa.gl_account.isin(comp_gl)]
cw = []
for a in ag.agency_id:
    mtd_a = fc[(fc.agency_id == a) & (fc.period == NOV)].amount.sum(); ytd_a = fc[(fc.agency_id == a) & (fc.period >= "2026-01")].amount.sum()
    mtd_b = cb[(cb.agency_id == a) & (cb.period == NOV)].budget_amount.sum(); ytd_b = cb[(cb.agency_id == a) & (cb.period.between("2026-01", NOV))].budget_amount.sum()
    if mtd_b == 0 and mtd_a == 0: continue
    hcn = pay[(pay.agency_id == a) & (pay.period == NOV)].employee_id.nunique()
    cw.append((a, agx.loc[a, "agency_name"], reg(a, NOV), hcn, round(mtd_a, 2), round(mtd_b, 2), round(ytd_a, 2), round(ytd_b, 2)))
cw = pd.DataFrame(cw, columns=["agency_id", "agency_name", "region", "headcount_nov", "comp_mtd_actual", "comp_mtd_budget", "comp_ytd_actual", "comp_ytd_budget"])
cw["mtd_variance_pct"] = (cw.comp_mtd_actual / cw.comp_mtd_budget.replace(0, np.nan) - 1).round(4)
cw["ytd_variance_pct"] = (cw.comp_ytd_actual / cw.comp_ytd_budget.replace(0, np.nan) - 1).round(4)
cw["flag"] = np.where((cw.ytd_variance_pct.abs() >= .06) | (cw.mtd_variance_pct.abs() >= .12), "Flag", "")

# ------------------------------------------------ quarterly compensation bridge Q3 2026 vs Q3 2025, by person
em = S["emp_master"]; legacy_of = S["legacy_of"]
id2key = {}
for k in em: id2key[legacy_of[k]] = k; id2key[f"HS{int(k[1:]):06d}"] = k
xw = pd.read_csv(f"{M}/reference/employee_id_crosswalk.csv")
xw_legacy = set(xw.legacy_employee_id)
def resolved_key(eid, crosswalk=True):
    k = id2key[eid]
    a = em[k]["agency_id"]
    if eid.startswith("HS") or not crosswalk: return k if crosswalk else eid
    return k
Q25 = ["2025-07", "2025-08", "2025-09"]; Q26 = ["2026-07", "2026-08", "2026-09"]
pq = pay[pay.period.isin(Q25 + Q26)].copy()
pq["q"] = np.where(pq.period.isin(Q25), "q25", "q26")
pq["person"] = [id2key[e] for e in pq.employee_id]
# "with crosswalk" resolves legacy->branch ids where a crosswalk row exists or an approved AI match; "without" uses raw employee_id
xw_missing = S["xw_missing"]
pq["resolved"] = pq.person
pq["unresolved"] = pq.employee_id
moves = pd.DataFrame(S["transfers"], columns=["period", "person", "agency_id", "kind", "from", "to"])
moved = set(moves[(moves.period > "2025-09") & (moves.period <= "2026-09")].person)
def bridge(keycol):
    g = pq.groupby([keycol, "q", "earnings_type"]).amount.sum().unstack("q").fillna(0).reset_index()
    per = pq.groupby(keycol).agg(agency_id=("agency_id", "first"), person=("person", "first")).reset_index()
    out = []
    for k, d in g.groupby(keycol):
        a = per.set_index(keycol).loc[k, "agency_id"]; pkey = per.set_index(keycol).loc[k, "person"]
        q25, q26 = d.q25.sum() if "q25" in d else 0, d.q26.sum() if "q26" in d else 0
        acq_new = agx.loc[a, "acq"] > P("2025-07")
        if q25 == 0 and q26 > 0:
            out.append((k, a, "Acquisitions" if acq_new else "Hires", q25, q26, q26)); continue
        if q26 == 0 and q25 > 0:
            reason = em[pkey]["term_reason"]
            b_ = "Cost initiatives" if reason == "Position eliminated" else "Terminations"
            out.append((k, a, b_, q25, q26, -q25)); continue
        dd = d.set_index("earnings_type")
        get = lambda t, q: dd.loc[t, q] if t in dd.index else 0
        parts = {"Merit and salary": sum(get(t, "q26") - get(t, "q25") for t in ("Salary", "Overtime")),
                 "Commissions and draws": sum(get(t, "q26") - get(t, "q25") for t in ("Commission", "Draw")),
                 "Benefits and taxes": sum(get(t, "q26") - get(t, "q25") for t in ("Health benefits", "Retirement", "Employer taxes")),
                 "Bonus": get("Bonus", "q26") - get("Bonus", "q25")}
        for b_, v in parts.items():
            if abs(v) > .005: out.append((k, a, b_, None, None, v))
        if pkey in moved: out.append((k, a, "Structure changes (moved branch or department)", None, None, 0.0))
    return pd.DataFrame(out, columns=["employee_key", "agency_id", "bucket", "q3_2025", "q3_2026", "change"])
br_res = bridge("resolved"); br_raw = bridge("unresolved")
br_res["region"] = [reg(a, "2026-09") for a in br_res.agency_id]
tot25, tot26 = pq[pq.q == "q25"].amount.sum(), pq[pq.q == "q26"].amount.sum()
summ = []
for name, d in [("With employee ID crosswalk", br_res), ("Without crosswalk (raw Paycor IDs)", br_raw)]:
    for b_, v in d.groupby("bucket").change.sum().items():
        n = d[(d.bucket == b_)].employee_key.nunique()
        summ.append((name, b_, round(v, 2), int(n)))
summ = pd.DataFrame(summ, columns=["version", "bucket", "change", "people"])
print("bridge totals", round(tot25), round(tot26), summ[summ.version.str.startswith("With ")].change.sum().round(0))

# ------------------------------------------------ exceptions from the history mapping (one-off)
hx = []
for a in xw_missing:
    n_ = pay[(pay.agency_id == a) & pay.employee_id.str.startswith("HS")].employee_id.nunique()
    hx.append(("Employee ID crosswalk missing", a, agx.loc[a, "agency_name"], f"{n_} branch IDs with no legacy match", "AI match on name-free attributes (role, hire month, pay pattern); payroll approves", "Resolved in history mapping"))
for a in S["stale_dept"]:
    n_ = pay[(pay.agency_id == a) & (pay.department_code == "SVC") & (pay.period >= "2025-07")].employee_id.nunique()
    if n_: hx.append(("Retired department code SVC still used", a, agx.loc[a, "agency_name"], f"{n_} employees", "Split to SVC-CL / SVC-PL by title and book", "Rule applied; titles without a line go to review"))
for (a, t), (p, nc) in S["corr"].items():
    hx.append(("Earnings code fixed going forward only", a, agx.loc[a, "agency_name"], f"{t} coded {S['cat'][a][t][0]} until {p - 1}, {nc[0]} after", "Both codes mapped to the same earnings type; history restated", "Resolved in history mapping"))
for a in S["new_acct_ag"]:
    t = agx.loc[a, "template"]; hx.append(("New local account not in entity mapping", a, agx.loc[a, "agency_name"], f"{NEWACCT[t][0]} {NEWACCT[t][1]} since 2025-09", f"Mapped to {NEWACCT[t][2]}", "AI proposal approved"))
hx = pd.DataFrame(hx, columns=["issue", "agency_id", "agency_name", "detail", "resolution", "status"])

# ------------------------------------------------ write gold
gm = f"{G}/mapping_approved"
apm.to_csv(f"{gm}/paycor_earnings_code_mapping_approved.csv", index=False)
ent_appr.to_csv(f"{gm}/entity_coa_mapping_approved.csv", index=False)
VR.to_csv(f"{gm}/vendor_rules_approved.csv", index=False)
pd.DataFrame(chg, columns=["rule_id", "mapping_type", "item", "from_gl", "to_gl", "effective_from", "restates_history", "status", "approver", "approved_date", "note"]).to_csv(f"{G}/mapping_change_log.csv", index=False)
fx.to_csv(f"{G}/fact_expense_mapped_monthly.csv", index=False)
rec.to_csv(f"{G}/fact_reconciliation_monthly.csv", index=False)
prop.to_csv(f"{G}/fact_mapping_workflow_2026_11.csv", index=False)
flag.to_csv(f"{G}/fact_opex_heatmap_flags_2026_11.csv", index=False)
cw.to_csv(f"{G}/fact_comp_workbook_2026_11.csv", index=False)
br_res.round(2).to_csv(f"{G}/fact_comp_bridge_q3_2026_by_employee.csv", index=False)
summ.to_csv(f"{G}/fact_comp_bridge_q3_2026_summary.csv", index=False)
hx.to_csv(f"{G}/history_mapping_exceptions.csv", index=False)
pd.DataFrame([
    ("NetSuite", "Two tiers", "Integrated agencies post transaction detail (Tipalti, Concur, Paycor journals); others arrive as TB_IMPORT totals; acquisitions carry PRO_FORMA history"),
    ("Tipalti", "Inconsistent vendor coding", "Adobe coded to Supplies at 30 agencies (8 recoded in Nov 2026); Zoom coded to Other Software at 35; Amazon Business coded at random between IT and Supplies"),
    ("Tipalti", "New vendors in Nov 2026", "26 bill lines from 6 vendors not in the vendor rules"),
    ("Concur", "Software through T&E", "Software subscriptions expensed via Concur and coded to Travel & Meals"),
    ("Paycor", "Agency-specific earnings codes", "Each of 250 companies has its own codes; draws coded as 'SAL2 Salary - Producer' and commissions as 'BONC Bonus - Commission' at some agencies"),
    ("Paycor", "Fixes going forward only", "Some agencies corrected those codes from Jul 2025; earlier months keep the old code"),
    ("Paycor", "New codes", "SPOT awards from Apr 2026 not in today's mapping; RETRO pay adjustments new in Nov 2026"),
    ("Paycor", "Department reorg", "SVC split into SVC-CL / SVC-PL from Jul 2025; 50 agencies still post SVC"),
    ("Paycor", "Employee ID change at conversion", "Legacy IDs replaced by HS IDs when an agency converts; crosswalk missing for ~15% of converted agencies"),
    ("Trial balances", "Layouts change", "Four layouts (YTD debit/credit; header block + signed balance; monthly + YTD; semicolon, $ text, parentheses); ~18% of files differ from the agency's usual layout"),
    ("Trial balances", "Combined local accounts", "e.g. 'Office Expense' mixes software, supplies and telecom; today each entity maps it to a different single GL"),
    ("Trial balances", "Mapping changed in Nov 2026", "Six entities' 'Office Expense' import mapping changed to Other Software"),
    ("Hierarchy", "Region realignment", "Mid-Atlantic & Carolinas split into Mid-Atlantic and Carolinas from Jan 2025"),
    ("Budget", "Annual items", "E&O premium billed annually in Nov at 12 agencies; budget spreads it monthly"),
], columns=["source", "issue", "description"]).to_csv(f"{R}/known_data_issues.csv", index=False)
print("gold written")
