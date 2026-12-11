"""Synthetic dataset for a Highstreet-style insurance brokerage roll-up demo.
All agencies, carriers, people and figures are fictional."""
import numpy as np, pandas as pd, json, os, string
from datetime import date
from pathlib import Path

rng = np.random.default_rng(42)
OUT = Path(__file__).resolve().parent
for d in ["raw/ams_applied_epic", "raw/ams_ams360", "raw/ams_hawksoft", "raw/ams_ezlynx", "raw/gl", "mapping", "gold"]:
    os.makedirs(f"{OUT}/{d}", exist_ok=True)

MONTHS = pd.period_range("2021-01", "2026-11", freq="M")
AS_OF = pd.Period("2026-11", "M")

# ---------------------------------------------------------------- regions / geography
REGIONS = {
    "Great Lakes": [("MI", ["Traverse City", "Grand Rapids", "Troy", "Lansing", "Kalamazoo", "Petoskey"]), ("OH", ["Columbus", "Dayton", "Toledo"]), ("IN", ["Fort Wayne", "Carmel"]), ("WI", ["Green Bay", "Madison"]), ("IL", ["Naperville", "Peoria"])],
    "Northeast": [("NY", ["Albany", "Rochester", "Saratoga Springs", "Buffalo"]), ("CT", ["Hartford", "Stamford"]), ("NJ", ["Morristown", "Toms River"]), ("PA", ["Lancaster", "Harrisburg", "Erie"])],
    "Mid-Atlantic & Carolinas": [("MD", ["Frederick", "Annapolis"]), ("VA", ["Richmond", "Roanoke"]), ("NC", ["Charlotte", "Raleigh", "Asheville", "Wilmington"]), ("SC", ["Greenville", "Charleston", "Columbia"])],
    "Southeast": [("FL", ["Tampa", "Orlando", "Sarasota", "Jacksonville", "Naples"]), ("GA", ["Savannah", "Athens", "Winder"]), ("TN", ["Knoxville", "Nashville", "Chattanooga"])],
    "Central": [("MO", ["Fenton", "Springfield", "Kansas City"]), ("IA", ["Des Moines", "Cedar Rapids"]), ("TX", ["Austin", "Fort Worth", "San Antonio"]), ("CO", ["Denver", "Colorado Springs"])],
    "West": [("OR", ["Oregon City", "Bend", "Eugene"]), ("WA", ["Spokane", "Tacoma"]), ("AZ", ["Scottsdale", "Tucson"])],
}

# ---------------------------------------------------------------- lines of business
SUBLINES = [  # (lob, sub_line, comm_rate_new, comm_rate_ren, nb_share_base)
    ("Personal Lines", "Personal Auto", 0.13, 0.12, 0.13),
    ("Personal Lines", "Homeowners", 0.15, 0.14, 0.13),
    ("Personal Lines", "Personal Umbrella", 0.15, 0.15, 0.12),
    ("Commercial P&C", "Commercial Package", 0.16, 0.15, 0.12),
    ("Commercial P&C", "Workers Compensation", 0.10, 0.09, 0.11),
    ("Commercial P&C", "Commercial Auto", 0.13, 0.12, 0.12),
    ("Commercial P&C", "General Liability", 0.15, 0.15, 0.13),
    ("Employee Benefits", "Group Medical", 0.045, 0.04, 0.09),
    ("Employee Benefits", "Group Ancillary", 0.10, 0.10, 0.10),
    ("Life & Financial Services", "Individual Life", 0.65, 0.04, 0.30),
    ("Specialty", "Specialty Programs", 0.17, 0.16, 0.14),
]
SL = pd.DataFrame(SUBLINES, columns=["lob", "sub_line", "rate_new", "rate_ren", "nb_share"])
LOB_CODE = {"Personal Auto": "PL-AUTO", "Homeowners": "PL-HOME", "Personal Umbrella": "PL-UMB", "Commercial Package": "CL-PKG",
            "Workers Compensation": "CL-WC", "Commercial Auto": "CL-AUTO", "General Liability": "CL-GL", "Group Medical": "EB-MED",
            "Group Ancillary": "EB-ANC", "Individual Life": "LF-LIFE", "Specialty Programs": "SP-PROG"}

# market rate change by LOB-family and year (illustrative)
RATE = {
    "Personal Lines": {2021: .03, 2022: .06, 2023: .12, 2024: .14, 2025: .08, 2026: .03},
    "Commercial P&C": {2021: .07, 2022: .06, 2023: .06, 2024: .05, 2025: .03, 2026: .01},
    "WC": {y: -.02 for y in range(2021, 2027)},
    "Employee Benefits": {2021: .04, 2022: .05, 2023: .06, 2024: .07, 2025: .08, 2026: .09},
    "Life & Financial Services": {y: 0.0 for y in range(2021, 2027)},
    "Specialty": {2021: .05, 2022: .05, 2023: .06, 2024: .05, 2025: .03, 2026: .02},
}
BASE_RET = {"Personal Lines": .885, "Commercial P&C": .905, "Employee Benefits": .925, "Life & Financial Services": .95, "Specialty": .89}
SEASON = {  # monthly revenue seasonality multipliers
    "Personal Lines": [1.0] * 12,
    "Commercial P&C": [1.25, 0.9, 0.95, 1.05, 0.95, 0.95, 1.2, 0.9, 0.9, 1.0, 0.95, 1.0],
    "Employee Benefits": [1.9, 0.85, 0.8, 0.85, 0.8, 0.85, 1.0, 0.8, 0.8, 0.85, 0.8, 0.8],
    "Life & Financial Services": [0.9, 0.9, 1.0, 1.0, 1.0, 0.95, 0.9, 0.9, 1.0, 1.05, 1.1, 1.3],
    "Specialty": [1.1, 0.95, 1.0, 1.05, 1.0, 0.95, 1.0, 0.95, 0.95, 1.0, 1.0, 1.05],
}
for k, v in SEASON.items():
    s = sum(v); SEASON[k] = [x * 12 / s for x in v]

PROFILES = {  # share of revenue by sub-line
    "Personal Lines focus": [.30, .32, .05, .12, .04, .05, .04, .02, .01, .04, .01],
    "Commercial focus": [.06, .07, .01, .30, .14, .12, .12, .06, .03, .02, .07],
    "Employee Benefits focus": [.04, .04, .01, .10, .05, .03, .03, .48, .18, .03, .01],
    "Full-service": [.14, .15, .03, .20, .08, .07, .07, .12, .05, .06, .03],
    "Captive conversion": [.38, .36, .07, .07, .02, .03, .02, .00, .00, .05, .00],
}

