"""Governance page: data quality, cluster health, resources, MapReduce check, cost, access log."""
import os

import pandas as pd
import plotly.express as px
import streamlit as st

from lib import auth, cluster, data
from lib.analytics import SEA, banner, show, table


def render(user):
    banner("Governance", "Data quality, cluster health, resources, cost and access  ·  governance role only")
    t_quality, t_cluster, t_cost, t_access = st.tabs(["Data quality", "Cluster and resources", "Cost", "Access"])

    with t_quality:
        # ------------------------------------------------------------ 1. data quality
        st.subheader("Data quality (last Spark run)")
        q = data.load("quality", user).iloc[0]
        staged, loaded, rej = int(q["staged"]), int(q["loaded"]), int(q["rejected"])
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Lines staged", f"{staged:,}")
        c2.metric("Lines loaded", f"{loaded:,}")
        c3.metric("Lines rejected", f"{rej:,}", f"{rej / staged * 100:.2f} % of staged", delta_color="off")
        c4.metric("Last run", str(q["last_run"])[:10], str(q["last_run"])[11:19], delta_color="off", delta_arrow="off")
        fort = data.load("fortnight_gov", user)
        checks = [("staged = loaded + rejected", staged == loaded + rej, f"{staged:,} = {loaded:,} + {rej:,}"),
                  ("loaded = samples in the gold tables", loaded == int(fort["n"].sum()),
                   f"{loaded:,} vs {int(fort['n'].sum()):,}")]
        for label, ok, detail in checks:
            (st.success if ok else st.error)(f"{'OK' if ok else 'MISMATCH'}: {label} ({detail})")
        rr = data.load("reject_reasons", user).sort_values("n", ascending=False)
        fig = px.bar(rr, x="n", y="reason", orientation="h", color_discrete_sequence=[SEA],
                     title="Rejected lines by reason (number of lines)", labels={"n": "lines"})
        fig.update_yaxes(autorange="reversed")
        show(fig, "rej")

    with t_cluster:
        # ------------------------------------------------------------ 2. cluster health
        st.subheader("Cluster health (read from the NameNode)")
        nn = cluster.namenode_state()
        if "error" in nn:
            st.warning(nn["error"])
        else:
            a, b, c, d = st.columns(4)
            a.metric("Live DataNodes", nn["live"], f"{nn['dead']} dead", delta_color="off")
            b.metric("Under-replicated blocks", nn["under_replicated"])
            c.metric("Missing blocks", nn["missing"])
            used, tot = nn["used"] or 0, nn["total"] or 0
            d.metric("Space used", f"{used / 1e6:,.0f} MB", f"of {tot / 1e9:,.0f} GB", delta_color="off")
            if nn["under_replicated"]:
                st.warning("Some blocks have fewer than 2 copies (a DataNode is down or re-replicating).")

        # ------------------------------------------------------------ 3. resources
        st.subheader("Resources")
        zs = cluster.zone_sizes()
        left, right = st.columns(2)
        with left:
            st.markdown("**Size of each lake zone**")
            table(zs)
        with right:
            st.markdown("**Spark cluster**")
            sp = cluster.spark_state()
            if "error" in sp:
                st.warning(sp["error"])
            else:
                st.write(f"Master status: {sp['status']}, alive workers: {sp['alive']}")
                table(sp["workers"])
        st.caption("CPU and memory of every container: run `docker stats --no-stream` on the laptop and paste it "
                   "in the report (a container must not control Docker, so the dashboard does not run it).")

        # ------------------------------------------------------------ 4. MapReduce vs Spark
        st.subheader("MapReduce and Spark give the same total")
        mr = cluster.mapreduce_total()
        sp_total = int(fort["n_nc"].sum())
        if "error" in mr:
            st.warning(mr["error"])
        else:
            ok = mr["total"] == sp_total
            (st.success if ok else st.error)(
                f"{'OK' if ok else 'MISMATCH'}: non-compliant samples, Spark {sp_total:,} vs MapReduce {mr['total']:,}")

    with t_cost:
        # ------------------------------------------------------------ 5. cost at 10 x the data
        st.subheader("Monthly cost at 10 times the data (illustrative prices of Chapter 10)")
        sizes = zs.set_index("zone")["MB"].astype(float).fillna(0)
        lake_mb = float(sizes.drop(["mr", "dim"], errors="ignore").sum())
        cur_mb = float(sizes.get("curated", 0)) or lake_mb
        if not cluster.IS_WEB:      # offline demo: sizes measured on the cluster with hdfs dfs -du (Q6)
            lake_mb, cur_mb = 70.45, 13.4
            st.caption("Offline mode: zone sizes are the ones measured on the cluster on 5 December 2026 (Q6).")
        if lake_mb == 0:
            st.warning("Zone sizes are not available (cluster down): enter them by hand.")
            lake_mb = st.number_input("Lake size today (MB)", 1.0, 1e6, 100.0)
            cur_mb = lake_mb
        a, b, c = st.columns(3)
        scans = a.number_input("Full scans of the curated zone per month", 1, 1000, 30)
        nodes = b.number_input("Nodes", 1, 100, 3)
        hours = c.number_input("Hours per node per month (730 = always on)", 1, 744, 730)
        cost = cluster.monthly_cost(lake_mb, cur_mb, scans, nodes, hours)
        table(pd.concat([cost, pd.DataFrame([("Total", "", cost["EUR / month"].sum())], columns=cost.columns)]))
        alt = cluster.monthly_cost(lake_mb, cur_mb, scans, nodes, 60)["EUR / month"].sum()
        st.caption(f"Lake today {lake_mb:,.0f} MB, x10 = {lake_mb * 10 / 1e6:.4f} TB. The nodes dominate the bill: the same "
                   f"platform started only for the batch (about 60 h per month) would cost {alt:,.2f} EUR (elasticity).")

    with t_access:
        # ------------------------------------------------------------ 6. access log
        st.subheader("Access: who logged in, with which role, when")
        if os.path.exists(auth.LOG_FILE):
            log = pd.read_csv(auth.LOG_FILE)
            table(log.tail(30).iloc[::-1])
            summary = log.groupby(["user", "role", "event"]).size().reset_index(name="count")
            table(summary)
        else:
            st.info("No access recorded yet.")
