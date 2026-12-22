"""CfD levy tracker: Streamlit app.

Pulls LCCC Data Portal data live (cached for 6 hours) and shows the GB CfD levy
(actual CfD payments / actual eligible demand), strike and capture prices, day-ahead baseload and capture rate.
"""
import json
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import cfd_levy_pipeline as pipeline

import plotly.io as pio

# Flow&Ebb brand colours. Variable names kept so the existing charts still work:
# NAVY = Ink, TEAL = Blue (bright teal is too faint on white), ORANGE, GREY
NAVY, TEAL, ORANGE, GREY = "#090A0C", "#007AFF", "#FFA300", "#5A6366"

st.set_page_config(page_title="CfD levy tracker | Flow&Ebb", layout="wide")

st.markdown("""
<style>
html, body, [data-testid="stAppViewContainer"], [data-testid="stSidebar"] {
    font-family: Helvetica, Arial, sans-serif;
    color: #090A0C;
}
h1, h2, h3 { font-family: Helvetica, Arial, sans-serif; color: #090A0C; font-weight: 700; }
h1 { font-size: 34px; }
h2 { font-size: 24px; }
h3 { font-size: 18px; }
p, li, label { font-size: 15px; color: #5A6366; }
[data-testid="stMetric"] {
    background-color: #F2F4F5; border: none; border-radius: 0;
    box-shadow: none; padding: 14px 16px;
}
[data-testid="stMetricLabel"] p {
    text-transform: uppercase; font-size: 12px; letter-spacing: 0.04em; color: #5A6366;
}
[data-testid="stMetricValue"] { font-size: 36px; font-weight: 700; color: #090A0C; }
button[data-baseweb="tab"] p { font-size: 15px; color: #5A6366; }
button[data-baseweb="tab"][aria-selected="true"] p { color: #090A0C; font-weight: 700; }
div[data-baseweb="tab-highlight"] { background-color: #00FFDD; height: 3px; }
hr { border-color: #E3E7E8; }
.fe-footer { font-size: 12px; color: #5A6366; border-top: 1px solid #E3E7E8;
             padding-top: 8px; margin-top: 32px; }
</style>
""", unsafe_allow_html=True)

pio.templates["flowebb"] = go.layout.Template(layout=dict(
    font=dict(family="Helvetica, Arial, sans-serif", size=12, color="#090A0C"),
    paper_bgcolor="#FFFFFF", plot_bgcolor="#FFFFFF",
    colorway=["#090A0C", "#007AFF", "#5A6366", "#80CC00", "#FFA300", "#FF004F"],
    xaxis=dict(showgrid=False, showline=True, linecolor="#5A6366", zeroline=False),
    yaxis=dict(showgrid=True, gridcolor="#E3E7E8", zeroline=True, zerolinecolor="#5A6366"),
    legend=dict(orientation="h", x=0, y=1.08, title_text=""),
    margin=dict(l=50, r=20, t=40, b=40),
    hovermode="x unified",
))
pio.templates.default = "flowebb"


SNAPSHOT = Path(__file__).parent / "data"


@st.cache_data(ttl=6 * 3600, show_spinner="Pulling the latest settlement data from LCCC (about 30 seconds)...")
def load_live():
    """Live pull from LCCC, cached for 6 hours. A failure raises and is not cached."""
    daily, tech = pipeline.build()
    return pd.DataFrame(daily), pd.DataFrame(tech), datetime.now(timezone.utc)


@st.cache_data(ttl=15 * 60, show_spinner=False)
def load():
    """Live data if LCCC answers; otherwise the snapshot in data/, retried after 15 minutes."""
    try:
        return (*load_live(), None)
    except Exception as e:
        d = json.load(open(SNAPSHOT / "daily.json"))
        t = json.load(open(SNAPSHOT / "tech_monthly.json"))
        stamp = datetime.fromtimestamp((SNAPSHOT / "daily.json").stat().st_mtime, timezone.utc)
        return pd.DataFrame(d["rows"]), pd.DataFrame(t["rows"]), stamp, str(e)


def agg(v):
    s = lambda c: pd.to_numeric(v[c], errors="coerce").fillna(0).sum()
    pay, dem, gen, sx = s("cfd_payments_gbp"), s("eligible_demand_mwh"), s("cfd_generation_mwh"), s("strike_x_gen_gbp")
    ig, ir, h, ps = s("int_generation_mwh"), s("int_ref_x_gen_gbp"), s("da_hours"), s("da_price_sum")
    cap = ir / ig if ig else None
    base = ps / h if h else None
    return pd.Series(dict(rate=pay / dem if dem else None, payments_gbp_m=pay / 1e6, demand_twh=dem / 1e6,
                          strike=sx / gen if gen else None, capture=cap, baseload=base,
                          capture_rate=cap / base if cap is not None and base else None,
                          start=v.date.min(), end=v.date.max()))


