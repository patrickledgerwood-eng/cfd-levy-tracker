"""CfD levy, capture price, strike price and day-ahead price from the LCCC Data Portal (dp.lowcarboncontracts.uk).

Outputs (JSON {rows, meta}); the dashboard does every division itself, from sums:
- daily.json, one row per settlement day:
    cfd_payments_gbp     sum of CFD_Payments_GBP across all units (net of generator paybacks)
    eligible_demand_mwh  Actual_Eligible_Demand_MWh
    cfd_generation_mwh   sum of CFD_Generation_MWh, all units; units = distinct CfD_ID
    strike_x_gen_gbp     sum of Strike_Price_GBP_Per_MWh x CFD_Generation_MWh, all units
    int_generation_mwh   generation of intermittent (IMRP-referenced) units
    int_ref_x_gen_gbp    sum of Weighted_IMRP_GBP_Per_MWh x CFD_Generation_MWh, intermittent units
                         (Weighted_IMRP is the reference price that drives payments: strike minus it, times generation)
    da_hours, da_price_sum  count and sum of hourly IMRP (GB day-ahead hourly price, LCCC IMRP actuals)
- tech_monthly.json, one row per month and technology: generation, reference price x generation,
  strike x generation and payments.

Levy rate = sum(payments) / sum(eligible demand). Capture price = sum(ref x gen) / sum(gen).
Average strike = sum(strike x gen) / sum(gen). Day-ahead baseload = sum(hourly IMRP) / hours.

/datastore/dump returns 403 from LCCC's server, so data is paged via datastore_search (32,000 rows/page).

Usage: python -I cfd_levy_pipeline.py --outdir DIR [--local DIR_WITH_<resource_id>.csv] [--start 2022-01-01]
"""
import argparse, json, os, time, urllib.request
import pandas as pd

BASE = "https://dp.lowcarboncontracts.uk"
RES = {
    "gen":  "37d1bef4-55d7-4b8e-8a47-1d24b123a20e",  # Actual CfD generation and payments (daily, by unit)
    "dem":  "1780e207-63ff-4b4c-946c-b527f43919ca",  # Actual eligible demand (daily)
    "imrp": "d0e58993-d8b2-4ab5-90e0-518b1e7b2f1e",  # IMRP actuals (GB day-ahead hourly price)
}


HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; FlowEbb-CfD-Tracker/1.0)", "Accept": "application/json"}


def fetch_json(url, tries=3, timeout=60):
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers=HEADERS)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.load(r)
        except Exception as e:  # network error, timeout, HTTP error: retry with backoff
            last = e
            time.sleep(3 * (i + 1))
    raise RuntimeError(f"LCCC request failed after {tries} attempts: {last}")


def load(key, local_dir=None):
    rid = RES[key]
    if local_dir and os.path.exists(os.path.join(local_dir, f"{rid}.csv")):
        return pd.read_csv(os.path.join(local_dir, f"{rid}.csv"))
    rows, off, total = [], 0, None
    while total is None or off < total:
        url = f"{BASE}/api/3/action/datastore_search?resource_id={rid}&limit=32000&offset={off}"
        res = fetch_json(url)["result"]
        total = res["total"]
        if not res["records"]:
            break
        rows += res["records"]
        off += 32000
    return pd.DataFrame(rows)


def num(df, cols):
    for c in cols:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    return df


