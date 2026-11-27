"""Canaries (LFS microdata) — the SIGNALLING hypothesis test, in detail.

The thesis (Spence 1973 signalling, applied to the AI shock): generative AI drove the marginal
cost of producing polished job-market signals (CVs, cover letters, take-home tests, portfolios)
toward zero. Employers can no longer cheaply verify a junior candidate's unobserved ability, so
they stop opening the entry door. The prediction is a HIRING FREEZE (low hire) and staff hoarding
(low fire), concentrated exactly where:

  (a) the candidate has NO verifiable prior track record  -> age cut. The penalty must live in
      first-job / graduate cohorts and vanish once a worker has 2+ years of verified tenure.
  (b) screening is DIGITAL and delivery is REMOTE        -> the signal can be faked and the output
      checked cheaply. On-site work needs in-person demonstration that an LLM cannot fake.
  (c) the work is AI-EXPOSED                             -> there is a substitute to hire for.

This module produces the four cuts that locate WHERE the mechanism holds vs breaks:

  canaries_lfs_sig_age.csv       — recent-hire index by fine AGE band x exposure quintile.
                                   Locates the age at which the freeze stops.
  canaries_lfs_sig_agegrad.csv   — change (ppt) in young-exposed employment by single-year age.
  canaries_lfs_sig_sector.csv    — recent-hire index by SECTOR (SIC section) x exposure.
  canaries_lfs_sig_remote.csv    — recent-hire index by WORK ARRANGEMENT (home vs on-site) x exposure.
                                   The smoking gun: does the freeze vanish on-site?

All indexed to 2022 Q4 = 100 (eve of ChatGPT), 4-quarter rolling, person weights (PWT*).
Local-only: requires the EUL LFS files in data/canaries/lfs/ (self-skips if absent).

Run: python src/canaries_lfs_signalling.py
"""
import glob, io, os, re, zipfile
import numpy as np
import pandas as pd
import sources

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LFS = os.path.join(ROOT, "data", "canaries", "lfs")
OUT = os.path.join(ROOT, "data", "canaries")
QUINT = os.path.join(OUT, "occupation_exposure_quintiles.csv")

CAL = {"jm": 1, "aj": 2, "js": 3, "od": 4}
QE = {1: (3, 31), 2: (6, 30), 3: (9, 30), 4: (12, 31)}
BASE = pd.Timestamp(2022, 12, 31)
RECENT = {1, 2, 3}                       # EMPLEN < 12 months = hired in the last year
HOME_CODE = 1                            # HOME==1 = mainly works from own home

# SIC 2007 section letter -> readable name (used for the sector cut).
def _open(path):
    z = zipfile.ZipFile(path)
    inner = [n for n in z.namelist() if n.lower().endswith(".dta")][0]
    return io.BytesIO(z.open(inner).read()), os.path.basename(inner)


def load():
    """Load LFS person files with age, SOC, industry section, WFH, tenure, weight."""
    qmap = pd.read_csv(QUINT).rename(columns={"Unnamed: 0": "soc"})
    qmap = qmap.assign(soc=lambda d: d.soc.astype(int)).set_index("soc")["quintile"]
    want = {"soc": "SOC20M", "age": "AGE", "ilo": "ILODEFR", "emplen": "EMPLEN",
            "sec": "INDS07M", "home": "HOME"}
    parts = []
    for f in sorted(glob.glob(os.path.join(LFS, "*.zip")) + glob.glob(os.path.join(LFS, "*.dta"))):
        buf, inner = _open(f) if f.lower().endswith(".zip") else (io.BytesIO(open(f, "rb").read()), os.path.basename(f))
        m = re.search(r"lfsp_([a-z]{2})(\d{2})", inner.lower())
        if not m or m.group(1) not in CAL:
            continue
        up = {c.upper(): c for c in pd.io.stata.StataReader(buf).variable_labels().keys()}
        cols, names = [], {}
        for k, p in want.items():
            h = up.get(p) or next((up[c] for c in sorted(up) if c.startswith(p)), None)
            if h and h not in names:
                cols.append(h); names[h] = k
        pw = next((up[c] for c in sorted(up) if c.upper().startswith("PWT")), None)
        if pw and pw not in names:
            cols.append(pw); names[pw] = "wt"
        buf.seek(0)
        d = pd.read_stata(buf, columns=list(dict.fromkeys(cols)), convert_categoricals=False).rename(columns=names)
        for c in ("soc", "age", "ilo", "wt", "emplen", "home"):
            d[c] = pd.to_numeric(d.get(c), errors="coerce")
        d = d[d.ilo == 1].dropna(subset=["soc", "age", "wt"])
        d["soc"] = d.soc.astype(int)
        d["quintile"] = d.soc.map(qmap)
        d["recent"] = d.emplen.isin(RECENT)
        d["remote"] = (pd.to_numeric(d.home, errors="coerce") == HOME_CODE).astype(int)
        d["section"] = _section_name(d.sec)
        d["date"] = pd.Timestamp(int("20" + m.group(2)), *QE[CAL[m.group(1)]])
        parts.append(d.dropna(subset=["quintile"])[
            ["date", "soc", "quintile", "age", "section", "remote", "recent", "wt"]])
    return pd.concat(parts, ignore_index=True) if parts else pd.DataFrame()


