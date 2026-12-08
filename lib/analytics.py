"""Analytics page: KPI cards, curve, donut, histogram, bars along the hierarchy, P90, heat map."""
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from lib import data
from lib.data import share

ECOLI_T, ENTERO_T = 500, 185
SEASONS = ["winter", "spring", "summer", "autumn"]
CLASS_ORDER = ["excellent", "good", "sufficient", "poor", "not classified"]
CLASS_COLORS = {"excellent": "#1d7a8c", "good": "#5aa469", "sufficient": "#e0b04a",
                "poor": "#c4533d", "not classified": "#9aa7ad"}
SEA = "#0b6e8a"


def show(fig, key):
    """Plotly chart that works on old and new Streamlit versions."""
    fig.update_layout(margin=dict(t=55, l=10, r=10, b=10), template="plotly_white",
                      paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)")
    try:
        st.plotly_chart(fig, width="stretch", key=key)
    except TypeError:
        st.plotly_chart(fig, use_container_width=True, key=key)


def table(df, **kw):
    try:
        st.dataframe(df, width="stretch", hide_index=True, **kw)
    except TypeError:
        st.dataframe(df, use_container_width=True, hide_index=True, **kw)


def banner(title, subtitle):
    st.markdown(f"<div style='background:linear-gradient(120deg,#063b4c,#0b6e8a);border-radius:14px;padding:20px 26px;"
                f"margin-bottom:14px'><div style='color:#fff;font-size:1.9rem;font-weight:700'>{title}</div>"
                f"<div style='color:#d6ecf2;font-size:0.95rem;margin-top:4px'>{subtitle}</div></div>",
                unsafe_allow_html=True)


def pct(x):
    return "n/a" if pd.isna(x) else f"{x * 100:.1f} %"


