"""Canaries (HMRC RTI) — employment and churn from administrative payroll data.

Replaces the survey-based LFS pipeline for routine refreshes. The ONS/HMRC Pay As You Earn Real
Time Information (PAYE RTI) reference tables are a monthly administrative census of ~30m UK
payrolled employees (tax records, not a survey) -> no response bias, no attrition, no manual
UK Data Service download. They run July 2014 -> latest month.

Three outputs:
  1. SECTOR EXPOSURE employment index. RTI gives payrolled employees by industry section; we group
     sections by AI exposure and compare high- vs low-exposure sectors over time. (RTI does NOT cross
     age with industry, so we cannot slice young x sector here — the age cut is a separate national
     series below.)
  2. AGE cut. Payrolled employment by age band nationally, young (18-24) vs all ages.
  3. HIRING GATE + LOW HIRE / LOW FIRE. RTI employee flows give gross monthly hires (inflows) and
     separations (outflows) since Jan 2017 — the churn-freeze test.

Exposure grouping: RTI industry sections are mapped to a coarse AI-exposure class by the average
ILO 2025 GenAI exposure of the 4-digit SOC occupations that dominate each section (see REF crosswalk
via the SOC2020 major-group composition). We use a transparent, hand-audited mapping rather than a
weighted crosswalk because RTI publishes at section (1-digit SIC) level only.

Run: python src/canaries_rti.py  ->  data/canaries/canaries_rti_*.csv, charts/canaries/*.png
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pandas as pd, numpy as np, matplotlib.pyplot as plt
import sources

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data", "canaries"); CHARTS = os.path.join(ROOT, "charts", "canaries")
os.makedirs(DATA, exist_ok=True); os.makedirs(CHARTS, exist_ok=True)
plt.rcParams.update({"figure.dpi": 130, "font.size": 10, "axes.spines.top": False, "axes.spines.right": False})

BASE = pd.Timestamp("2022-10-01")   # eve of ChatGPT (Nov 2022)

# SIC section -> AI-exposure class (high = knowledge/desk work AI can do; low = physical/in-person).
# Hand-audited from the ILO 2025 GenAI index (mean GPT-4o automation score) of the SOC major groups
# that dominate each section. 'high' sections are where the Stanford canary mechanism should bite.
EXPOSURE = {
    "Information and communication": "high",
    "Professional, scientific and technical": "high",
    "Finance and insurance": "high",
    "Real estate": "high",
    "Administrative and support services": "high",
    "Education": "mid",
    "Public administration and defence; social security": "mid",
    "Health and social work": "mid",
    "Wholesale and retail; repair of motor vehicles": "low",
    "Manufacturing": "low",
    "Construction": "low",
    "Accommodation and food service activities": "low",
    "Transportation and storage": "low",
    "Arts, entertainment and recreation": "low",
    "Other service activities": "low",
    "Agriculture, forestry and fishing": "low",
    "Mining and quarrying": "low",
    "Energy production and supply": "low",
    "Water supply, sewerage and waste": "low",
}

# ---------------------------------------------------------------- 1. EXPOSURE (sector totals)
# RTI publishes at SIC section (1-digit) level, so we track ALL-AGE payrolled employment in
# high-exposure sections vs low-exposure sections directly (no age cross — RTI does not cross age
# with industry). This is the sectoral canary: are AI-exposed sectors shedding payroll vs others?
def build_exposure():
    ind = sources.rti_payrolled_by_industry()
    ind = ind[ind.industry != "UK"].copy()
    ind["expo"] = ind.industry.map(EXPOSURE)
    unmapped = sorted(ind[ind.expo.isna() & (ind.industry != "Households and Extraterritorial")].industry.unique())
    if unmapped:
        print(f"  ! RTI sections not in the exposure map (dropped): {unmapped}")
    ind = ind.dropna(subset=["expo"])
    cls = ind.groupby(["date", "expo"]).value.sum().unstack("expo").sort_index()
    for c in ("high", "low"):
        if c not in cls.columns:
            raise RuntimeError(f"RTI exposure grouping missing '{c}' class — check EXPOSURE map")
    cls = cls.dropna(subset=["high", "low"])
    # drop any partial forward quarter (RTI lags ~1 month, so the final quarter is often 1 month)
    q = cls.resample("QE").last()
    counts = cls.resample("QE").count()
    q = q[counts["high"] >= 2].dropna(how="all")
    roll = q.rolling(4, min_periods=2).mean()
    idx = pd.DataFrame(index=roll.index)
    for col, label in [("high", "high_exposure"), ("low", "low_exposure")]:
        base = roll.loc[roll.index <= BASE, col].iloc[-1]
        idx[label] = roll[col] / base * 100
    idx.index.name = "date"; idx = idx.reset_index()
    idx["gap"] = idx["high_exposure"] - idx["low_exposure"]
    idx.to_csv(os.path.join(DATA, "canaries_rti_exposure.csv"), index=False)

    # Tercile aggregation (data-driven from LFS high-exposure job concentration)
    tercile_map = {
        "Finance and insurance": "high_tercile",
        "Information and communication": "high_tercile",
        "Professional, scientific and technical": "high_tercile",
        "Public administration and defence; social security": "mid_tercile",
        "Real estate": "mid_tercile",
        "Administrative and support services": "mid_tercile",
        "Energy production and supply": "mid_tercile",
        "Education": "mid_tercile",
        "Arts, entertainment and recreation": "mid_tercile",
        "Wholesale and retail; repair of motor vehicles": "low_tercile",
        "Manufacturing": "low_tercile",
        "Health and social work": "low_tercile",
        "Construction": "low_tercile",
        "Accommodation and food service activities": "low_tercile",
        "Transportation and storage": "low_tercile",
        "Other service activities": "low_tercile",
        "Agriculture, forestry and fishing": "low_tercile",
        "Mining and quarrying": "low_tercile",
        "Water supply, sewerage and waste": "low_tercile",
    }
    ind_t = ind.copy()
    ind_t["tercile"] = ind_t.industry.map(tercile_map)
    p_all = ind_t.pivot(index="date", columns="industry", values="value")
    g_t = ind_t.dropna(subset=["tercile"]).groupby(["date", "tercile"]).value.sum().unstack("tercile").sort_index()
    g_t["tech"] = p_all["Information and communication"]
    q_t = g_t.resample("QE").last()
    counts_t = g_t.resample("QE").count()
    q_t = q_t[counts_t.iloc[:, 0] >= 2].dropna(how="all")
    roll_t = q_t.rolling(4, min_periods=2).mean()
    base_t = roll_t.loc[roll_t.index <= BASE].iloc[-1]
    idx_t = (roll_t / base_t * 100).reset_index()
    idx_t.to_csv(os.path.join(DATA, "canaries_rti_terciles.csv"), index=False)

    return idx


# ---------------------------------------------------------------- 1b. AGE (national totals)
def build_age():
    age = sources.rti_payrolled_by_age().set_index("date").sort_index()
    q = age.resample("QE").last().dropna(how="all")
    roll = q.rolling(4, min_periods=2).mean()
    idx = pd.DataFrame(index=roll.index)
    for col, label in [("18 to 24", "young_18_24"), ("25 to 34", "age_25_34"),
                       ("35 to 49", "age_35_49"), ("UK", "all_ages")]:
        base = roll.loc[roll.index <= BASE, col].iloc[-1]
        idx[label] = roll[col] / base * 100
    idx.index.name = "date"; idx = idx.reset_index()
    idx.to_csv(os.path.join(DATA, "canaries_rti_age.csv"), index=False)
    return idx


# ---------------------------------------------------------------- 2. HIRING GATE + 3. CHURN (flows)
def build_flows():
    f = sources.rti_flows().dropna(subset=["inflows", "outflows"])
    f["churn"] = f.inflows + f.outflows                       # gross monthly reallocation
    f["hire_rate"] = f.inflows                                # month-level hires (levels, thousands)
    out = f[["date", "inflows", "outflows", "net", "churn"]].copy()
    out.to_csv(os.path.join(DATA, "canaries_rti_flows.csv"), index=False)
    return out


def main():
    print("Canaries RTI (HMRC administrative payroll, no UKDS download):")
    expo = build_exposure()
    le = expo.dropna().iloc[-1]
    print(f"  exposure: {expo.date.min().date()}..{expo.date.max().date()}")
    print(f"    high-exposure sectors vs 2022Q4=100: {le['high_exposure']-100:+.1f}%")
    print(f"    low-exposure sectors  vs 2022Q4=100: {le['low_exposure']-100:+.1f}%")
    print(f"    gap (high - low):                    {le['gap']:+.1f} index pts")

    age = build_age()
    la = age.dropna().iloc[-1]
    print(f"  age (national):")
    print(f"    young 18-24 vs 2022Q4=100: {la['young_18_24']-100:+.1f}%   (all ages {la['all_ages']-100:+.1f}%)")

    flows = build_flows()
    pre = flows[flows.date <= BASE].tail(12)   # 12 months to Oct 2022
    now = flows.tail(12)                        # latest 12 months
    print(f"  churn (gross hires+separations/mo): {pre.churn.mean():,.0f} (pre) -> {now.churn.mean():,.0f} (now) "
          f"= {(now.churn.mean()/pre.churn.mean()-1)*100:+.1f}%")
    print(f"    hires/mo {pre.inflows.mean():,.0f} -> {now.inflows.mean():,.0f} ({(now.inflows.mean()/pre.inflows.mean()-1)*100:+.1f}%)")
    print(f"    seps/mo  {pre.outflows.mean():,.0f} -> {now.outflows.mean():,.0f} ({(now.outflows.mean()/pre.outflows.mean()-1)*100:+.1f}%)")

    # ---- chart: payrolled employment, high- vs low-exposure sectors (RTI) ----
    fig, axp = plt.subplots(figsize=(8.5, 4.7))
    axp.plot(expo.date, expo.high_exposure, "o-", lw=2.4, color="#c0392b", label="High-exposure sectors (tech, professional, finance)")
    axp.plot(expo.date, expo.low_exposure, "o-", lw=2.4, color="#2a6", label="Low-exposure sectors (retail, hospitality, manufacturing)")
    axp.axhline(100, color="#999", lw=0.8, ls="--")
    axp.axvline(pd.Timestamp("2022-11-01"), color="#999", lw=0.8, ls=":")
    axp.set_title("Canaries (HMRC RTI): payrolled employment by sector AI-exposure", fontweight="bold")
    axp.set_ylabel("Employment index (2022 Q4 = 100)")
    axp.legend(fontsize=9, frameon=False)
    fig.text(0.01, 0.01, "Source: ONS/HMRC Pay As You Earn RTI, administrative payroll census (Jul 2014-Oct 2026), 4q rolling.", fontsize=7, color="#666")
    fig.tight_layout(rect=(0, 0.03, 1, 1)); fig.savefig(os.path.join(CHARTS, "4_rti_exposure.png")); plt.close(fig)

    # ---- chart: the low-hire / low-fire churn freeze ----
    fig, axf = plt.subplots(figsize=(8.5, 4.7))
    axf.plot(flows.date, flows.inflows.rolling(12, min_periods=6).mean(), lw=2.4, color="#c0392b", label="Gross hires (inflows)")
    axf.plot(flows.date, flows.outflows.rolling(12, min_periods=6).mean(), lw=2.4, color="#2a6", label="Separations (outflows)")
    axf.axvline(pd.Timestamp("2022-11-01"), color="#999", lw=0.8, ls=":")
    axf.text(pd.Timestamp("2022-11-15"), axf.get_ylim()[0], "ChatGPT", rotation=90, va="bottom", fontsize=8, color="#666")
    axf.set_title("The churn freeze: UK monthly hires vs separations (12m avg)", fontweight="bold")
    axf.set_ylabel("Payrolled employees per month")
    axf.legend(fontsize=9, frameon=False)
    fig.text(0.01, 0.01, "Source: ONS/HMRC PAYE RTI employee flows (Jan 2017-Oct 2026), seasonally adjusted.", fontsize=7, color="#666")
    fig.tight_layout(rect=(0, 0.03, 1, 1)); fig.savefig(os.path.join(CHARTS, "5_rti_churn.png")); plt.close(fig)
    print("  charts -> 4_rti_exposure.png, 5_rti_churn.png")

    # ---- chart: exposure synthesis (ILO theoretical vs Anthropic observed automation) ----
    syn_path = os.path.join(ROOT, "reference", "exposure_synthesis.csv")
    if os.path.exists(syn_path):
        syn = pd.read_csv(syn_path).dropna(subset=["ilo_exposure", "aei_automation"])
        fig, axs = plt.subplots(figsize=(8.5, 5))
        axs.scatter(syn.ilo_exposure, syn.aei_automation, s=60, color="#0e7c86", zorder=3)
        for _, r in syn.iterrows():
            axs.annotate(r.major_name, (r.ilo_exposure, r.aei_automation),
                         textcoords="offset points", xytext=(6, 3), fontsize=8.5, color="#33475b")
        axs.plot([0, 0.6], [0, 0.6], color="#bbb", lw=1, ls="--", zorder=1)
        axs.set_xlabel("ILO 2025 theoretical exposure (mean GPT-4o score)")
        axs.set_ylabel("Anthropic AEI observed automation share")
        axs.set_title("Theoretical exposure vs observed AI use, by occupation group", fontweight="bold")
        fig.text(0.01, 0.01, "Sources: ILO 2025 GenAI index (theory) vs Anthropic Economic Index (observed Claude usage). Dashed line = theory = observation.", fontsize=7, color="#666")
        fig.tight_layout(rect=(0, 0.03, 1, 1)); fig.savefig(os.path.join(CHARTS, "6_exposure_synthesis.png")); plt.close(fig)
        print("  chart  -> 6_exposure_synthesis.png")


if __name__ == "__main__":
    main()