# LFS INDS07M is a numeric section code 1..21 (SIC 2007 sections A..U). Map to letters + names.
_SEC_LETTER = {i: l for i, l in enumerate("ABCDEFGHIJKLMNOPQRSTU", start=1)}
SECTION = {
    "A": "Agriculture", "B": "Mining", "C": "Manufacturing", "D": "Energy",
    "E": "Water & waste", "F": "Construction", "G": "Wholesale & retail",
    "H": "Transport & storage", "I": "Accommodation & food", "J": "Information & comms",
    "K": "Finance & insurance", "L": "Real estate", "M": "Professional & technical",
    "N": "Administrative & support", "O": "Public admin", "P": "Education",
    "Q": "Health & social work", "R": "Arts & recreation", "S": "Other services",
    "T": "Households", "U": "Extraterritorial",
}


def _section_name(sec):
    """Map numeric LFS section code (1..21) to a section letter; missing/other -> None."""
    s = pd.to_numeric(sec, errors="coerce")
    return s.round().map(_SEC_LETTER)


def index_by(d, keys):
    """4Q-rolling weighted headcount by a key tuple, indexed to 2022 Q4 = 100."""
    lvl = d.groupby(["date"] + keys).wt.sum().unstack(keys).sort_index()
    roll = lvl.rolling(4, min_periods=2).mean()
    if BASE not in roll.index:
        raise RuntimeError(f"baseline quarter {BASE.date()} absent from the LFS panel — "
                           f"cannot index to the eve of ChatGPT (have {roll.index.min().date()}..{roll.index.max().date()})")
    base = roll.loc[BASE]
    return roll / base * 100


def _emit(df, path, rows):
    for date, r in df.iterrows():
        for col, val in r.items():
            if pd.notna(val):
                rows.append({"date": date.date(), "key": col, "idx": round(val, 2)})
    pd.DataFrame(rows).to_csv(path, index=False)
    print(f"  -> {os.path.basename(path)} ({len(rows)} rows)")


def test_age(d, min_avg_emp=5_000):
    """Recent-hire index by fine age band x exposure quintile — where does the freeze stop?
    Each band's average recent-hire headcount is recorded so thin bands can be read with caution."""
    print("\nSIGNALLING TEST 1 — age cut (recent hires, age x exposure):")
    bands = {"18-21": (18, 21), "22-25": (22, 25), "26-29": (26, 29),
             "30-34": (30, 34), "35-44": (35, 44), "45-59": (45, 59)}
    nq = d.date.nunique()
    rows = []
    for b, (lo, hi) in bands.items():
        sub = d[d.recent & (d.age >= lo) & (d.age <= hi)]
        idx = index_by(sub, ["quintile"])
        gap = idx[5].iloc[-1] - idx[1].iloc[-1]
        avg_emp = float(sub.wt.sum()) / nq if nq else 0.0
        print(f"  [{b}] recent hires vs 2022Q4:  Q5 {idx[5].iloc[-1]-100:+5.1f}%  "
              f"Q1 {idx[1].iloc[-1]-100:+5.1f}%  gap {gap:+5.1f} pts"
              f"{'  (small sample)' if avg_emp < min_avg_emp else ''}")
        for date, r in idx.iterrows():
            rows.append({"date": date.date(), "band": b, "Q1": round(r.get(1), 2),
                         "Q3": round(r.get(3), 2), "Q5": round(r.get(5), 2)})
    pd.DataFrame(rows).to_csv(os.path.join(OUT, "canaries_lfs_sig_age.csv"), index=False)
    print("  -> canaries_lfs_sig_age.csv")


