"""Synthetic expense-mapping dataset v2, modelled on the Highstreet expense-mapping brief (Dec 2026).
Everything here is invented: agencies, people, vendors, codes and amounts. Seed 11.

Sources mirrored: NetSuite OneWorld GL (integrated agencies, transaction detail; TB imports and pro forma
for the rest), Tipalti bill lines, SAP Concur expense lines, Paycor (one setup per EIN, agency-specific
earnings codes), monthly trial-balance files whose layout changes, NetSuite Planning budget.
Outputs: mapped expense dataset, Other OpEx heat map with classified flags, compensation workbook,
quarterly compensation bridge by person, monthly mapping proposals, change log."""
import numpy as np, pandas as pd, os, json, shutil

rng = np.random.default_rng(11)
OLD = "/home/claude/highstreet_demo_data/gold"
OUT = "/home/claude/expense_v2"
if os.path.exists(OUT): shutil.rmtree(OUT)
for d in ["raw/netsuite", "raw/tipalti", "raw/concur", "raw/paycor", "raw/trial_balances", "mapping/current", "mapping/reference", "gold/mapping_approved"]:
    os.makedirs(f"{OUT}/{d}", exist_ok=True)
PER = list(pd.period_range("2024-01", "2026-11", freq="M"))
AS_OF = PER[-1]
P = lambda s: pd.Period(s, "M")

# =============================================================== reference: chart, taxonomies
GL = [("5100", "Salaries & Wages", "Compensation", "Salary"), ("5105", "Producer Draws", "Compensation", "Draw"),
      ("5110", "Commissions", "Compensation", "Commission"), ("5120", "Bonuses & Incentives", "Compensation", "Bonus"),
      ("5130", "Overtime", "Compensation", "Overtime"), ("5200", "Payroll Taxes", "Compensation", "Employer taxes"),
      ("5210", "Health Benefits", "Compensation", "Health benefits"), ("5220", "Retirement Match", "Compensation", "Retirement"),
      ("5300", "Temporary Labor", "Compensation", "Temporary labor"),
      ("6000", "Rent & Occupancy", "Other OpEx", "Rent & occupancy"), ("6010", "Utilities", "Other OpEx", "Utilities"),
      ("6100", "Other Software", "Other OpEx", "Software"), ("6110", "IT Hardware & Support", "Other OpEx", "IT hardware & support"),
      ("6120", "Telecom", "Other OpEx", "Telecom"), ("6200", "Marketing & Advertising", "Other OpEx", "Marketing"),
      ("6210", "Lead Generation", "Other OpEx", "Lead generation"), ("6300", "Travel & Meals", "Other OpEx", "Travel & meals"),
      ("6400", "Professional Fees", "Other OpEx", "Professional fees"), ("6500", "E&O Insurance", "Other OpEx", "E&O insurance"),
      ("6510", "Licenses & Dues", "Other OpEx", "Licensing & dues"), ("6600", "Supplies & Postage", "Other OpEx", "Supplies & postage"),
      ("6800", "Bank Fees", "Other OpEx", "Bank fees"), ("6900", "Other G&A", "Other OpEx", "Other G&A"),
      ("7900", "Integration & Deal Costs", "Non-recurring", "Integration & deal costs"), ("9999", "Suspense - Unmapped", "Suspense", "Unmapped")]
coa = pd.DataFrame(GL, columns=["gl_account", "gl_name", "expense_group", "standard_category"])
CAT2GL = dict(zip(coa.standard_category, coa.gl_account))
GLNAME = dict(zip(coa.gl_account, coa.gl_name))
OPEX_CATS = [c for g, c in zip(coa.expense_group, coa.standard_category) if g == "Other OpEx"]
COMP_TYPES = ["Salary", "Draw", "Commission", "Bonus", "Overtime", "Employer taxes", "Health benefits", "Retirement"]

# =============================================================== agencies, branches, hierarchy
old = pd.read_csv(f"{OLD}/dim_agency.csv")
old = old[old.agency_id != "HQ"].sort_values("acquisition_date").iloc[:250].reset_index(drop=True)
rev = pd.read_csv(f"{OLD}/fact_revenue_monthly.csv")
rev = rev[rev.period >= "2024-01"].groupby(["agency_id", "period"]).revenue.sum() * 1.36
ag = pd.DataFrame({"agency_id": ["AG%03d" % (i + 1) for i in range(250)], "old_id": old.agency_id, "agency_name": old.agency_name,
                   "region0": old.region, "state": old.state, "city": old.city, "acq": pd.PeriodIndex(old.acquisition_date, freq="M"), "profile": old.agency_profile})
ag["legal_entity"] = ag.agency_name + np.where(rng.random(250) < .6, " LLC", " Inc.")
ag["ein_ref"] = ["EIN-REF-%04d" % (i + 1) for i in range(250)]            # placeholder, not a real EIN format
ag["netsuite_subsidiary"] = ["SUB-%03d" % (i + 101) for i in range(250)]
ag["paycor_company"] = ["PCY%04d" % (i + 1001) for i in range(250)]
ag["rev"] = [{str(p): rev.get((o, str(p)), 0.0) for p in PER} for o in ag.old_id]
ag["l12"] = [sum(v for k, v in r.items() if k >= "2025-12") for r in ag.rev]
# integration: older agencies, to ~62% of revenue
order = ag[ag.acq < P("2024-06")].sample(frac=1, random_state=3).index
tot = ag.l12.sum(); cum = 0; integ = set()
for i in order:
    if cum / tot >= .62: break
    integ.add(i); cum += ag.at[i, "l12"]
ag["integrated"] = ag.index.isin(integ)
conv = []
for i, r in ag.iterrows():
    if r.integrated:
        c = r.acq + int(rng.integers(10, 44))
        conv.append(min(c, P("2026-06")))
    else: conv.append(None)
ag["conversion"] = conv
def region_at(r, p):
    if r.region0 == "Mid-Atlantic & Carolinas" and p >= P("2025-01"):
        return "Mid-Atlantic" if r.state in ("MD", "VA") else "Carolinas"
    return r.region0
