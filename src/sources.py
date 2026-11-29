"""Live parsers for UK Takeoff-Tracker series that have no ONS CDID (xlsx / zip only).
Each returns a tidy DataFrame [date, value] or raises (caller falls back to curated values)."""
import csv, io, re, zipfile, openpyxl, requests, pandas as pd, numpy as np
from ons_fetch import fetch_bytes, resolve_ons_current_xlsx, HDRS

# ---- ONS Capital Stocks (net, current prices) -> asset shares of total fixed assets ----
CAPSTOCK_URL = ("https://www.ons.gov.uk/file?uri=/economy/nationalaccounts/uksectoraccounts/datasets/"
                "grossandnetcapitalstocksfortotaleconomybyindustryandassetincurrentpricesandchainedvolumemeasures/"
                "current/grossandnetcapitalstockbyassetandindustry.xlsx")

def _capstock_table():
    raw = fetch_bytes(CAPSTOCK_URL, "capital_stocks.xlsx")
    wb = openpyxl.load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
    ws = wb["Current prices"]; rows = list(ws.iter_rows(values_only=True))
    years = [c for c in rows[4][5:] if isinstance(c, (int, float))]
    out = {}  # asset_code -> {year: value}
    for r in rows[5:]:
        asset_code, measure, icode = r[3], r[1], r[4]
        if icode == "_T" and measure and "Net" in str(measure):
            vals = {}
            for yi, y in enumerate(years):
                v = r[5 + yi]
                try: vals[int(y)] = float(v)
                except (TypeError, ValueError): pass
            out[asset_code] = vals
    return out

def capital_stock_shares():
    """Net-stock asset shares mirroring Stanford's BEA capital-composition indicators:
      ip_equipment    = computer hardware / total fixed assets (IP-equipment share)
      software_share  = software / (software + R&D)                 [Stanford #9]
      intangible_share= (software + R&D) / total fixed assets       [Stanford #10]
    """
    t = _capstock_table()
    def ratio(num_codes, den_codes):
        yrs = sorted(set.intersection(*[set(t[c]) for c in (num_codes + den_codes)]))
        return pd.DataFrame({"date": pd.to_datetime([f"{y}-01-01" for y in yrs]),
                             "value": [sum(t[c][y] for c in num_codes) / sum(t[c][y] for c in den_codes) * 100 for y in yrs]})
    return {"ip_equipment":     ratio(["N11321N"], ["N11N"]),                 # computer hardware / total
            "software_share":   ratio(["N1173N"], ["N1173N", "N1171N"]),      # software / (software+R&D)
            "intangible_share": ratio(["N1173N", "N1171N"], ["N11N"])}        # (software+R&D) / total

# ---- ONS Business investment by asset (quarterly): ICT-equipment share of business investment ----
# Live quarterly twin of the annual capital-stock hardware ratio. ICT equipment ("the single capital
# good most at risk") as a share of total business investment. Chained volume measure, SA, £m.
# Releases quarterly (Business investment bulletin), so it advances ~every 3 months, unlike the
# Blue-Book-cycle capital-stock dataset which is frozen at 2024.
BIA_URL = ("https://www.ons.gov.uk/file?uri=/economy/grossdomesticproductgdp/datasets/"
           "businessinvestmentbyasset/current/businessinvestmentbyasset.xlsx")