# ---------------------------------------------------------------- carriers (fictional)
CARRIERS = [
    ("C001", "Summit National Insurance Co", "Standard", ["Personal Lines", "Commercial P&C"]),
    ("C002", "Great Lakes Mutual", "Regional mutual", ["Personal Lines", "Commercial P&C"]),
    ("C003", "Harborview Casualty", "Standard", ["Commercial P&C"]),
    ("C004", "Pinecrest Indemnity", "Regional mutual", ["Personal Lines", "Commercial P&C"]),
    ("C005", "Keystone General", "Standard", ["Personal Lines", "Commercial P&C"]),
    ("C006", "Bluewater Specialty", "E&S", ["Specialty", "Commercial P&C"]),
    ("C007", "Ironbridge Workers Comp Fund", "Monoline WC", ["WC"]),
    ("C008", "Meridian Health Plans", "Health", ["Employee Benefits"]),
    ("C009", "Cardinal Benefit Life", "Life & Health", ["Employee Benefits", "Life & Financial Services"]),
    ("C010", "Northstar Life & Annuity", "Life", ["Life & Financial Services"]),
    ("C011", "Coastal Home & Auto", "Standard", ["Personal Lines"]),
    ("C012", "Frontier Farm Bureau Mutual", "Regional mutual", ["Personal Lines", "Commercial P&C"]),
    ("C013", "Atlas Commercial Underwriters", "MGA", ["Commercial P&C", "Specialty"]),
    ("C014", "Evergreen Health Alliance", "Health", ["Employee Benefits"]),
    ("C015", "Riverbend Insurance Exchange", "Standard", ["Personal Lines"]),
    ("C016", "Granite State Casualty", "Standard", ["Commercial P&C", "WC"]),
    ("C017", "Sunbelt Property & Casualty", "Standard", ["Personal Lines", "Commercial P&C"]),
    ("C018", "Prairie Mutual", "Regional mutual", ["Personal Lines", "Commercial P&C"]),
    ("C019", "Lighthouse Excess & Surplus", "E&S", ["Specialty", "Personal Lines"]),
    ("C020", "Unity Dental & Vision", "Ancillary", ["Employee Benefits"]),
]
dim_carrier = pd.DataFrame([(c[0], c[1], c[2]) for c in CARRIERS], columns=["carrier_id", "carrier_name", "carrier_type"])
dim_carrier["preferred_partner"] = dim_carrier.carrier_id.isin(["C001", "C002", "C005", "C008", "C009", "C016"])

def carriers_for(lob, sub_line, region):
    fam = "WC" if sub_line == "Workers Compensation" else lob
    pool = [c[0] for c in CARRIERS if fam in c[3] or (fam == "WC" and "Commercial P&C" in c[3] and c[0] in ("C001", "C005", "C016"))]
    if region == "Southeast" and lob == "Personal Lines":
        pool += ["C011", "C017", "C019", "C017"]
    if region in ("Great Lakes", "Central") and lob in ("Personal Lines", "Commercial P&C"):
        pool += ["C002", "C018", "C012"]
    return pool

# ---------------------------------------------------------------- agencies
acq_per_year = {2018: 3, 2019: 6, 2020: 12, 2021: 58, 2022: 44, 2023: 35, 2024: 40, 2025: 32, 2026: 21}
SURN = ["Anderson", "Baker", "Siebold", "Carroll", "Dalton", "Ellison", "Fairbanks", "Garrison", "Hartwell", "Ingram", "Jansen", "Kessler", "Lindgren", "Mercer",
        "Nolan", "Olsen", "Prescott", "Quinlan", "Ramsey", "Sutton", "Thorne", "Underwood", "Vance", "Whitaker", "Yardley", "Zeller", "Abbott", "Brennan", "Calloway",
        "Delaney", "Eastman", "Fletcher", "Gallagher", "Holloway", "Irwin", "Kendrick", "Langley", "McAllister", "Newcomb", "Osborne", "Pruitt", "Radcliffe",
        "Sheffield", "Tolliver", "Vaughn", "Winslow", "Ashford", "Blackwood", "Crandall", "Driscoll", "Emerson", "Fenwick", "Hadley", "Kimball", "Lockhart",
        "Marchetti", "Norcross", "Pemberton", "Rutledge", "Stanton", "Truitt", "Wakefield", "Ainsworth", "Bellamy", "Cortland", "Dunmore", "Everly", "Galloway"]
NAME_FMT = ["{a} Insurance Agency", "{a} & {b} Insurance", "{a} Insurance Group", "{a} Agency", "{city} Insurance Associates", "{a} Risk Advisors",
            "{a}-{b} Insurance Services", "{a} Benefits Group", "{city} Insurance Center", "{a} Family Insurance"]
region_w = {"Great Lakes": .24, "Northeast": .17, "Mid-Atlantic & Carolinas": .22, "Southeast": .15, "Central": .14, "West": .08}

agencies = []; used = set(); aid = 0
for yr, n in acq_per_year.items():
    for i in range(n):
        aid += 1
        if yr == 2021 and 10 <= i < 37:  # captive conversion cohort, all closed Dec 2021
            region = rng.choice(["Mid-Atlantic & Carolinas", "Southeast", "Northeast"], p=[.6, .25, .15]); profile = "Captive conversion"
            adate = date(2021, 12, 1)
        else:
            region = rng.choice(list(region_w), p=list(region_w.values()))
            profile = rng.choice(list(PROFILES)[:4], p=[.30, .30, .12, .28])
            m = int(rng.integers(1, 12 if yr == 2026 else 13)) if yr != 2018 else int(rng.integers(8, 13))
            adate = date(yr, m, 1)
        st, cities = REGIONS[region][rng.integers(len(REGIONS[region]))]
        city = rng.choice(cities)
        while True:
            a, b = rng.choice(SURN, 2, replace=False)
            nm = rng.choice(NAME_FMT).format(a=a, b=b, city=city)
            if profile == "Employee Benefits focus" and "Benefits" not in nm and rng.random() < .5: nm = f"{a} Benefits Group"
            if nm not in used: used.add(nm); break
        if profile == "Captive conversion":
            ttm = float(np.clip(rng.lognormal(np.log(0.9e6), 0.35), 4e5, 2.5e6))
        else:
            ttm = float(np.clip(rng.lognormal(np.log(1.66e6), 0.75), 3.0e5, 2.2e7))
        agencies.append(dict(agency_id=f"A{aid:03d}", agency_name=nm, region=region, state=st, city=city, profile=profile, acquisition_date=adate, acquired_ttm_revenue=round(ttm, -3)))
