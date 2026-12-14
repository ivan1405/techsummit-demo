"""Synthetic expense-mapping dataset for an insurance-brokerage roll-up (Highstreet-style demo).
All branches, people, vendors and figures are fictional.

Scenario: ~250 acquired branches. ~60% are integrated into the group ERP (transaction-level GL after
cutover; only summary balances were converted for the months before cutover). ~40% send monthly
year-to-date trial balances on their own legacy chart of accounts. Payroll for most branches runs
through one consolidated payroll system. Mapping tables (formerly Excel) translate all of it into the
consolidated chart of accounts. Gold is produced by applying those mappings to the raw files."""
import numpy as np, pandas as pd, os, json

rng = np.random.default_rng(7)
OLD = "/home/claude/highstreet_demo_data/gold"
OUT = "/home/claude/expense_demo_data"
for d in ["raw/erp", "raw/trial_balances", "raw/payroll", "mapping", "gold"]:
    os.makedirs(f"{OUT}/{d}", exist_ok=True)
PER = pd.period_range("2024-01", "2026-11", freq="M")
AS_OF = PER[-1]
SCALE = 1.36  # lifts revenue to ~just under $1B run-rate

# ------------------------------------------------------------------ consolidated chart of accounts
COA = [
    ("4000", "Commission Revenue - New Business", "Revenue", "Revenue"),
    ("4010", "Commission Revenue - Renewal", "Revenue", "Revenue"),
    ("4100", "Contingent Commission", "Revenue", "Revenue"),
    ("4200", "Fee Income", "Revenue", "Revenue"),
    ("5000", "Producer Commissions & Bonuses", "Compensation", "Producer compensation"),
    ("5100", "Salaries - Producers (base)", "Compensation", "Salaries"),
    ("5110", "Salaries - Service & Admin", "Compensation", "Salaries"),
    ("5120", "Salaries - Branch Management", "Compensation", "Salaries"),
    ("5130", "Salaries - Corporate", "Compensation", "Salaries"),
    ("5150", "Bonuses - Staff", "Compensation", "Salaries"),
    ("5200", "Payroll Taxes", "Compensation", "Benefits & payroll taxes"),
    ("5210", "Health & Welfare Benefits", "Compensation", "Benefits & payroll taxes"),
    ("5220", "Retirement Plan Match", "Compensation", "Benefits & payroll taxes"),
    ("5300", "Temporary & Contract Labor", "Compensation", "Temporary labor"),
    ("6000", "Rent", "Occupancy", "Occupancy"),
    ("6010", "Utilities", "Occupancy", "Occupancy"),
    ("6100", "Software & SaaS Licences", "Technology", "Technology"),
    ("6110", "IT Support & Hardware", "Technology", "Technology"),
    ("6120", "Telecom", "Technology", "Technology"),
    ("6200", "Marketing & Advertising", "Sales & marketing", "Sales & marketing"),
    ("6210", "Lead Generation", "Sales & marketing", "Sales & marketing"),
    ("6300", "Travel & Entertainment", "Other operating", "Travel & entertainment"),
    ("6400", "Professional Fees - Legal", "Other operating", "Professional fees"),
    ("6410", "Professional Fees - Accounting", "Other operating", "Professional fees"),
    ("6500", "E&O Insurance", "Other operating", "Insurance & licensing"),
    ("6510", "Licences & Carrier Appointments", "Other operating", "Insurance & licensing"),
    ("6600", "Office Supplies & Postage", "Other operating", "Other G&A"),
    ("6700", "Dues & Subscriptions", "Other operating", "Other G&A"),
    ("6800", "Bank & Merchant Fees", "Other operating", "Other G&A"),
    ("6900", "Other G&A", "Other operating", "Other G&A"),
    ("7900", "Integration & Deal Costs", "Non-recurring", "Non-recurring"),
    ("9999", "Suspense - Unmapped", "Suspense", "Suspense"),
]
dim_account = pd.DataFrame(COA, columns=["account", "account_name", "pl_group", "pl_line"])
dim_account["in_adjusted_ebitda"] = ~dim_account.pl_group.isin(["Non-recurring", "Suspense"])
REV_ACCTS = ["4000", "4010", "4100", "4200"]
COMP_PAYROLL = ["5000", "5100", "5110", "5120", "5130", "5150", "5200", "5210", "5220"]

# ------------------------------------------------------------------ branches (reuse the earlier synthetic agencies)
ag = pd.read_csv(f"{OLD}/dim_agency.csv")
ag = ag[ag.agency_id != "HQ"].sort_values("acquisition_date").iloc[:250].reset_index(drop=True)
rev = pd.read_csv(f"{OLD}/fact_revenue_monthly.csv")
rev = rev[rev.period >= "2024-01"]
rv = rev.groupby(["agency_id", "period", "revenue_type"]).revenue.sum().unstack(fill_value=0) * SCALE
RT = {"New Business": "4000", "Renewal": "4010", "Contingent Commission": "4100", "Fee Income": "4200"}

br = pd.DataFrame({
    "branch_code": "BR" + ag.agency_id.str[1:], "agency_id": ag.agency_id, "branch_name": ag.agency_name,
    "region": ag.region, "state": ag.state, "city": ag.city, "acquisition_date": ag.acquisition_date, "profile": ag.agency_profile})
br["acq"] = pd.PeriodIndex(br.acquisition_date, freq="M")
elig = br.index[br.acq < pd.Period("2024-07", "M")]
integ = set(rng.choice(elig, 150, replace=False))
br["erp_integrated"] = br.index.isin(integ)
cut = []
for i, r in br.iterrows():
    if r.erp_integrated:
        c = r.acq + int(rng.integers(8, 40))
        if c > pd.Period("2026-08", "M"): c = pd.Period("2026-08", "M")
        cut.append(c)
    else:
        cut.append(None)
