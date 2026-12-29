"""Download FDA device adverse event (MAUDE) data from openFDA.

Run from the repo root:  python src/fetch_data.py
Writes small Parquet files into data/ that the Streamlit app reads.
"""
import os
import sys
import time
from pathlib import Path

import pandas as pd
import requests

sys.path.append(str(Path(__file__).resolve().parent))
from config import ALL_CODES, BASE_URL, END_DATE, START_DATE  # noqa: E402

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
API_KEY = os.environ.get("OPENFDA_API_KEY", "")
SESSION = requests.Session()


def _get(search: str, **params) -> dict:
    """Call openFDA once. Returns {} when nothing matches (openFDA answers 404)."""
    query = {"search": search, **params}
    if API_KEY:
        query = {"api_key": API_KEY, **query}
    # openFDA reads '+' as a space, so build the query string by hand.
    qs = "&".join(f"{k}={str(v).replace(' ', '+')}" for k, v in query.items())
    for attempt in range(3):
        resp = SESSION.get(f"{BASE_URL}?{qs}", timeout=60)
        if resp.status_code == 404:
            return {}
        if resp.status_code == 429:          # too many requests: wait, retry
            time.sleep(5 * (attempt + 1))
            continue
        resp.raise_for_status()
        return resp.json()
    resp.raise_for_status()
    return {}


def date_filter(start: str = START_DATE, end: str = END_DATE) -> str:
    return f"date_received:[{start} TO {end}]"


def code_filter(code: str) -> str:
    return f"device.device_report_product_code:{code}"


def fetch_counts(search: str, field: str, limit: int = 999) -> pd.DataFrame:
    """A count query: openFDA does the grouping and returns (term, count) rows."""
    data = _get(search, count=field, limit=limit)
    return pd.DataFrame(data.get("results", []))


def fetch_records(search: str, max_records: int = 5000, page_size: int = 999) -> list:
    """Download full reports, page by page (skip can go up to 25,000)."""
    records, skip = [], 0
    while skip < max_records:
        data = _get(search, limit=page_size, skip=skip)
        batch = data.get("results", [])
        records.extend(batch)
        total = data.get("meta", {}).get("results", {}).get("total", 0)
        skip += page_size
        if not batch or skip >= total:
            break
        time.sleep(0.3)                      # be polite to the API
    return records


def _event_text(mdr_text: list) -> str:
    for item in mdr_text or []:
        if item.get("text_type_code") == "Description of Event or Problem":
            return item.get("text", "")
    return ""


def flatten(record: dict) -> dict:
    """Turn one nested report into one flat row (first device listed)."""
    device = (record.get("device") or [{}])[0]
    patients = record.get("patient") or []
    patient_problems = sorted({p for pt in patients for p in (pt.get("patient_problems") or [])})
    return {
        "report_number": record.get("report_number"),
        "mdr_report_key": record.get("mdr_report_key"),
        "date_received": record.get("date_received"),
        "date_of_event": record.get("date_of_event"),
        "event_type": record.get("event_type"),
        "event_location": record.get("event_location"),
        "report_source": record.get("report_source_code"),
        "product_code": device.get("device_report_product_code"),
        "device_name": (device.get("openfda") or {}).get("device_name"),
        "brand_name": device.get("brand_name"),
        "generic_name": device.get("generic_name"),
        "manufacturer": device.get("manufacturer_d_name"),
        "product_problems": "; ".join(record.get("product_problems") or []),
        "patient_problems": "; ".join(patient_problems),
        "event_text": _event_text(record.get("mdr_text")),
    }


def main() -> None:
    DATA_DIR.mkdir(exist_ok=True)
    dates = date_filter()

    # 1. Count queries for every product code.
    trend_frames, type_frames, maker_frames, problem_frames = [], [], [], []
    for code in ALL_CODES:
        search = f"{code_filter(code)} AND {dates}"
        t = fetch_counts(search, "date_received")
        if not t.empty:
            trend_frames.append(t.rename(columns={"time": "date"}).assign(product_code=code))
        for field, frames in [
            ("event_type.exact", type_frames),
            ("device.manufacturer_d_name.exact", maker_frames),
            ("product_problems.exact", problem_frames),
        ]:
            df = fetch_counts(search, field, limit=25)
            if not df.empty:
                frames.append(df.assign(product_code=code))
        print(f"{code}: counts done")
        time.sleep(0.3)

    pd.concat(trend_frames).to_parquet(DATA_DIR / "daily_counts.parquet", index=False)
    pd.concat(type_frames).to_parquet(DATA_DIR / "event_types.parquet", index=False)
    pd.concat(maker_frames).to_parquet(DATA_DIR / "manufacturers.parquet", index=False)
    pd.concat(problem_frames).to_parquet(DATA_DIR / "product_problems.parquet", index=False)

    # 2. Full reports for the small compression therapy group (JOW + IRP).
    rows = []
    for code in ["JOW", "IRP"]:
        recs = fetch_records(f"{code_filter(code)} AND {dates}", max_records=10000)
        rows.extend(flatten(r) for r in recs)
        print(f"{code}: {len(recs)} full reports")
    pd.DataFrame(rows).to_parquet(DATA_DIR / "compression_reports_raw.parquet", index=False)
    print("Saved files to", DATA_DIR)


if __name__ == "__main__":
    main()