# branches
br_rows = []
for i, r in ag.iterrows():
    n = rng.choice([1, 2, 3], p=[.55, .35, .10])
    for k in range(n):
        br_rows.append(dict(branch_id=f"BR{i + 1:03d}-{k + 1}", agency_id=r.agency_id, branch_name=f"{r.city} office" if k == 0 else f"{r.city} office {k + 1}", weight=1.0 if k == 0 else rng.uniform(.3, .7)))
brs = pd.DataFrame(br_rows)
BR_OF = {a: g.branch_id.tolist() for a, g in brs.groupby("agency_id")}
BW = {a: (g.weight / g.weight.sum()).tolist() for a, g in brs.groupby("agency_id")}
# hierarchy with effective dates
hier = []
for i, r in ag.iterrows():
    for b in BR_OF[r.agency_id]:
        if r.region0 == "Mid-Atlantic & Carolinas":
            hier.append((b, r.agency_id, "Mid-Atlantic & Carolinas", str(max(r.acq, P("2018-01")).to_timestamp().date()), "2024-12-31"))
            hier.append((b, r.agency_id, region_at(r, P("2025-01")), "2025-01-01", ""))
        else:
            hier.append((b, r.agency_id, r.region0, str(r.acq.to_timestamp().date()), ""))
hier = pd.DataFrame(hier, columns=["branch_id", "agency_id", "region", "effective_from", "effective_to"])
DEPTS = pd.DataFrame([("SALES", "Sales / Producers", "2018-01-01", ""), ("SVC", "Service (all lines)", "2018-01-01", "2025-06-30"),
                      ("SVC-CL", "Service - Commercial Lines", "2025-07-01", ""), ("SVC-PL", "Service - Personal Lines", "2025-07-01", ""),
                      ("BEN", "Employee Benefits", "2018-01-01", ""), ("ADMIN", "Office Administration", "2018-01-01", ""), ("MGMT", "Branch Management", "2018-01-01", "")],
                     columns=["department_code", "department_name", "effective_from", "effective_to"])
stale_dept = set(rng.choice(ag.agency_id, 50, replace=False))   # Paycor still posts SVC after the reorg

# =============================================================== Paycor earnings-code catalogs per agency
V = {"Salary": [("REG", "Regular"), ("SAL", "Salary"), ("BASE", "Base Pay"), ("R1", "Regular Earnings")],
     "Overtime": [("OT", "Overtime"), ("OT15", "Overtime 1.5x"), ("OVT", "Overtime Pay")],
     "Draw": [("DRAW", "Draw"), ("PDRW", "Producer Draw"), ("ADV", "Draw Advance")],
     "Commission": [("COMM", "Commission"), ("COM", "Commissions"), ("PRODC", "Production Comp")],
     "Bonus": [("BON", "Bonus"), ("BONUS", "Annual Bonus"), ("INC", "Incentive")],
     "Employer taxes": [("ER-FICA", "Employer FICA/Medicare"), ("ERTAX", "Employer Taxes")],
     "Health benefits": [("ER-MED", "Employer Medical"), ("HLTH-ER", "Health - Company Paid"), ("BEN-ER", "Benefits ER")],
     "Retirement": [("401K-ER", "401k Match"), ("ERMATCH", "Employer Match"), ("RET-ER", "Retirement ER")]}
MISLEAD = {"Draw": ("SAL2", "Salary - Producer"), "Commission": ("BONC", "Bonus - Commission")}
cat = {}; corr = {}; spot = set(rng.choice(ag.agency_id, 12, replace=False))
for a in ag.agency_id:
    c = {t: V[t][int(rng.integers(len(V[t])))] for t in V}
    if rng.random() < .22: c["Draw"] = MISLEAD["Draw"]
    if rng.random() < .16: c["Commission"] = MISLEAD["Commission"]
    cat[a] = c
    for t in ("Draw", "Commission"):
        if c[t] == MISLEAD[t] and rng.random() < .6:
            corr[(a, t)] = (P("2025-07"), V[t][0])       # coding fixed going forward only
def code_for(a, t, p):
    if t == "Bonus" and a in spot and p >= P("2026-04"): return ("SPOT", "Spot Award")
    if (a, t) in corr and p >= corr[(a, t)][0]: return corr[(a, t)][1]
    return cat[a][t]

# =============================================================== employees & payroll truth
REG = {"Northeast": 1.08, "West": 1.06, "Southeast": .95, "Central": .97, "Great Lakes": .98, "Mid-Atlantic & Carolinas": .99}
ROLE = {"Producer": (.27, 58000), "Account Manager": (.30, 63000), "CSR": (.28, 45500), "Office Admin": (.10, 42500), "Branch Manager": (0, 112000)}
TITLES = {"Producer": ["Producer", "Sales Executive", "Commercial Lines Producer", "Personal Lines Producer"], "Account Manager": ["Account Manager", "Commercial Account Manager", "Client Advisor"],
          "CSR": ["CSR", "Customer Service Rep", "Service Associate"], "Office Admin": ["Office Administrator", "Receptionist"], "Branch Manager": ["Branch Manager", "Agency Principal"]}
HEALTH = {2024: 1080, 2025: 1180, 2026: 1300}
cost_init = set(rng.choice(ag.agency_id[ag.acq < P("2025-01")], 12, replace=False))
seq = [0]; pay = []; emp_master = {}; xwalk = []; transfers = []
def hire(a, role, region, p, lob):
    seq[0] += 1; n = seq[0]
    pre = "".join([ch for ch in a_name[a].upper() if ch.isalpha()][:3])
    e = dict(key=f"P{n:06d}", legacy=f"{pre}{n % 10000:04d}", hs=f"HS{n:06d}", role=role, title=rng.choice(TITLES[role]), lob=lob,
             base=ROLE[role][1] * REG.get(region, 1) * rng.normal(1, .09) * 1.035 ** (p.year - 2024), start=p, w=rng.pareto(1.5) + .4,
             enr=rng.random() < .8, ret=rng.random() < .7, branch=rng.choice(BR_OF[a], p=BW[a]), comm_ytd={}, dept_override=None)
    emp_master[e["key"]] = dict(agency_id=a, role=role, hire=p, term=None, term_reason="")
    return e