def ict_investment_share(since_year=1997, cvm=True):
    """ICT-equipment investment as a share of total business investment, quarterly (%). Returns
    tidy [date, value]. Denominator = total business investment (NPEL/NPEK); numerator = 'ICT
    equipment and other machinery and equipment' (EDOP CVM-SA / EDWH CP-SA)."""
    raw = fetch_bytes(BIA_URL, "business_investment_by_asset.xlsx")
    wb = openpyxl.load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
    sn = "CVM_SA_(Quarterly)" if cvm else "CP_SA_(Quarterly)"
    ws = wb[sn]; rows = list(ws.iter_rows(values_only=True))
    # header rows: row idx 2 = labels, row idx 3 = series identifiers
    labels, ids = rows[2], rows[3]
    def col_for(ident):
        for j, c in enumerate(ids):
            if c is not None and str(c).strip() == ident:
                return j
        return None
    j_tot, j_ict = col_for("NPEL") if cvm else col_for("NPEK"), col_for("EDOP") if cvm else col_for("EDWH")
    if j_tot is None or j_ict is None:
        raise RuntimeError(f"ICT/total business-investment columns not found in {sn}")
    recs = []
    for r in rows[4:]:
        if not r or r[0] is None: break          # end of the first levels table
        m = re.match(r"\s*(\d{4})\s*Q([1-4])", str(r[0]))
        if not m: break                          # next table header / blank
        y, q = int(m.group(1)), int(m.group(2))
        try:
            tot, ict = float(r[j_tot]), float(r[j_ict])
        except (TypeError, ValueError, IndexError):
            continue
        if tot:
            recs.append((pd.Timestamp(f"{y}-{(q-1)*3+1:02d}-01"), ict / tot * 100))
    df = pd.DataFrame(recs, columns=["date", "value"]).sort_values("date").reset_index(drop=True)
    return df[df.date.dt.year >= since_year].reset_index(drop=True)


# ---- BoE index-linked (real) gilt yield curve: 10-year spot, quarter-end ----
BOE_REAL_ZIP = "https://www.bankofengland.co.uk/-/media/boe/files/statistics/yield-curves/glcrealddata.zip"
def boe_real_yield_10y(since_year=1985):
    raw = fetch_bytes(BOE_REAL_ZIP, "boe_real.zip", max_age=86400)
    z = zipfile.ZipFile(io.BytesIO(raw))
    frames = []
    for name in z.namelist():
        if not name.lower().endswith(".xlsx"): continue
        if "glc real daily data" not in name.lower(): continue   # read ALL period files (1985->present)
        wb = openpyxl.load_workbook(io.BytesIO(z.read(name)), read_only=True, data_only=True)
        sn = [s for s in wb.sheetnames if "spot" in s.lower() and "short" not in s.lower()][0]
        rows = list(wb[sn].iter_rows(values_only=True))
        yrs = rows[3]
        col = min((i for i, v in enumerate(yrs) if isinstance(v, (int, float))),
                  key=lambda i: abs(float(yrs[i]) - 10.0))
        for r in rows[5:]:
            if r[0] and isinstance(r[col], (int, float)):
                frames.append((pd.Timestamp(r[0]), float(r[col])))
    df = pd.DataFrame(frames, columns=["date", "value"]).sort_values("date")
    df = df[df.date.dt.year >= since_year]
    q = df.set_index("date").resample("QE").last().dropna().reset_index()  # quarter-end
    return q

# ---- ONS UK trade in services by service type: computer-services imports (BoP, CP NSA) ----
# The Pink Book CDID FJDL is the annual source of record, but it publishes ~10 months after
# year-end. This granular dataset runs a year ahead on the same NSA basis (its values match
# FJDL exactly on the overlap), so the tracker can advance to the latest calendar year without
# waiting for the next Pink Book.
SERVICETYPE_PAGE = ("https://www.ons.gov.uk/businessindustryandtrade/internationaltrade/datasets/"
                    "uktradeinservicesservicetypebypartnercountrynonseasonallyadjusted")

def computer_services_imports():
    """Annual UK computer-services imports, current prices NSA, world total. Tidy [date, value]."""
    url = resolve_ons_current_xlsx(SERVICETYPE_PAGE)
    raw = fetch_bytes(url, "service_type_by_country.xlsx")
    wb = openpyxl.load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
    ws = wb["Sheet 1. Time Series"]
    rows = list(ws.iter_rows(values_only=True))
    header = rows[2]
    year_cols = {j: int(c) for j, c in enumerate(header)
                 if isinstance(c, str) and len(c) == 4 and c.isdigit()}   # annual cols only
    for r in rows[3:]:
        if r[0] == "Imports" and str(r[2]).strip() == "Computer services" and str(r[4]).strip() == "World total":
            recs = [(pd.Timestamp(f"{y}-01-01"), float(r[j])) for j, y in year_cols.items()
                    if j < len(r) and isinstance(r[j], (int, float))]
            return pd.DataFrame(recs, columns=["date", "value"]).sort_values("date").reset_index(drop=True)
    raise RuntimeError("computer services imports row not found in service-type dataset")

