"""
UK AI Adoption Monitor — builds tidy CSVs + charts from public UK survey data.

Mirrors Stanford's Adoption Monitor (firm + individual AI adoption over time).
Data is hand-curated from public UK sources (see FEASIBILITY.md / source URLs below);
survey series are not cleanly API-pullable, so the figures are seeded here and dated.

Run: python src/adoption_monitor.py
Outputs: data/adoption/*.csv, charts/adoption/*.png

NOTE on denominators: firm-adoption sources measure DIFFERENT things (16% DSIT strict ...
71% NBER exec panel ... 75% BoE finance-only). They are kept as separate series on purpose.
Do not chart them on one axis as if comparable.
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pandas as pd, matplotlib.pyplot as plt
from matplotlib.ticker import PercentFormatter
import sources

def _live(fn):
    """Best-effort live fetch; returns None (caller uses curated fallback) on any failure."""
    try:
        return fn()
    except Exception as e:
        print(f"  ! live fetch failed {getattr(fn, '__name__', fn)}: {e}")
        return None

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data", "adoption"); CHARTS = os.path.join(ROOT, "charts", "adoption")
os.makedirs(DATA, exist_ok=True); os.makedirs(CHARTS, exist_ok=True)
plt.rcParams.update({"figure.dpi": 130, "font.size": 10, "axes.spines.top": False, "axes.spines.right": False})

# ---------------------------------------------------------------- 1. FIRM SPINE: ONS BICS
# Firm spine (% currently using >=1 AI technology). PRIMARY = ONS BICS headline on the
# 10+ EMPLOYEES basis, which ONS's "AI in UK businesses: 2023 to 2026" article (pub 20 Jul
# 2026) has made its canonical cut and runs to wave 159 / June 2026. Retained as HISTORICAL:
# the all-business bulletin headline (headline_all_pct, ONS stopped featuring it for 2026 —
# it only confirmed 25% all-business at Dec 2025) and the DSIT ad-hoc consistent-definition
# series (waves 92-147 only; no newer ad-hoc release). None = not published on that basis.
# Sources: ONS "AI in UK businesses: 2023 to 2026" (Figure 1) + BICS bulletins + DSIT AI ad-hoc
# tables (waves 92-147). https://www.ons.gov.uk/businessindustryandtrade/business/businessservices/articles/artificialintelligenceinukbusinesses/2023to2026
bics = pd.DataFrame({
    "date":      ["2023-09","2023-12","2024-03","2024-06","2024-09","2024-12","2025-03","2025-06","2025-09","2025-12","2026-03","2026-06"],
    "wave":      [92,98,105,111,117,123,129,135,141,147,153,159],
    "firm_10plus_pct":   [11.9,11.8,13.8,14.8,17.8,18.2,20.6,25.1,27.2,28.7,32.1,34.9], # ONS BICS headline, 10+ employees (canonical, to Jun-2026)
    "headline_all_pct":  [9,10,14,13,15,16,18,20,23,25,None,None],          # ONS bulletin headline, ALL businesses (historical; not published for 2026)
    "headline_250plus_pct":[18,None,24,25,30,28,31,None,None,44,None,None], # large firms (250+)
    "adhoc_using_pct":   [16.3,15.4,21.0,19.8,21.4,23.9,25.3,27.3,31.5,32.6,None,None],   # DSIT ad-hoc, consistent definition (waves 92-147 only)
    "adhoc_planning_pct":[18.9,17.0,20.6,19.1,19.7,20.6,23.4,25.6,25.6,29.5,None,None],
})
# Live overlay: the canonical 10+ employees spine, scraped from the current ONS article chart
# series. New waves are appended; if the fetch fails the curated series above is kept as-is.
bics_live = _live(sources.bics_firm_adoption)
if bics_live is not None and len(bics_live):
    for _, r in bics_live.iterrows():
        hit = bics.date == r.date
        if hit.any():
            bics.loc[hit, "firm_10plus_pct"] = r.firm_10plus_pct
        else:
            bics = pd.concat([bics, pd.DataFrame([{
                "date": r.date, "wave": None, "firm_10plus_pct": r.firm_10plus_pct,
                "headline_all_pct": None, "headline_250plus_pct": None,
                "adhoc_using_pct": None, "adhoc_planning_pct": None}])], ignore_index=True)
    bics = bics.sort_values("date").reset_index(drop=True)
    print(f"  BICS 10+ spine: LIVE (ONS article) — latest {bics.date.iloc[-1]} = {bics.firm_10plus_pct.iloc[-1]:.1f}%")
else:
    print("  BICS 10+ spine: curated fallback (live article unavailable)")

# Raw-wave overlay: the ONS article trails the raw BICS waves (article ends wave 159, raw wave 165 is
# published). The raw workbook uses a DIFFERENT question basis, so its LEVEL is higher than the
# article's headline (W159: raw 46.4% vs article 34.9%). We therefore do NOT overwrite the canonical
# level: we apply the raw workbook's wave-on-wave RATIO to the article's last headline, extending the
# spine to the newest wave on the same basis. Reported separately as *_raw for transparency.
bics_raw = _live(sources.bics_wave_latest)
if bics_raw is not None and len(bics_raw):
    bics_raw.to_csv(os.path.join(DATA,"bics_raw_wave.csv"), index=False)
    # anchor: article headline at its last wave, and raw level at the same wave
    last_art = bics.dropna(subset=["firm_10plus_pct"]).iloc[-1]
    art_wave = last_art.wave
    raw_anchor = bics_raw[bics_raw.wave == art_wave]
    if len(raw_anchor) and pd.notna(art_wave):
        anchor_raw = raw_anchor.iloc[0].firm_10plus_pct
        newer = bics_raw[(bics_raw.wave > art_wave) & (bics_raw.firm_10plus_pct.notna())].copy()
        if len(newer):
            # ratio-anchor the raw-workbook level onto the article's canonical headline
            newer["firm_10plus_pct"] = (newer.firm_10plus_pct / anchor_raw) * last_art.firm_10plus_pct
            existing_waves = set(bics.wave.dropna().astype(int))
            newer = newer[~newer.wave.isin(existing_waves)]          # dedup: never double-append a wave
            for _, r in newer.iterrows():
                bics = pd.concat([bics, pd.DataFrame([{
                    "date": r.date, "wave": r.wave, "firm_10plus_pct": round(r.firm_10plus_pct, 1),
                    "headline_all_pct": None, "headline_250plus_pct": None,
                    "adhoc_using_pct": None, "adhoc_planning_pct": None}])], ignore_index=True)
            bics = bics.sort_values("date").reset_index(drop=True)
            print(f"  BICS 10+ spine: extended to wave {int(newer.wave.max())} via raw workbook "
                  f"(anchored on article W{int(art_wave)}={last_art.firm_10plus_pct:.1f}%) "
                  f"— latest {bics.date.iloc[-1]} = {bics.firm_10plus_pct.iloc[-1]:.1f}%")
        else:
            print(f"  BICS 10+ spine: raw workbook has no wave newer than {int(art_wave)} — spine unchanged")
    else:
        print(f"  ! BICS raw workbook: no anchor wave {art_wave} present (waves {list(bics_raw.wave)}) "
              f"— spine NOT extended, article headline kept as-is")
bics.to_csv(os.path.join(DATA,"bics_firm_adoption.csv"), index=False)

# BICS by sector (DSIT ad-hoc, % currently using AI)
bics_sector = pd.DataFrame({
    "date":["2023-09","2023-12","2024-03","2024-06","2024-09","2024-12","2025-03","2025-06","2025-09","2025-12"],
    "Adv Manufacturing":[22.0,17.9,31.5,29.8,32.8,29.4,30.0,28.7,42.4,48.3],
    "Creative":        [27.5,26.3,34.0,31.0,36.8,35.8,40.2,39.9,45.6,49.3],
    "Defence":         [10.2,13.1,4.8,14.0,3.9,13.2,15.0,16.1,28.2,35.2],
    "Digital & Tech":  [30.0,26.7,32.9,32.0,34.5,35.8,39.1,39.3,42.1,45.4],
    "Prof & Biz Svcs": [17.2,18.7,27.4,25.6,28.4,31.4,35.4,34.4,39.5,43.4],
    "All business":    [16.3,15.4,21.0,19.8,21.4,23.9,25.3,27.3,31.5,32.6],
})
bics_sector.to_csv(os.path.join(DATA,"bics_firm_adoption_by_sector.csv"), index=False)

# ---------------------------------------------------------------- 2. INDIVIDUAL SPINE: Ofcom + Lloyds
# % of UK adults / internet users who have used generative-AI tools.
# Sources: Ofcom Online Nation 2023/24 + Adults' Media Use & Attitudes 2024/25; Lloyds CDI 2025.
individual = pd.DataFrame({
    "date":   ["2023-11","2024-06","2024-11","2025-11"],
    "ofcom_adults_used_ai_pct":[31, 41, None, 54],   # Online Nation 2023(31) / 2024(41 past-yr) / Adults Media 2025(54)
    "source": ["Ofcom Online Nation 2023","Ofcom Online Nation 2024","",
               "Ofcom Adults Media 2025"],
})
individual.to_csv(os.path.join(DATA,"individual_adoption.csv"), index=False)

# ---------------------------------------------------------------- 2b. INDIVIDUAL SENTIMENT: ONS OPN
# ONS Opinions and Lifestyle Survey (OPN) AI module measures attitudes, not usage: % of GB adults
# who AGREE that AI will benefit them. A repeated official individual-level series (Table 7 trend).
# Source: ONS "Public opinions and social trends, GB: artificial intelligence", Nov 2023-Jun 2026.
opn = pd.DataFrame({
    "date":   ["2023-11","2024-01","2024-03","2024-06","2024-08","2024-11","2025-08","2026-06"],
    "agree_ai_benefits_me_pct": [38, 39, 38, 37, 39, 43, 41, 36],
})
# Live: the full OPN Table 7 trend, straight from the current ONS release (falls back to above).
opn_live = _live(sources.opn_ai_sentiment)
if opn_live is not None and len(opn_live):
    opn = opn_live
    print(f"  OPN sentiment: LIVE (ONS Table 7) — {len(opn)} points, latest "
          f"{opn.date.iloc[-1]} = {opn.agree_ai_benefits_me_pct.iloc[-1]}%")
else:
    print("  OPN sentiment: curated fallback (live release unavailable)")
opn.to_csv(os.path.join(DATA,"opn_individual_sentiment.csv"), index=False)

# ---------------------------------------------------------------- 2b(ii). INDIVIDUAL OPINION: ONS OPN benefits-vs-risks
# The same OPN AI module also asks a sharper, three-way question: "Which statement best reflects
# your views about the benefits and risks of AI?" — more benefits / equal / more risks (Table 8).
# This moves where the vague "will AI benefit me?" tracker does not: the more-risks share climbed
# from ~26% (2023) to 38% (Jun 2026). The GB-live three-way opinion series.
# Source: ONS "Public opinions and social trends, GB: artificial intelligence", Nov 2023-Jun 2026.
opn_br = pd.DataFrame({
    "date": ["2023-11","2024-01","2024-03","2024-06","2024-08","2024-11","2026-06"],
    "benefits_pct": [16, 15, 14, 15, 15, 13, 13],
    "equal_pct":    [46, 51, 49, 44, 50, 43, 43],
    "risks_pct":    [26, 22, 25, 29, 25, 38, 38],
})
opn_br_live = _live(sources.opn_ai_benefits_risks)
if opn_br_live is not None and len(opn_br_live):
    opn_br = opn_br_live
    print(f"  OPN benefits/risks: LIVE (ONS Table 8) — {len(opn_br)} points, latest "
          f"{opn_br.date.iloc[-1]} = {opn_br.benefits_pct.iloc[-1]}/{opn_br.equal_pct.iloc[-1]}/{opn_br.risks_pct.iloc[-1]}")
else:
    print("  OPN benefits/risks: curated fallback (live release unavailable)")
opn_br.to_csv(os.path.join(DATA,"opn_benefits_risks.csv"), index=False)

# ---------------------------------------------------------------- 2b(ii). PUBLIC OPINION (YouGov GB)
# The ONS OPN "benefits vs risks" three-way is regular but moves little year-to-year. YouGov runs a
# cleaner, more dynamic GB tracker: "Would you say you are optimistic or pessimistic about the impact
# that artificial intelligence will have overall?" (~2,000 GB adults, weighted). Pessimism climbs from
# 34% (2024) to 52% (Sep 2026) while optimism stays flat near 19% — the clearest public-opinion signal
# available for GB. Curated: YouGov publishes these as articles/chart data, not a machine-readable feed.
# The question also has a "neither/don't know" bucket, so optimistic + pessimistic is under 100%;
# `neutral_pct` (neither + don't know) makes the three shares add to 100.
# Sources: YouGov GB (May 2023, Oct 2023, Feb 2024, Sep 2026).
yougov = pd.DataFrame({
    "date": ["2023-05", "2023-10", "2024-02", "2026-09"],
    "optimistic_pct":  [19, 18, 22, 19],
    "neutral_pct":     [47, 47, 44, 29],   # neither optimistic nor pessimistic + don't know
    "pessimistic_pct": [35, 35, 34, 52],
})
yougov.to_csv(os.path.join(DATA,"yougov_ai_optimism.csv"), index=False)

# ---------------------------------------------------------------- 2c. GOLD-STANDARD SURVEY PANEL
# A tight comparison of the few UK sources with a large, regularly-updated, weighted sample:
#   - ONS BICS: official fortnightly census-based business survey (~10k firms), 10+ employees.
#   - BoE Decision Maker Panel: official monthly CFO/CEO panel (~2.5k firms), employment-weighted.
#   - ONS OPN: official individual-level survey (~2.5k adults) — the consumer counterpart.
# The sporadic, unweighted PR surveys (BCC/Atos, Lloyds) and one-off DSIT polls are dropped to
# cut noise and protect the signal.
# Sources: ONS BICS (Sep-Oct 2026); BoE DMP (fieldwork May-Jul 2026, 88% employment-weighted);
# ONS OPN AI module (Jun 2026, % of GB adults using AI).
survey_compare = pd.DataFrame({
    "survey": ["ONS BICS (firms)", "BoE Decision Maker Panel (firms)", "ONS OPN (adults)"],
    "firm_pct": [37.0, 88, 54],
    "basis":   ["10+ employees, current use (firms)",
                "10+ employees, employment-weighted (CFOs/CEOs)",
                "GB adults who have used AI tools"],
    "fieldwork": ["Sep-Oct 2026", "May-Jul 2026", "Jun 2026"],
})
survey_compare.to_csv(os.path.join(DATA,"survey_comparison.csv"), index=False)

# ---------------------------------------------------------------- 2c(ii). DMP AI EXPECTATIONS
# What firms themselves expect AI to do. The Bank of England's Decision Maker Panel (DMP) — a
# monthly panel of ~2.5k UK CFOs/CEOs, run with Stanford and Nottingham (Yotzov et al) — asks the
# expected effect of AI over the NEXT THREE YEARS on sales-per-employee (productivity) and on
# headcount (employment), as a five-box split assigned numeric values (±7.5 / ±2.5 / 0) and
# employment-weighted. This is the forward-looking counterpart to the backward-looking adoption
# surveys: not "are they using it" but "what do they think it will do".
# Source: NBER WP 34836 (Davis, Yotzov et al), aggregate data updated Oct 2026; BoE MPR Nov 2026 Box D.
dmp_exp = pd.DataFrame({
    "wave": ["Feb–Apr 2025", "Nov 2025–Jan 2026", "May–Jul 2026"],
    "date": ["2025-03", "2025-12", "2026-06"],
    "productivity_pct": [1.5, 1.9, 2.6],     # expected cumulative effect on output per worker, next 3 yrs (%)
    "employment_pct":  [-0.8, -1.4, -1.3],   # expected cumulative effect on headcount, next 3 yrs (%)
})
dmp_exp.to_csv(os.path.join(DATA,"dmp_ai_expectations.csv"), index=False)

# ---------------------------------------------------------------- 2c(iii). ANTHROPIC ECONOMIC INDEX
# The Anthropic Economic Index (release 2026-06-26) measures Claude usage by geography. Unlike
# OpenAI Signals (a long monthly UK series), Anthropic publishes only two monthly snapshots
# (Apr + May 2026), so a UK-over-time line is impossible. Instead we chart the cross-country
# relationship Anthropic itself highlights: GDP per capita (x) vs Claude usage per adult (y),
# across 121 countries, with the UK highlighted.
# Usage source: data/release-2026-06-26.zip (Anthropic Economic Index, May 2026), geo_level=country.
# GDP source: World Bank NY.GDP.PCAP.CD (GDP per capita, current US$), latest year (2025), fetched
# 2026-11; Taiwan added from IMF WEO (World Bank does not report it). Join is by ISO-3 code.
_COUNTRY_NAME = {
    "AGO": "Angola", "ALB": "Albania", "ARE": "UAE", "ARG": "Argentina", "ARM": "Armenia",
    "AUS": "Australia", "AUT": "Austria", "AZE": "Azerbaijan", "BEL": "Belgium", "BEN": "Benin",
    "BFA": "Burkina Faso", "BGD": "Bangladesh", "BGR": "Bulgaria", "BHR": "Bahrain",
    "BIH": "Bosnia & Herz.", "BOL": "Bolivia", "BRA": "Brazil", "BWA": "Botswana", "CAN": "Canada",
    "CHE": "Switzerland", "CHL": "Chile", "CIV": "Côte d'Ivoire", "CMR": "Cameroon", "COG": "Congo",
    "COL": "Colombia", "CRI": "Costa Rica", "CYP": "Cyprus", "CZE": "Czechia", "DEU": "Germany",
    "DNK": "Denmark", "DOM": "Dominican Rep.", "DZA": "Algeria", "ECU": "Ecuador", "EGY": "Egypt",
    "ESP": "Spain", "EST": "Estonia", "FIN": "Finland", "FRA": "France", "GBR": "United Kingdom",
    "GEO": "Georgia", "GHA": "Ghana", "GRC": "Greece", "GTM": "Guatemala", "HND": "Honduras",
    "HRV": "Croatia", "HTI": "Haiti", "HUN": "Hungary", "IDN": "Indonesia", "IND": "India",
    "IRL": "Ireland", "IRQ": "Iraq", "ISL": "Iceland", "ISR": "Israel", "ITA": "Italy",
    "JAM": "Jamaica", "JOR": "Jordan", "JPN": "Japan", "KAZ": "Kazakhstan", "KEN": "Kenya",
    "KGZ": "Kyrgyzstan", "KHM": "Cambodia", "KOR": "South Korea", "KWT": "Kuwait", "LBN": "Lebanon",
    "LKA": "Sri Lanka", "LTU": "Lithuania", "LUX": "Luxembourg", "LVA": "Latvia", "MAR": "Morocco",
    "MDA": "Moldova", "MDG": "Madagascar", "MEX": "Mexico", "MKD": "North Macedonia", "MLT": "Malta",
    "MNG": "Mongolia", "MOZ": "Mozambique", "MUS": "Mauritius", "MYS": "Malaysia", "NAM": "Namibia",
    "NGA": "Nigeria", "NLD": "Netherlands", "NOR": "Norway", "NPL": "Nepal", "NZL": "New Zealand",
    "OMN": "Oman", "PAK": "Pakistan", "PAN": "Panama", "PER": "Peru", "PHL": "Philippines",
    "POL": "Poland", "PRI": "Puerto Rico", "PRT": "Portugal", "PRY": "Paraguay", "PSE": "Palestine",
    "QAT": "Qatar", "ROU": "Romania", "RWA": "Rwanda", "SAU": "Saudi Arabia", "SEN": "Senegal",
    "SGP": "Singapore", "SLV": "El Salvador", "SRB": "Serbia", "SVK": "Slovakia", "SVN": "Slovenia",
    "SWE": "Sweden", "TGO": "Togo", "THA": "Thailand", "TTO": "Trinidad & Tobago", "TUN": "Tunisia",
    "TUR": "Türkiye", "TWN": "Taiwan", "TZA": "Tanzania", "UGA": "Uganda", "UKR": "Ukraine",
    "URY": "Uruguay", "USA": "United States", "UZB": "Uzbekistan", "VNM": "Vietnam",
    "ZAF": "South Africa", "ZMB": "Zambia", "ZWE": "Zimbabwe",
}
_GDP_PC = {
    "AGO": 3236, "ALB": 12998, "ARE": 50274, "ARG": 14898, "ARM": 9474, "AUS": 63864, "AUT": 55119,
    "AZE": 7156, "BEL": 50662, "BEN": 1485, "BFA": 924, "BGD": 2639, "BGR": 17069, "BHR": 28663,
    "BIH": 8425, "BOL": 3986, "BRA": 9886, "BWA": 7466, "CAN": 53372, "CHE": 99995, "CHL": 16454,
    "CIV": 2665, "CMR": 1721, "COG": 2474, "COL": 7979, "CRI": 17428, "CYP": 38952, "CZE": 30427,
    "DEU": 54302, "DNK": 68898, "DOM": 11176, "DZA": 5163, "ECU": 6539, "EGY": 3450, "ESP": 33909,
    "EST": 31386, "FIN": 52732, "FRA": 46103, "GBR": 57602, "GEO": 8138, "GHA": 2231, "GRC": 23304,
    "GTM": 6072, "HND": 3252, "HRV": 23086, "HTI": 1624, "HUN": 23286, "IDN": 4960, "IND": 2481,
    "IRL": 106059, "IRQ": 6073, "ISL": 84666, "ISR": 53372, "ITA": 39603, "JAM": 7020, "JOR": 4603,
    "JPN": 33834, "KAZ": 13897, "KEN": 1947, "KGZ": 1881, "KHM": 2930, "KOR": 33121, "KWT": 32215,
    "LBN": 4136, "LKA": 3830, "LTU": 27835, "LUX": 130377, "LVA": 23370, "MAR": 3846, "MDA": 7398,
    "MDG": 497, "MEX": 14279, "MKD": 8223, "MLT": 38208, "MNG": 6121, "MOZ": 654, "MUS": 12523,
    "MYS": 12509, "NAM": 4412, "NGA": 1671, "NLD": 66960, "NOR": 89158, "NPL": 1340, "NZL": 48531,
    "OMN": 20928, "PAK": 1547, "PAN": 19573, "PER": 8453, "PHL": 3872, "POL": 22393, "PRI": 35209,
    "PRT": 27382, "PRY": 6065, "PSE": 3218, "QAT": 81763, "ROU": 20137, "RWA": 972, "SAU": 32495,
    "SEN": 1732, "SGP": 92883, "SLV": 5721, "SRB": 11454, "SVK": 25332, "SVN": 34144, "SWE": 56749,
    "TGO": 1003, "THA": 7171, "TTO": 17140, "TUN": 4188, "TUR": 15224, "TWN": 34400, "TZA": 1130,
    "UGA": 1081, "UKR": 5505, "URY": 22368, "USA": 90027, "UZB": 3321, "VNM": 4766, "ZAF": 6075,
    "ZMB": 1446, "ZWE": 2236,
}
def _anthropic_percapita():
    import zipfile
    zp = os.path.join(os.path.dirname(DATA), "release-2026-06-26.zip")
    if not os.path.exists(zp):
        zp = os.path.join(DATA, "release-2026-06-26.zip")
    rows = []
    with zipfile.ZipFile(zp) as z:
        with z.open("aei_claude_ai_2026-06-26.csv") as f:
            for chunk in pd.read_csv(f, chunksize=200000):
                sub = chunk[(chunk["category_name"] == "overall")
                            & (chunk["metric_id"] == "usage_per_capita_index")
                            & (chunk["geo_level"] == "country")
                            & (chunk["date_start"] == "2026-05-01")]
                if len(sub):
                    rows.append(sub[["geo_id", "value"]])
    if not rows:
        return None
    df = pd.concat(rows).dropna().sort_values("value", ascending=False).reset_index(drop=True)
    df["rank"] = df.index + 1
    df["gdp_pc"] = df.geo_id.map(_GDP_PC)
    df["name"] = df.geo_id.map(_COUNTRY_NAME).fillna(df.geo_id)
    return df
_anth_pc = _anthropic_percapita()
if _anth_pc is not None:
    _anth_pc.to_csv(os.path.join(DATA, "anthropic_usage_percapita.csv"), index=False)
    _uk = _anth_pc[_anth_pc.geo_id == "GBR"]
    _n_gdp = int(_anth_pc.gdp_pc.notna().sum())
    print(f"  Anthropic per-capita: {len(_anth_pc)} countries; GDP joined for {_n_gdp}; UK rank "
          f"{int(_uk['rank'].iloc[0])}/{len(_anth_pc)} (index {_uk.value.iloc[0]:.2f})")
else:
    print("  Anthropic per-capita: release zip not found — skipped")

# ---------------------------------------------------------------- 2d. ENTERPRISE SPEND (Stripe UK)
# The Stripe AI Index (Ernie Tedeschi, Stripe Economics, Nov 2026) tracks weekly pay-ins volume for
# ~20,000 AI-native businesses, with a US / EU / UK split — the only transaction-based AI revenue
# barometer with a UK cut. Stripe reports UK AI application companies earn ~15x less than US peers
# in aggregate, and that UK AI-native firm growth leads traditional SaaS. This is a spend/revenue
# signal (what firms actually pay for), complementing survey adoption (what firms say they use).
stripe_ai = pd.DataFrame({
    "metric":   ["AI-native revenue growth (52w, aggregate)", "AI-native revenue growth (52w, median)",
                 "Traditional SaaS growth (52w, aggregate)", "UK vs US AI-app aggregate revenue"],
    "value":    [103, 41, 33, 1/15],
    "display":  ["+103%", "+41%", "+33%", "~1/15 of US"],
    "source":   ["Stripe AI Index (Nov 2026)"]*4,
})
stripe_ai.to_csv(os.path.join(DATA,"stripe_ai_uk.csv"), index=False)

# ---------------------------------------------------------------- 3. FINANCIAL SERVICES: BoE/FCA
boe_fs = pd.DataFrame({
    "year":[2019,2022,2024],
    "currently_using_pct":[None,58,75],      # 2019 reported 'using or developing'
    "using_or_developing_pct":[67,72,None],
    "planning_pct":[None,14,10],
})
boe_fs.to_csv(os.path.join(DATA,"boe_financial_services.csv"), index=False)

# ---------------------------------------------------------------- 4. CROSS-COUNTRY: Yotzov et al. (NBER w34836)
xcountry = pd.DataFrame({
    "country":["United States","United Kingdom","Germany","Australia"],
    "any_ai_pct":[78,71,65,59],
    "text_gen_pct":[54,33,46,30],
    "data_ml_pct":[37,33,21,22],
    "robotics_pct":[13,14,4,7],
})
xcountry.to_csv(os.path.join(DATA,"crosscountry_firm_adoption.csv"), index=False)
print("  Curated (no auto-parsable feed): Ofcom adults, BoE/FCA financial services, DMP survey comparison, Stripe AI Index")

# ================================================================ CHARTS
def _x(dates): return pd.to_datetime([d+"-01" for d in dates])

# Chart 1: firm adoption over time
fig, ax = plt.subplots(figsize=(8,4.5))
ax.plot(_x(bics.date), bics.headline_all_pct, "o-", lw=2, label="ONS BICS headline (all firms)")
ax.plot(_x(bics.date), bics.adhoc_using_pct, "s--", lw=1.6, color="#888", label="BICS/DSIT ad-hoc (consistent definition)")
ax.plot(_x([d for d,v in zip(bics.date,bics.headline_250plus_pct) if v]),
        [v for v in bics.headline_250plus_pct if v], "^:", lw=1.6, color="#c44", label="Large firms (250+)")
ax.axvline(pd.Timestamp("2022-11-01"), color="k", lw=0.8, ls=":"); ax.text(pd.Timestamp("2022-11-15"), 5, "ChatGPT", rotation=90, va="bottom", fontsize=8)
ax.yaxis.set_major_formatter(PercentFormatter()); ax.set_ylim(0,50)
ax.set_title("UK firm AI adoption is climbing steadily", fontweight="bold")
ax.set_ylabel("% of businesses using AI"); ax.legend(fontsize=8, frameon=False)
fig.text(0.01,0.01,"Source: ONS Business Insights and Conditions Survey (BICS), Sep 2023-Dec 2025", fontsize=7, color="#666")
fig.tight_layout(rect=(0,0.03,1,1)); fig.savefig(os.path.join(CHARTS,"1_firm_adoption_timeseries.png")); plt.close(fig)

# Chart 2: individual adoption
fig, ax = plt.subplots(figsize=(7,4.2))
ind = individual.dropna(subset=["ofcom_adults_used_ai_pct"])
ax.plot(_x(ind.date), ind.ofcom_adults_used_ai_pct, "o-", lw=2.2, color="#2a6")
for d,v in zip(ind.date, ind.ofcom_adults_used_ai_pct): ax.annotate(f"{v:.0f}%",(_x([d])[0],v),textcoords="offset points",xytext=(0,8),ha="center",fontsize=9)
ax.yaxis.set_major_formatter(PercentFormatter()); ax.set_ylim(0,65)
ax.set_title("UK adults using AI tools: 31% → 54% in two years", fontweight="bold")
ax.set_ylabel("% of UK adults / internet users")
fig.text(0.01,0.01,"Source: Ofcom Online Nation & Adults' Media Use and Attitudes, 2023-2025", fontsize=7, color="#666")
fig.tight_layout(rect=(0,0.03,1,1)); fig.savefig(os.path.join(CHARTS,"2_individual_adoption_timeseries.png")); plt.close(fig)

# Chart 3: firm adoption by sector (latest vs first wave)
fig, ax = plt.subplots(figsize=(8,4.5))
secs = [c for c in bics_sector.columns if c!="date"]
first, last = bics_sector.iloc[0], bics_sector.iloc[-1]
order = sorted(secs, key=lambda s: last[s])
y = range(len(order))
ax.barh(y, [last[s] for s in order], color="#36c", label="Dec 2025")
ax.barh(y, [first[s] for s in order], color="#bcd", height=0.45, label="Sep 2023")
ax.set_yticks(list(y)); ax.set_yticklabels(order, fontsize=9)
ax.xaxis.set_major_formatter(PercentFormatter())
ax.set_title("AI adoption by sector — broad-based gains", fontweight="bold")
ax.legend(fontsize=8, frameon=False)
fig.text(0.01,0.01,"Source: ONS BICS / DSIT AI adoption ad-hoc tables (waves 92-147)", fontsize=7, color="#666")
fig.tight_layout(rect=(0,0.03,1,1)); fig.savefig(os.path.join(CHARTS,"3_firm_adoption_by_sector.png")); plt.close(fig)

# Chart 4: cross-country
fig, ax = plt.subplots(figsize=(7,4.2))
ax.bar(xcountry.country, xcountry.any_ai_pct, color=["#36c" if c=="United Kingdom" else "#bbb" for c in xcountry.country])
for i,v in enumerate(xcountry.any_ai_pct): ax.text(i,v+1,f"{v}%",ha="center",fontsize=9)
ax.yaxis.set_major_formatter(PercentFormatter()); ax.set_ylim(0,90)
ax.set_title("Firm AI adoption: UK vs peers (any AI)", fontweight="bold"); ax.set_ylabel("% of firms")
fig.text(0.01,0.01,"Source: Yotzov et al., 'Firm Data on AI', NBER w34836 (2026); UK via BoE Decision Maker Panel", fontsize=7, color="#666")
fig.tight_layout(rect=(0,0.03,1,1)); fig.savefig(os.path.join(CHARTS,"4_crosscountry_firm_adoption.png")); plt.close(fig)

# Chart 5: UK survey comparison (the number moves with the question)
fig, ax = plt.subplots(figsize=(8,4.4))
sc = survey_compare.sort_values("firm_pct")
cols = ["#36c" if s=="ONS BICS" else "#c77" if "Decision Maker" in s else "#bbc"
        for s in sc.survey]
ax.barh(sc.survey, sc.firm_pct, color=cols)
for i,(v,b) in enumerate(zip(sc.firm_pct, sc.basis)):
    ax.text(v+1, i, f"{v:.0f}%  · {b}", va="center", fontsize=7.5, color="#444")
ax.xaxis.set_major_formatter(PercentFormatter()); ax.set_xlim(0,100)
ax.set_title("UK firm AI adoption depends on who you ask", fontweight="bold")
ax.set_xlabel("% of firms using AI (latest wave each)")
fig.text(0.01,0.01,"Sources: ONS BICS, BoE Decision Maker Panel, DSIT, Lloyds, BCC. Definitions differ — not directly comparable.", fontsize=7, color="#666")
fig.tight_layout(rect=(0,0.03,1,1)); fig.savefig(os.path.join(CHARTS,"5_survey_comparison.png")); plt.close(fig)

print("Adoption Monitor built:")
print("  CSVs   ->", DATA)
print("  charts ->", CHARTS)
for f in sorted(os.listdir(CHARTS)): print("    -", f)