# a handful of larger platform deals
for k in rng.choice(range(len(agencies)), 6, replace=False):
    if agencies[k]["profile"] != "Captive conversion":
        agencies[k]["acquired_ttm_revenue"] = round(float(rng.uniform(8e6, 19e6)), -3)
ag = pd.DataFrame(agencies)
ag["acquisition_cohort"] = pd.to_datetime(ag.acquisition_date).dt.year
mult = np.where(ag.acquired_ttm_revenue > 8e6, rng.uniform(11, 14, len(ag)), rng.uniform(7.5, 11, len(ag)))
mult = np.where(ag.profile == "Captive conversion", rng.uniform(4.5, 6.5, len(ag)), mult)
ag["acquired_ttm_ebitda"] = (ag.acquired_ttm_revenue * np.where(ag.profile == "Captive conversion", rng.uniform(.10, .16, len(ag)), rng.uniform(.22, .34, len(ag)))).round(-3)
# valuation multiples drift up in 2021-22 peak
yrmult = ag.acquisition_cohort.map({2018: .85, 2019: .9, 2020: .95, 2021: 1.08, 2022: 1.1, 2023: 1.0, 2024: 1.0, 2025: 1.02, 2026: 1.03})
ag["ebitda_multiple"] = (mult * yrmult).round(2)
ag["upfront_consideration"] = (ag.acquired_ttm_ebitda * ag.ebitda_multiple * rng.uniform(.70, .85, len(ag))).round(-3)
ag["earnout_max"] = (ag.acquired_ttm_ebitda * ag.ebitda_multiple - ag.upfront_consideration).round(-3)
ag["earnout_revenue_target_cagr"] = np.where(ag.profile == "Captive conversion", .05, rng.choice([.06, .07, .08], len(ag)))
ag["deal_model_y1_revenue"] = (ag.acquired_ttm_revenue * (1 + ag.earnout_revenue_target_cagr)).round(-3)
ag["deal_model_y2_revenue"] = (ag.acquired_ttm_revenue * (1 + ag.earnout_revenue_target_cagr) ** 2).round(-3)
ag["deal_model_y3_revenue"] = (ag.acquired_ttm_revenue * (1 + ag.earnout_revenue_target_cagr) ** 3).round(-3)

# source AMS & migration to the standard platform (Applied Epic)
src = rng.choice(["Applied Epic", "AMS360", "HawkSoft", "EZLynx"], len(ag), p=[.38, .30, .18, .14])
src = np.where(ag.profile == "Captive conversion", "EZLynx", src)
ag["original_ams"] = src
mig = []
for _, r in ag.iterrows():
    if r.original_ams != "Applied Epic" and rng.random() < .45 and r.acquisition_date < date(2025, 6, 1):
        p = pd.Period(r.acquisition_date, "M") + int(rng.integers(12, 30))
        mig.append(p.to_timestamp().date() if p <= AS_OF else None)
    else:
        mig.append(None)
ag["ams_migration_date"] = mig
ag["current_ams"] = np.where(ag.ams_migration_date.notna(), "Applied Epic", ag.original_ams)

# storyline: underperformers (key producer departures)
cand = ag[(ag.profile != "Captive conversion") & (ag.acquisition_cohort.between(2022, 2024))].index
under = rng.choice(cand, 14, replace=False)
ag["_under_from"] = None
for k in under:
    p = pd.Period(ag.at[k, "acquisition_date"], "M") + int(rng.integers(5, 13))
    ag.at[k, "_under_from"] = p
# storyline: star performers
star = rng.choice(ag[(ag.profile.isin(["Commercial focus", "Full-service"])) & (~ag.index.isin(under))].index, 18, replace=False)
ag["_star"] = ag.index.isin(star)
ag["agency_president"] = [f"{rng.choice(['J.', 'M.', 'K.', 'S.', 'R.', 'D.', 'L.', 'T.', 'A.', 'C.'])} {rng.choice(SURN)}" for _ in range(len(ag))]
ag["integration_status"] = ""

# ---------------------------------------------------------------- simulate revenue
rows_rev = []; rows_cli = []; ag_month_rev = {}
book_mix = {}
for _, a in ag.iterrows():
    shares = np.array(PROFILES[a.profile]) * rng.uniform(.6, 1.4, len(SL)); shares[np.array(PROFILES[a.profile]) == 0] = 0
    shares = np.where(shares < .015, 0, shares); shares /= shares.sum()
    acq_p = pd.Period(a.acquisition_date, "M")
    agency_nb_boost = rng.normal(0, .025) + (.05 if a._star else 0)
    agency_ret_adj = rng.normal(0, .012)
    # carrier allocation per sub-line
    alloc = {}
    for j, s in SL.iterrows():
        if shares[j] == 0: continue
        pool = carriers_for(s.lob, s.sub_line, a.region)
        k = int(min(len(set(pool)), rng.integers(1, 4)))
        cs = list(rng.choice(pool, k, replace=False)) if len(set(pool)) >= k else list(set(pool))
        cs = list(dict.fromkeys(cs))
        w = rng.dirichlet(np.ones(len(cs)) * 1.5)
        alloc[j] = list(zip(cs, w))
    book_mix[a.agency_id] = (shares, alloc)
    # walk back: revenue level at acquisition = ttm; level in month m = ttm * prod growth
    level = {}  # annual revenue level per sub-line, evolving monthly
    lvl = a.acquired_ttm_revenue * shares
    start = max(acq_p, MONTHS[0])
    # if acquired before 2021, grow forward to 2021 using ~6%
    if acq_p < MONTHS[0]:
        lvl = lvl * (1.06 ** ((MONTHS[0] - acq_p).n / 12))
    clients = None
    for p in pd.period_range(start, AS_OF, freq="M"):
        y = p.year; months_since = (p - acq_p).n
        tot_m = 0
        for j, s in SL.iterrows():
            if shares[j] == 0: continue
            fam = "WC" if s.sub_line == "Workers Compensation" else s.lob
            rate = RATE[fam][y]
            ret = BASE_RET[s.lob] + agency_ret_adj
            nbs = s.nb_share - 0.03 + agency_nb_boost
            if a.profile == "Captive conversion":
                if months_since < 12: ret -= .035; nbs -= .03
                else: nbs += .02
            if a.region == "Southeast" and s.lob == "Personal Lines" and (y == 2024 or (y == 2025 and p.month <= 6)):
                ret -= .07  # carrier non-renewals / market withdrawals
            if a._under_from is not None and p >= a._under_from:
                ret -= .13; nbs -= .08
            if s.lob == "Employee Benefits" and a.profile in ("Commercial focus", "Full-service") and months_since > 18:
                nbs += .03  # cross-sell of benefits into commercial book post integration
            nbs = max(nbs, .01)
            g = ret + nbs + rate - 1
            lvl[j] *= (1 + g) ** (1 / 12)
            mrev = lvl[j] / 12 * SEASON[s.lob][p.month - 1] * rng.normal(1, .06)
            nb_frac = nbs / (ret + nbs)
            if s.sub_line == "Individual Life": nb_frac = min(.85, nb_frac * 2.2)
            for c, w in alloc[j]:
                for rt, frac, cr in (("New Business", nb_frac, s.rate_new), ("Renewal", 1 - nb_frac, s.rate_ren)):
                    comm = mrev * w * frac * rng.normal(1, .04)
                    if comm <= 0: continue
                    prem = comm / (cr * rng.normal(1, .03))
                    avg_prem = {"Personal Lines": 1900, "Commercial P&C": 7500, "Employee Benefits": 42000, "Life & Financial Services": 3200, "Specialty": 9500}[s.lob]
                    pol = max(1, int(round(prem / avg_prem * rng.normal(1, .05))))
                    rows_rev.append((str(p), a.agency_id, s.lob, s.sub_line, c, rt, round(prem, 2), round(comm, 2), pol, round(ret, 4), round(nbs, 4)))
                    tot_m += comm
        ag_month_rev[(a.agency_id, str(p))] = tot_m