# ---- ONS Growth Accounting: Multi-Factor Productivity (market sector), annual ----
MFP_PAGE = ("https://www.ons.gov.uk/economy/economicoutputandproductivity/productivitymeasures/datasets/"
            "growthaccountingannualuk")

def mfp_market_sector(since_year=1995):
    url = resolve_ons_current_xlsx(MFP_PAGE)
    raw = fetch_bytes(url, "mfp.xlsx")
    wb = openpyxl.load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
    ws = wb["Table_7"]; rows = list(ws.iter_rows(values_only=True))
    recs = []
    for r in rows:
        try:
            y = int(str(r[0]).strip()); v = float(r[1])  # col A year, col B Total (Market Sector)
            if 1900 < y < 2100: recs.append((pd.Timestamp(f"{y}-01-01"), v))
        except (TypeError, ValueError): pass
    df = pd.DataFrame(recs, columns=["date", "value"])
    return df[df.date.dt.year >= since_year].reset_index(drop=True)

# ---- DESNZ Energy Trends ET 5.1: total UK electricity generated (TWh), annual ----
ELEC_PAGE = "https://www.gov.uk/government/statistics/electricity-section-5-energy-trends"

def electricity_consumption(since_year=1998):
    """Total UK electricity SUPPLIED (incl. net interconnector imports), annual, TWh — the demand
    met, regardless of whether generated here or imported. ET 5.1 'Annual' sheet is transposed
    (years across columns, fuel rows down). The total is Table 5.1c 'electricity supplied by fuel'
    -> 'All generating companies / Total all generating companies' (already in TWh)."""
    import re
    html = __import__("requests").get(ELEC_PAGE, headers={"User-Agent": "uk-aiei/0.1"}, timeout=60).text
    links = sorted(set(re.findall(r'https://assets\.publishing\.service\.gov\.uk/media/[^"\']*?ET_5[._]1[^"\']*?\.xlsx', html)))
    if not links: raise RuntimeError("no ET 5.1 xlsx link on DESNZ page")
    raw = fetch_bytes(links[0], "energy_et51.xlsx")
    wb = openpyxl.load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
    sn = next(s for s in wb.sheetnames if s.strip().lower().startswith("annual"))
    rows = list(wb[sn].iter_rows(values_only=True))
    def yr(c):
        try: v = int(str(c).strip()); return v if 1900 < v < 2100 else None
        except (TypeError, ValueError): return None
    i5b = next(i for i, r in enumerate(rows) if isinstance(r[0], str) and "electricity supplied by fuel" in r[0].strip().lower())
    i_tot = next(i for i in range(i5b, len(rows))
                 if len(rows[i]) > 1 and isinstance(rows[i][1], str) and "total all generating companies" in rows[i][1].lower())
    i_hdr = max(i for i in range(0, i_tot) if sum(1 for c in rows[i] if yr(c)) >= 5)  # nearest year header above
    year_cols = {j: yr(c) for j, c in enumerate(rows[i_hdr]) if yr(c)}
    tot = rows[i_tot]
    recs = [(pd.Timestamp(f"{y}-01-01"), float(tot[j])) for j, y in year_cols.items()
            if j < len(tot) and isinstance(tot[j], (int, float))]
    df = pd.DataFrame(recs, columns=["date", "value"]).sort_values("date")
    if df.empty: raise RuntimeError("ET 5.1 parse found no annual generation rows")
    return df[df.date.dt.year >= since_year].reset_index(drop=True)