def build(local_dir=None, start="2022-01-01"):
    gen = num(load("gen", local_dir), ["CFD_Payments_GBP", "CFD_Generation_MWh", "Strike_Price_GBP_Per_MWh", "Weighted_IMRP_GBP_Per_MWh"])
    dem = num(load("dem", local_dir), ["Actual_Eligible_Demand_MWh"])
    imrp = num(load("imrp", local_dir), ["IMRP_Amount"])
    gen["date"] = pd.to_datetime(gen["Settlement_Date"].astype(str).str[:10])
    dem["date"] = pd.to_datetime(dem["Settlement_Date"].astype(str).str[:10])
    imrp["date"] = pd.to_datetime(imrp["IMRP_Date"].astype(str).str[:10])
    gen = gen[gen.date >= start].copy()

    gen["strike_x_gen"] = gen.Strike_Price_GBP_Per_MWh * gen.CFD_Generation_MWh
    gen["ref_x_gen"] = gen.Weighted_IMRP_GBP_Per_MWh * gen.CFD_Generation_MWh
    is_int = gen.Reference_Type.eq("IMRP")
    gen["int_gen"] = gen.CFD_Generation_MWh.where(is_int, 0.0)
    gen["int_ref_x_gen"] = gen.ref_x_gen.where(is_int, 0.0)

    day = gen.groupby("date").agg(cfd_payments_gbp=("CFD_Payments_GBP", "sum"), cfd_generation_mwh=("CFD_Generation_MWh", "sum"),
                                  units=("CfD_ID", "nunique"), strike_x_gen_gbp=("strike_x_gen", "sum"),
                                  int_generation_mwh=("int_gen", "sum"), int_ref_x_gen_gbp=("int_ref_x_gen", "sum"))
    da = imrp.groupby("date").agg(da_hours=("IMRP_Amount", "count"), da_price_sum=("IMRP_Amount", "sum"))
    d = day.join(dem.set_index("date")["Actual_Eligible_Demand_MWh"].rename("eligible_demand_mwh"), how="inner").join(da, how="left")
    d = d[d.eligible_demand_mwh > 0].sort_index()

    def r(v, n):
        return None if pd.isna(v) else round(float(v), n)
    daily = [dict(date=str(i.date()), cfd_payments_gbp=r(x.cfd_payments_gbp, 2), eligible_demand_mwh=r(x.eligible_demand_mwh, 3),
                  cfd_generation_mwh=r(x.cfd_generation_mwh, 3), units=int(x.units), strike_x_gen_gbp=r(x.strike_x_gen_gbp, 2),
                  int_generation_mwh=r(x.int_generation_mwh, 3), int_ref_x_gen_gbp=r(x.int_ref_x_gen_gbp, 2),
                  da_hours=None if pd.isna(x.da_hours) else int(x.da_hours), da_price_sum=r(x.da_price_sum, 2))
             for i, x in d.iterrows()]

    gen = gen[gen.date <= d.index.max()]
    gen["month"] = gen.date.dt.strftime("%Y-%m")
    t = gen.groupby(["month", "Technology", "Reference_Type"]).agg(
        generation_mwh=("CFD_Generation_MWh", "sum"), ref_x_gen_gbp=("ref_x_gen", "sum"),
        strike_x_gen_gbp=("strike_x_gen", "sum"), payments_gbp=("CFD_Payments_GBP", "sum"), units=("CfD_ID", "nunique")).reset_index()
    tech = [dict(month=x.month, technology=x.Technology, reference_type=x.Reference_Type, key=f"{x.month}|{x.Technology}",
                 generation_mwh=round(float(x.generation_mwh), 3), ref_x_gen_gbp=round(float(x.ref_x_gen_gbp), 2),
                 strike_x_gen_gbp=round(float(x.strike_x_gen_gbp), 2), payments_gbp=round(float(x.payments_gbp), 2), units=int(x.units))
            for x in t.itertuples()]
    return daily, tech


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--local")
    ap.add_argument("--outdir", required=True)
    ap.add_argument("--start", default="2022-01-01")
    a = ap.parse_args()
    daily, tech = build(a.local, a.start)
    code = open(os.path.abspath(__file__)).read()
    meta = [{"label": "cfd_levy_pipeline.py", "value": code, "type": "code", "lang": "python"},
            {"label": "Input (LCCC resource ids)", "value": ", ".join(f"{k}: {v}" for k, v in RES.items())},
            {"label": "Data to", "value": daily[-1]["date"]}]
    json.dump({"rows": daily, "meta": meta}, open(os.path.join(a.outdir, "daily.json"), "w"))
    json.dump({"rows": tech, "meta": meta}, open(os.path.join(a.outdir, "tech_monthly.json"), "w"))
    print(len(daily), daily[0]["date"], daily[-1]["date"], len(tech))