rev = pd.DataFrame(rows_rev, columns=["period", "agency_id", "line_of_business", "sub_line", "carrier_id", "revenue_type", "written_premium", "commission_revenue", "policy_count", "_ret", "_nbs"])
print("rev rows", len(rev))

# fees (broker / service fees) - mostly commercial & benefits consulting
fee_rows = []
for (aid_, per), tot in ag_month_rev.items():
    prof = ag.loc[ag.agency_id == aid_, "profile"].iat[0]
    pct = {"Commercial focus": .05, "Employee Benefits focus": .09, "Full-service": .04, "Personal Lines focus": .01, "Captive conversion": .005}[prof]
    f = tot * pct * rng.normal(1, .15)
    lob = "Employee Benefits" if prof == "Employee Benefits focus" else ("Commercial P&C" if prof != "Personal Lines focus" else "Personal Lines")
    sub = {"Employee Benefits": "Benefits Consulting Fees", "Commercial P&C": "Broker Service Fees", "Personal Lines": "Policy Fees"}[lob]
    if f > 0: fee_rows.append((per, aid_, lob, sub, None, "Fee Income", 0.0, round(f, 2), 0))

# contingent / profit-sharing commission: paid Mar-Apr on prior-year P&C commission, driven by carrier loss ratio
lr_base = {c[0]: rng.uniform(.48, .62) for c in CARRIERS}
cont_rows = []; lr_rows = []
pc = rev[rev.line_of_business.isin(["Personal Lines", "Commercial P&C", "Specialty"])].copy()
pc["year"] = pc.period.str[:4].astype(int)
py = pc.groupby(["agency_id", "carrier_id", "year"], as_index=False).agg(comm=("commission_revenue", "sum"), prem=("written_premium", "sum"))
reg = ag.set_index("agency_id").region
for _, r in py.iterrows():
    if r.year >= 2026: continue
    lr = lr_base[r.carrier_id] + rng.normal(0, .08)
    if reg[r.agency_id] == "Southeast" and r.year == 2024: lr += .22  # hurricane season losses
    if reg[r.agency_id] in ("Central",) and r.year == 2023: lr += .12  # severe convective storms
    lr = float(np.clip(lr, .2, 1.3))
    lr_rows.append((r.year, r.agency_id, r.carrier_id, round(r.prem, 2), round(lr, 4)))
    if lr < .60:
        cont = r.prem * (0.60 - lr) * 0.12 * rng.normal(1, .1)
        paid = pd.Period(f"{r.year + 1}-{int(rng.choice([3, 4]))}", "M")
        if paid <= AS_OF and cont > 50:
            cont_rows.append((str(paid), r.agency_id, "Contingent", "Contingent / Profit Sharing", r.carrier_id, "Contingent Commission", 0.0, round(cont, 2), 0))
other = pd.DataFrame(fee_rows + cont_rows, columns=["period", "agency_id", "line_of_business", "sub_line", "carrier_id", "revenue_type", "written_premium", "commission_revenue", "policy_count"])
fact_rev = pd.concat([rev.drop(columns=["_ret", "_nbs"]), other], ignore_index=True)
fact_rev = fact_rev.rename(columns={"commission_revenue": "revenue"})
fact_rev["policy_count"] = fact_rev.policy_count.astype(int)
fact_carrier_lr = pd.DataFrame(lr_rows, columns=["year", "agency_id", "carrier_id", "written_premium", "loss_ratio"])

# ---------------------------------------------------------------- clients & retention (agency x LOB x month)
avg_rev_client = {"Personal Lines": 420, "Commercial P&C": 2600, "Employee Benefits": 9500, "Life & Financial Services": 900, "Specialty": 3100}
g = rev.groupby(["period", "agency_id", "line_of_business"]).agg(rev=("commission_revenue", "sum"), ret=("_ret", "mean"), nbs=("_nbs", "mean"), pol=("policy_count", "sum")).reset_index()
g["active_clients"] = (g.rev * 12 / g.line_of_business.map(avg_rev_client) * rng.normal(1, .02, len(g))).round().astype(int)
g["renewal_eligible_policies"] = (g.pol * rng.uniform(.95, 1.05, len(g))).round().astype(int)
g["renewed_policies"] = (g.renewal_eligible_policies * np.clip(g.ret + rng.normal(0, .01, len(g)), .5, .99)).round().astype(int)
g["lost_clients"] = (g.active_clients * (1 - g.ret) / 12 * rng.normal(1, .1, len(g))).clip(0).round().astype(int)
g["new_clients"] = (g.active_clients * g.nbs / 12 * rng.normal(1, .1, len(g))).clip(0).round().astype(int)
fact_clients = g[["period", "agency_id", "line_of_business", "active_clients", "new_clients", "lost_clients", "renewal_eligible_policies", "renewed_policies"]]