# ---- DESNZ Energy Trends ET 1.2: inland primary energy consumption (Mtoe), annual ----
ENERGY_PAGE = "https://www.gov.uk/government/statistics/total-energy-section-1-energy-trends"

def primary_energy(since_year=2000):
    import re
    html = __import__("requests").get(ENERGY_PAGE, headers={"User-Agent": "uk-aiei/0.1"}, timeout=60).text
    links = sorted(set(re.findall(r'https://assets\.publishing\.service\.gov\.uk/media/[^"\']*?ET_1[._]2[^"\']*?\.xlsx', html)))
    if not links: raise RuntimeError("no ET 1.2 xlsx link on DESNZ page")
    raw = fetch_bytes(links[0], "energy_et12.xlsx")
    wb = openpyxl.load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
    ws = wb["Annual"]; recs = []
    for r in ws.iter_rows(values_only=True):
        try:
            y = int(str(r[0]).strip()); v = float(r[1])  # col A year, col B unadjusted total
            if 1900 < y < 2100: recs.append((pd.Timestamp(f"{y}-01-01"), v))
        except (TypeError, ValueError): pass
    df = pd.DataFrame(recs, columns=["date", "value"])
    return df[df.date.dt.year >= since_year].reset_index(drop=True)

# ================================================================ ADOPTION (surveys)
_MONTHS = {m: f"{i:02d}" for i, m in enumerate(
    ["january", "february", "march", "april", "may", "june", "july", "august",
     "september", "october", "november", "december"], start=1)}

# ---- ONS BICS: canonical firm AI adoption (10+ employees) ----
# The BICS workbook itself carries only the DSIT-consistent-definition "All businesses" series
# and per-size-band rows. The canonical 10+ employees headline ONS now leads with lives in the
# "Artificial intelligence in UK businesses" article (Figure 1), downloadable as a chart CSV.
BICS_AI_SEARCH = "https://www.ons.gov.uk/search?q=artificial+intelligence+in+UK+businesses"

def bics_firm_adoption():
    """Live canonical BICS firm AI-adoption (10+ employees) from the latest ONS 'Artificial
    intelligence in UK businesses' article. Returns tidy [date (YYYY-MM), firm_10plus_pct]."""
    html = requests.get(BICS_AI_SEARCH, headers=HDRS, timeout=60).text
    arts = re.findall(r"(/businessindustryandtrade/business/businessservices/articles/"
                      r"artificialintelligenceinukbusinesses/\d{4}to\d{4})", html)
    if not arts:
        raise RuntimeError("no BICS AI article found in ONS search")
    art = "https://www.ons.gov.uk" + sorted(set(arts))[-1]
    art_html = requests.get(art, headers=HDRS, timeout=60).text
    m = re.search(r'href="(/generator\?uri=[^"]*artificialintelligenceinukbusinesses[^"]*&format=csv)"', art_html)
    if not m:
        raise RuntimeError("no Figure 1 chart CSV on BICS AI article")
    csv_text = requests.get("https://www.ons.gov.uk" + m.group(1), headers=HDRS, timeout=60).text
    recs = []
    for cells in csv.reader(io.StringIO(csv_text)):
        if len(cells) < 2:
            continue
        try:
            val = float(cells[1].strip())
        except (TypeError, ValueError):
            continue
        d = re.search(r"(\d{1,2}\s+[A-Za-z]+)\s+(\d{4})", cells[0])     # first (start) date in period
        if d:
            mon = d.group(1).split()[1].lower()
            if mon in _MONTHS:
                recs.append({"date": f"{d.group(2)}-{_MONTHS[mon]}", "firm_10plus_pct": val})
    if not recs:
        raise RuntimeError("BICS AI Figure 1 CSV parse found no rows")
    return (pd.DataFrame(recs).drop_duplicates("date", keep="last")
            .sort_values("date").reset_index(drop=True))