br["cutover"] = cut
br["erp_cutover_month"] = [str(c) if c is not None else "" for c in br.cutover]
br["erp_entity"] = np.where(br.erp_integrated, "ENT" + br.branch_code.str[2:].str.zfill(4), "")
tmpl = np.where(br.profile == "Captive conversion", "T4-LEGACY", rng.choice(["T1-QB", "T2-SAGE", "T3-XERO"], len(br), p=[.45, .30, .25]))
br["local_coa_template"] = np.where(br.erp_integrated, "", tmpl)
br["tb_submitter_code"] = np.where(br.erp_integrated, "", [n.split()[0][:6].upper().replace("&", "") + "-" + c[2:] for n, c in zip(br.branch_name, br.branch_code)])
_size = br.agency_id.map(rv.sum(axis=1).groupby(level=0).sum())
_small_nonint = br.index[(~br.erp_integrated) & (_size < _size[~br.erp_integrated].median())]
_own_payroll = set(rng.choice(_small_nonint, 34, replace=False))
br["central_payroll"] = ~br.index.isin(_own_payroll)
br["payroll_company_code"] = np.where(br.central_payroll, "PC" + br.branch_code.str[2:], "")
cons = set(rng.choice(br.index[br.region.isin(["Great Lakes", "Northeast"]) & (br.acq < pd.Period("2024-01", "M"))], 14, replace=False))
br["office_consolidated_2025_07"] = br.index.isin(cons)
REG_PAY = {"Northeast": 1.08, "West": 1.06, "Southeast": .95, "Central": .97, "Great Lakes": .98, "Mid-Atlantic & Carolinas": .99}

# ------------------------------------------------------------------ payroll simulation (employee level)
ROLES = {"Producer": (.27, 58000), "Account Manager": (.30, 64000), "CSR": (.28, 46000), "Office Admin": (.11, 43000), "Branch Manager": (0, 115000)}
TITLES = {"Producer": ["Producer", "Sales Executive", "Commercial Lines Producer", "Personal Lines Producer", "Account Executive - Sales"],
          "Account Manager": ["Account Manager", "Commercial Account Manager", "Client Advisor"],
          "CSR": ["CSR", "Customer Service Rep", "Service Associate", "PL Service Rep"],
          "Office Admin": ["Office Administrator", "Receptionist", "Admin Assistant"],
          "Branch Manager": ["Branch Manager", "Agency Principal", "Office Leader"],
          "Corporate": ["Corporate Finance", "Corporate IT", "Corporate HR", "Corporate Operations", "M&A Integration"]}
HEALTH = {2024: 1080, 2025: 1180, 2026: 1300}
emp_seq = [0]
pay_rows = []

def new_emp(role, region, p):
    emp_seq[0] += 1
    base = ROLES[role][1] if role != "Corporate" else 98000
    return dict(id=f"E{emp_seq[0]:06d}", role=role, title=rng.choice(TITLES[role]), base=base * REG_PAY.get(region, 1) * rng.normal(1, .1) * 1.035 ** (p.year - 2024) * (.97 if p > PER[0] else 1),
                w=rng.pareto(1.5) + .4, enrolled=rng.random() < .8, ret=rng.random() < .7, comm_ytd={}, start=p)

def simulate(code, region, months, revenue, hq=False):
    staff = []
    for p in months:
        r = revenue.get(str(p), 0.0)
        hist = [revenue.get(str(p - k), None) for k in range(12)]; hist = [h for h in hist if h is not None] or [r]
        if hq:
            H = int(140 + 20 * (p - PER[0]).n / len(PER))
            targets = {"Corporate": H}
        else:
            H = max(3, int(round(np.mean(hist) * 12 / 235000)))
            targets = {"Branch Manager": 1, "Producer": max(1, round(H * .27)), "Account Manager": max(1, round(H * .30)), "CSR": max(1, round(H * .28))}
            targets["Office Admin"] = max(0, H - sum(targets.values()))
        if p.month == 4:
            for e in staff: e["base"] *= 1.038
        staff = [e for e in staff if rng.random() > (.02 if e["role"] == "CSR" else .012)]
        for role, t in targets.items():
            cur = [e for e in staff if e["role"] == role]
            for _ in range(t - len(cur)): staff.append(new_emp(role, region, p))
            if len(cur) > t + 1:
                for e in rng.choice(cur, len(cur) - t, replace=False): staff.remove(e)
        prods = [e for e in staff if e["role"] == "Producer"]
        pool = r * .19
        ws = np.array([e["w"] * min(1, max(.2, (p - e["start"]).n / 24)) for e in prods]) if prods else np.array([])
        for e in staff:
            base_m = e["base"] / 12
            comm = pool * (e["w"] * min(1, max(.2, (p - e["start"]).n / 24))) / ws.sum() if e["role"] == "Producer" and ws.sum() > 0 else 0.0
            e["comm_ytd"][p.year] = e["comm_ytd"].get(p.year, 0) + comm
            bonus = 0.0
            if p.month == 3:
                if e["role"] == "Producer": bonus = .04 * e["comm_ytd"].get(p.year - 1, comm * 12)
                elif e["role"] in ("Branch Manager",): bonus = .15 * e["base"]
                elif e["role"] == "Corporate": bonus = .12 * e["base"]
                else: bonus = .05 * e["base"]
            gross = base_m + comm + bonus
            pay_rows.append((str(p), code, e["id"], e["title"], round(base_m, 2), round(comm, 2), round(bonus, 2), round(gross * .0765, 2),
                             round(HEALTH[p.year] if e["enrolled"] else 0, 2), round(base_m * .035 if e["ret"] else 0, 2), e["role"]))
    return

revmap = {}
for _, b in br.iterrows():
    sub = rv.loc[b.agency_id] if b.agency_id in rv.index.get_level_values(0) else None
    revmap[b.branch_code] = {} if sub is None else sub.sum(axis=1).to_dict()
for _, b in br.iterrows():
    months = [p for p in PER if p >= b.acq]
    simulate(b.branch_code, b.region, months, revmap[b.branch_code])
simulate("HQ", "Great Lakes", list(PER), {}, hq=True)
pay = pd.DataFrame(pay_rows, columns=["period", "branch_code", "employee_id", "job_title", "base_pay", "commission_pay", "bonus_pay", "employer_taxes", "health_benefits", "retirement_match", "_role"])
print("payroll rows", len(pay))