a_name = dict(zip(ag.agency_id, ag.agency_name))
truth_comp = []   # (period, agency, branch, dept_std, emp_key, type, amount)
for _, r in ag.iterrows():
    a = r.agency_id; staff = []; cut = 0
    months = [p for p in PER if p >= r.acq]
    benefits_focus = r.profile == "Employee Benefits focus"
    for p in months:
        hist = [r.rev.get(str(p - k)) for k in range(12)]; hist = [h for h in hist if h] or [r.rev.get(str(p), 1e5)]
        H = max(3, int(round(np.mean(hist) * 12 / 280000)))
        if a in cost_init and p == P("2025-10"): cut = 2
        tg = {"Branch Manager": 1, "Producer": max(1, round(H * .27)), "Account Manager": max(1, round(H * .30)), "CSR": max(1, round(H * .28) - cut)}
        tg["Office Admin"] = max(0, H - sum(tg.values()))
        if p.month == 4:
            for e in staff: e["base"] *= 1.038
        keep = []
        for e in staff:
            if a in cost_init and p == P("2025-10") and e["role"] in ("CSR", "Office Admin") and sum(1 for k in keep if k["role"] == e["role"]) >= tg.get(e["role"], 0):
                emp_master[e["key"]].update(term=p, term_reason="Position eliminated"); continue
            if rng.random() < (.019 if e["role"] == "CSR" else .011):
                emp_master[e["key"]].update(term=p, term_reason=rng.choice(["Resigned", "Resigned", "Terminated", "Retired"])); continue
            keep.append(e)
        staff = keep
        for role, t in tg.items():
            cur = [e for e in staff if e["role"] == role]
            for _ in range(t - len(cur)): staff.append(hire(a, role, r.region0, p, "CL" if rng.random() < (.65 if r.profile != "Personal Lines focus" else .3) else "PL"))
            if len(cur) > t + 1:
                for e in rng.choice(cur, len(cur) - t, replace=False):
                    emp_master[e["key"]].update(term=p, term_reason="Resigned"); staff.remove(e)
        if p.month in (1, 4, 7, 10):  # structure changes: branch or department moves
            for e in staff:
                if rng.random() < .015 and len(BR_OF[a]) > 1:
                    nb = rng.choice([b for b in BR_OF[a] if b != e["branch"]]); transfers.append((str(p), e["key"], a, "Branch move", e["branch"], nb)); e["branch"] = nb
                elif rng.random() < .008 and e["role"] == "Account Manager":
                    e["dept_override"] = "BEN" if e["dept_override"] != "BEN" else None; transfers.append((str(p), e["key"], a, "Department move", "SVC", e["dept_override"] or "SVC"))
        prods = [e for e in staff if e["role"] == "Producer"]
        pool = r.rev.get(str(p), 0) * .19
        ws = np.array([e["w"] * min(1, max(.2, (p - e["start"]).n / 24)) for e in prods])
        converted = r.conversion is not None and p >= r.conversion
        for e in staff:
            # department (standard) and as reported by Paycor
            if e["role"] == "Producer": d_std = "SALES"
            elif e["role"] == "Office Admin": d_std = "ADMIN"
            elif e["role"] == "Branch Manager": d_std = "MGMT"
            elif e["dept_override"] == "BEN" or (benefits_focus and e["role"] == "Account Manager"): d_std = "BEN"
            else: d_std = ("SVC-CL" if e["lob"] == "CL" else "SVC-PL") if p >= P("2025-07") else "SVC"
            d_rep = "SVC" if (d_std in ("SVC-CL", "SVC-PL") and a in stale_dept) else d_std
            eid = e["hs"] if converted else e["legacy"]
            base_m = e["base"] / 12; amt = {"Salary": base_m}
            if e["role"] in ("CSR", "Office Admin") and rng.random() < .6: amt["Overtime"] = base_m * rng.uniform(.01, .07)
            if e["role"] == "Producer":
                earned = pool * (e["w"] * min(1, max(.2, (p - e["start"]).n / 24))) / ws.sum() if ws.sum() else 0
                draw = 2500 * REG.get(r.region0, 1) if (p - e["start"]).n < 24 else 0
                amt["Draw"] = draw; amt["Commission"] = max(0.0, earned - draw)
                e["comm_ytd"][p.year] = e["comm_ytd"].get(p.year, 0) + earned
            if p.month == 3:
                amt["Bonus"] = (.04 * e["comm_ytd"].get(p.year - 1, 0)) if e["role"] == "Producer" else (.15 if e["role"] == "Branch Manager" else .05) * e["base"]
            gross = sum(v for k, v in amt.items())
            amt["Employer taxes"] = gross * .0765
            if e["enr"]: amt["Health benefits"] = HEALTH[p.year]
            if e["ret"]: amt["Retirement"] = base_m * .035
            for t, v in amt.items():
                if v <= 0: continue
                v = round(v, 2)
                c, desc = code_for(a, t, p)
                pay.append((r.paycor_company, str(p), eid, d_rep, e["title"], c, desc, v))
                truth_comp.append((str(p), a, e["branch"], d_std, e["key"], t, v))
        for e in staff: emp_master[e["key"]].setdefault("last", None)
    if r.conversion is not None:
        for k, m in emp_master.items():
            if m["agency_id"] == a and (m["term"] is None or m["term"] >= r.conversion) and m["hire"] < r.conversion:
                xwalk.append((r.paycor_company, k))
pay = pd.DataFrame(pay, columns=["paycor_company", "period", "employee_id", "department_code", "job_title", "earnings_code", "earnings_description", "amount"])
tc = pd.DataFrame(truth_comp, columns=["period", "agency_id", "branch_id", "department", "person_key", "comp_type", "amount"])
print("paycor rows", len(pay), "people", len(emp_master))

# =============================================================== Other OpEx truth (agency x month x category), events
OPEX_PCT = {"Utilities": None, "Software": None, "IT hardware & support": .011, "Telecom": None, "Marketing": .011, "Lead generation": .004,
            "Travel & meals": .008, "Professional fees": .006, "E&O insurance": .0075, "Licensing & dues": .004, "Supplies & postage": None, "Bank fees": .002, "Other G&A": .006}