# multi-line (cross-sell) clients
mono = fact_clients.groupby(["period", "agency_id"]).active_clients.sum().reset_index()

# ---------------------------------------------------------------- headcount & producers
agrev = fact_rev.groupby(["agency_id", "period"]).revenue.sum().reset_index()
agrev["annual_run"] = agrev.revenue * 12
prod_rows = []; dim_prod = []; hc_rows = []
pid = 0
for a_id, grp in agrev.groupby("agency_id"):
    a = ag.set_index("agency_id").loc[a_id]
    run0 = grp.annual_run.head(6).mean()
    n_prod = max(1, int(round(run0 / rng.uniform(750e3, 1000e3))))
    prods = []
    for i in range(n_prod):
        pid += 1
        hire = date(int(rng.integers(1992, 2021)), int(rng.integers(1, 13)), 1)
        w = rng.pareto(1.6) + .4
        prods.append([f"P{pid:04d}", w, hire, None])
    # departures for underperformers: top producer leaves
    if a._under_from is not None and len(prods) > 0:
        top = max(prods, key=lambda x: x[1]); top[3] = a._under_from
    # new hires over time (producer development program)
    extra = int(rng.poisson(len(prods) * .2))
    for i in range(extra):
        pid += 1
        hp = grp.period.iloc[int(rng.integers(0, len(grp)))]
        prods.append([f"P{pid:04d}", rng.uniform(.15, .5), pd.Period(hp, "M").to_timestamp().date(), None])
    for p_ in prods:
        dim_prod.append((p_[0], a_id, p_[2], p_[3].to_timestamp().date() if p_[3] is not None else None, rng.choice(["Personal Lines", "Commercial P&C", "Employee Benefits", "Life & Financial Services"], p=[.3, .45, .15, .1]) if a.profile != "Captive conversion" else "Personal Lines"))
    nb = fact_rev[(fact_rev.agency_id == a_id) & (fact_rev.revenue_type == "New Business")].groupby("period").agg(nbrev=("revenue", "sum"), nbpol=("policy_count", "sum"))
    for _, r in grp.iterrows():
        per = pd.Period(r.period, "M")
        act = [p_ for p_ in prods if pd.Period(p_[2], "M") <= per and (p_[3] is None or per < p_[3])]
        if not act: act = prods[:1]
        # ramp: new hires grow into book
        ws = np.array([p_[1] * min(1, max(.15, (per - pd.Period(p_[2], "M")).n / 36)) for p_ in act]); ws /= ws.sum()
        nbr = nb.nbrev.get(r.period, 0); nbp = nb.nbpol.get(r.period, 0)
        for p_, wi in zip(act, ws):
            prod_rows.append((r.period, p_[0], a_id, round(r.revenue * wi * .85, 2), round(nbr * wi * rng.normal(1, .1), 2), int(round(nbp * wi))))
        staff = max(2, int(round(r.annual_run / rng.normal(240e3, 8e3) - len(act))))
        hc_rows.append((r.period, a_id, len(act), staff, len(act) + staff))
dim_producer = pd.DataFrame(dim_prod, columns=["producer_id", "agency_id", "hire_date", "termination_date", "primary_line_of_business"])
fact_producer = pd.DataFrame(prod_rows, columns=["period", "producer_id", "agency_id", "book_revenue", "new_business_revenue", "new_policies"])
fact_headcount = pd.DataFrame(hc_rows, columns=["period", "agency_id", "producers", "service_and_admin_staff", "total_fte"])

# ---------------------------------------------------------------- operating expenses (agency P&L)
OPEX = [  # (pl_line, gl_account, base % of revenue)
    ("Producer Compensation", "6100", .195), ("Staff Compensation", "6200", .300), ("Payroll Taxes & Benefits", "6250", .062),
    ("Occupancy", "6400", .042), ("Technology & Software", "6500", .036), ("Marketing & Advertising", "6600", .014),
    ("Travel & Entertainment", "6700", .009), ("Professional Fees", "6800", .010), ("Insurance & E&O", "6850", .008), ("Other Operating", "6900", .018),
]
opex_rows = []
for _, r in agrev.iterrows():
    a = ag.set_index("agency_id").loc[r.agency_id]
    per = pd.Period(r.period, "M"); ms = (per - pd.Period(a.acquisition_date, "M")).n
    run = agrev[(agrev.agency_id == r.agency_id)].annual_run.iloc[:3].mean() / 12  # fixed-ish costs scale on base
    synergy = max(0, .07 * (1 - min(ms, 24) / 24))  # cost synergies realised over 24 months
    if a.profile == "Captive conversion": synergy += max(0, .10 * (1 - min(ms, 36) / 36)) + .07
    if a._under_from is not None and per >= a._under_from: synergy += .03
    for pl, acct, pctg in OPEX:
        base = r.revenue * pctg if pl in ("Producer Compensation",) else (r.revenue * .6 + run * .4) * pctg
        adj = 1 + synergy * (1.4 if pl in ("Staff Compensation", "Technology & Software", "Occupancy", "Professional Fees") else .3)
        if pl == "Technology & Software" and a.ams_migration_date is not None and pd.Period(a.ams_migration_date, "M") <= per: adj *= .85
        amt = base * adj * rng.normal(1, .05)
        opex_rows.append((r.period, r.agency_id, pl, acct, round(amt, 2), "Operating"))
    # one-off integration costs in first 6 months (excluded from adjusted EBITDA)
    if 0 <= ms < 6:
        opex_rows.append((r.period, r.agency_id, "Integration & Deal Costs", "7900", round(r.revenue * rng.uniform(.10, .18), 2), "Non-recurring"))
# corporate HQ cost centre
tot_by_p = agrev.groupby("period").revenue.sum()
for per, tr in tot_by_p.items():
    for pl, acct, pctg in [("Corporate Shared Services", "8100", .042), ("Corporate Technology", "8200", .012), ("M&A Team & Diligence", "8300", .006)]:
        opex_rows.append((per, "HQ", pl, acct, round(tr * pctg * rng.normal(1, .05), 2), "Non-recurring" if acct == "8300" else "Operating"))
fact_opex = pd.DataFrame(opex_rows, columns=["period", "agency_id", "pl_line", "gl_account", "amount", "expense_class"])

