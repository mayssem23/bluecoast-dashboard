"""Data access layer. The access rule is enforced HERE, when the tables are loaded,
so no page can draw data the user is not allowed to see (not only hidden in the interface).

LAKE = ./data/lake                                  -> local mode (folders gold/<table>/part-*.parquet)
LAKE = http://namenode:9870/webhdfs/v1/bluecoast    -> WebHDFS mode (Docker, as in Chapter 9)
"""
import io
import os
import time

import pandas as pd
import requests
import streamlit as st

LAKE = os.environ.get("LAKE", "./data/lake").rstrip("/")
IS_WEB = LAKE.startswith("http")
GOV_TABLES = {"quality", "reject_reasons"}      # governance role only
NO_BEACH = {"fortnight_gov", "hist"}            # aggregates without a beach column
PRIVATE_CLASS = "not classified"


def webhdfs_open(url, timeout=20, attempts=6):
    """OPEN a file over WebHDFS. The NameNode redirects to one DataNode holding the block; just after a
    DataNode stops it may still be chosen (Q7), so ask again until a live replica answers."""
    for i in range(attempts):
        try:
            r = requests.get(url, params={"op": "OPEN"}, timeout=(4, timeout))
            r.raise_for_status()
            return r
        except requests.RequestException:
            if i == attempts - 1:
                raise
            time.sleep(0.5)


@st.cache_data(ttl=60, show_spinner=False)
def _raw(name, lake):
    """Read one gold table (all its part files). Cached 60 s, so a new Spark run shows up quickly."""
    base = f"{lake}/gold/{name}"
    if lake.startswith("http"):
        r = requests.get(base, params={"op": "LISTSTATUS"}, timeout=15)
        r.raise_for_status()
        parts = [s["pathSuffix"] for s in r.json()["FileStatuses"]["FileStatus"]
                 if s["pathSuffix"].endswith(".parquet")]
        frames = []
        for p in parts:   # OPEN answers with a redirect to a DataNode; requests follows it
            c = webhdfs_open(f"{base}/{p}")
            frames.append(pd.read_parquet(io.BytesIO(c.content)))
        return pd.concat(frames, ignore_index=True)
    return pd.read_parquet(base)


def load(name, user):
    """Load a gold table AS SEEN BY this user. Raises PermissionError if the role may not read it."""
    if name in GOV_TABLES and user["role"] != "governance":
        raise PermissionError(f"role '{user['role']}' may not read '{name}'")
    df = _raw(name, LAKE).copy()
    if name in GOV_TABLES:
        return df
    if user.get("governorate") and "governorate" in df.columns:        # row rule: health office
        df = df[df["governorate"] == user["governorate"]]
    if user.get("public"):                                              # row rule: public view
        if name in NO_BEACH:        # cannot be limited to classified beaches -> not served at all
            return df.iloc[0:0]
        hidden = _raw("classes", LAKE).query("`class` == @PRIVATE_CLASS")["beach"]
        df = df[~df["beach"].isin(hidden)] if "beach" in df.columns else df
        if name == "classes":
            df = df[df["class"] != PRIVATE_CLASS]
    return df.reset_index(drop=True)


def last_run():
    """Date of the last Spark run (not sensitive: used in the lineage box for every role)."""
    return str(_raw("quality", LAKE)["last_run"].iloc[0])


def share(df, num="n_nc", den="n"):
    """Ratio KPI from sums, never an average of ratios. Returns NaN on an empty selection."""
    d = df[den].sum()
    return df[num].sum() / d if d else float("nan")
