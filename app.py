"""CfD levy tracker: Streamlit app.

Pulls LCCC Data Portal data live (cached for 6 hours) and shows the GB CfD levy
(actual CfD payments / actual eligible demand), strike and capture prices, day-ahead baseload and capture rate.
Styled to the Flow&Ebb brand specification (light theme).
"""
import base64
import json
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import plotly.io as pio
import streamlit as st

import cfd_levy_pipeline as pipeline

# ---------------------------------------------------------------------------
# Flow&Ebb brand
# ---------------------------------------------------------------------------
INK = "#090A0C"        # primary text, strike price line
BLUE = "#007AFF"       # main data series (bright teal is too faint on white)
TEAL = "#00FFDD"       # brand accent (logo ampersand); too faint for lines or text on white
GREY = "#5A6366"       # secondary text, baseload line, negative bars
LIGHT = "#F2F4F5"      # KPI tile background
RULE = "#E3E7E8"       # gridlines and dividers
FONT = "Helvetica, Arial, sans-serif"
LOGO = Path(__file__).parent / "flowebb_logo_black.png"

st.set_page_config(page_title="CfD levy tracker | Flow&Ebb", layout="wide")

st.markdown(f"""
<style>
/* Brand font everywhere except Streamlit's icon glyphs */
html, body, .stApp, .stApp *:not([data-testid="stIconMaterial"]):not(.material-symbols-rounded) {{
    font-family: {FONT} !important;
}}
.stApp {{ color: {INK}; }}
h1 {{ font-size: 34px !important; font-weight: 700 !important; color: {INK} !important; letter-spacing: -0.01em; }}
h2 {{ font-size: 24px !important; font-weight: 700 !important; color: {INK} !important; }}
h3 {{ font-size: 18px !important; font-weight: 700 !important; color: {INK} !important; }}
[data-testid="stMarkdownContainer"] p, [data-testid="stMarkdownContainer"] li {{ font-size: 15px; color: {GREY}; }}
[data-testid="stMarkdownContainer"] strong {{ color: {INK}; }}
[data-testid="stCaptionContainer"] p {{ font-size: 13px !important; color: {GREY} !important; }}

/* KPI tiles: neutral grey, square, no shadow; labels wrap, values never truncate */
[data-testid="stMetric"] {{
    background-color: {LIGHT}; border: none; border-radius: 0; box-shadow: none;
    padding: 12px 14px; min-height: 96px;
}}
[data-testid="stMetricLabel"], [data-testid="stMetricLabel"] * {{
    white-space: normal !important; overflow: visible !important; text-overflow: clip !important;
}}
[data-testid="stMetricLabel"] p {{
    text-transform: uppercase; font-size: 11px !important; letter-spacing: 0.05em;
    color: {GREY} !important; line-height: 1.3;
}}
[data-testid="stMetricValue"], [data-testid="stMetricValue"] * {{
    white-space: nowrap !important; overflow: visible !important; text-overflow: clip !important;
}}
[data-testid="stMetricValue"], [data-testid="stMetricValue"] * {{ font-size: 26px !important; font-weight: 700 !important; color: {INK} !important; line-height: 1.3; }}

/* Tabs: grey text, Ink when selected (underline colour comes from config.toml) */
button[data-baseweb="tab"] p {{ font-size: 15px !important; color: {GREY} !important; }}
button[data-baseweb="tab"][aria-selected="true"] p {{ color: {INK} !important; font-weight: 700; }}

/* Tables and footer */
[data-testid="stDataFrame"] > div {{ border-radius: 0 !important; }}
hr {{ border-color: {RULE}; }}
.fe-footer {{ font-size: 12px; color: {GREY}; border-top: 1px solid {RULE};
             padding-top: 8px; margin-top: 32px; line-height: 1.5; }}
</style>
""", unsafe_allow_html=True)

pio.templates["flowebb"] = go.layout.Template(layout=dict(
    font=dict(family=FONT, size=12, color=INK),
    paper_bgcolor="white", plot_bgcolor="white",
    colorway=[INK, BLUE, GREY, "#80CC00", "#FFA300", "#FF004F"],
    xaxis=dict(showgrid=False, showline=True, linecolor=GREY, zeroline=False, ticks="outside", tickcolor=GREY),
    yaxis=dict(showgrid=True, gridcolor=RULE, zeroline=True, zerolinecolor=GREY, zerolinewidth=1),
    legend=dict(orientation="h", x=0, y=1.1, title_text=""),
    hovermode="x unified",
    hoverlabel=dict(font=dict(family=FONT)),
))
pio.templates.default = "flowebb"