# ---- ONS OPN: AI sentiment (Table 7 trend) ----
OPN_AI_PAGE = ("https://www.ons.gov.uk/peoplepopulationandcommunity/wellbeing/datasets/"
               "publicopinionsandsocialtrendsgreatbritainartificialintelligenceai")

def opn_ai_sentiment():
    """ONS Opinions and Lifestyle Survey AI module Table 7: % GB adults agreeing AI will benefit
    them (Nov 2023 onward). Returns tidy [date (YYYY-MM), agree_ai_benefits_me_pct]."""
    html = requests.get(OPN_AI_PAGE, headers=HDRS, timeout=60).text
    xlsxs = [x for x in re.findall(r'href="(/file\?uri=[^"]*\.xlsx)"', html)
             if "artificialintelligence" in x.lower() or "publicawareness" in x.lower()]
    if not xlsxs:
        raise RuntimeError("no OPN AI xlsx found")
    raw = fetch_bytes("https://www.ons.gov.uk" + xlsxs[0], "opn_ai.xlsx")   # newest listed first
    wb = openpyxl.load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
    recs = []
    for row in wb["Table_7"].iter_rows(values_only=True):
        if not row or row[0] is None or row[1] is None:
            continue
        try:
            val = float(row[1])
        except (TypeError, ValueError):
            continue
        m = re.search(r"([A-Za-z]+)\s+(20\d{2})", str(row[0]))
        if m and m.group(1).lower() in _MONTHS:
            recs.append({"date": f"{m.group(2)}-{_MONTHS[m.group(1).lower()]}",
                         "agree_ai_benefits_me_pct": int(val)})
    if not recs:
        raise RuntimeError("OPN Table 7 parse found no rows")
    return (pd.DataFrame(recs).drop_duplicates("date", keep="last")
            .sort_values("date").reset_index(drop=True))

def opn_ai_benefits_risks():
    """ONS OPN AI module Table 8: % GB adults by view on the benefits vs risks of AI
    (Nov 2023 onward). Returns tidy [date (YYYY-MM), benefits_pct, equal_pct, risks_pct]."""
    html = requests.get(OPN_AI_PAGE, headers=HDRS, timeout=60).text
    xlsxs = [x for x in re.findall(r'href="(/file\?uri=[^"]*\.xlsx)"', html)
             if "artificialintelligence" in x.lower() or "publicawareness" in x.lower()]
    if not xlsxs:
        raise RuntimeError("no OPN AI xlsx found")
    raw = fetch_bytes("https://www.ons.gov.uk" + xlsxs[0], "opn_ai.xlsx")   # newest listed first
    wb = openpyxl.load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
    recs = []
    for row in wb["Table_8"].iter_rows(values_only=True):
        if not row or row[0] is None or row[1] is None:
            continue
        label = str(row[0])
        # OPN fieldwork spans a range ("5 to 30 June 2024"): use the LAST month-year in the label so
        # fortnightly waves don't collapse onto each other (two April rows -> two distinct dates).
        ms = list(re.finditer(r"([A-Za-z]+)\s+(20\d{2})", label))
        ms = [m for m in ms if m.group(1).lower() in _MONTHS]
        if not ms:
            continue
        m = ms[-1]
        # columns: [q, benefits %, ...LCL/UCL, equal %, ...LCL/UCL, risks %, ...LCL/UCL, dk %, ...]
        try:
            benefits, equal, risks = int(row[1]), int(row[4]), int(row[7])
        except (TypeError, ValueError):
            continue
        recs.append({"date": f"{m.group(2)}-{_MONTHS[m.group(1).lower()]}",
                     "benefits_pct": benefits, "equal_pct": equal, "risks_pct": risks})
    if not recs:
        raise RuntimeError("OPN Table 8 parse found no rows")
    # keep the latest print if two waves share a month; otherwise preserve every wave
    return (pd.DataFrame(recs).drop_duplicates("date", keep="last")
            .sort_values("date").reset_index(drop=True))