# ---------------------------------------------------------------- budget FY2025 & FY2026
act_y = fact_rev.assign(year=fact_rev.period.str[:4].astype(int), m=fact_rev.period.str[5:].astype(int)).groupby(["agency_id", "year", "m"]).revenue.sum()
opx_y = fact_opex[fact_opex.expense_class == "Operating"].assign(year=fact_opex.period.str[:4].astype(int), m=fact_opex.period.str[5:].astype(int)).groupby(["agency_id", "year", "m"]).amount.sum()
bud = []
for _, a in ag.iterrows():
    for y in (2025, 2026):
        for m in range(1, 13):
            per = pd.Period(f"{y}-{m:02d}", "M")
            if per < pd.Period(a.acquisition_date, "M"): continue
            prior = act_y.get((a.agency_id, y - 1, m))
            if prior is None or np.isnan(prior):
                r_b = a.deal_model_y1_revenue / 12
                o_b = r_b * .72
            else:
                r_b = prior * (1.085 if y == 2025 else 1.08) * rng.normal(1, .01)
                po = opx_y.get((a.agency_id, y - 1, m), prior * .7)
                o_b = po * 1.03
            bud.append((str(per), a.agency_id, round(r_b, 2), round(o_b, 2), round(r_b - o_b, 2)))
fact_budget = pd.DataFrame(bud, columns=["period", "agency_id", "budget_revenue", "budget_operating_expense", "budget_agency_ebitda"])

# ---------------------------------------------------------------- dims
ag["integration_status"] = np.select(
    [pd.to_datetime(ag.acquisition_date) > pd.Timestamp("2026-05-31"), ag.ams_migration_date.notna() | (ag.original_ams == "Applied Epic")],
    ["Onboarding (<6 months)", "Fully integrated"], "Integrated - legacy AMS")
dim_agency = ag[["agency_id", "agency_name", "region", "state", "city", "profile", "agency_president", "acquisition_date", "acquisition_cohort", "acquired_ttm_revenue",
                 "acquired_ttm_ebitda", "ebitda_multiple", "upfront_consideration", "earnout_max", "earnout_revenue_target_cagr", "deal_model_y1_revenue",
                 "deal_model_y2_revenue", "deal_model_y3_revenue", "original_ams", "ams_migration_date", "current_ams", "integration_status"]].rename(columns={"profile": "agency_profile"})
dim_agency = pd.concat([dim_agency, pd.DataFrame([dict(agency_id="HQ", agency_name="Corporate HQ (shared services)", region="Corporate", state="MI", city="Traverse City", agency_profile="Corporate")])], ignore_index=True)
dim_lob = SL[["lob", "sub_line", "rate_new", "rate_ren"]].rename(columns={"lob": "line_of_business", "rate_new": "typical_new_commission_rate", "rate_ren": "typical_renewal_commission_rate"})
dim_lob["sub_line_code"] = dim_lob.sub_line.map(LOB_CODE)
dim_lob = pd.concat([dim_lob, pd.DataFrame([
    dict(line_of_business="Employee Benefits", sub_line="Benefits Consulting Fees", sub_line_code="EB-FEE"),
    dict(line_of_business="Commercial P&C", sub_line="Broker Service Fees", sub_line_code="CL-FEE"),
    dict(line_of_business="Personal Lines", sub_line="Policy Fees", sub_line_code="PL-FEE"),
    dict(line_of_business="Contingent", sub_line="Contingent / Profit Sharing", sub_line_code="CONT")])], ignore_index=True)
dim_lob = dim_lob[["sub_line_code", "line_of_business", "sub_line", "typical_new_commission_rate", "typical_renewal_commission_rate"]]
fact_rev["sub_line_code"] = fact_rev.sub_line.map(dict(zip(dim_lob.sub_line, dim_lob.sub_line_code)))
dim_date = pd.DataFrame({"period": [str(p) for p in MONTHS]})
dim_date["month_start"] = [p.to_timestamp().date() for p in MONTHS]
dim_date["year"] = [p.year for p in MONTHS]; dim_date["quarter"] = [f"Q{p.quarter}" for p in MONTHS]; dim_date["month_name"] = [p.strftime("%b") for p in MONTHS]
dim_date["is_closed"] = True

# ---------------------------------------------------------------- write gold
G = f"{OUT}/gold"
fact_rev = fact_rev[["period", "agency_id", "line_of_business", "sub_line_code", "sub_line", "carrier_id", "revenue_type", "written_premium", "revenue", "policy_count"]]
fact_rev.to_csv(f"{G}/fact_revenue_monthly.csv", index=False)
fact_opex.to_csv(f"{G}/fact_operating_expense_monthly.csv", index=False)
fact_clients.to_csv(f"{G}/fact_client_retention_monthly.csv", index=False)
fact_headcount.to_csv(f"{G}/fact_headcount_monthly.csv", index=False)
fact_producer.to_csv(f"{G}/fact_producer_monthly.csv", index=False)
fact_budget.to_csv(f"{G}/fact_budget_monthly.csv", index=False)
fact_carrier_lr.to_csv(f"{G}/fact_carrier_loss_ratio_annual.csv", index=False)
dim_agency.to_csv(f"{G}/dim_agency.csv", index=False)
dim_carrier.to_csv(f"{G}/dim_carrier.csv", index=False)
dim_lob.to_csv(f"{G}/dim_line_of_business.csv", index=False)
dim_producer.to_csv(f"{G}/dim_producer.csv", index=False)
dim_date.to_csv(f"{G}/dim_date.csv", index=False)

# ---------------------------------------------------------------- raw layer: per-AMS extracts in different shapes
src_code = {}  # agency code per system
def sys_for(a, per):
    if a.ams_migration_date is not None and per >= pd.Period(a.ams_migration_date, "M"): return "Applied Epic"
    return a.original_ams
agi = ag.set_index("agency_id")
for a_id, a in agi.iterrows():
    src_code[(a_id, a.original_ams)] = {"Applied Epic": f"HSI{int(a_id[1:]):04d}", "AMS360": f"{rng.integers(1000, 9999)}-{a.state}", "HawkSoft": f"{a.agency_name.split()[0][:6].upper()}{rng.integers(10, 99)}", "EZLynx": f"ezl_{rng.integers(100000, 999999)}"}[a.original_ams]
    if a.current_ams == "Applied Epic" and a.original_ams != "Applied Epic":
        src_code[(a_id, "Applied Epic")] = f"HSI{int(a_id[1:]):04d}"

r = fact_rev[fact_rev.agency_id != "HQ"].copy()
r["_per"] = r.period.apply(lambda s: pd.Period(s, "M"))
r["system"] = [sys_for(agi.loc[x], p) for x, p in zip(r.agency_id, r._per)]
cname = dim_carrier.set_index("carrier_id").carrier_name