# payroll mapping: (role, earnings type) -> account, versioned. Producer bonus moved to 5000 from Jan 2025.
PM = []
for role in list(ROLES) + ["Corporate"]:
    sal = {"Producer": "5100", "Branch Manager": "5120", "Corporate": "5130"}.get(role, "5110")
    PM += [(role, "base_pay", sal, "2020-01", ""), (role, "commission_pay", "5000", "2020-01", ""), (role, "employer_taxes", "5200", "2020-01", ""),
           (role, "health_benefits", "5210", "2020-01", ""), (role, "retirement_match", "5220", "2020-01", "")]
    if role == "Producer":
        PM += [(role, "bonus_pay", "5150", "2020-01", "2024-12"), (role, "bonus_pay", "5000", "2025-01", "")]
    else:
        PM += [(role, "bonus_pay", "5150", "2020-01", "")]
payroll_mapping = pd.DataFrame(PM, columns=["role", "earnings_type", "account", "effective_from", "effective_to"])
payroll_mapping["rule_id"] = ["PR-%03d" % (i + 1) for i in range(len(payroll_mapping))]
payroll_mapping["note"] = np.where((payroll_mapping.role == "Producer") & (payroll_mapping.earnings_type == "bonus_pay"),
                                   np.where(payroll_mapping.effective_to == "", "FP&A decision Jan 2025: producer production bonuses reported as producer compensation (restates history)", "Superseded"), "")

def payroll_account(role, et, period, historic=True):
    m = payroll_mapping[(payroll_mapping.role == role) & (payroll_mapping.earnings_type == et)]
    if not historic: return m[m.effective_to == ""].account.iat[0]
    for _, x in m.iterrows():
        if x.effective_from <= period and (x.effective_to == "" or period <= x.effective_to): return x.account
    return m.account.iat[0]

ET = ["base_pay", "commission_pay", "bonus_pay", "employer_taxes", "health_benefits", "retirement_match"]
pl = pay.melt(id_vars=["period", "branch_code", "_role"], value_vars=ET, var_name="et", value_name="amt")
pl = pl.groupby(["period", "branch_code", "_role", "et"], as_index=False).amt.sum()
keymap = {}
for role in list(ROLES) + ["Corporate"]:
    for et in ET:
        for y in ("2024-06", "2025-06"):
            keymap[(role, et, y[:4])] = payroll_account(role, et, y)
pl["acct_hist"] = [keymap[(r, e, p[:4] if p[:4] != "2026" else "2025")] for r, e, p in zip(pl._role, pl.et, pl.period)]
pl["acct_now"] = [keymap[(r, e, "2025")] for r, e in zip(pl._role, pl.et)]
comp_hist = pl.groupby(["period", "branch_code", "acct_hist"]).amt.sum()

# ------------------------------------------------------------------ non-payroll truth by branch-month
truth = []  # (period, branch, account, amount)
for _, b in br.iterrows():
    rmo = revmap[b.branch_code]
    hc = pay[pay.branch_code == b.branch_code].groupby("period").employee_id.count().to_dict()
    sub = rv.loc[b.agency_id]
    rent0 = None
    for p in PER:
        if p < b.acq: continue
        ps = str(p)
        r = rmo.get(ps, 0.0); H = hc.get(ps, 3); n = lambda: rng.normal(1, .06)
        for rt, acct in RT.items():
            v = sub.loc[ps, rt] if (ps in sub.index and rt in sub.columns) else 0
            if v: truth.append((ps, b.branch_code, acct, v))
        if rent0 is None: rent0 = 560 * REG_PAY[b.region] * H
        rent = rent0 * 1.03 ** (p.year - 2024)
        if b.office_consolidated_2025_07 and p >= pd.Period("2025-07", "M"): rent *= .6
        a = {"6000": rent, "6010": rent * .09 * (1.25 if p.month in (1, 2, 7, 8) else 1) * n(),
             "6100": H * 185 * 1.06 ** (p.year - 2024) * n(), "6110": .011 * r * n(), "6120": H * 58 * n(),
             "6200": .011 * r * n(), "6210": .004 * r * (2 if b.profile in ("Personal Lines focus", "Captive conversion") else 1) * n(),
             "6300": .008 * r * (1.3 if p.month in (3, 4, 10) else .9) * n(), "6400": .0025 * r * n(),
             "6410": (.0035 if b.erp_integrated and b.cutover is not None and p >= b.cutover else .0065) * r * n(),
             "6500": .0075 * r * n(), "6510": .0025 * r * n(), "6600": H * 38 * n(), "6700": .0015 * r * n(), "6800": .002 * r * n(),
             "6900": .006 * r * n(), "5300": .004 * r * n()}
        if b.cutover is not None and b.cutover >= PER[0]:
            if b.cutover - 6 <= p <= b.cutover + 2: a["6100"] += H * 95  # duplicate legacy AMS licences during cutover
            if p in (b.cutover, b.cutover + 1): a["5300"] += 3 * 46000 / 12 * max(1, H / 15)
            if p == b.cutover: a["7900"] = a.get("7900", 0) + 30000
        ms = (p - b.acq).n
        if 0 <= ms < 6 and b.acq >= pd.Period("2023-07", "M"): a["7900"] = a.get("7900", 0) + .06 * r
        if b.office_consolidated_2025_07 and ps == "2025-06": a["7900"] = a.get("7900", 0) + 6 * rent0 * 1.03
        for k, v in a.items(): truth.append((ps, b.branch_code, k, round(v, 2)))
# HQ corporate costs
totrev = pd.Series({str(p): sum(revmap[c].get(str(p), 0) for c in revmap) for p in PER})
newacq = br.groupby(br.acq.astype(str)).size()
for p in PER:
    ps = str(p); T = totrev[ps]; n = lambda: rng.normal(1, .05)
    for acct, v in {"6000": 95000, "6010": 9000, "6100": .006 * T, "6110": .002 * T, "6120": 8000, "6300": .0015 * T, "6400": .0015 * T,
                    "6410": .0025 * T, "6500": .0008 * T, "6700": .0005 * T, "6900": .0012 * T}.items():
        truth.append((ps, "HQ", acct, round(v * n(), 2)))
    truth.append((ps, "HQ", "7900", round(40000 * newacq.get(ps, 0) + 60000 * n(), 2)))