hc = tc[tc.comp_type == "Salary"].groupby(["agency_id", "period"]).person_key.nunique()
eo_annual = set(rng.choice(ag.agency_id[ag.acq < P("2024-06")], 12, replace=False))   # E&O premium billed annually in Nov
events = []  # Nov 2026 real changes
nov = "2026-11"
ev_mkt = set(rng.choice(ag.agency_id, 22, replace=False)); ev_te = set(rng.choice(ag.agency_id, 14, replace=False))
ev_it = set(rng.choice(ag.agency_id, 10, replace=False)); ev_rent = set(rng.choice(ag.agency_id, 8, replace=False))
opx = []
for _, r in ag.iterrows():
    a = r.agency_id; rent0 = None
    for p in PER:
        if p < r.acq: continue
        ps = str(p); R = r.rev.get(ps, 0); H = hc.get((a, ps), 3); n = lambda: rng.normal(1, .07)
        if rent0 is None: rent0 = 560 * REG.get(r.region0, 1) * H
        rent = rent0 * 1.03 ** (p.year - 2024)
        if ps == nov and a in ev_rent: rent *= 1.35; events.append((a, "Rent & occupancy", "Real change", "Lease renewal at a higher rate from Nov 2026"))
        c = {"Rent & occupancy": rent, "Utilities": rent * .09 * (1.25 if p.month in (1, 2, 7, 8) else 1) * n(), "Software": H * 190 * 1.06 ** (p.year - 2024) * n(),
             "Telecom": H * 58 * n(), "Supplies & postage": H * 40 * n(), "Temporary labor": .004 * R * n()}
        for k, v in OPEX_PCT.items():
            if v: c[k] = v * R * n()
        if a in eo_annual: c["E&O insurance"] = (.0075 * R * 12 * rng.normal(1, .03)) if p.month == 11 else 0.0
        if ps == nov:
            if a in ev_mkt: c["Marketing"] *= rng.uniform(2.2, 3.5); events.append((a, "Marketing", "Real change", "Local marketing campaign"))
            if a in ev_te: c["Travel & meals"] *= rng.uniform(2.5, 4); events.append((a, "Travel & meals", "Real change", "Producers attended a carrier conference"))
            if a in ev_it: c["IT hardware & support"] *= rng.uniform(2.5, 4); events.append((a, "IT hardware & support", "Real change", "Laptop refresh"))
            if a in eo_annual: events.append((a, "E&O insurance", "Timing", "Annual E&O premium billed in November; budget spreads it monthly"))
        ms = (p - r.acq).n
        if 0 <= ms < 6 and r.acq >= P("2023-07"): c["Integration & deal costs"] = .06 * R
        if r.conversion is not None and p == r.conversion: c["Integration & deal costs"] = c.get("Integration & deal costs", 0) + 30000
        for k, v in c.items():
            if v > 0: opx.append((ps, a, k, round(v, 2)))
opx = pd.DataFrame(opx, columns=["period", "agency_id", "standard_category", "amount"])
print("opex rows", len(opx))

# =============================================================== CURRENT coding practices (as reported today)
# vendors and their GL coding per agency (inconsistent)
VEND = {"Rent & occupancy": ["Front Street Properties", "Harbor Realty Partners", "Main Street Holdings", "Oakridge Commercial RE"],
        "Utilities": ["Consolidated Power & Light", "City Water Utility"], "Software": ["Adobe", "Microsoft 365", "Applied Systems", "Vertafore", "Zywave", "DocuSign"],
        "IT hardware & support": ["CDW", "NetSure Managed IT", "Amazon Business"], "Telecom": ["Verizon Business", "RingCentral", "Zoom"],
        "Marketing": ["Google Ads", "Meta Ads", "Local Media Group"], "Lead generation": ["EverQuote", "QuoteWizard"],
        "Professional fees": ["Whitford & Lane LLP", "Northpoint CPA"], "E&O insurance": ["Lighthouse E&O Program"], "Licensing & dues": ["NIPR", "IIABA", "State Dept of Insurance"],
        "Supplies & postage": ["Staples", "Amazon Business", "USPS"], "Other G&A": ["Cintas", "Local services"], "Temporary labor": ["Robert Half"],
        "Integration & deal costs": ["Integration project costs", "Diligence advisors LLP"]}
DESC = {"Amazon Business": {"IT hardware & support": ["Monitors", "Docking stations", "Keyboards"], "Supplies & postage": ["Toner", "Copy paper", "Envelopes"]}}
adobe_supplies = set(rng.choice(ag.agency_id[ag.integrated], 30, replace=False))   # code Adobe to Supplies
zoom_software = set(rng.choice(ag.agency_id[ag.integrated], 35, replace=False))    # code Zoom to Software
adobe_fix_nov = set(list(adobe_supplies)[:8])                                      # Accounting recodes Adobe in Nov 2026
def coded_gl(a, vendor, cat, p, desc=""):
    if vendor == "Adobe" and a in adobe_supplies and not (a in adobe_fix_nov and p >= P("2026-11")): return "6600"
    if vendor == "Zoom" and a in zoom_software: return "6100"
    if vendor == "Amazon Business": return "6110" if rng.random() < .5 else "6600"   # coded at random regardless of item
    return CAT2GL[cat]
# payroll codes -> GL as mapped today (naive by description; misleading codes land in the wrong account; SPOT missing)
cur_pay_map = []
for a in ag.agency_id:
    seen = set()
    for t in V:
        codes = [cat[a][t]] + ([corr[(a, t)][1]] if (a, t) in corr else []) + ([("SPOT", "Spot Award")] if (t == "Bonus" and a in spot) else [])
        for c, d in codes:
            if c in seen: continue
            seen.add(c)
            if c == "SPOT": continue    # not yet in the mapping
            gl = {"SAL2": "5100", "BONC": "5120"}.get(c, CAT2GL[t])
            cur_pay_map.append((ag.loc[ag.agency_id == a, "paycor_company"].iat[0], c, d, gl))