# Number formats for every table
FORMATS = {
    "Levy £/MWh": st.column_config.NumberColumn(format="%.2f"),
    "Payments £m": st.column_config.NumberColumn(format="%.1f"),
    "Demand TWh": st.column_config.NumberColumn(format="%.2f"),
    "Strike £/MWh": st.column_config.NumberColumn(format="%.2f"),
    "Capture £/MWh": st.column_config.NumberColumn(format="%.2f"),
    "Baseload £/MWh": st.column_config.NumberColumn(format="%.2f"),
    "Capture %": st.column_config.NumberColumn(format="%.1f%%"),
    "Generation GWh": st.column_config.NumberColumn(format="%,.0f"),
    "Reference £/MWh": st.column_config.NumberColumn(format="%.2f"),
}


def show_table(df):
    cfg = {k: v for k, v in FORMATS.items() if k in df.columns}
    st.dataframe(df, hide_index=True, width="stretch", column_config=cfg)


def show_chart(fig):
    # theme=None stops Streamlit's own chart theme overriding the brand template
    st.plotly_chart(fig, width="stretch", theme=None)


# ---------------------------------------------------------------------------
# Data
# ---------------------------------------------------------------------------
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
    fig.update_layout(height=h, margin=dict(l=60, r=10, t=30, b=50))
    fig.update_yaxes(tickprefix="£")
    return fig


# ---------------------------------------------------------------------------
# Header
# ---------------------------------------------------------------------------
col_title, col_logo = st.columns([5, 1], vertical_alignment="center")
with col_title:
    st.title("CfD levy tracker", anchor=False)
with col_logo:
    if LOGO.exists():
        logo_b64 = base64.b64encode(LOGO.read_bytes()).decode()
        st.markdown(f'<div style="text-align:right"><img src="data:image/png;base64,{logo_b64}" '
                    f'alt="Flow&amp;Ebb" style="width:160px;height:auto;"></div>', unsafe_allow_html=True)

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

st.markdown(f"**{mtd_label}** ({datetime.strptime(mtd.start, '%Y-%m-%d'):%-d %b} to "
            f"{datetime.strptime(mtd.end, '%Y-%m-%d'):%-d %b %Y}): CfD payments divided by eligible demand come to "
            f"**{gbp(mtd.rate)}/MWh**. Wind and solar CfD generators captured **{gbp(mtd.capture)}/MWh** against a "
            f"day-ahead baseload of **{gbp(mtd.baseload)}/MWh**, while the average strike price was "
            f"**{gbp(mtd.strike)}/MWh**.")

c = st.columns(6)
c[0].metric("Levy £/MWh", gbp(mtd.rate))
c[1].metric("CfD payments", gbp(mtd.payments_gbp_m, 1) + "m", help=f"Over {mtd.demand_twh:.2f} TWh eligible demand")
c[2].metric("Strike £/MWh", gbp(mtd.strike))
c[3].metric("Capture £/MWh", gbp(mtd.capture), help="Wind and solar, generation-weighted")
c[4].metric("Day-ahead £/MWh", gbp(mtd.baseload))
c[5].metric("Capture rate", f"{mtd.capture_rate:.1%}" if pd.notna(mtd.capture_rate) else "n/a")

# ---------------------------------------------------------------------------
# Tabs
# ---------------------------------------------------------------------------
t1, t2, t3, t4, t5 = st.tabs(["Monthly levy", "Strike vs capture", "By technology", "Daily", "Method"])
chart_m = months[months.month >= "2023-01"].copy()
chart_m["m"] = pd.to_datetime(chart_m.month + "-01")

with t1:
    st.caption("Each month's total CfD payments divided by its total eligible demand. "
               "Below zero, generators paid back more than they received.")
    fig = go.Figure(go.Bar(x=chart_m.m, y=chart_m.rate,
                           marker_color=[GREY if v < 0 else BLUE for v in chart_m.rate],
                           hovertemplate="£%{y:.2f}/MWh<extra></extra>"))
    fig.update_xaxes(tickformat="%b %y", hoverformat="%B %Y")
    show_chart(layout(fig))
    tbl = months.tail(12).iloc[::-1]
    show_table(pd.DataFrame({
        "Month": pd.to_datetime(tbl.month + "-01").dt.strftime("%b %Y"),
        "Levy £/MWh": tbl.rate, "Payments £m": tbl.payments_gbp_m,
        "Demand TWh": tbl.demand_twh, "Strike £/MWh": tbl.strike,
        "Capture £/MWh": tbl.capture, "Baseload £/MWh": tbl.baseload,
        "Capture %": tbl.capture_rate * 100}))

