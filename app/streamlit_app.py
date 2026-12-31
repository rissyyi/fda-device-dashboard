"""FDA Medical Device Malfunction Dashboard.  Run: streamlit run app/streamlit_app.py"""
import re
import sys
from pathlib import Path

import pandas as pd
import plotly.express as px
import requests
import streamlit as st

ROOT = Path(__file__).resolve().parent.parent
sys.path.append(str(ROOT / "src"))
from config import ALL_CODES, BASE_URL, DEVICE_GROUPS  # noqa: E402
from fetch_data import flatten  # noqa: E402

DATA = ROOT / "data"
CODE_LABELS = {code: f"{code}: {name}" for g in DEVICE_GROUPS.values() for code, name in g.items()}

st.set_page_config(page_title="FDA Device Malfunction Dashboard", layout="wide")


@st.cache_data
def load(name: str) -> pd.DataFrame:
    return pd.read_parquet(DATA / name)


monthly = load("monthly_counts.parquet")
types = load("event_types.parquet")
makers = load("manufacturers.parquet")
problems = load("product_problems.parquet")
reports = load("compression_reports.parquet")

# ---------- sidebar ----------
st.sidebar.title("Filters")
group = st.sidebar.selectbox("Device group", list(DEVICE_GROUPS))
codes = st.sidebar.multiselect(
    "Product codes", list(DEVICE_GROUPS[group]), default=list(DEVICE_GROUPS[group]),
    format_func=lambda c: CODE_LABELS[c],
)
st.sidebar.caption(
    "Data: FDA MAUDE via openFDA. Reports are unverified and cannot show that a "
    "device caused an event or how often problems happen. See the About tab."
)
if not codes:
    st.warning("Required: Pick at least one product code.")
    st.stop()

st.title("FDA Medical Device Malfunction Dashboard")
st.caption(f"Adverse event reports received by FDA, {monthly['month'].min():%b %Y} to {monthly['month'].max():%b %Y}")

tab_over, tab_makers, tab_comp, tab_reader, tab_about = st.tabs(
    ["Overview", "Devices and makers", "Compression therapy", "Report reader", "About the data"]
)

# ---------- Overview ----------
with tab_over:
    m = monthly[monthly["product_code"].isin(codes)]
    t = types[types["product_code"].isin(codes)].groupby("term", as_index=False)["count"].sum()
    total = int(t["count"].sum())
    malf = int(t.loc[t["term"] == "Malfunction", "count"].sum())
    inj = int(t.loc[t["term"] == "Injury", "count"].sum())
    c1, c2, c3 = st.columns(3)
    c1.metric("Reports", f"{total:,}")
    c2.metric("Malfunction reports", f"{malf:,}", f"{malf / total:.0%} of all" if total else None, delta_color="off")
    c3.metric("Injury reports", f"{inj:,}")

    fig = px.line(m, x="month", y="count", color="product_code",
                  labels={"month": "Month received", "count": "Reports", "product_code": "Product code"},
                  title="Reports received per month")
    st.plotly_chart(fig, width="stretch")
    st.caption("A rise can mean more devices in use or better reporting, not only more problems.")

    fig = px.bar(t.sort_values("count"), x="count", y="term", orientation="h",
                 labels={"count": "Reports", "term": "Event type"}, title="Reports by event type")
    st.plotly_chart(fig, width="stretch")

# ---------- Devices and makers ----------
with tab_makers:
    mk = makers[makers["product_code"].isin(codes)].groupby("term", as_index=False)["count"].sum()
    mk = mk.nlargest(10, "count").sort_values("count")
    fig = px.bar(mk, x="count", y="term", orientation="h",
                 labels={"count": "Reports", "term": "Manufacturer (as reported)"},
                 title="Top 10 manufacturers by number of reports")
    st.plotly_chart(fig, width="stretch")
    st.caption("More reports often means more devices sold, so this is not a ranking of safety.")

    pp = problems[problems["product_code"].isin(codes)].groupby("term", as_index=False)["count"].sum()
    pp = pp.nlargest(10, "count").sort_values("count")
    fig = px.bar(pp, x="count", y="term", orientation="h",
                 labels={"count": "Reports", "term": "Device problem"},
                 title="Most common device problems")
    st.plotly_chart(fig, width="stretch")