tr = pd.DataFrame(truth, columns=["period", "branch_code", "account", "amount"])
tr = tr.groupby(["period", "branch_code", "account"], as_index=False).amount.sum()

brx = br.set_index("branch_code")
def is_post_cut(code, ps):
    if code == "HQ": return True
    b = brx.loc[code]
    return bool(b.erp_integrated) and pd.Period(ps, "M") >= b.cutover
def is_integrated(code): return code == "HQ" or bool(brx.loc[code].erp_integrated)

# ------------------------------------------------------------------ RAW 1: ERP journal lines
VEND = {"6000": ("Landlord", ["Front Street Properties LLC", "Harbor Realty Partners", "Main Street Holdings", "Commerce Park Associates", "Oakridge Commercial RE"]),
        "6010": ("Utilities", ["Consolidated Power & Light", "City Water Utility", "Regional Gas Co"]),
        "6100": ("Software", ["Applied Systems", "Vertafore", "Microsoft", "DocuSign", "Zywave", "Salesforce", "Legacy AMS Vendor"]),
        "6110": ("IT services", ["NetSure Managed IT", "Dell Technologies", "CDW"]),
        "6120": ("Telecom", ["Verizon Business", "Comcast Business", "RingCentral"]),
        "6200": ("Marketing", ["Local Media Group", "Google Ads", "Meta Ads", "Chamber of Commerce"]),
        "6210": ("Lead generation", ["EverQuote", "SmartFinancial", "QuoteWizard"]),
        "6300": ("Travel", ["Amex Corporate Card", "Delta Air Lines", "Marriott"]),
        "6400": ("Legal", ["Whitford & Lane LLP", "Carrow Legal Group"]),
        "6410": ("Accounting", ["Baird Tax Advisors", "Northpoint CPA"]),
        "6500": ("Insurance", ["Lighthouse E&O Program"]), "6510": ("Licensing", ["State Dept of Insurance", "NIPR"]),
        "6600": ("Office supplies", ["Staples", "USPS", "Pitney Bowes"]), "6700": ("Subscriptions", ["Big I Membership", "IIABA", "LinkedIn"]),
        "6800": ("Bank fees", ["Chase Treasury", "Stripe"]), "6900": ("Other", ["Misc vendor", "Cintas", "Local services"]),
        "5300": ("Staffing", ["Robert Half", "Kelly Services"]), "7900": ("Integration", ["Integration project", "Diligence advisors LLP", "Lease exit settlement"])}
erp = []
jl = [0]
def jline(ps, ent, acct, amt, src, vendor="", vcat="", desc=""):
    jl[0] += 1
    day = int(rng.integers(1, 28))
    erp.append((f"JL{jl[0]:08d}", f"{ps}-{day:02d}", ps, ent, acct, round(amt, 2), src, vendor, vcat, desc))
ent_of = dict(zip(br.branch_code, br.erp_entity)); ent_of["HQ"] = "ENT0000"
trg = tr.groupby(["period", "branch_code"])
for (ps, code), g in trg:
    if not is_integrated(code): continue
    ent = ent_of[code]
    post = is_post_cut(code, ps)
    if post:
        for _, x in g.iterrows():
            if x.account in REV_ACCTS:
                jline(ps, ent, x.account, -x.amount, "AMS-INTERFACE", desc="Monthly commission interface")
            else:
                vcat, vs = VEND[x.account]
                k = 1 if x.account in ("6000", "6500") else int(rng.integers(1, 4))
                parts = rng.dirichlet(np.ones(k)) * x.amount
                for amt in parts:
                    v = rng.choice(vs) if x.account != "6100" or "Legacy" not in vs else rng.choice(vs[:-1])
                    acct = x.account
                    if x.account == "6100" and rng.random() < .04: acct = "6900"  # miscoded software invoice
                    jline(ps, ent, acct, amt, "AP", v, vcat, f"{vcat} invoice")
        if code != "HQ":
            for acct, amt in comp_hist.loc[(ps, code)].items():
                jline(ps, ent, acct, amt, "PAYROLL", "Consolidated payroll", "Payroll", f"Payroll journal {ps}")
    else:  # months before cutover: only summary balances were converted
        rows = g.set_index("account").amount.to_dict()
        for acct, amt in comp_hist.loc[(ps, code)].items(): rows[acct] = rows.get(acct, 0) + amt * rng.normal(1, .01)
        for acct, amt in rows.items():
            jline(ps, ent, acct, -amt if acct in REV_ACCTS else amt, "CONVERSION_SUMMARY", desc="ERP conversion - summary TB load")
# HQ payroll
for acct, amt in comp_hist.xs("HQ", level="branch_code").groupby(level=[0, 1]).sum().items():
    jline(acct[0], "ENT0000", acct[1], amt, "PAYROLL", "Consolidated payroll", "Payroll", f"Payroll journal {acct[0]}")
# duplicate-licence vendor detail in post-cutover months
erpdf = pd.DataFrame(erp, columns=["journal_line_id", "posting_date", "fiscal_period", "entity", "account", "amount", "source", "vendor", "vendor_category", "description"])
dup_mask = (erpdf.source == "AP") & (erpdf.account.isin(["6100"])) & (rng.random(len(erpdf)) < .08)
erpdf.loc[dup_mask, "vendor"] = "Legacy AMS Vendor"
print("erp lines", len(erpdf))