# ---- ONS BICS raw wave workbook: AI usage time series (by size band, WTD) ----
# The ONS analytical article ("AI in UK businesses") trails the raw BICS waves: the article's
# Figure 1 still ends at wave 159, but the raw workbook for wave 165 (Sep-Oct 2026) is already
# published on the BICS dataset landing page. Parsing the workbook directly lets the firm-adoption
# spine advance a quarter+ ahead of the article, without waiting for a delayed publication.
BICS_LANDING = ("https://www.ons.gov.uk/economy/economicoutputandproductivity/output/datasets/"
                "businessinsightsandimpactontheukeconomy")
# try successive wave numbers; the workbook filename convention is bicswave{N}2final.xlsx
BICS_WAVE_URL = ("https://www.ons.gov.uk/file?uri=/economy/economicoutputandproductivity/output/datasets/"
                 "businessinsightsandimpactontheukeconomy/bicswave{w}/bicswave{w}2final.xlsx")

def _bics_wave_number():
    """Latest published wave number whose raw workbook link is present on the landing page."""
    html = requests.get(BICS_LANDING, headers=HDRS, timeout=60).text
    ws = [int(m) for m in re.findall(r"bicswave(\d+)/bicswave\d+2final\.xlsx", html)]
    if not ws:   # fall back to any mention
        ws = [int(m) for m in re.findall(r"bicswave(\d+)", html)]
    return max(ws) if ws else None

def _parse_bics_usage(raw):
    """Parse an 'AI Current Usage TS (WTD)' sheet -> per-wave rows for the 10+ employees cut.
    'any AI' is derived as 100 - (%business does not currently use AI)."""
    wb = openpyxl.load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
    sn = next((s for s in wb.sheetnames if s.strip().lower().startswith("ai current usage ts")), None)
    if sn is None:
        raise RuntimeError("no 'AI Current Usage TS (WTD)' sheet in BICS workbook")
    ws = wb[sn]; rows = list(ws.iter_rows(values_only=True))
    hdr = next(r for r in rows[:8] if r and r[0] == "Dates")
    ci = {str(c).strip(): j for j, c in enumerate(hdr) if c}
    def col(*names):
        for n in names:
            for k, j in ci.items():
                if n.lower() in k.lower(): return j
        return None
    c_wave, c_band = ci.get("Wave"), ci.get("Industry/Size Band")
    c_text = col("Text generation"); c_ml = col("Data processing")
    c_vis = col("Visual content"); c_no = col("does not currently use")
    recs = []
    for r in rows[6:]:
        if not r or c_wave is None or r[c_wave] is None: continue
        band = str(r[c_band]) if c_band is not None and r[c_band] else ""
        if "All size bands excluding" not in band: continue        # 10+ employees headline cut
        def num(j):
            if j is None or j >= len(r): return None
            try: return round(float(r[j]) * 100, 1)
            except (TypeError, ValueError): return None
        no = num(c_no)
        wv = str(r[c_wave]).replace("Wave", "").strip()
        m = re.search(r"(\d{1,2}\s+\w+\s+(\d{4}))", str(r[0]))
        recs.append({"wave": int(wv) if wv.isdigit() else None,
                     "date": f"{m.group(2)}-{_MONTHS.get(m.group(1).split()[1].lower(),'01')}" if m else None,
                     "firm_10plus_pct": round(100 - no, 1) if no is not None else None,
                     "text_gen_pct": num(c_text), "data_ml_pct": num(c_ml), "visual_pct": num(c_vis)})
    df = pd.DataFrame(recs).dropna(subset=["wave"]).sort_values("wave").drop_duplicates("wave", keep="last")
    if df.empty:
        raise RuntimeError("BICS usage sheet parsed but no 10+ employee rows found")
    return df.reset_index(drop=True)