# carrier aliases per system
def alias(name, sysname):
    if sysname == "AMS360":
        n = name.upper().replace("INSURANCE", "INS").replace("NATIONAL", "NATL").replace("COMPANY", "CO").replace("MUTUAL", "MUT")
        return n
    if sysname == "HawkSoft":
        return " ".join(name.split()[:2])
    return name
EPIC_LOB = {"PL-AUTO": "AUTOP", "PL-HOME": "HOME", "PL-UMB": "PUMBR", "CL-PKG": "CPKG", "CL-WC": "WORK", "CL-AUTO": "AUTOB", "CL-GL": "CGL", "EB-MED": "GRPMED",
            "EB-ANC": "GRPDEN", "LF-LIFE": "LIFE", "SP-PROG": "PROG", "EB-FEE": "FEECONS", "CL-FEE": "FEESVC", "PL-FEE": "FEEPOL", "CONT": "CONTING"}
AMS_LOB = {"PL-AUTO": "Private Passenger Auto", "PL-HOME": "Homeowners", "PL-UMB": "Personal Umbrella", "CL-PKG": "Commercial Package", "CL-WC": "Workers Comp",
           "CL-AUTO": "Business Auto", "CL-GL": "General Liability", "EB-MED": "Group Health", "EB-ANC": "Group Dental/Vision/Life", "LF-LIFE": "Life",
           "SP-PROG": "Program Business", "EB-FEE": "Consulting Fee", "CL-FEE": "Service Fee", "PL-FEE": "Policy Fee", "CONT": "Contingency"}
HS_LOB = {k: k for k in EPIC_LOB}; HS_LOB.update({"PL-AUTO": "PAUTO", "PL-HOME": "PHOME", "CL-PKG": "BOP/PKG", "CL-WC": "WC", "EB-MED": "MED", "EB-ANC": "ANC"})
EZ_LOB = {"PL-AUTO": "auto", "PL-HOME": "homeowners", "PL-UMB": "umbrella", "LF-LIFE": "life", "PL-FEE": "agency_fee", "CONT": "contingency",
          "CL-PKG": "commercial", "CL-AUTO": "commercial_auto", "CL-WC": "workers_comp", "CL-GL": "commercial", "SP-PROG": "other", "EB-MED": "health", "EB-ANC": "health", "EB-FEE": "agency_fee", "CL-FEE": "agency_fee"}
TT = {"Applied Epic": {"New Business": "NEW", "Renewal": "REN", "Fee Income": "FEE", "Contingent Commission": "CONT"},
      "AMS360": {"New Business": "N", "Renewal": "R", "Fee Income": "F", "Contingent Commission": "C"},
      "HawkSoft": {"New Business": "New Business", "Renewal": "Renewal", "Fee Income": "Fee", "Contingent Commission": "Contingency"},
      "EZLynx": {"New Business": "new", "Renewal": "renewal", "Fee Income": "fee", "Contingent Commission": "contingent"}}

dq_log = []
def inject(df, sysname):
    df = df.copy()
    # duplicates
    dup = df.sample(frac=.003, random_state=1); df = pd.concat([df, dup]); dq_log.append((sysname, "duplicate_rows", len(dup), "Exact duplicate lines re-sent in a later extract"))
    return df.sample(frac=1, random_state=2).reset_index(drop=True)

# Applied Epic: YYYYMM period, codes
e = r[r.system == "Applied Epic"].copy()
epic = pd.DataFrame({"AgencyCode": [src_code[(x, "Applied Epic")] for x in e.agency_id], "PostingPeriod": e.period.str.replace("-", ""),
                     "LineOfBusinessCode": e.sub_line_code.map(EPIC_LOB), "CompanyCode": e.carrier_id.fillna("").str.replace("C0", "CO-"),
                     "TransType": e.revenue_type.map(TT["Applied Epic"]), "WrittenPremium": e.written_premium.round(2), "AgencyCommission": e.revenue.round(2), "PolicyCount": e.policy_count})
# chargebacks: split some commission into positive + negative cancellation lines (net unchanged)
cb = epic[epic.TransType == "NEW"].sample(frac=.02, random_state=3).copy()
cb["TransType"] = "CXL"; cb["AgencyCommission"] = -(cb.AgencyCommission * .15).round(2); cb["WrittenPremium"] = -(cb.WrittenPremium * .15).round(2); cb["PolicyCount"] = 0
epic.loc[cb.index, "AgencyCommission"] = (epic.loc[cb.index, "AgencyCommission"] - cb.AgencyCommission).round(2)
epic.loc[cb.index, "WrittenPremium"] = (epic.loc[cb.index, "WrittenPremium"] - cb.WrittenPremium).round(2)
epic = pd.concat([epic, cb]); dq_log.append(("Applied Epic", "cancellation_chargebacks", len(cb), "TransType CXL negative lines; net to New Business (gold nets them)"))
epic = inject(epic, "Applied Epic")
epic.to_csv(f"{OUT}/raw/ams_applied_epic/epic_commission_extract.csv", index=False)

# AMS360: statement date (month end, US format), text LOB, upper-case abbreviated carrier names, $-formatted strings
a3 = r[r.system == "AMS360"].copy()
ams = pd.DataFrame({"agency_no": [src_code[(x, "AMS360")] for x in a3.agency_id], "stmt_date": a3._per.apply(lambda p: p.to_timestamp(how="end").strftime("%m/%d/%Y")),
                    "lob_desc": a3.sub_line_code.map(AMS_LOB), "writing_co_name": [alias(cname[c], "AMS360") if isinstance(c, str) else "" for c in a3.carrier_id],
                    "bus_type": a3.revenue_type.map(TT["AMS360"]), "written_prem": a3.written_premium.map(lambda v: f"${v:,.2f}"), "comm_amt": a3.revenue.map(lambda v: f"${v:,.2f}"), "items": a3.policy_count})
miss = ams.sample(frac=.004, random_state=4).index; ams.loc[miss, "written_prem"] = ""; dq_log.append(("AMS360", "missing_premium", len(miss), "written_prem blank; commission present"))
ams = inject(ams, "AMS360")
ams.to_csv(f"{OUT}/raw/ams_ams360/ams360_commission_statement.csv", index=False)