# ------------------------------------------------------------------ RAW 2: trial balances (YTD) on local charts
# template definition: local account -> list of (consolidated account, share used when FP&A allocates)
T = {
 "T1-QB": [("4000", "Commission Income", {"4000": None, "4010": None}), ("4050", "Contingent Income", {"4100": 1}), ("4060", "Fee Income", {"4200": 1}),
           ("6010", "Payroll:Salaries", {"5100": None, "5110": None, "5120": None}), ("6015", "Payroll:Commissions", {"5000": 1}), ("6020", "Payroll:Bonus", {"5150": 1}),
           ("6030", "Payroll:Taxes", {"5200": 1}), ("6040", "Payroll:Benefits", {"5210": None, "5220": None}), ("6050", "Contract Labor", {"5300": 1}),
           ("6100", "Rent", {"6000": 1}), ("6110", "Utilities", {"6010": 1}), ("6200", "Office Expense", {"6100": None, "6600": None, "6120": None}),
           ("6300", "Computer & IT", {"6110": 1}), ("6400", "Advertising", {"6200": None, "6210": None}), ("6500", "Travel & Meals", {"6300": 1}),
           ("6600", "Professional Fees", {"6400": None, "6410": None}), ("6700", "Insurance", {"6500": 1}), ("6800", "Licenses & Dues", {"6510": None, "6700": None}),
           ("6850", "Bank Charges", {"6800": 1}), ("6900", "Miscellaneous", {"6900": 1}), ("6950", "Acquisition Expense", {"7900": 1})],
 "T2-SAGE": [("40100", "Commissions - New", {"4000": 1}), ("40200", "Commissions - Renewal", {"4010": 1}), ("40300", "Profit Sharing", {"4100": 1}), ("40400", "Fees", {"4200": 1}),
             ("60100", "Salaries - Producers", {"5100": 1}), ("60110", "Salaries - Staff", {"5110": None, "5120": None}), ("60150", "Producer Commissions", {"5000": 1}),
             ("60160", "Bonuses", {"5150": 1}), ("60200", "Employer Taxes", {"5200": 1}), ("60210", "Group Insurance", {"5210": 1}), ("60220", "401k Match", {"5220": 1}),
             ("60300", "Temporary Help", {"5300": 1}), ("61000", "Occupancy", {"6000": None, "6010": None}), ("62000", "Technology", {"6100": None, "6110": None, "6120": None}),
             ("63000", "Marketing", {"6200": 1}), ("63100", "Leads", {"6210": 1}), ("64000", "Travel & Entertainment", {"6300": 1}), ("65000", "Legal & Accounting", {"6400": None, "6410": None}),
             ("66000", "E&O Premium", {"6500": 1}), ("66100", "Licensing", {"6510": 1}), ("67000", "Office & Postage", {"6600": 1}), ("67100", "Subscriptions", {"6700": 1}),
             ("68000", "Bank Fees", {"6800": 1}), ("69000", "Other Expense", {"6900": 1}), ("69500", "Transaction Costs", {"7900": 1})],
 "T3-XERO": [("200", "Sales - Commissions", {"4000": None, "4010": None, "4100": None}), ("260", "Other Revenue", {"4200": 1}),
             ("477", "Wages and Salaries", {"5100": None, "5110": None, "5120": None, "5150": None}), ("478", "Commissions Paid", {"5000": 1}), ("479", "Payroll Tax", {"5200": 1}),
             ("480", "Employee Benefits", {"5210": None, "5220": None}), ("485", "Subcontractors", {"5300": 1}), ("469", "Rent", {"6000": 1}), ("445", "Light, Power, Heating", {"6010": 1}),
             ("463", "IT Software", {"6100": 1}), ("464", "IT Support", {"6110": 1}), ("489", "Telephone & Internet", {"6120": 1}), ("400", "Advertising", {"6200": None, "6210": None}),
             ("493", "Travel - National", {"6300": 1}), ("412", "Consulting & Accounting", {"6400": None, "6410": None}), ("433", "Insurance", {"6500": None, "6510": None}),
             ("461", "Printing & Stationery", {"6600": 1}), ("425", "Dues & Subscriptions", {"6700": 1}), ("404", "Bank Fees", {"6800": 1}), ("429", "General Expenses", {"6900": None, "7900": None})],
 "T4-LEGACY": [("4000", "Revenue", {"4000": None, "4010": None, "4100": None, "4200": None}),
               ("5000", "Payroll", {a: None for a in ["5000", "5100", "5110", "5120", "5150", "5200", "5210", "5220", "5300"]}),
               ("6000", "Facilities", {"6000": None, "6010": None}),
               ("6500", "Operating Expenses", {a: None for a in ["6100", "6110", "6120", "6200", "6210", "6300", "6600", "6700", "6800", "6900"]}),
               ("6800", "Professional & Insurance", {a: None for a in ["6400", "6410", "6500", "6510"]}), ("6900", "Non-recurring", {"7900": 1})],
}
cons_to_local = {t: {a: (la, ln) for la, ln, m in rows for a in m} for t, rows in T.items()}
REVLOCAL = {t: {la for la, ln, m in rows if any(a in REV_ACCTS for a in m)} for t, rows in T.items()}

# monthly truth for non-integrated branches incl. compensation (TB comp includes accrual noise vs payroll)
recon_break = set()
tb_rows = []
late = set(rng.choice(br.branch_code[~br.erp_integrated & (br.acq < pd.Period("2026-06", "M"))], 3, replace=False))
newacct_br = list(rng.choice(br.branch_code[~br.erp_integrated & (br.local_coa_template != "T4-LEGACY") & (br.acq < pd.Period("2025-06", "M"))], 8, replace=False))
NEWACCT = {"T1-QB": ("6455", "IT Consulting", "6110"), "T2-SAGE": ("62100", "Cyber Insurance", "6500"), "T3-XERO": ("466", "Cloud Hosting", "6100")}
comp_hist_df = comp_hist.reset_index().rename(columns={"acct_hist": "account", "amt": "amount"})
for code in br.branch_code[~br.erp_integrated]:
    b = brx.loc[code]; t = b.local_coa_template
    g = pd.concat([tr[tr.branch_code == code][["period", "account", "amount"]], comp_hist_df[comp_hist_df.branch_code == code][["period", "account", "amount"]]])
    ytd = {}
    for ps, gg in g.groupby("period"):
        if code in late and ps == str(AS_OF): continue
        noise = rng.normal(1, .012)
        if rng.random() < .025: noise = rng.choice([.9, 1.1]); recon_break.add((ps, code))
        act = {}
        for _, x in gg.iterrows():
            amt = x.amount * (noise if x.account in COMP_PAYROLL else 1)
            la, ln = cons_to_local[t][x.account]
            if code in newacct_br and ps >= "2025-09" and x.account == NEWACCT[t][2]:
                la2, ln2, _ = NEWACCT[t]; act[(la2, ln2)] = act.get((la2, ln2), 0) + amt * .35; amt *= .65
            act[(la, ln)] = act.get((la, ln), 0) + amt
        yr = ps[:4]
        for k, v in act.items():
            ytd[(yr, k)] = ytd.get((yr, k), 0) + v
        for (yy, (la, ln)), v in ytd.items():
            if yy != yr: continue
            is_rev = la in REVLOCAL[t]
            tb_rows.append((b.tb_submitter_code, ps, la, ln, round(0 if is_rev else v, 2), round(v if is_rev else 0, 2), f"{t}"))
