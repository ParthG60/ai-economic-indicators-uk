"""OpenAI Signals — UK time series of ChatGPT usage from the OpenAI public release.

OpenAI publishes a monthly/quarterly public release of aggregate ChatGPT usage shares
("OpenAI Signals" v3.0, data dictionary v3.0). Sample: ~1m consumer ChatGPT messages/month,
July 2024 to September 2026, differentially private (epsilon=1). We extract the UK (country ==
"GB") cuts — monthly work-related share and the age gradient — to give a live observed-usage
time series that complements the survey-based adoption spine.

This is OBSERVED USAGE (what people actually ask ChatGPT), not stated adoption. It is a
complement to, not a substitute for, the ONS BICS / OPN survey series.

Run: python src/openai_signals.py  ->  data/adoption/openai_signals_uk.csv
"""
import os, sys, io, zipfile
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data", "adoption")
ZIP = os.path.join(ROOT, "data", "open_ai_data-download-csv.zip")
os.makedirs(DATA, exist_ok=True)

# age_group -> an ordered, readable label; the release uses 18-24 ... 65+.
AGE_COLS = ["share_18_24", "share_25_34", "share_35_44", "share_45_54", "share_55_64", "share_65plus"]
AGE_MAP = {"18-24": "share_18_24", "25-34": "share_25_34", "35-44": "share_35_44",
           "45-54": "share_45_54", "55-64": "share_55_64", "65+": "share_65plus"}


def _read(zf, name):
    with zf.open(name) as f:
        return pd.read_csv(f)


def build():
    with zipfile.ZipFile(ZIP) as zf:
        base = "public_release_csv/"

        # 1. UK monthly work-related share: what fraction of GB ChatGPT messages are work.
        wr = _read(zf, base + "share_of_messages_by_work_related_country_month.csv")
        gb = wr[(wr.country == "GB") & (wr.work_related == 1)][["month", "share_of_messages"]]
        gb = gb.rename(columns={"month": "date", "share_of_messages": "work_related_share"})
        gb["date"] = pd.to_datetime(gb.date); gb = gb.sort_values("date").reset_index(drop=True)

        # 2. UK monthly age gradient.
        ag = _read(zf, base + "share_of_messages_by_age_group_country_month.csv")
        ag = ag[ag.country == "GB"].copy()
        ag["date"] = pd.to_datetime(ag.month)
        age = ag.pivot_table(index="date", columns="age_group", values="share_of_messages").reset_index()
        age = age.rename(columns=AGE_MAP)
        for c in AGE_COLS:
            if c not in age.columns:
                age[c] = pd.NA

        out = gb.merge(age[["date"] + AGE_COLS], on="date", how="outer").sort_values("date")
    out = out.drop_duplicates(subset="date").reset_index(drop=True)
    return out.reset_index(drop=True)


def main():
    if not os.path.exists(ZIP):
        print("OpenAI Signals zip not found (data/open_ai_data-download-csv.zip) — skipping.")
        return
    df = build()
    df.to_csv(os.path.join(DATA, "openai_signals_uk.csv"), index=False)
    first = df.dropna(subset=["work_related_share"]).iloc[0]
    last = df.dropna(subset=["work_related_share"]).iloc[-1]
    print(f"OpenAI Signals UK: {len(df)} months ({df.date.min():%Y-%m}..{df.date.max():%Y-%m})")
    print(f"  work-related share of GB ChatGPT messages: {first.work_related_share*100:.1f}% "
          f"({first.date:%b-%Y}) -> {last.work_related_share*100:.1f}% ({last.date:%b-%Y})")
    print("  -> data/adoption/openai_signals_uk.csv")


if __name__ == "__main__":
    main()