# HawkSoft: Mon-YYYY, short carrier names, a typo'd carrier alias not in the mapping
h = r[r.system == "HawkSoft"].copy()
hs = pd.DataFrame({"Office": [src_code[(x, "HawkSoft")] for x in h.agency_id], "Month": h._per.apply(lambda p: p.strftime("%b-%Y")), "Coverage": h.sub_line_code.map(HS_LOB),
                   "Carrier": [alias(cname[c], "HawkSoft") if isinstance(c, str) else "" for c in h.carrier_id], "NewRenew": h.revenue_type.map(TT["HawkSoft"]),
                   "Premium_USD": h.written_premium.round(2), "Commission_USD": h.revenue.round(2), "Count": h.policy_count})
ty = hs[hs.Carrier == "Great Lakes"].sample(frac=.05, random_state=5).index; hs.loc[ty, "Carrier"] = "Grt Lakes Mutual"
dq_log.append(("HawkSoft", "unmapped_carrier_alias", len(ty), "Carrier 'Grt Lakes Mutual' not in mapping_carrier (should map to C002)"))
hs = inject(hs, "HawkSoft")
hs.to_csv(f"{OUT}/raw/ams_hawksoft/hawksoft_commissions.csv", index=False)

# EZLynx: JSONL, ISO dates, coarse LOB (needs carrier+lob rule to split commercial), cents as integers
z = r[r.system == "EZLynx"].copy()
with open(f"{OUT}/raw/ams_ezlynx/ezlynx_commissions.jsonl", "w") as f:
    recs = []
    for _, x in z.iterrows():
        recs.append({"account_id": src_code[(x.agency_id, "EZLynx")], "statement_month": x._per.to_timestamp().strftime("%Y-%m-%d"), "line": EZ_LOB[x.sub_line_code],
                     "line_detail": x.sub_line if EZ_LOB[x.sub_line_code] in ("commercial", "health") else None,
                     "carrier": {"id": None, "name": cname[x.carrier_id] if isinstance(x.carrier_id, str) else None}, "txn": TT["EZLynx"][x.revenue_type],
                     "premium_cents": int(round(x.written_premium * 100)), "commission_cents": int(round(x.revenue * 100)), "policies": int(x.policy_count)})
    n_late = 0
    for rec in recs:
        f.write(json.dumps(rec) + "\n")
dq_log.append(("EZLynx", "coarse_line_codes", int((z.sub_line_code.map(EZ_LOB).isin(["commercial", "health"])).sum()), "line 'commercial'/'health' must be split using line_detail"))

# GL extract (opex) - one consolidated GL but entity codes differ from agency ids; debit/credit
gl = fact_opex.copy()
ent = {x: f"E{100 + i}" for i, x in enumerate(sorted(gl.agency_id.unique()))}
glx = pd.DataFrame({"entity_code": gl.agency_id.map(ent), "fiscal_period": gl.period.str[:4] + "-P" + gl.period.str[5:], "account_no": gl.gl_account + "-" + gl.agency_id.map(lambda x: "000" if x == "HQ" else "100"),
                    "account_desc": gl.pl_line.str.upper(), "debit": gl.amount.round(2), "credit": 0.0, "source": "GL"})
# a late-posted prior-period adjustment batch
late = glx.sample(frac=.002, random_state=6).copy(); late["debit"] = 0.0; late["credit"] = (glx.loc[late.index, "debit"] * .1).round(2); late["source"] = "ADJ-PRIOR-PERIOD"
glx.loc[late.index, "debit"] = (glx.loc[late.index, "debit"] * 1.1).round(2)
glx = pd.concat([glx, late]).sample(frac=1, random_state=7)
dq_log.append(("GL", "prior_period_adjustments", len(late), "Credit lines reverse 10% over-accruals; net debit-credit equals gold"))
glx.to_csv(f"{OUT}/raw/gl/gl_opex_extract.csv", index=False)

# ---------------------------------------------------------------- mapping tables (what used to live in Excel)
m_ag = [(sysn, code, aid_) for (aid_, sysn), code in src_code.items()]
pd.DataFrame(m_ag, columns=["source_system", "source_agency_code", "agency_id"]).to_csv(f"{OUT}/mapping/mapping_agency.csv", index=False)
pd.DataFrame([(e_, a_) for a_, e_ in ent.items()], columns=["gl_entity_code", "agency_id"]).to_csv(f"{OUT}/mapping/mapping_gl_entity.csv", index=False)
ml = []
for code, sl in LOB_CODE.items() if False else []: pass
for std, ep in EPIC_LOB.items(): ml.append(("Applied Epic", ep, None, std))
for std, t in AMS_LOB.items(): ml.append(("AMS360", t, None, std))
for std, t in HS_LOB.items(): ml.append(("HawkSoft", t, None, std))
for std, t in EZ_LOB.items():
    detail = dim_lob.set_index("sub_line_code").sub_line.get(std) if t in ("commercial", "health") else None
    ml.append(("EZLynx", t, detail, std))
ml = pd.DataFrame(ml, columns=["source_system", "source_line_code", "source_line_detail", "sub_line_code"]).drop_duplicates()
ml.to_csv(f"{OUT}/mapping/mapping_line_of_business.csv", index=False)
mc = []
for cid, nm in cname.items():
    mc += [("Applied Epic", cid.replace("C0", "CO-"), cid), ("AMS360", alias(nm, "AMS360"), cid), ("HawkSoft", alias(nm, "HawkSoft"), cid), ("EZLynx", nm, cid)]
pd.DataFrame(mc, columns=["source_system", "source_carrier", "carrier_id"]).drop_duplicates().to_csv(f"{OUT}/mapping/mapping_carrier.csv", index=False)
tt = [(s, v, k) for s, d in TT.items() for k, v in d.items()] + [("Applied Epic", "CXL", "New Business")]
pd.DataFrame(tt, columns=["source_system", "source_txn_type", "revenue_type"]).to_csv(f"{OUT}/mapping/mapping_transaction_type.csv", index=False)
pd.DataFrame([(a, b) for b, a, _ in OPEX] + [("7900", "Integration & Deal Costs"), ("8100", "Corporate Shared Services"), ("8200", "Corporate Technology"), ("8300", "M&A Team & Diligence")],
             columns=["gl_account_prefix", "pl_line"]).assign(expense_class=lambda d: np.where(d.gl_account_prefix.isin(["7900", "8300"]), "Non-recurring", "Operating")).to_csv(f"{OUT}/mapping/mapping_gl_account.csv", index=False)
pd.DataFrame(dq_log, columns=["source_system", "issue", "rows_affected", "description"]).to_csv(f"{OUT}/raw/known_data_quality_issues.csv", index=False)
print("done")