def render(user):
    bs, cls = data.load("beach_season", user), data.load("classes", user)
    clo, heat = data.load("closures", user), data.load("heat", user)
    fort, hist = data.load("fortnight_gov", user), data.load("hist", user)
    public = bool(user.get("public"))

    # ------------------------------------------------------------ filters (sidebar)
    sb = st.sidebar
    sb.subheader("Filters")
    govs = sorted(bs["governorate"].unique())
    if len(govs) == 1:
        sb.markdown(f"**Governorate:** {govs[0]}  \n(your health office)")
        gsel = govs
    else:
        gsel = sb.multiselect("Governorate", govs, default=govs)
    years = sorted(bs["year"].unique())
    ysel = sb.multiselect("Year", years, default=years)
    ssel = sb.multiselect("Season", SEASONS, default=SEASONS)
    if not (gsel and ysel and ssel):
        st.warning("Select at least one governorate, one year and one season.")
        return
    y0, y1 = min(years), max(years)

    bs_f = bs[bs["governorate"].isin(gsel) & bs["year"].isin(ysel) & bs["season"].isin(ssel)]
    cls_f = cls[cls["governorate"].isin(gsel)]
    clo_f = clo[clo["governorate"].isin(gsel) & clo["year"].isin(ysel)]
    heat_f = heat[heat["governorate"].isin(gsel) & heat["year"].isin(ysel)]
    fort_f = fort[fort["governorate"].isin(gsel) & fort["fortnight"].str[:4].astype(int).isin(ysel)]
    hist_f = hist[hist["governorate"].isin(gsel)]

    banner("BlueCoast: bathing water quality",
           f"{user['label']}  ·  Tunisian beaches, samples {y0}-{y1}  ·  last Spark run {data.last_run()[:10]}")

    # ------------------------------------------------------------ KPI cards
    n_poor = int((cls_f["class"] == "poor").sum())
    n_cls = int((cls_f["class"] != "not classified").sum())
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Samples", f"{int(bs_f['n'].sum()):,}", border=True)
    c2.metric("Non-compliant samples", pct(share(bs_f)), border=True,
              help="sum(non-compliant) / sum(samples). Non-compliant = E. coli > 500 or enterococci > 185 CFU/100 ml.")
    c3.metric("Beach closed-days", f"{int(clo_f['closed_days'].sum()):,}", border=True,
              help="Project rule: a beach is closed on a day when a sample exceeds twice a threshold. Not split by season.")
    c4.metric("Beaches rated poor", f"{n_poor} of {n_cls}", border=True, help="Classified beaches only, whole period.")

    # ------------------------------------------------------------ key findings, computed from the filtered data
    level0 = "governorate" if len(gsel) > 1 else "beach"
    g0 = bs_f.groupby(level0)[["n_nc", "n"]].sum()
    if len(g0):
        g0 = (g0["n_nc"] / g0["n"]).sort_values(ascending=False)
        msg = (f"**Highest share:** {g0.index[0]} ({pct(g0.iloc[0])}).  **Lowest:** {g0.index[-1]} ({pct(g0.iloc[-1])}).  ")
        msg += (f"**{n_poor} beach(es) rated poor** over {y0}-{y1}: see the priority list." if n_poor
                else f"**No beach is rated poor** over {y0}-{y1}.")
        st.info(msg)

    overview, trends, dist, detail = st.tabs(["Overview", "Trends", "Distribution and P90", "Data and lineage"])

    with overview:
        left, right = st.columns([3, 2])
        with left, st.container(border=True):
            level = st.radio("Level of the hierarchy", ["governorate", "municipality", "beach"], horizontal=True,
                             index=2 if len(gsel) == 1 else 0, key="lvl")
            g = bs_f.groupby(level, as_index=False)[["n_nc", "n"]].sum()
            g["share"] = g["n_nc"] / g["n"] * 100
            g = g.sort_values("share", ascending=False).head(15).sort_values("share")
            fig = px.bar(g, x="share", y=level, orientation="h", color_discrete_sequence=[SEA], text="share",
                         title=f"Non-compliant samples by {level}, % (15 highest)",
                         labels={"share": "non-compliant (%)", level: ""})
            fig.update_traces(texttemplate="%{text:.1f}", textposition="outside", cliponaxis=False)
            fig.update_layout(height=430)
            show(fig, "hier")
        with right, st.container(border=True):
            d = cls_f.groupby("class", as_index=False).size().rename(columns={"size": "beaches"})
            d["class"] = pd.Categorical(d["class"], CLASS_ORDER, ordered=True)
            fig = px.pie(d.sort_values("class"), names="class", values="beaches", hole=0.6, color="class",
                         color_discrete_map=CLASS_COLORS, title="Beaches by class (number of beaches)")
            fig.update_traces(sort=False, textinfo="value+label")
            fig.update_layout(showlegend=False, height=510,
                              annotations=[dict(text=f"{len(cls_f)}<br>beaches", showarrow=False, font_size=18)])
            show(fig, "donut")

        st.subheader("Priority beaches")
        st.caption("Beaches rated poor, worst first. P90 values cover the whole period; share and closed-days follow the filters.")
        poor = cls_f[cls_f["class"] == "poor"]
        if poor.empty:
            st.success("No beach is rated poor in this selection.")
        else:
            sh = bs_f.groupby("beach")[["n_nc", "n"]].sum()
            pr = poor[["beach", "governorate", "p90_ecoli", "p90_entero", "n"]].copy()
            pr["share"] = pr["beach"].map(sh["n_nc"] / sh["n"] * 100)
            pr["closed"] = pr["beach"].map(clo_f.groupby("beach")["closed_days"].sum()).fillna(0).astype(int)
            pr = pr.sort_values("p90_ecoli", ascending=False)
            table(pr.rename(columns={"p90_ecoli": "P90 E. coli (limit 500)", "p90_entero": "P90 enterococci (limit 185)",
                                     "n": "samples (all years)"}),
                  column_config={"share": st.column_config.ProgressColumn("non-compliant %", format="%.1f", min_value=0,
                                                                          max_value=100),
                                 "closed": st.column_config.NumberColumn("closed-days")})

    with trends:
        if public:
            st.info("The time curve and the histogram are not part of the public view: "
                    "their tables mix classified and unclassified beaches.")
        else:
            with st.container(border=True):
                mode = st.radio("Parameter", ["Either parameter", "E. coli", "Enterococci"], horizontal=True, key="p_curve")
                num = {"Either parameter": "n_nc", "E. coli": "n_nc_ecoli", "Enterococci": "n_nc_entero"}[mode]
                g = fort_f.groupby("fortnight", as_index=False)[[num, "n"]].sum().sort_values("fortnight")
                g["share"] = g[num] / g["n"] * 100          # ratio of sums, per fortnight
                fig = px.line(g, x="fortnight", y="share", color_discrete_sequence=[SEA],
                              title=f"Share of non-compliant samples per fortnight ({mode.lower()}), %",
                              labels={"share": "non-compliant (%)", "fortnight": "fortnight (year-Fnn)"})
                fig.update_xaxes(tickangle=-60, nticks=18)
                fig.update_layout(hovermode="x unified")
                show(fig, "curve")
        with st.container(border=True):
            h = heat_f.groupby(["governorate", "beach", "month"], as_index=False)[["n_nc", "n"]].sum()
            h["share"] = h["n_nc"] / h["n"] * 100
            pv = h.pivot(index="beach", columns="month", values="share")
            order = h.drop_duplicates("beach").sort_values(["governorate", "beach"])["beach"]
            pv = pv.reindex(order)
            fig = go.Figure(go.Heatmap(z=pv.values, x=[f"{m:02d}" for m in pv.columns], y=pv.index,
                                       colorscale="Blues", colorbar=dict(title="%"), xgap=1, ygap=1,
                                       hovertemplate="%{y}, month %{x}: %{z:.1f} %<extra></extra>"))
            fig.update_layout(title="Non-compliant samples by beach and month, % (selected years)",
                              xaxis_title="month", height=max(320, 16 * len(pv) + 110))
            fig.update_yaxes(autorange="reversed")
            show(fig, "heat")
            st.caption("Beaches with very few samples (a new beach) can show 0 % or 100 % in a month: "
                       "check the number of samples before concluding.")

    with dist:
        left, right = st.columns(2)
        with right, st.container(border=True):
            st.markdown("**90th percentile per beach**")
            prm = st.radio("Parameter", ["E. coli", "Enterococci"], horizontal=True, key="p_p90")
            col, thr = ("p90_ecoli", ECOLI_T) if prm == "E. coli" else ("p90_entero", ENTERO_T)
            t = cls_f.sort_values(col, ascending=False).head(15).sort_values(col)
            fig = px.bar(t, x=col, y="beach", orientation="h", color="class", color_discrete_map=CLASS_COLORS,
                         title=f"{prm}, P90 per beach (CFU/100 ml, 15 highest)",
                         labels={col: "P90 (CFU/100 ml)", "beach": ""})
            fig.add_vline(x=thr, line_dash="dash", line_color="#16303a", annotation_text=f"limit {thr}")
            fig.update_layout(height=460, legend=dict(orientation="h", y=-0.18, title=""))
            fig.update_yaxes(categoryorder="array", categoryarray=list(t["beach"]))
            show(fig, "p90")
            st.caption("A percentile is not additive: each bar was computed from the samples of ONE beach over "
                       f"{y0}-{y1}. There is deliberately no total, average or governorate bar.")
        with left, st.container(border=True):
            if public:
                st.info("The histogram is not part of the public view.")
            else:
                st.markdown("**Distribution of the measured values**")
                prm = st.radio("Histogram of", ["E. coli", "Enterococci"], horizontal=True, key="p_hist")
                key, thr, unit = ("ecoli", ECOLI_T, "CFU/100 ml") if prm == "E. coli" else ("entero", ENTERO_T, "CFU/100 ml")
                h = hist_f[hist_f["parameter"] == key].groupby(["bin_low", "bin_high"], as_index=False)["n"].sum()
                w = int(h["bin_high"].iloc[0] - h["bin_low"].iloc[0]) if len(h) else 100
                fig = px.bar(x=h["bin_low"] + w / 2, y=h["n"], color_discrete_sequence=[SEA],
                             title=f"{prm}: samples per {w} {unit} bin",
                             labels={"x": f"{prm} ({unit}); last bin = cap and above", "y": "samples"})
                fig.update_traces(width=w * 0.92)
                fig.add_vline(x=thr, line_dash="dash", line_color="#c4533d", annotation_text=f"limit {thr}")
                fig.update_layout(height=460)
                show(fig, "hist")
                st.caption("The histogram covers all years; it follows the governorate filter.")

    with detail:
        st.markdown("**Per beach and season (Q19): share of non-compliant samples and P90**")
        q = bs_f.sort_values(["beach", "year", "season"])[
            ["beach", "season", "year", "n", "n_nc", "share_nc", "p90_ecoli", "p90_entero"]].copy()
        q["share_nc"] = (q["n_nc"] / q["n"] * 100).round(2)
        table(q.rename(columns={"share_nc": "non-compliant %", "p90_ecoli": "P90 E. coli",
                                "p90_entero": "P90 enterococci"}))
        st.markdown("**Which Spark job produced each table, and when**")
        lr = data.last_run()
        lin = pd.DataFrame([
            ("fortnight_gov", "curve", "fortnight x governorate"), ("hist", "histogram", "governorate x bin"),
            ("classes", "donut, P90 bars", "beach (whole period)"), ("beach_season", "KPI cards, hierarchy bars, Q19",
                                                                     "beach x season x year"),
            ("heat", "heat map", "beach x month x year"), ("closures", "closed-days card", "beach x year")],
            columns=["gold table", "used for", "grain"])
        lin["Spark job"] = "jobs/gold.py (reads clean/samples, written by jobs/elt.py)"
        lin["last run"] = lr
        table(lin)