tb = pd.DataFrame(tb_rows, columns=["submitter_code", "period", "local_account", "local_account_name", "ytd_debit", "ytd_credit", "source_template"])
print("tb rows", len(tb))

# ------------------------------------------------------------------ mapping tables
# allocation shares: FP&A rules for coarse local accounts, based on group-wide integrated mix
integ_mix = tr[tr.branch_code.map(lambda c: is_post_cut(c, "2025-12") if c != "HQ" else False) & (tr.period.str[:4] == "2025")].groupby("account").amount.sum()
comp_mix = pl[pl.period.str[:4] == "2025"].groupby("acct_now").amt.sum()
mix = pd.concat([integ_mix, comp_mix]).groupby(level=0).sum()
lm = []; rid = 0
for t, rows in T.items():
    for la, ln, m in rows:
        accts = list(m)
        if len(accts) == 1:
            rid += 1; lm.append((f"CM-{rid:04d}", t, "", la, ln, accts[0], 1.0, "Direct", "2020-01", "", ""))
        else:
            sh = np.array([mix.get(a, 1.0) for a in accts]); sh = sh / sh.sum()
            for a, s in zip(accts, sh):
                rid += 1; lm.append((f"CM-{rid:04d}", t, "", la, ln, a, round(float(s), 4), "Allocation", "2020-01", "", "FP&A split based on group mix of integrated branches (2025)"))
# branch overrides: a few T1 branches use 'Computer & IT' for software licences
ovr = list(rng.choice(br.branch_code[br.local_coa_template == "T1-QB"], 5, replace=False))
for code in ovr:
    rid += 1; lm.append((f"CM-{rid:04d}", "T1-QB", code, "6300", "Computer & IT", "6100", 1.0, "Direct", "2020-01", "", "Branch override: account used for software licences at this branch"))
# versioned change: T2 'Bonuses' -> after Jan 2025 split? keep payroll change as the restatement example; add a T3 version change
rid += 1; lm.append((f"CM-{rid:04d}", "T3-XERO", "", "485", "Subcontractors", "5300", 1.0, "Direct", "2020-01", "2024-12", "Superseded"))
rid += 1; lm.append((f"CM-{rid:04d}", "T3-XERO", "", "485", "Subcontractors", "6110", 1.0, "Direct", "2025-01", "", "FP&A decision Jan 2025: Xero 'Subcontractors' is mainly outsourced IT; restates history"))
lmap = pd.DataFrame(lm, columns=["rule_id", "template", "branch_override", "local_account", "local_account_name", "account", "allocation_share", "rule_type", "effective_from", "effective_to", "note"])
# remove the original (non-versioned) T3 485 row
lmap = lmap[~((lmap.template == "T3-XERO") & (lmap.local_account == "485") & (lmap.effective_from == "2020-01") & (lmap.effective_to == ""))]

vend_rules = pd.DataFrame([("VR-001", "Software", "6900", "6100", "Software vendor invoices coded to Other G&A are reclassified to Software & SaaS"),
                           ("VR-002", "Software", "", "6100", "Legacy AMS Vendor invoices tagged as duplicate-licence cost (driver: AMS migration)")],
                          columns=["rule_id", "vendor_category", "if_account", "map_to_account", "description"])
title_map = pd.DataFrame([(t, r) for r, ts in TITLES.items() for t in ts], columns=["job_title", "role"])

# ------------------------------------------------------------------ write raw + mapping
erpdf.to_csv(f"{OUT}/raw/erp/erp_gl_journal_lines.csv", index=False)
tb.drop(columns=["source_template"]).to_csv(f"{OUT}/raw/trial_balances/tb_monthly_submissions_ytd.csv", index=False)
pay[pay.branch_code.isin(list(br.branch_code[br.central_payroll]) + ["HQ"])].drop(columns=["_role"]).assign(
    payroll_company_code=lambda d: d.branch_code.map(dict(zip(br.branch_code, br.payroll_company_code)) | {"HQ": "PC000"})).drop(columns=["branch_code"])[
    ["period", "payroll_company_code", "employee_id", "job_title", "base_pay", "commission_pay", "bonus_pay", "employer_taxes", "health_benefits", "retirement_match"]
].to_csv(f"{OUT}/raw/payroll/payroll_register.csv", index=False)
bm = br[["branch_code", "branch_name", "region", "state", "city", "acquisition_date", "erp_integrated", "erp_cutover_month", "erp_entity", "local_coa_template", "tb_submitter_code", "central_payroll", "payroll_company_code"]]
bm = pd.concat([bm, pd.DataFrame([dict(branch_code="HQ", branch_name="Corporate HQ", region="Corporate", state="MI", city="Traverse City", acquisition_date="", erp_integrated=True, erp_cutover_month="2019-01", erp_entity="ENT0000", local_coa_template="", tb_submitter_code="", central_payroll=True, payroll_company_code="PC000")])])
bm.to_csv(f"{OUT}/mapping/branch_master.csv", index=False)
dim_account.to_csv(f"{OUT}/mapping/consolidated_chart_of_accounts.csv", index=False)
lmap.to_csv(f"{OUT}/mapping/local_coa_mapping.csv", index=False)
payroll_mapping.to_csv(f"{OUT}/mapping/payroll_mapping.csv", index=False)
title_map.to_csv(f"{OUT}/mapping/job_title_mapping.csv", index=False)
vend_rules.to_csv(f"{OUT}/mapping/vendor_category_rules.csv", index=False)