def bics_wave_latest():
    """Latest BICS raw-wave AI usage on the 10+ employees basis (advances past the ONS article).

    Downloads the newest wave workbook on the BICS landing page and returns a tidy frame over waves
    [wave, date (YYYY-MM), firm_10plus_pct, text_gen_pct, data_ml_pct, visual_pct]."""
    www = _bics_wave_number()
    if www is None:
        raise RuntimeError("no BICS wave number on landing page")
    # The newest wave on the page can 404 (workbook not yet published) or 429 (rate limit); step
    # back a few waves, with a small pause between attempts, and parse the first workbook that loads.
    import time
    last_err = None
    for w in range(www, max(www - 4, 100), -1):
        try:
            raw = fetch_bytes(BICS_WAVE_URL.format(w=w), f"bics_wave{w}.xlsx")
            return _parse_bics_usage(raw)
        except Exception as e:
            last_err = e; time.sleep(3); continue
    raise RuntimeError(f"no parseable BICS wave workbook found ({last_err})")

# ================================================================ HMRC RTI PAYE (monthly admin census)
# The ONS/HMRC Pay As You Earn Real Time Information reference tables are a monthly administrative
# census of ~30m UK payrolled employees (tax records, not a survey) -> no response bias, no attrition.
# They run continuously from July 2014 to the latest month, by age band, by industry, and with gross
# monthly hires (inflows) / separations (outflows). This replaces the survey-based LFS pipeline for
# the labour-market tracker, so no manual UK Data Service download is needed for routine refreshes.
RTI_PAGE = ("https://www.ons.gov.uk/employmentandlabourmarket/peopleinwork/earningsandworkinghours/datasets/"
            "realtimeinformationstatisticsreferencetableseasonallyadjusted")

def _rti_workbook():
    """Download the current seasonally-adjusted RTI reference workbook (cached)."""
    url = resolve_ons_current_xlsx(RTI_PAGE)
    return openpyxl.load_workbook(io.BytesIO(fetch_bytes(url, "rti_sa.xlsx", max_age=86400)),
                                  read_only=True, data_only=True)
def _rti_rows(ws):
    """Return (header, data_rows) from an RTI sheet: locate the 'Date' header row (which sits below
    any 'Additional notes' row), then the data. Guards against a re-layout where 'Date' is not col 0."""
    rows = list(ws.iter_rows(values_only=True))
    hi = next((i for i, r in enumerate(rows) if r and any(str(c).strip().lower() == "date" for c in r[:3])), None)
    if hi is None:
        raise RuntimeError(f"no 'Date' header row found in RTI sheet")
    return rows[hi], rows[hi + 1:]

def _rti_month(s):
    """'July 2014' -> Timestamp('2014-07-01')."""
    return pd.to_datetime(str(s).strip(), format="%B %Y", errors="coerce")

def rti_payrolled_by_age():
    """Monthly payrolled employees by age band (RTI sheet 28), UK SA. Tidy: date + one column per band."""
    wb = _rti_workbook()
    ws = wb["28. Employees (Age)"]
    header, data = _rti_rows(ws)
    cols = [str(c).strip() for c in header[1:] if c]                    # '0 to 17','18 to 24',...
    if not any("18 to 24" == c for c in cols):
        raise RuntimeError(f"RTI age sheet columns changed (expected '18 to 24'); got {cols}")
    recs = []
    for r in data:
        d = _rti_month(r[0])
        if pd.isna(d): continue
        rec = {"date": d}
        for j, name in enumerate(cols, start=1):
            try: rec[name] = float(r[j])
            except (TypeError, ValueError): rec[name] = None
        recs.append(rec)
    return pd.DataFrame(recs).sort_values("date").reset_index(drop=True)

def rti_payrolled_by_industry():
    """Monthly payrolled employees by industry section (RTI sheet 23), UK SA. Tidy long: date, industry, value."""
    wb = _rti_workbook()
    ws = wb["23. Employees (Industry)"]
    header, data = _rti_rows(ws)
    inds = [str(c).strip() for c in header[1:] if c]
    recs = []
    for r in data:
        d = _rti_month(r[0])
        if pd.isna(d): continue
        for j, name in enumerate(inds, start=1):
            try: v = float(r[j])
            except (TypeError, ValueError): continue
            recs.append({"date": d, "industry": name, "value": v})
    return pd.DataFrame(recs).sort_values(["industry", "date"]).reset_index(drop=True)