cur_pay_map = pd.DataFrame(cur_pay_map, columns=["paycor_company", "earnings_code", "earnings_description", "gl_account"])
# local charts for TB agencies (templates) and current entity mapping tables (inconsistent)
TPL = {"QB": [("4000", "Commission Income"), ("6010", "Payroll:Salaries"), ("6012", "Payroll:Overtime"), ("6015", "Payroll:Commissions"), ("6016", "Payroll:Draws"), ("6020", "Payroll:Bonus"),
              ("6030", "Payroll:Taxes"), ("6040", "Payroll:Benefits"), ("6050", "Contract Labor"), ("6100", "Rent"), ("6110", "Utilities"), ("6200", "Office Expense"),
              ("6300", "Computer & IT"), ("6400", "Advertising"), ("6500", "Travel & Meals"), ("6600", "Professional Fees"), ("6700", "Insurance"), ("6800", "Licenses & Dues"),
              ("6850", "Bank Charges"), ("6900", "Miscellaneous"), ("6950", "Acquisition Expense")],
       "SAGE": [("40100", "Commissions"), ("60100", "Salaries"), ("60110", "Overtime"), ("60150", "Producer Compensation"), ("60160", "Bonuses"), ("60200", "Employer Taxes"),
                ("60210", "Group Insurance"), ("60220", "401k Match"), ("60300", "Temporary Help"), ("61000", "Occupancy"), ("62000", "Technology"), ("63000", "Marketing"),
                ("63100", "Leads"), ("64000", "Travel & Entertainment"), ("65000", "Legal & Accounting"), ("66000", "E&O Premium"), ("66100", "Licensing"), ("67000", "Office & Postage"),
                ("68000", "Bank Fees"), ("69000", "Other Expense"), ("69500", "Transaction Costs")],
       "XERO": [("200", "Sales"), ("477", "Wages and Salaries"), ("478", "Commissions Paid"), ("479", "Payroll Tax"), ("480", "Employee Benefits"), ("485", "Subcontractors"),
                ("469", "Rent"), ("445", "Light, Power, Heating"), ("463", "IT Software"), ("464", "IT Support"), ("489", "Telephone & Internet"), ("400", "Advertising"),
                ("493", "Travel"), ("412", "Consulting & Accounting"), ("433", "Insurance"), ("461", "Printing & Stationery"), ("404", "Bank Fees"), ("429", "General Expenses")]}
# true category -> local account per template
T2L = {"QB": {"Salary": "6010", "Overtime": "6012", "Commission": "6015", "Draw": "6016", "Bonus": "6020", "Employer taxes": "6030", "Health benefits": "6040", "Retirement": "6040",
              "Temporary labor": "6050", "Rent & occupancy": "6100", "Utilities": "6110", "Software": "6200", "Supplies & postage": "6200", "Telecom": "6200", "IT hardware & support": "6300",
              "Marketing": "6400", "Lead generation": "6400", "Travel & meals": "6500", "Professional fees": "6600", "E&O insurance": "6700", "Licensing & dues": "6800", "Bank fees": "6850",
              "Other G&A": "6900", "Integration & deal costs": "6950"},
       "SAGE": {"Salary": "60100", "Overtime": "60110", "Commission": "60150", "Draw": "60150", "Bonus": "60160", "Employer taxes": "60200", "Health benefits": "60210", "Retirement": "60220",
                "Temporary labor": "60300", "Rent & occupancy": "61000", "Utilities": "61000", "Software": "62000", "IT hardware & support": "62000", "Telecom": "62000", "Marketing": "63000",
                "Lead generation": "63100", "Travel & meals": "64000", "Professional fees": "65000", "E&O insurance": "66000", "Licensing & dues": "66100", "Supplies & postage": "67000",
                "Bank fees": "68000", "Other G&A": "69000", "Integration & deal costs": "69500"},
       "XERO": {"Salary": "477", "Overtime": "477", "Bonus": "477", "Draw": "478", "Commission": "478", "Employer taxes": "479", "Health benefits": "480", "Retirement": "480", "Temporary labor": "485",
                "IT hardware & support": "464", "Rent & occupancy": "469", "Utilities": "445", "Software": "463", "Telecom": "489", "Marketing": "400", "Lead generation": "400", "Travel & meals": "493",
                "Professional fees": "412", "E&O insurance": "433", "Licensing & dues": "433", "Supplies & postage": "461", "Bank fees": "404", "Other G&A": "429", "Integration & deal costs": "429"}}
tb_ag = ag[~ag.integrated | ag.conversion.notna()].copy()
ag["template"] = ""
for i, r in ag.iterrows():
    if (not r.integrated) or r.conversion is not None:
        ag.at[i, "template"] = rng.choice(["QB", "SAGE", "XERO"], p=[.45, .3, .25])
ag["tb_submitter"] = [("".join(ch for ch in n.split()[0].upper() if ch.isalpha())[:6] + f"-{i + 1:03d}") if t else "" for i, (n, t) in enumerate(zip(ag.agency_name, ag.template))]
# current entity mapping (one-to-one, chosen by whoever set the entity up: inconsistent for combined accounts)
COMBINED_CHOICES = {("QB", "6200"): ["6600", "6100", "6900"], ("QB", "6400"): ["6200"], ("QB", "6600"): ["6400"], ("QB", "6040"): ["5210"], ("SAGE", "60150"): ["5110", "5105"],
                    ("SAGE", "61000"): ["6000"], ("SAGE", "62000"): ["6100", "6110"], ("XERO", "477"): ["5100"], ("XERO", "478"): ["5110"], ("XERO", "480"): ["5210"],
                    ("XERO", "433"): ["6500"], ("XERO", "400"): ["6200"], ("XERO", "429"): ["6900"], ("XERO", "485"): ["5300", "6110"]}
def direct_gl(t, la):
    cats = [c for c, l in T2L[t].items() if l == la]
    return CAT2GL[cats[0]] if len(cats) == 1 else None
cur_ent_map = []
for _, r in ag[ag.template != ""].iterrows():
    for la, ln in TPL[r.template]:
        if la in ("4000", "40100", "200"): continue
        gl = direct_gl(r.template, la)
        if gl is None: gl = rng.choice(COMBINED_CHOICES.get((r.template, la), ["6900"]))
        cur_ent_map.append((r.netsuite_subsidiary, r.tb_submitter, la, ln, gl))