# ---------- Compression therapy ----------
with tab_comp:
    st.subheader("Pneumatic compression devices (product codes JOW and IRP)")
    st.write(
        "Compression sleeves and pumps are used to prevent blood clots in hospitals "
        "and to treat lymphedema at home. This view uses every report for these two codes."
    )
    r = reports.copy()
    loc = st.radio("Where the event happened", ["All", "Home", "Hospital"], horizontal=True)
    if loc != "All":
        r = r[r["event_location"].str.upper().eq(loc.upper())]
    c1, c2, c3 = st.columns(3)
    c1.metric("Reports", f"{len(r):,}")
    c2.metric("Share malfunction", f"{(r['event_type'] == 'Malfunction').mean():.0%}" if len(r) else "n/a")
    c3.metric("Median days, event to FDA", f"{r['days_to_report'].median():.0f}" if r["days_to_report"].notna().any() else "n/a")

    yearly = r.groupby(["year", "event_type"], as_index=False).size()
    fig = px.bar(yearly, x="year", y="size", color="event_type",
                 labels={"year": "Year received", "size": "Reports", "event_type": "Event type"},
                 title="Reports per year by event type")
    st.plotly_chart(fig, width="stretch")

    top_pp = (r["product_problems"].str.split("; ").explode().replace("", pd.NA).dropna()
              .value_counts().head(10).rename_axis("problem").reset_index(name="reports"))
    fig = px.bar(top_pp.sort_values("reports"), x="reports", y="problem", orientation="h",
                 title="Top device problems in compression reports")
    st.plotly_chart(fig, width="stretch")

    # Stretch: keyword breakdown of the event descriptions
    st.markdown("**Keywords in event descriptions**")
    keywords = st.text_input("Comma-separated keywords", "burn, leak, tube, pressure, alarm, blister")
    words = [w.strip().upper() for w in keywords.split(",") if w.strip()]
    if words:
        kw = pd.DataFrame({"keyword": words,
                           "reports": [r["event_text"].str.upper().str.contains(rf"\b{re.escape(w)}", regex=True).sum() for w in words]})
        st.plotly_chart(px.bar(kw.sort_values("reports"), x="reports", y="keyword", orientation="h"),
                        width="stretch")

# ---------- Report reader ----------
@st.cache_data(ttl=3600)
def live_reports(code: str, text: str) -> pd.DataFrame:
    search = f"device.device_report_product_code:{code}"
    text = re.sub(r"[^A-Za-z0-9]", "", text)   # keep the URL safe: letters and digits only
    if text:
        search += f' AND mdr_text.text:"{text}"'
    url = f"{BASE_URL}?search={search.replace(' ', '+')}&sort=date_received:desc&limit=50"
    resp = requests.get(url, timeout=30)
    if resp.status_code == 404:
        return pd.DataFrame()
    resp.raise_for_status()
    return pd.DataFrame([flatten(x) for x in resp.json()["results"]])

with tab_reader:
    st.write("Read the newest reports for one product code, straight from openFDA.")
    code = st.selectbox("Product code", ALL_CODES, format_func=lambda c: CODE_LABELS[c])
    text = st.text_input("Only reports mentioning (optional, one word)", "")
    try:
        live = live_reports(code, text.strip())
    except requests.RequestException as err:
        st.error(f"openFDA did not answer: {err}")
        live = pd.DataFrame()
    if live.empty:
        st.info("No reports matched.")
    else:
        st.dataframe(live[["date_received", "event_type", "brand_name", "manufacturer", "product_problems"]],
                     width="stretch", hide_index=True)
        pick = st.selectbox("Open a report", live["report_number"])
        row = live[live["report_number"] == pick].iloc[0]
        st.markdown(f"**{row['brand_name']}** · {row['manufacturer']} · {row['event_type']}")
        st.write(row["event_text"] or "No event description in this report.")

# ---------- About ----------
with tab_about:
    st.markdown("""
**Source.** FDA's MAUDE database of medical device reports, through the openFDA device adverse event API (updated weekly).

**What this data can't tell you**
- Reports are not verified, so they don't prove a device caused an event.
- Many events are never reported, and FDA has no count of devices in use, so you can't compute failure rates.
- Popular devices get more reports simply because more people use them.
- Jumps over time can come from changes in reporting rules, not only device problems.
- Manufacturer names are typed by hand, so one company can appear under several spellings.
""")