def rti_flows():
    """Monthly gross hires (inflows) and separations (outflows) (RTI sheet 6), UK SA.

    This is the 'low hire / low fire' churn feed: both series since Jan 2017."""
    wb = _rti_workbook()
    ws = wb["6. Employee flows (UK)"]
    header, data = _rti_rows(ws)
    recs = []
    for r in data:
        d = _rti_month(r[0])
        if pd.isna(d): continue
        def num(j):
            try: return float(r[j])
            except (TypeError, ValueError): return None
        recs.append({"date": d, "inflows": num(1), "outflows": num(2), "net": num(3)})
    return pd.DataFrame(recs).sort_values("date").reset_index(drop=True)

# ---- Implied quarterly Solow residual (quasi-TFP) ----------------------------------------------
# ONS's annual Multi-Factor Productivity release is frozen at calendar-2024 (postponed pending the
# LFS reweighting). We build a timely quarterly analogue from live ONS series:
#     d ln A = d ln Y - (1 - a) d ln L - a d ln K
# with Y = real GDP (ABMI), L = whole-economy hours worked (YBUS), a = capital share (100 - labour
# share FZLN, /100), and K = a perpetual-inventory capital stock from quarterly nominal GFCF (NPQT).
# The result is an ANNUALISED % growth rate of TFP, reported alongside market-sector output per hour.
def _pim_capital(gfcf, dep=0.06, seed_mult=12.0):
    """Simple perpetual-inventory capital stock (quarterly) from nominal GFCF. The seed is
    seed_mult x the first observed GFCF (a crude steady-state approximation: K ~ I/dep; 12x at 6%
    annual depreciation). Quarterly depreciation = dep/4. Returns [date, value]. The seed only
    affects the earliest periods; the log-difference growth rate is insensitive to it after ~2yr."""
    g = gfcf.dropna(subset=["value"]).sort_values("date").reset_index(drop=True)
    if g.empty: return None
    k, out = seed_mult * g.value.iloc[0], []
    for _, r in g.iterrows():
        k = k * (1 - dep / 4) + r.value
        out.append({"date": r.date, "value": k})
    return pd.DataFrame(out)

def implied_solow_residual(gdp, hours, capshare, gfcf):
    """Annualised YoY % growth of implied TFP from live ONS inputs. Each input is a tidy [date, value]
    frame (quarterly); `capshare` is the capital share in PERCENT (100 - labour share), converted to a
    fraction internally. Returns tidy [date, value] (% YoY), or None if inputs are missing."""
    if any(x is None or len(x) == 0 for x in (gdp, hours, capshare, gfcf)):
        return None
    def q(df): return df.dropna(subset=["value"]).set_index("date")["value"].resample("QE").last().dropna()
    Y, L = q(gdp), q(hours)
    cs = q(capshare) / 100.0                                     # capital share as a fraction (alpha)
    K = _pim_capital(gfcf)
    if K is None: return None
    Kq = K.set_index("date")["value"].resample("QE").last().dropna()
    idx = Y.index.intersection(L.index).intersection(cs.index).intersection(Kq.index)
    if len(idx) < 8: return None
    Y, L, cs, Kq = Y.reindex(idx), L.reindex(idx), cs.reindex(idx), Kq.reindex(idx)
    dY = np.log(Y).diff(4); dL = np.log(L).diff(4); dK = np.log(Kq).diff(4)
    alpha = cs.rolling(4, min_periods=1).mean()                 # smooth the noisier capital share
    # d ln A = d ln Y - (1-a) d ln L - a d ln K
    tfp = (dY - (1 - alpha) * dL - alpha * dK) * 100            # annualised % (4-quarter log-diff)
    out = tfp.dropna().reset_index(); out.columns = ["date", "value"]
    return out