cur_ent_map = pd.DataFrame(cur_ent_map, columns=["netsuite_subsidiary", "tb_submitter", "local_account", "local_account_name", "gl_account"])
remap_nov = set(rng.choice(ag.agency_id[(ag.template == "QB") & ~ag.integrated], 6, replace=False))  # accounting changes 'Office Expense' mapping in Nov 2026
NEWACCT = {"QB": ("6455", "IT Consulting", "IT hardware & support"), "SAGE": ("62100", "Cyber Insurance", "E&O insurance"), "XERO": ("466", "Cloud Hosting", "Software")}
new_acct_ag = set(rng.choice(ag.agency_id[(ag.template != "") & ~ag.integrated & (ag.acq < P("2025-06"))], 9, replace=False))

# =============================================================== build raw: Tipalti, Concur, NetSuite GL, TB files, pro forma
tip = []; con = []; gl = []; tbfiles = {}
sub_of = dict(zip(ag.agency_id, ag.netsuite_subsidiary)); pc_of = dict(zip(ag.agency_id, ag.paycor_company))
lid = [0]; bid = [0]
def gl_line(ps, a, loc, dept, acct, amt, src, ref="", memo=""):
    lid[0] += 1; gl.append((f"NS{lid[0]:08d}", ps, sub_of[a], loc, dept, acct, round(amt, 2), src, ref, memo))
agx = ag.set_index("agency_id")
opx_g = opx.groupby(["agency_id", "period"])
tc_g = tc.groupby(["agency_id", "period"])
# current payroll GL per (agency, code)
cpm = {(r.paycor_company, r.earnings_code): r.gl_account for r in cur_pay_map.itertuples()}
pay_g = pay.groupby(["paycor_company", "period"])
for a, r in agx.iterrows():
    for p in PER:
        if p < r.acq: continue
        ps = str(p)
        detail = r.integrated and p >= r.conversion
        o = opx_g.get_group((a, ps)) if (a, ps) in opx_g.groups else None
        if detail:
            for x in o.itertuples():
                catg = x.standard_category
                if catg == "Travel & meals":   # Concur
                    k = int(rng.integers(3, 9)); parts = rng.dirichlet(np.ones(k)) * x.amount
                    for amt in parts:
                        typ = rng.choice(["Airfare", "Hotel", "Meals", "Mileage", "Client entertainment", "Conference fees"])
                        bid[0] += 1; ref = f"CNQ{bid[0]:08d}"
                        con.append((ref, ps, sub_of[a], f"EMP-{rng.integers(1, 9999):04d}", typ, typ.split()[0], "6300", round(amt, 2)))
                        gl_line(ps, a, rng.choice(BR_OF[a], p=BW[a]), "", "6300", amt, "CONCUR", ref, typ)
                    if rng.random() < .25:  # software subscription expensed through Concur, coded to T&E
                        amt = rng.uniform(30, 90); bid[0] += 1; ref = f"CNQ{bid[0]:08d}"
                        con.append((ref, ps, sub_of[a], f"EMP-{rng.integers(1, 9999):04d}", "Software subscription", rng.choice(["Adobe", "LinkedIn"]), "6300", round(amt, 2)))
                        gl_line(ps, a, BR_OF[a][0], "", "6300", amt, "CONCUR", ref, "Software subscription")
                    continue
                if catg == "Bank fees":
                    gl_line(ps, a, BR_OF[a][0], "ADMIN", "6800", x.amount, "MANUAL_JE", "", "Bank charges"); continue
                vs = VEND[catg]
                k = 1 if catg in ("Rent & occupancy", "E&O insurance") else int(rng.integers(1, 4))
                parts = rng.dirichlet(np.ones(k)) * x.amount
                for amt in parts:
                    v = vs[0] if catg == "Rent & occupancy" else rng.choice(vs)
                    desc = rng.choice(DESC[v][catg]) if v in DESC else f"{catg} invoice"
                    acct = coded_gl(a, v, catg, p, desc)
                    loc = rng.choice(BR_OF[a], p=BW[a])
                    bid[0] += 1; ref = f"TIP{bid[0]:08d}"
                    tip.append((ref, ps, sub_of[a], loc, v, desc, acct, round(amt, 2)))
                    gl_line(ps, a, loc, "", acct, amt, "TIPALTI", ref, v)
            # payroll journal from Paycor using today's code mapping (by location+department)
            if (pc_of[a], ps) in pay_g.groups:
                pg = pay_g.get_group((pc_of[a], ps))
                pg = pg.assign(gl=[cpm.get((pc_of[a], c), "9999") for c in pg.earnings_code])
                for (d, acct), v in pg.groupby(["department_code", "gl"]).amount.sum().items():
                    gl_line(ps, a, "", d, acct, v, "PAYCOR_JE", f"PR-{pc_of[a]}-{ps}", "Payroll journal")
        else:
            # trial balance month: build local TB activity from truth, then NetSuite import via today's entity mapping
            t = r.template
            act = {}
            for x in (o.itertuples() if o is not None else []):
                la = T2L[t][x.standard_category]
                if a in new_acct_ag and ps >= "2025-09" and x.standard_category == NEWACCT[t][2]:
                    act[NEWACCT[t][0]] = act.get(NEWACCT[t][0], 0) + x.amount * .4; act[la] = act.get(la, 0) + x.amount * .6
                else: act[la] = act.get(la, 0) + x.amount
            if (a, ps) in tc_g.groups:
                for typ, v in tc_g.get_group((a, ps)).groupby("comp_type").amount.sum().items():
                    la = T2L[t][typ]; act[la] = act.get(la, 0) + v * rng.normal(1, .01)
            act[{"QB": "4000", "SAGE": "40100", "XERO": "200"}[t]] = -r.rev.get(ps, 0)
            tbfiles[(a, ps)] = act
            emap = cur_ent_map[cur_ent_map.tb_submitter == r.tb_submitter].set_index("local_account").gl_account.to_dict()
            if a in remap_nov and ps >= nov: emap["6200"] = "6100"
            for la, v in act.items():
                if la in ("4000", "40100", "200"): continue
                gl_line(ps, a, "", "", emap.get(la, "9999"), v, "TB_IMPORT", f"TB-{r.tb_submitter}-{ps}", "Monthly trial balance import")
