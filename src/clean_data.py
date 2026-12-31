"""Clean the raw files from fetch_data.py.  Run: python src/clean_data.py"""
import re
from pathlib import Path

import pandas as pd

DATA_DIR = Path(__file__).resolve().parent.parent / "data"

# Manufacturer names are typed by hand, so one company appears many ways.
MAKER_ALIASES = {
    "COVIDIEN MEDICAL PRODUCTS": "COVIDIEN",
    "TYCO HEALTHCARE KENDALL": "COVIDIEN",   # Kendall became part of Covidien
    "MEDLINE": "MEDLINE INDUSTRIES",
    "MEDLINEINDUSTRIES": "MEDLINE INDUSTRIES",
    "CARDINAL HEALTH 200": "CARDINAL HEALTH",
    "CARDINAL HEALTH200 LCC": "CARDINAL HEALTH",
    "ARJO SUZHOU": "ARJO",
    "ARJOHUNTLEIGH AB": "ARJO",
    "ARJOHUNTLEIGH POLSKA SP Z O O": "ARJO",
    "ARJOHUNTLEIGH POLSKA SP ZO O": "ARJO",
    "TACTILE SYSTEMS TECHNOLOGY DBA TACTILE MEDICAL": "TACTILE MEDICAL",
    "TACTILE SYSTEMS TECHNOLOGY": "TACTILE MEDICAL",
    "TACTILE MEDICAL TECHNOLOGY": "TACTILE MEDICAL",
    "DJO GLOBAL DJO": "DJO",
    "UNK": "UNKNOWN",
}


def clean_maker(name) -> str:
    if not isinstance(name, str) or not name.strip():
        return "UNKNOWN"
    n = name.upper()
    n = re.sub(r"[^A-Z0-9 ]", " ", n)              # drop punctuation
    n = re.sub(r"\b(INC|LLC|LP|LTD|CO|CORP|CORPORATION)\b", " ", n)
    n = re.sub(r"\s+", " ", n).strip()
    return MAKER_ALIASES.get(n, n)


def clean_reports(raw: pd.DataFrame) -> pd.DataFrame:
    df = raw.copy()
    df = df.drop_duplicates(subset="mdr_report_key")
    for col in ["date_received", "date_of_event"]:
        df[col] = pd.to_datetime(df[col], format="%Y%m%d", errors="coerce")
    df["month"] = df["date_received"].dt.to_period("M").dt.to_timestamp()
    df["year"] = df["date_received"].dt.year
    df["manufacturer_clean"] = df["manufacturer"].map(clean_maker)
    df["event_type"] = df["event_type"].replace({"": "Not reported"}).fillna("Not reported")
    df["event_text"] = df["event_text"].fillna("")
    df["days_to_report"] = (df["date_received"] - df["date_of_event"]).dt.days
    return df


def clean_daily(daily: pd.DataFrame) -> pd.DataFrame:
    df = daily.copy()
    df["date"] = pd.to_datetime(df["date"].astype(str), format="%Y%m%d")
    df["month"] = df["date"].dt.to_period("M").dt.to_timestamp()
    return df.groupby(["product_code", "month"], as_index=False)["count"].sum()


def main() -> None:
    raw = pd.read_parquet(DATA_DIR / "compression_reports_raw.parquet")
    clean_reports(raw).to_parquet(DATA_DIR / "compression_reports.parquet", index=False)
    daily = pd.read_parquet(DATA_DIR / "daily_counts.parquet")
    clean_daily(daily).to_parquet(DATA_DIR / "monthly_counts.parquet", index=False)
    print("Cleaned files saved.")


if __name__ == "__main__":
    main()