with t2:
    st.caption("The gap between the average strike price and the capture price is what each MWh of CfD generation is paid. "
               "Capture sits below baseload because wind and solar generate most when prices are lowest.")
    fig = go.Figure()
    for col, name, colour in [("strike", "Average strike price", INK),
                              ("capture", "CfD capture price (wind and solar)", BLUE),
                              ("baseload", "Day-ahead baseload (IMRP)", GREY)]:
        fig.add_trace(go.Scatter(x=chart_m.m, y=chart_m[col], name=name, mode="lines",
                                 line=dict(color=colour, width=2), hovertemplate="£%{y:.2f}"))
    fig.update_xaxes(tickformat="%b %y", hoverformat="%B %Y")
    show_chart(layout(fig))

with t3:
    tm = sorted(tech.month.unique(), reverse=True)
    pick = st.selectbox("Month", tm, format_func=lambda m: datetime.strptime(m, "%Y-%m").strftime("%B %Y"))
    t = tech[(tech.month == pick) & (tech.generation_mwh > 0)].copy()
    b = months.set_index("month").baseload.get(pick)
    t["ref"] = t.ref_x_gen_gbp / t.generation_mwh
    t["strike"] = t.strike_x_gen_gbp / t.generation_mwh
    t["cr"] = [r.ref / b * 100 if r.reference_type == "IMRP" and b else None for r in t.itertuples()]
    t = t.sort_values("generation_mwh", ascending=False)
    show_table(pd.DataFrame({
        "Technology": t.technology, "Generation GWh": t.generation_mwh / 1e3,
        "Strike £/MWh": t.strike, "Reference £/MWh": t.ref,
        "Capture %": t.cr, "Payments £m": t.payments_gbp / 1e6}))
    st.caption("Reference price is the generation-weighted market reference price: the capture price for wind and solar, "
               "and the seasonal baseload price for biomass and energy from waste. Capture rate applies to wind and solar only.")

with t4:
    d90 = daily.tail(90).copy()
    d90["rate"] = d90.cfd_payments_gbp / d90.eligible_demand_mwh
    st.caption("Each day's CfD payments divided by that day's eligible demand, last 90 days.")
    fig = go.Figure(go.Bar(x=pd.to_datetime(d90.date), y=d90.rate,
                           marker_color=[GREY if v < 0 else BLUE for v in d90.rate],
                           customdata=d90.cfd_payments_gbp / 1e6,
                           hovertemplate="£%{y:.2f}/MWh<br>Payments £%{customdata:.1f}m<extra></extra>"))
    fig.update_xaxes(tickformat="%-d %b", hoverformat="%-d %b %Y")
    show_chart(layout(fig))

with t5:
    st.markdown("""
- **CfD levy rate:** total actual CfD payments to all units divided by total actual eligible demand over the period. Daily rates are never averaged. Payments are net of generator paybacks, so they can be negative.
- **Average strike price:** each CfD unit's indexed strike price, weighted by its generation.
- **CfD capture price:** the reference price that settles each wind and solar unit's CfD payments, weighted by generation.
- **Day-ahead baseload:** average of LCCC's hourly Intermittent Market Reference Price (IMRP), the GB day-ahead hourly price built from the EPEX and N2EX auctions.
- **Capture rate:** capture price divided by day-ahead baseload over the same days.
- **Timing:** settlement data lags about ten days and the latest weeks can be revised slightly. The operational costs levy is not included.
""")

# ---------------------------------------------------------------------------
# Footer
# ---------------------------------------------------------------------------
st.markdown(
    f'<div class="fe-footer">Indicative figures based on LCCC initial settlement data, subject to reconciliation. '
    f'Not investment advice.<br>Source: Low Carbon Contracts Company (LCCC) Data Portal, dp.lowcarboncontracts.uk: '
    f'Actual CfD Generation and avoided GHG emissions, Actual Eligible Demand, IMRP actuals. '
    f'© Flow&Ebb {datetime.now().year}.</div>',
    unsafe_allow_html=True)