# pro forma: two years before acquisition, summary by GL (for agencies acquired inside the window)
pf = []
for a, r in agx.iterrows():
    if r.acq <= P("2024-01"): continue
    first = opx[(opx.agency_id == a)].groupby("standard_category").amount.apply(lambda s: s.iloc[:3].mean())
    firstc = tc[(tc.agency_id == a)].groupby(["period", "comp_type"]).amount.sum().groupby("comp_type").apply(lambda s: s.iloc[:3].mean())
    for p in PER:
        if not (r.acq - 24 <= p < r.acq): continue
        k = (r.acq - p).n / 12
        for catg, v in pd.concat([first, firstc]).items():
            if catg == "Integration & deal costs": continue
            amt = v / (1.06 ** k) * rng.normal(1, .05)
            pf.append((str(p), a, catg, round(amt, 2)))
            gl_line(str(p), a, "", "", CAT2GL[catg], amt, "PRO_FORMA", f"PF-{sub_of[a]}", "Pro forma history booked at acquisition")
pf = pd.DataFrame(pf, columns=["period", "agency_id", "category", "amount"])
gldf = pd.DataFrame(gl, columns=["line_id", "posting_period", "subsidiary", "location", "department", "gl_account", "amount", "source", "source_ref", "memo"])
print("netsuite lines", len(gldf), "tipalti", len(tip), "concur", len(con), "tb files", len(tbfiles), "pro forma", len(pf))

# ---- TB files: layouts change; some agencies switch format month to month
FMT = {}
for a in tb_ag.agency_id: FMT[a] = rng.choice(["F1", "F2", "F3", "F4"])
def write_tb(a, ps, act):
    r = agx.loc[a]; f = FMT[a] if rng.random() > .18 else rng.choice(["F1", "F2", "F3", "F4"])
    names = dict(TPL[r.template]); names.update({NEWACCT[r.template][0]: NEWACCT[r.template][1]})
    y = ps[:4]; ytd = {}
    for (aa, pp), ac in tbfiles.items():
        if aa == a and pp[:4] == y and pp <= ps:
            for la, v in ac.items(): ytd[la] = ytd.get(la, 0) + v
    d = f"{OUT}/raw/trial_balances/{ps}"; os.makedirs(d, exist_ok=True)
    path = f"{d}/{r.tb_submitter}_{ps.replace('-', '')}"
    rows = sorted(act)
    if f == "F1":   # YTD debit/credit
        out = pd.DataFrame([(la, names.get(la, la), round(max(ytd[la], 0), 2), round(max(-ytd[la], 0), 2)) for la in rows], columns=["Account", "Description", "Debit", "Credit"])
        out.to_csv(path + ".csv", index=False)
    elif f == "F2":  # header block, signed YTD balance
        with open(path + ".csv", "w") as fh:
            fh.write(f"{r.legal_entity}\nTrial Balance as of {pd.Period(ps, 'M').to_timestamp(how='end').strftime('%B %d, %Y')}\n\n")
            pd.DataFrame([(la, names.get(la, la), round(ytd[la], 2)) for la in rows], columns=["Acct #", "Account Name", "Balance"]).to_csv(fh, index=False)
    elif f == "F3":  # monthly activity + YTD
        pd.DataFrame([(la, names.get(la, la), round(act[la], 2), round(ytd[la], 2)) for la in rows], columns=["GL Code", "GL Description", "Period Activity", "YTD Balance"]).to_csv(path + ".csv", index=False)
    else:            # monthly, $ text with parentheses, income/expense column, semicolon-separated
        fmt = lambda v: (f"(${-v:,.2f})" if v < 0 else f"${v:,.2f}")
        pd.DataFrame([(names.get(la, la) + f" [{la}]", "Income" if act[la] < 0 else "Expense", fmt(act[la])) for la in rows], columns=["Account", "Type", "Amount"]).to_csv(path + ".csv", index=False, sep=";")
    return f
fmt_used = {}
for (a, ps), act in tbfiles.items(): fmt_used[(a, ps)] = write_tb(a, ps, act)

# ---- Paycor employees roster
roster = []
for k, m in emp_master.items():
    a = m["agency_id"]; r = agx.loc[a]
    conv_p = r.conversion
    ids = []
    legacy = None
    for x in pay[(pay.paycor_company == pc_of[a])].employee_id.unique()[:0]: pass
    roster.append((k, a, m["role"], str(m["hire"]), str(m["term"]) if m["term"] is not None else "", m["term_reason"]))
roster = pd.DataFrame(roster, columns=["person_key", "agency_id", "role", "hire_period", "term_period", "term_reason"])
# person key -> ids
id_rows = []
seen_ids = pay.groupby(["paycor_company", "employee_id"]).period.agg(["min", "max"]).reset_index()
# derive person key back from id format
key_by_id = {}
for k in emp_master:
    n = int(k[1:]); key_by_id[f"HS{n:06d}"] = k
a_by_pc = dict(zip(ag.paycor_company, ag.agency_id))
for x in seen_ids.itertuples():
    if x.employee_id.startswith("HS"): key_by_id_ = key_by_id[x.employee_id]
roster_out = []
legacy_of = {}
for e_key, m in emp_master.items():
    pass
# rebuild legacy ids deterministically (same formula as hire())
for e_key, m in emp_master.items():
    a = m["agency_id"]; n = int(e_key[1:])
    pre = "".join([ch for ch in a_name[a].upper() if ch.isalpha()][:3])
    legacy_of[e_key] = f"{pre}{n % 10000:04d}"
emp_rows = []
for x in seen_ids.itertuples():
    pass
for e_key, m in emp_master.items():
    a = m["agency_id"]; r = agx.loc[a]; n = int(e_key[1:])
    noconv = pd.isna(r.conversion)
    ids = [(legacy_of[e_key], "legacy")] if (noconv or m["hire"] < r.conversion) else []
    if (not noconv) and (m["term"] is None or m["term"] >= r.conversion): ids.append((f"HS{n:06d}", "branch"))
    for eid, kind in ids:
        start = str(m["hire"]) if (kind == "legacy" or noconv or m["hire"] >= r.conversion) else str(r.conversion)
        end = (str(m["term"]) if m["term"] is not None else "") if (kind == "branch" or noconv) else (str(m["term"]) if (m["term"] is not None and m["term"] < r.conversion) else str(r.conversion - 1))
        reason = m["term_reason"] if (end and (kind == "branch" or noconv or (m["term"] is not None and m["term"] < r.conversion))) else ("Converted to branch ID" if (kind == "legacy" and not noconv) else "")
        emp_rows.append((pc_of[a], eid, m["role"], start, end, reason))
