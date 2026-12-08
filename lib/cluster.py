"""Cluster health for the governance page: NameNode (JMX + WebHDFS), Spark master, MapReduce result.
In local mode (no cluster) every function returns an explicit 'not available' instead of inventing numbers."""
import glob
import os

import pandas as pd
import requests
import streamlit as st

from lib.data import IS_WEB, LAKE, webhdfs_open

NAMENODE = os.environ.get("NAMENODE", "http://namenode:9870").rstrip("/")
SPARK_MASTER = os.environ.get("SPARK_MASTER", "http://spark-master:8080").rstrip("/")
ZONES = ["raw", "dim", "clean", "curated", "rejects", "gold", "mr"]


def _get(url, **params):
    r = requests.get(url, params=params or None, timeout=8)
    r.raise_for_status()
    return r


@st.cache_data(ttl=10, show_spinner=False)
def namenode_state():
    """Live DataNodes, space used, under-replicated blocks, read from the NameNode JMX."""
    if not IS_WEB:
        return {"error": "local mode: no NameNode (set LAKE to the WebHDFS URL)"}
    try:
        out = {}
        for bean in ("FSNamesystem", "FSNamesystemState"):
            b = _get(f"{NAMENODE}/jmx", qry=f"Hadoop:service=NameNode,name={bean}").json()["beans"]
            out.update(b[0] if b else {})
        return {"live": out.get("NumLiveDataNodes"), "dead": out.get("NumDeadDataNodes"),
                "under_replicated": out.get("UnderReplicatedBlocks"), "missing": out.get("MissingBlocks"),
                "blocks": out.get("BlocksTotal"), "used": out.get("CapacityUsed"),
                "total": out.get("CapacityTotal")}
    except Exception as e:      # noqa: BLE001 - shown to the user, not hidden
        return {"error": f"NameNode not reachable ({type(e).__name__})"}


@st.cache_data(ttl=30, show_spinner=False)
def zone_sizes():
    """Size of each lake zone. WebHDFS: length (logical) and spaceConsumed (with replication)."""
    rows = []
    for z in ZONES:
        try:
            if IS_WEB:
                s = _get(f"{LAKE}/{z}", op="GETCONTENTSUMMARY").json()["ContentSummary"]
                rows.append((z, s["length"], s["spaceConsumed"], s["fileCount"]))
            else:   # local copy: only gold (and the raw csv) exist on the laptop
                path = os.path.join(LAKE, z)
                files = glob.glob(os.path.join(path, "**", "*"), recursive=True) if os.path.isdir(path) else []
                files = [f for f in files if os.path.isfile(f)]
                if z == "raw":
                    files = glob.glob(os.path.join(os.path.dirname(LAKE), "bluecoast_samples.csv"))
                rows.append((z, sum(os.path.getsize(f) for f in files), None, len(files)) if files
                            else (z, None, None, None))
        except Exception:   # noqa: BLE001 - zone missing or cluster down
            rows.append((z, None, None, None))
    df = pd.DataFrame(rows, columns=["zone", "bytes", "bytes_replicated", "files"])
    df["MB"] = (df["bytes"] / 1e6).round(2)
    df["MB with replication"] = (df["bytes_replicated"] / 1e6).round(2)
    return df.drop(columns=["bytes", "bytes_replicated"])


@st.cache_data(ttl=10, show_spinner=False)
def spark_state():
    """Spark master JSON: workers with cores and memory (the 'resources' evidence besides docker stats)."""
    try:
        j = _get(f"{SPARK_MASTER}/json/").json()
        workers = pd.DataFrame([{"worker": w["id"], "state": w["state"], "cores": w["cores"],
                                 "cores used": w["coresused"], "memory MB": w["memory"],
                                 "memory used MB": w["memoryused"]} for w in j.get("workers", [])])
        return {"status": j.get("status"), "alive": j.get("aliveworkers"), "workers": workers}
    except Exception as e:      # noqa: BLE001
        return {"error": f"Spark master not reachable ({type(e).__name__})"}


@st.cache_data(ttl=30, show_spinner=False)
def mapreduce_total():
    """Sum of the counts of the MapReduce wordcount (one key per non-compliant sample)."""
    try:
        if IS_WEB:
            base = f"{LAKE}/mr/nc_counts"
            text = webhdfs_open(f"{base}/part-r-00000").text
        else:
            text = open(os.path.join(LAKE, "mr", "nc_counts", "part-r-00000"), encoding="utf-8").read()
        return {"total": sum(int(l.split("\t")[1]) for l in text.splitlines() if "\t" in l)}
    except Exception as e:      # noqa: BLE001
        return {"error": f"MapReduce result not found ({type(e).__name__}): run step 5 of RUN.md"}


def monthly_cost(lake_mb, curated_mb, scans, nodes, hours, factor=10, p_storage=20.0, p_scan=5.0, p_node=0.25):
    """Illustrative prices of Chapter 10: storage 20 EUR/TB-month, scan 5 EUR/TB, node 0.25 EUR/hour."""
    lake_tb = lake_mb * factor / 1e6
    scan_tb = curated_mb * factor / 1e6 * scans
    rows = [("Storage", f"{lake_tb:.4f} TB x {p_storage:g} EUR", lake_tb * p_storage),
            ("Scans", f"{scans} scans x {curated_mb * factor / 1e6:.4f} TB x {p_scan:g} EUR", scan_tb * p_scan),
            ("Nodes", f"{nodes} nodes x {hours} h x {p_node:g} EUR", nodes * hours * p_node)]
    return pd.DataFrame(rows, columns=["item", "calculation", "EUR / month"])
