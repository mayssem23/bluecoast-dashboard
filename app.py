"""BlueCoast dashboard: login, role-based navigation, two pages (analytics, governance)."""
import os

import streamlit as st

from lib import analytics, auth, governance

auth.load_dotenv()
st.set_page_config(page_title="BlueCoast", page_icon="🌊", layout="wide")
try:                                    # online demo: passwords come from the Streamlit "Secrets" box
    for k, v in st.secrets.items():
        os.environ.setdefault(k, str(v))
except Exception:                       # noqa: BLE001 - no secrets file (Docker and local runs use .env)
    pass

if "user" not in st.session_state:
    st.session_state.user = None

if st.session_state.user is None:
    _, mid, _ = st.columns([1, 1.4, 1])
    mid.title("🌊 BlueCoast")
    mid.write("Bathing water quality of Tunisian beaches. Sign in to continue.")
    if not auth.passwords_configured():
        st.error("No password is configured. Copy .env.example to .env and restart (see README).")
    with mid.form("login"):
        name = st.text_input("User")
        pwd = st.text_input("Password", type="password")
        go = st.form_submit_button("Sign in")
    if go:
        user = auth.check(name, pwd)
        if user:
            st.session_state.user = user
            st.rerun()
        else:
            mid.error("Wrong user or password.")
    st.stop()

user = st.session_state.user
pages = ["Analytics"] + (["Governance"] if user["role"] == "governance" else [])
st.sidebar.markdown(f"**{user['name']}**  \nrole: {user['role']}")
choice = st.sidebar.radio("Page", pages, label_visibility="collapsed") if len(pages) > 1 else pages[0]
if st.sidebar.button("Sign out"):
    auth.log_access(user["name"], user["role"], "logout")
    st.session_state.user = None
    st.rerun()

try:
    if choice == "Governance":
        governance.render(user)       # also re-checked inside data.load: role must be governance
    else:
        analytics.render(user)
except PermissionError as e:
    st.error(f"Access denied: {e}")
except Exception as e:                # noqa: BLE001 - tell the user what is wrong instead of a stack trace
    st.error(f"Data not available: {e}. Check LAKE and that the gold tables exist (RUN.md step 6).")