# ================================================================== PIPELINE: raw + mapping -> gold
E = pd.read_csv(f"{OUT}/raw/erp/erp_gl_journal_lines.csv", dtype={"account": str})
TBr = pd.read_csv(f"{OUT}/raw/trial_balances/tb_monthly_submissions_ytd.csv", dtype={"local_account": str})
PR = pd.read_csv(f"{OUT}/raw/payroll/payroll_register.csv")
BM = pd.read_csv(f"{OUT}/mapping/branch_master.csv", dtype=str).fillna("")
LM = pd.read_csv(f"{OUT}/mapping/local_coa_mapping.csv", dtype=str).fillna("")
PM2 = pd.read_csv(f"{OUT}/mapping/payroll_mapping.csv", dtype=str).fillna("")
TM = pd.read_csv(f"{OUT}/mapping/job_title_mapping.csv")
ent2br = dict(zip(BM.erp_entity, BM.branch_code)); sub2br = dict(zip(BM.tb_submitter_code, BM.branch_code)); pc2br = dict(zip(BM.payroll_company_code, BM.branch_code))
br_tmpl = dict(zip(BM.branch_code, BM.local_coa_template)); central = set(BM.branch_code[BM.central_payroll == "True"])
gold = []; exc = []; eid = [0]
def add_exc(ps, code, src, la, ln, amt, issue, sugg, conf, status):
    eid[0] += 1; exc.append((f"EX-{eid[0]:05d}", ps, code, src, la, ln, round(amt, 2), issue, sugg, conf, status))

# payroll register -> comp (current mapping, restated)
PR["branch_code"] = PR.payroll_company_code.map(pc2br)
PR["role"] = PR.job_title.map(dict(zip(TM.job_title, TM.role)))
cur = PM2[PM2.effective_to == ""].set_index(["role", "earnings_type"])
prl = PR.melt(id_vars=["period", "branch_code", "role"], value_vars=ET, var_name="et", value_name="amt")
prl = prl.groupby(["period", "branch_code", "role", "et"], as_index=False).amt.sum()
prl["account"] = [cur.loc[(r, e), "account"] for r, e in zip(prl.role, prl.et)]
prl["rule"] = [cur.loc[(r, e), "rule_id"] for r, e in zip(prl.role, prl.et)]
for (ps, code, acct, rule), v in prl.groupby(["period", "branch_code", "account", "rule"]).amt.sum().items():
    gold.append((ps, code, acct, v, "Payroll register", "Transaction detail", rule, False))
reg_comp = prl.groupby(["period", "branch_code"]).amt.sum()

# ERP
E["branch_code"] = E.entity.map(ent2br)
E.loc[(E.vendor_category == "Software") & (E.account == "6900"), "rule"] = "VR-001"
for _, x in E[E.rule == "VR-001"].groupby(["fiscal_period", "branch_code"]).amount.sum().reset_index().iterrows():
    add_exc(x.fiscal_period, x.branch_code, "ERP", "6900", "Other G&A (software vendor)", x.amount, "Miscoded software invoices", "6100", 0.98, "Auto-resolved (rule VR-001)")
E.loc[E.rule == "VR-001", "account"] = "6100"
E["rule"] = E.rule.fillna("ERP-GL")
E["nat"] = np.where(E.account.isin(REV_ACCTS), -E.amount, E.amount)
erp_comp = E[E.account.isin(COMP_PAYROLL)].groupby(["fiscal_period", "branch_code"]).nat.sum()
Ek = E[~(E.account.isin(COMP_PAYROLL) & E.branch_code.isin(central))]
for (ps, code, acct, src, rule), v in Ek.groupby(["fiscal_period", "branch_code", "account", "source", "rule"]).nat.sum().items():
    lvl = "Summary only" if src == "CONVERSION_SUMMARY" else "Transaction detail"
    gold.append((ps, code, acct, v, "ERP conversion summary" if src == "CONVERSION_SUMMARY" else "ERP", lvl, rule, False))

# Trial balances: YTD -> monthly activity, then local -> consolidated
TBr["branch_code"] = TBr.submitter_code.map(sub2br)
TBr["bal"] = TBr.ytd_debit - TBr.ytd_credit
TBr = TBr.sort_values(["branch_code", "local_account", "period"])
TBr["yr"] = TBr.period.str[:4]
TBr["prev"] = TBr.groupby(["branch_code", "local_account", "yr"]).bal.shift(1).fillna(0)
TBr["activity"] = TBr.bal - TBr.prev
tb_comp = {}
LMD = {}
for m in LM.itertuples():
    LMD.setdefault((m.template, m.local_account), []).append(m)
for x in TBr.itertuples():
    code, ps, la = x.branch_code, x.period, x.local_account
    t = br_tmpl[code]
    allc = [m for m in LMD.get((t, la), []) if m.effective_from <= ps and (m.effective_to == "" or m.effective_to >= ps)]
    ov = [m for m in allc if m.branch_override == code]
    cand = ov if ov else [m for m in allc if m.branch_override == ""]
    if not cand:
        add_exc(ps, code, "Trial balance", la, x.local_account_name, x.activity, "Local account not in mapping", {"6455": "6110", "62100": "6500", "466": "6100"}.get(la, ""), 0.86, "Open")
        gold.append((ps, code, "9999", x.activity, "Trial balance", "Summary only", "UNMAPPED", True))
        continue
    for m in cand:
        v = x.activity * float(m.allocation_share)
        if m.account in REV_ACCTS: v = -v
        if m.account in COMP_PAYROLL:
            tb_comp[(ps, code)] = tb_comp.get((ps, code), 0) + v
            if code in central: continue  # payroll register is the system of record for compensation
        gold.append((ps, code, m.account, v, "Trial balance", "Summary only", m.rule_id, False))