def test_agegrad(d, min_avg_emp=10_000):
    """Single-year age gradient: young-exposed employment change, to pin the cut-off age.
    Single-year exposed-role cells are thin at the youngest ages, so flag any age whose average
    exposed-role headcount is below min_avg_emp — its single-year swing is survey noise."""
    print("\nSIGNALLING TEST 2 — single-year age gradient (exposed-role employment change):")
    q5 = d[(d.quintile == 5) & d.age.between(16, 34)]
    nq = q5.date.nunique()
    rows = []
    for a in range(16, 35):
        sub = q5[q5.age == a]
        lvl = sub.groupby("date").wt.sum().sort_index()
        roll = lvl.rolling(4, min_periods=2).mean()
        avg_emp = float(sub.wt.sum()) / nq if nq else 0.0
        try:
            chg = (roll.iloc[-1] / roll.loc[BASE] - 1) * 100
        except (IndexError, KeyError, ZeroDivisionError):
            chg = np.nan
        rows.append({"age": a, "chg_pct": round(chg, 1) if pd.notna(chg) else np.nan,
                     "avg_exposed_emp": int(avg_emp), "small_sample": bool(avg_emp < min_avg_emp)})
    df = pd.DataFrame(rows)
    df.to_csv(os.path.join(OUT, "canaries_lfs_sig_agegrad.csv"), index=False)
    for _, r in df.iterrows():
        if pd.notna(r.chg_pct):
            flag = "  (small sample)" if r.small_sample else ""
            print(f"  age {int(r.age):2d}: {r.chg_pct:+5.1f}%{flag}")
    print("  -> canaries_lfs_sig_agegrad.csv")


def test_sector(d, min_avg_emp=50_000):
    """Recent-hire index by SIC section, split high- vs low-exposure — where in the economy?
    Sections with a thin recent-hire sample (avg < min_avg_emp payrolled workers per quarter) are
    flagged small=True and excluded from the printed ranking — their index swings are survey noise."""
    print("\nSIGNALLING TEST 3 — sector cut (recent hires by SIC section):")
    sub = d[d.recent].dropna(subset=["section", "quintile"])
    idx = index_by(sub, ["section"])
    # exposure of each section = employment-weighted mean quintile of its workers
    wq = sub.groupby("section").apply(lambda g: np.average(g.quintile, weights=g.wt),
                                      include_groups=False)
    avg_emp = sub.groupby("section").wt.sum() / sub.date.nunique()   # avg recent-hire headcount/quarter
    rows = []
    for sec in idx.columns:
        chg = idx[sec].iloc[-1] - 100
        small = float(avg_emp.get(sec, 0)) < min_avg_emp
        rows.append({"section": sec, "section_name": SECTION.get(sec, sec),
                     "mean_quintile": round(float(wq.get(sec, np.nan)), 2),
                     "avg_recent_hires": int(avg_emp.get(sec, 0)),
                     "hire_chg_pct": round(chg, 1) if pd.notna(chg) else np.nan,
                     "small_sample": bool(small)})
    df = pd.DataFrame(rows).sort_values("mean_quintile", ascending=False)
    df.to_csv(os.path.join(OUT, "canaries_lfs_sig_sector.csv"), index=False)
    for _, r in df.iterrows():
        flag = "  (small sample — excluded)" if r.small_sample else ""
        print(f"  {r.section_name:<24} (mean Q {r.mean_quintile}): hires {r.hire_chg_pct:+.1f}%{flag}")
    print("  -> canaries_lfs_sig_sector.csv")


def test_remote(d):
    """Recent-hire index by work arrangement (home vs on-site) x exposure — the smoking gun."""
    print("\nSIGNALLING TEST 4 — work arrangement (recent hires, remote vs on-site x exposure):")
    rows = []
    for arr, lab in [(1, "remote"), (0, "onsite")]:
        sub = d[d.recent & (d.remote == arr)]
        idx = index_by(sub, ["quintile"])
        gap = idx[5].iloc[-1] - idx[1].iloc[-1]
        n_rec = int((sub.date == sub.date.max()).sum())     # records in the latest quarter
        n_q5 = int(((sub.date == sub.date.max()) & (sub.quintile == 5)).sum())
        print(f"  [{lab}] recent hires vs 2022Q4:  Q5 {idx[5].iloc[-1]-100:+5.1f}%  "
              f"Q1 {idx[1].iloc[-1]-100:+5.1f}%  gap {gap:+5.1f} pts  "
              f"(latest q: {n_rec:,} records, {n_q5:,} in Q5)")
        for date, r in idx.iterrows():
            rows.append({"date": date.date(), "arrangement": lab, "Q1": round(r.get(1), 2),
                         "Q5": round(r.get(5), 2)})
    pd.DataFrame(rows).to_csv(os.path.join(OUT, "canaries_lfs_sig_remote.csv"), index=False)
    print("  -> canaries_lfs_sig_remote.csv")


def main():
    d = load()
    if d.empty:
        print("No LFS microdata in data/canaries/lfs/ (EUL files are local-only). Skipping — "
              "committed CSVs kept.")
        return
    print(f"Loaded {d.date.nunique()} quarters ({d.date.min():%Y-%m}..{d.date.max():%Y-%m}); "
          f"{len(d):,} employed records, {int(d.recent.sum()):,} recent hires.\n")
    test_age(d)
    test_agegrad(d)
    test_sector(d)
    test_remote(d)
    print("\nWrote canaries_lfs_sig_{age,agegrad,sector,remote}.csv")


if __name__ == "__main__":
    main()