def gbp(v, dp=2):
    return "n/a" if v is None or pd.isna(v) else ("−£" if v < 0 else "£") + f"{abs(v):,.{dp}f}"


def layout(fig, h=380):
    fig.update_layout(height=h, margin=dict(l=10, r=10, t=10, b=10), font=dict(family="Arial", color="#1A1F2B"),
                      plot_bgcolor="white", paper_bgcolor="white", hovermode="x unified",
                      legend=dict(orientation="h", y=1.1, x=0))
    fig.update_yaxes(tickprefix="£", gridcolor="#E3E6EC", zerolinecolor=GREY)
    fig.update_xaxes(showgrid=False)
    return fig


col_title, col_logo = st.columns([5, 1], vertical_alignment="center")
with col_title:
    st.title("CfD levy tracker")
with col_logo:
    st.image("flowebb_logo_black.png", width=140)
daily, tech, fetched, live_error = load()
if live_error:
    st.warning("Live LCCC data could not be reached, so this page is showing the last saved snapshot. "
               "It will try LCCC again within 15 minutes.")
    with st.expander("Technical detail"):
        st.code(live_error)
daily["month"] = daily.date.str[:7]
months = daily.groupby("month").apply(agg, include_groups=False).reset_index()
mtd = months.iloc[-1]
mtd_label = datetime.strptime(mtd.month, "%Y-%m").strftime("%B %Y") + " to date"

with st.sidebar:
    st.markdown("### About")
    st.write("Actual CfD payments divided by actual eligible demand, from LCCC settlement data.")
    st.write(f"**Settlement data to:** {datetime.strptime(daily.date.iloc[-1], '%Y-%m-%d'):%-d %b %Y}")
    st.write(f"**{'Snapshot saved' if live_error else 'Pulled from LCCC'}:** {fetched:%-d %b %Y %H:%M} UTC")
    st.caption("Refreshes automatically every 6 hours. Settlement data lags about ten days.")
    if st.button("Refresh now"):
        load_live.clear()
        load.clear()
        st.rerun()

st.markdown(f"**{mtd_label}** ({datetime.strptime(mtd.start, '%Y-%m-%d'):%-d %b} to {datetime.strptime(mtd.end, '%Y-%m-%d'):%-d %b %Y}): "
            f"CfD payments divided by eligible demand come to **{gbp(mtd.rate)}/MWh**. Wind and solar CfD generators captured "
            f"**{gbp(mtd.capture)}/MWh** against a day-ahead baseload of **{gbp(mtd.baseload)}/MWh**, while the average strike price was "
            f"**{gbp(mtd.strike)}/MWh**.")

c = st.columns(6)
c[0].metric("CfD levy rate (£/MWh)", gbp(mtd.rate))
c[1].metric("CfD payments", gbp(mtd.payments_gbp_m, 1) + "m", help=f"Over {mtd.demand_twh:.2f} TWh eligible demand")
c[2].metric("Average strike", gbp(mtd.strike))
c[3].metric("Capture price", gbp(mtd.capture), help="Wind and solar, generation-weighted")
c[4].metric("Day-ahead baseload", gbp(mtd.baseload))
c[5].metric("Capture rate", f"{mtd.capture_rate:.0%}" if pd.notna(mtd.capture_rate) else "n/a")

t1, t2, t3, t4, t5 = st.tabs(["Monthly levy", "Strike vs capture", "By technology", "Daily", "Method"])
chart_m = months[months.month >= "2023-01"].copy()
chart_m["m"] = pd.to_datetime(chart_m.month + "-01")

with t1:
    st.caption("Each month's total CfD payments divided by its total eligible demand. Below zero, generators paid back more than they received.")
    fig = go.Figure(go.Bar(x=chart_m.m, y=chart_m.rate, marker_color=[GREY if v < 0 else TEAL for v in chart_m.rate],
                           hovertemplate="£%{y:.2f}/MWh<extra></extra>"))
    fig.update_xaxes(tickformat="%b %y", hoverformat="%B %Y")
    st.plotly_chart(layout(fig), use_container_width=True)
    tbl = months.tail(12).iloc[::-1]
    st.dataframe(pd.DataFrame({
        "Month": pd.to_datetime(tbl.month + "-01").dt.strftime("%b %Y"),
        "Levy £/MWh": tbl.rate.round(2), "CfD payments £m": tbl.payments_gbp_m.round(1),
        "Eligible demand TWh": tbl.demand_twh.round(2), "Avg strike £/MWh": tbl.strike.round(2),
        "Capture price £/MWh": tbl.capture.round(2), "DA baseload £/MWh": tbl.baseload.round(2),
        "Capture rate": (tbl.capture_rate * 100).round(0).astype("Int64").astype(str) + "%"}), hide_index=True, use_container_width=True)