# late trial balances -> estimate from prior month, flagged
for code in late:
    prev = [gg for gg in gold if gg[1] == code and gg[0] == str(AS_OF - 1) and gg[4] == "Trial balance"]
    tot = sum(gg[3] for gg in prev if gg[2] not in REV_ACCTS)
    for gg in prev:
        gold.append((str(AS_OF), code, gg[2], gg[3], "Estimate (TB not received)", "Summary only", "EST-PRIOR-MONTH", True))
    add_exc(str(AS_OF), code, "Trial balance", "", "", tot, "Trial balance not received", "Accrue from prior month", None, "Open")

# reconciliation: compensation per GL/TB vs payroll register
recon = []
for (ps, code), regv in reg_comp.items():
    if code == "HQ": continue
    glv = erp_comp.get((ps, code), tb_comp.get((ps, code)))
    if glv is None: continue
    var = glv - regv; pct = var / regv if regv else 0
    status = "Break" if abs(pct) > .03 else "OK"
    recon.append((ps, code, round(glv, 2), round(regv, 2), round(var, 2), round(pct, 4), status))
    if status == "Break":
        add_exc(ps, code, "Reconciliation", "", "Compensation per ledger vs payroll register", var, "Reconciliation break >3%", "Investigate accrual / timing", None,
                "Resolved" if ps < "2026-09" else "Open")
recon = pd.DataFrame(recon, columns=["period", "branch_code", "ledger_compensation", "payroll_register_compensation", "variance", "variance_pct", "status"])

gold = pd.DataFrame(gold, columns=["period", "branch_code", "account", "amount", "source", "detail_level", "mapping_rule_id", "review_required"])
gold = gold.groupby(["period", "branch_code", "account", "source", "detail_level", "mapping_rule_id", "review_required"], as_index=False).amount.sum()
gold["amount"] = gold.amount.round(2)
exc = pd.DataFrame(exc, columns=["exception_id", "period", "branch_code", "source", "local_account", "local_account_name", "amount", "issue", "suggested_account", "confidence", "status"])

# driver table (payroll register, all central-payroll branches)
drv = PR.groupby(["period", "branch_code", "role"]).agg(headcount=("employee_id", "nunique"), base_pay=("base_pay", "sum"), commission_pay=("commission_pay", "sum"),
      bonus_pay=("bonus_pay", "sum"), employer_taxes=("employer_taxes", "sum"), health_benefits=("health_benefits", "sum"), retirement_match=("retirement_match", "sum"),
      benefits_enrolled=("health_benefits", lambda s: int((s > 0).sum()))).reset_index().round(2)
apd = E[E.source == "AP"].groupby(["fiscal_period", "branch_code", "account", "vendor_category", "vendor"]).nat.sum().reset_index().rename(columns={"fiscal_period": "period", "nat": "amount"})
apd["amount"] = apd.amount.round(2)

dim_branch = bm.copy()
dim_date = pd.DataFrame({"period": [str(p) for p in PER], "year": [p.year for p in PER], "quarter": [f"Q{p.quarter}" for p in PER], "month_start": [str(p.to_timestamp().date()) for p in PER]})
G = f"{OUT}/gold"
gold.to_csv(f"{G}/fact_pnl_mapped_monthly.csv", index=False)
exc.to_csv(f"{G}/fact_mapping_exceptions.csv", index=False)
recon.to_csv(f"{G}/fact_reconciliation_monthly.csv", index=False)
drv.to_csv(f"{G}/fact_payroll_drivers_monthly.csv", index=False)
apd.to_csv(f"{G}/fact_ap_spend_by_vendor_monthly.csv", index=False)
dim_branch.to_csv(f"{G}/dim_branch.csv", index=False)
dim_account.to_csv(f"{G}/dim_account.csv", index=False)
dim_date.to_csv(f"{G}/dim_date.csv", index=False)
pd.DataFrame([
    ("ERP", "Conversion summary months", int((erpdf.source == "CONVERSION_SUMMARY").sum()), "Branches that cut over during 2024-26 have only one summary line per account for months before cutover: no vendor or transaction detail"),
    ("ERP", "Miscoded software invoices", int(((erpdf.vendor_category == "Software") & (erpdf.account == "6900")).sum()), "Software vendor invoices coded to 6900 Other G&A; rule VR-001 reclassifies"),
    ("ERP", "Sign convention", 0, "Revenue lines are credits (negative); gold reports revenue and expense as positive amounts"),
    ("ERP", "Historic payroll mapping", 0, "2024 producer bonuses were posted to 5150; current mapping (PR rules) restates them to 5000"),
    ("Trial balance", "Year-to-date balances", len(tb), "TBs are cumulative YTD; monthly activity = this month's balance minus last month's within the same year"),
    ("Trial balance", "Coarse local accounts", int(lmap.rule_type.eq("Allocation").sum()), "Several local accounts combine multiple consolidated accounts; FP&A allocation shares split them"),
    ("Trial balance", "New unmapped local accounts", int((exc.issue == "Local account not in mapping").sum()), "From Sep 2025 eight branches use accounts that are not in the mapping (6455, 62100, 466) -> suspense"),
    ("Trial balance", "Late submissions", len(late), "Three branches have not sent the Nov 2026 trial balance -> estimated from Oct and flagged"),
    ("Trial balance", "Branch overrides", len(ovr), "Five QuickBooks branches use 'Computer & IT' for software licences; branch-specific mapping rows"),
    ("Payroll", "Job title variants", len(title_map), "Job titles differ by branch; job_title_mapping assigns a role"),
    ("Payroll vs ledger", "Reconciliation breaks", int((recon.status == "Break").sum()), "Branch-months where ledger compensation differs from the payroll register by more than 3%"),
], columns=["source", "issue", "rows_or_count", "description"]).to_csv(f"{OUT}/raw/known_data_issues.csv", index=False)
print("gold rows", len(gold), "exceptions", len(exc))