emps = pd.DataFrame(emp_rows, columns=["paycor_company", "employee_id", "role_hint", "start_period", "end_period", "end_reason"])
emps = emps[emps.employee_id.isin(set(pay.employee_id))]
# crosswalk legacy -> branch id: exists for ~85% of converted agencies
xw_ag = [a for a in ag.agency_id[ag.conversion.notna()]]
xw_missing = set(rng.choice(xw_ag, max(1, int(len(xw_ag) * .15)), replace=False))
xw = []
for pcx, k in xwalk:
    a = a_by_pc[pcx]
    if agx.loc[a, "conversion"] is None or a in xw_missing: continue
    n = int(k[1:]); xw.append((pcx, legacy_of[k], f"HS{n:06d}", str(agx.loc[a, "conversion"])))
xw = pd.DataFrame(xw, columns=["paycor_company", "legacy_employee_id", "branch_employee_id", "effective_period"])
xw = xw[xw.legacy_employee_id.isin(set(pay.employee_id))]

# ---- budget (NetSuite Planning), by subsidiary x GL x month for 2025-2026: prior-year as-reported x growth, smoothed
glp = gldf[gldf.source != "PRO_FORMA"].copy()
glp["y"] = glp.posting_period.str[:4]
py = glp.groupby(["subsidiary", "gl_account", "posting_period"]).amount.sum()
acq_of = dict(zip(ag.netsuite_subsidiary, ag.acq))
bud = []
for (s, acct), g in glp.groupby(["subsidiary", "gl_account"]):
    if acct == "9999" or acct == "7900": continue
    ser = g.groupby("posting_period").amount.sum()
    for y in (2025, 2026):
        prior = ser[[k for k in ser.index if k.startswith(str(y - 1))]]
        owned = sum(1 for mm in range(1, 13) if P(f"{y - 1}-{mm:02d}") >= acq_of[s])
        if owned < 6 or not len(prior): continue
        mean = prior.sum() / owned
        for m in range(1, 13):
            pp = f"{y}-{m:02d}"
            seas = ser.get(f"{y - 1}-{m:02d}", mean) / mean if acct in ("6010", "5120") and mean else 1
            g_ = 1.035 if acct.startswith('5') else 1.08
            bud.append((s, acct, pp, round(mean * seas * g_ * rng.normal(1, .02), 2)))
bud = pd.DataFrame(bud, columns=["subsidiary", "gl_account", "period", "budget_amount"])

# =============================================================== write raw + reference + current mapping
R = f"{OUT}/raw"
gldf.to_csv(f"{R}/netsuite/gl_transaction_lines.csv", index=False)
bud.to_csv(f"{R}/netsuite/planning_budget.csv", index=False)
pd.DataFrame(tip, columns=["bill_line_id", "period", "subsidiary", "location", "vendor", "line_description", "gl_account", "amount"]).to_csv(f"{R}/tipalti/bill_lines.csv", index=False)
pd.DataFrame(con, columns=["expense_line_id", "period", "subsidiary", "employee_ref", "expense_type", "merchant", "gl_account", "amount"]).to_csv(f"{R}/concur/expense_lines.csv", index=False)
pay.to_csv(f"{R}/paycor/earnings_detail.csv", index=False)
emps.to_csv(f"{R}/paycor/employees.csv", index=False)
M = f"{OUT}/mapping"
coa.to_csv(f"{M}/reference/chart_of_accounts.csv", index=False)
pd.DataFrame([(c, g) for c, g in zip(coa.standard_category, coa.expense_group) if g != "Suspense"], columns=["standard_category", "expense_group"]).to_csv(f"{M}/reference/standard_expense_taxonomy.csv", index=False)
pd.DataFrame([("Salary", "Base salary and wages", "5100"), ("Draw", "Advance against producer commission", "5105"), ("Commission", "Commission earned above any draw", "5110"),
              ("Bonus", "Discretionary, production and spot bonuses", "5120"), ("Overtime", "Overtime pay", "5130"), ("Employer taxes", "Employer FICA, Medicare, unemployment", "5200"),
              ("Health benefits", "Employer share of medical/dental/vision", "5210"), ("Retirement", "Employer retirement match", "5220")],
             columns=["earnings_type", "definition", "gl_account"]).to_csv(f"{M}/reference/earnings_taxonomy.csv", index=False)
em = ag[["agency_id", "agency_name", "legal_entity", "ein_ref", "netsuite_subsidiary", "paycor_company", "tb_submitter", "state", "city"]].copy()
em["acquisition_month"] = ag.acq.astype(str); em["netsuite_integrated"] = ag.integrated
em["conversion_month"] = [str(c) if not pd.isna(c) else "" for c in ag.conversion]
em["local_chart"] = ag.template
em.to_csv(f"{M}/reference/entity_master.csv", index=False)
brs[["branch_id", "agency_id", "branch_name"]].to_csv(f"{M}/reference/branches.csv", index=False)
hier.to_csv(f"{M}/reference/branch_region_hierarchy.csv", index=False)
DEPTS.to_csv(f"{M}/reference/department_codes.csv", index=False)
xw.to_csv(f"{M}/reference/employee_id_crosswalk.csv", index=False)
cur_ent_map.to_csv(f"{M}/current/entity_coa_mapping.csv", index=False)
cur_pay_map.to_csv(f"{M}/current/paycor_earnings_code_mapping.csv", index=False)
pd.to_pickle(dict(ag=ag, opx=opx, tc=tc, pf=pf, events=events, eo_annual=eo_annual, adobe_fix_nov=adobe_fix_nov, adobe_supplies=adobe_supplies, zoom_software=zoom_software,
                  remap_nov=remap_nov, new_acct_ag=new_acct_ag, stale_dept=stale_dept, spot=spot, corr=corr, cat=cat, cost_init=cost_init, xw_missing=xw_missing,
                  transfers=transfers, emp_master=emp_master, legacy_of=legacy_of, T2L=T2L, TPL=TPL, NEWACCT=NEWACCT, fmt_used=fmt_used, BR_OF=BR_OF, BW=BW), "/home/claude/_v2state.pkl")
print("raw written")