with t2:
    st.caption("The gap between the average strike price and the capture price is what each MWh of CfD generation is paid. "
               "Capture sits below baseload because wind and solar generate most when prices are lowest.")
    fig = go.Figure()
    for col, name, colour in [("strike", "Average strike price", NAVY), ("capture", "CfD capture price (wind and solar)", TEAL),
                              ("baseload", "Day-ahead baseload (IMRP)", ORANGE)]:
        fig.add_trace(go.Scatter(x=chart_m.m, y=chart_m[col], name=name, mode="lines", line=dict(color=colour, width=2.5),
                                 hovertemplate="£%{y:.2f}"))
    fig.update_xaxes(tickformat="%b %y", hoverformat="%B %Y")
    st.plotly_chart(layout(fig), use_container_width=True)

with t3:
    tm = sorted(tech.month.unique(), reverse=True)
    pick = st.selectbox("Month", tm, format_func=lambda m: datetime.strptime(m, "%Y-%m").strftime("%B %Y"))
    t = tech[(tech.month == pick) & (tech.generation_mwh > 0)].copy()
    b = months.set_index("month").baseload.get(pick)
    t["ref"] = t.ref_x_gen_gbp / t.generation_mwh
    t["strike"] = t.strike_x_gen_gbp / t.generation_mwh
    t["cr"] = [r.ref / b if r.reference_type == "IMRP" and b else None for r in t.itertuples()]
    t = t.sort_values("generation_mwh", ascending=False)
    st.dataframe(pd.DataFrame({
        "Technology": t.technology, "Generation GWh": (t.generation_mwh / 1e3).round(0),
        "Avg strike £/MWh": t.strike.round(2), "Reference price £/MWh": t.ref.round(2),
        "Capture rate": [f"{v:.0%}" if pd.notna(v) else "n/a" for v in t.cr], "CfD payments £m": (t.payments_gbp / 1e6).round(1)}),
        hide_index=True, use_container_width=True)
    st.caption("Reference price is the generation-weighted market reference price: the capture price for wind and solar, "
               "and the seasonal baseload price for biomass and energy from waste.")

with t4:
    d90 = daily.tail(90).copy()
    d90["rate"] = d90.cfd_payments_gbp / d90.eligible_demand_mwh
    fig = go.Figure(go.Bar(x=pd.to_datetime(d90.date), y=d90.rate, marker_color=[GREY if v < 0 else TEAL for v in d90.rate],
                           customdata=d90.cfd_payments_gbp / 1e6,
                           hovertemplate="£%{y:.2f}/MWh<br>Payments £%{customdata:.1f}m<extra></extra>"))
    fig.update_xaxes(tickformat="%-d %b", hoverformat="%-d %b %Y")
    st.caption("Each day's CfD payments divided by that day's eligible demand, last 90 days.")
    st.plotly_chart(layout(fig), use_container_width=True)

with t5:
    st.markdown("""
- **CfD levy rate:** total actual CfD payments to all units divided by total actual eligible demand over the period. Daily rates are never averaged. Payments are net of generator paybacks, so they can be negative.
- **Average strike price:** each CfD unit's indexed strike price, weighted by its generation.
- **CfD capture price:** the reference price that settles each wind and solar unit's CfD payments, weighted by generation.
- **Day-ahead baseload:** average of LCCC's hourly Intermittent Market Reference Price (IMRP), the GB day-ahead hourly price built from the EPEX and N2EX auctions.
- **Capture rate:** capture price divided by day-ahead baseload over the same days.
- **Timing:** settlement data lags about ten days and the latest weeks can be revised slightly. The operational costs levy is not included.
""")

st.caption("Source: Low Carbon Contracts Company (LCCC) Data Portal, dp.lowcarboncontracts.uk: Actual CfD Generation and avoided GHG emissions, "
           "Actual Eligible Demand, IMRP actuals.")

st.markdown(
    f'<div class="fe-footer">Indicative figures based on LCCC initial settlement data, '
    f'subject to reconciliation. Not investment advice.<br>'
    f'Source: Low Carbon Contracts Company (LCCC) Data Portal. © Flow&Ebb {datetime.now().year}.</div>',
    unsafe_allow_html=True)
