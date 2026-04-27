
"""
dashboard.py - Real-time Streamlit monitoring dashboard.

Run with:
    streamlit run dashboard.py

Dependencies:
    pip install streamlit pandas plotly streamlit-autorefresh

The dashboard reads live data from the SQLite database and refreshes
automatically. The background monitoring loop is started once per
Streamlit process using session_state to prevent duplicate threads.

Changes from original:
    - Fixed blocking time.sleep() → replaced with st_autorefresh
    - Fixed XSS vulnerability in device cards (html.escape)
    - Fixed plotly_chart width parameter (use_container_width=True)
    - Added "Add Device" form in sidebar
    - Added "Stress Test" button for alert testing
    - Added try/except error handling around DB calls
"""

import html
import math
import threading
import time
import streamlit as st
import pandas as pd
import plotly.graph_objects as go
from datetime import datetime
from streamlit_autorefresh import st_autorefresh

import database as db
import monitor as mon
from utils import load_config, format_duration, status_emoji


# ── Page config ───────────────────────────────────────────────────────────────
st.set_page_config(
    page_title="NetWatch — Network Monitor",
    page_icon="🛰️",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ── Custom CSS — dark industrial theme ────────────────────────────────────────
st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Space+Mono:wght@400;700&family=Inter:wght@300;400;500;600&display=swap');

:root {
    --bg-base:#0a0e1a; --bg-card:#111827; --bg-card2:#1a2235; --border:#1e2d45;
    --accent-blue:#3b82f6; --accent-cyan:#06b6d4; --green:#22c55e; --yellow:#f59e0b;
    --red:#ef4444; --text-primary:#e2e8f0; --text-muted:#64748b;
    --mono:'Space Mono', monospace; --sans:'Inter', sans-serif;
}

html, body, [data-testid="stAppViewContainer"] {
    background-color: var(--bg-base) !important;
    color: var(--text-primary) !important;
    font-family: var(--sans) !important;
}
[data-testid="stSidebar"] { background-color:#0d1526 !important; border-right:1px solid var(--border); }
[data-testid="stHeader"] { background:transparent !important; }

.metric-card {
    background:var(--bg-card); border:1px solid var(--border); border-radius:12px;
    padding:20px 24px; margin-bottom:16px; position:relative; overflow:hidden;
}
.metric-card::before {
    content:''; position:absolute; top:0; left:0; width:4px; height:100%;
}
.card-online::before  { background:var(--green); }
.card-offline::before { background:var(--red); }
.card-degraded::before{ background:var(--yellow); }

.device-name {
    font-family:var(--mono); font-size:13px; font-weight:700;
    color:var(--accent-cyan); text-transform:uppercase; letter-spacing:1px;
}
.device-ip { font-family:var(--mono); font-size:11px; color:var(--text-muted); }

.status-badge {
    display:inline-block; padding:3px 10px; border-radius:20px;
    font-size:11px; font-weight:600; font-family:var(--mono);
    margin-top:8px;
}
.badge-online  { background:rgba(34,197,94,.15);  color:var(--green);  border:1px solid rgba(34,197,94,.3); }
.badge-offline { background:rgba(239,68,68,.15);  color:var(--red);    border:1px solid rgba(239,68,68,.3); }
.badge-degraded{ background:rgba(245,158,11,.15); color:var(--yellow); border:1px solid rgba(245,158,11,.3); }

.metric-row { display:flex; justify-content:space-between; margin-top:12px; gap:8px; }
.metric-pill { flex:1; background:var(--bg-card2); border-radius:8px; padding:8px 10px; text-align:center; }
.pill-label { font-size:9px; color:var(--text-muted); font-family:var(--mono); }
.pill-value { font-size:14px; font-weight:600; font-family:var(--mono); color:var(--text-primary); }
.pill-value.warn { color:var(--yellow); }
.pill-value.crit { color:var(--red); }

.stat-box {
    background:var(--bg-card); border:1px solid var(--border); border-radius:10px;
    padding:16px 20px; text-align:center;
}
.stat-value { font-family:var(--mono); font-size:28px; font-weight:700; color:var(--accent-cyan); }
.stat-label { font-size:11px; color:var(--text-muted); margin-top:4px; font-family:var(--mono); }

.section-header {
    font-family:var(--mono); font-size:11px; color:var(--text-muted);
    text-transform:uppercase; letter-spacing:2px; border-bottom:1px solid var(--border);
    padding-bottom:8px; margin:8px 0 16px;
}

.stress-banner {
    background:rgba(239,68,68,.1); border:1px solid rgba(239,68,68,.3);
    border-radius:10px; padding:10px 16px; margin-bottom:12px;
    font-family:'Space Mono', monospace; font-size:12px; color:#ef4444;
}
</style>
""", unsafe_allow_html=True)


# ── Helpers ───────────────────────────────────────────────────────────────────

def _plotly_dark(title: str = "", height: int = 300) -> dict:
    return dict(
        title=title,
        height=height,
        margin=dict(l=10, r=10, t=30 if title else 10, b=10),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(17,24,39,0.6)",
        font=dict(family="Space Mono, monospace", color="#94a3b8", size=10),
        xaxis=dict(gridcolor="#1e2d45", linecolor="#1e2d45"),
        yaxis=dict(gridcolor="#1e2d45", linecolor="#1e2d45"),
    )


def _pill_class(value, warn=75, crit=90):
    if value is None:
        return ""
    if value >= crit:
        return " crit"
    if value >= warn:
        return " warn"
    return ""


def _fmt(value, suffix="", decimals=1):
    if value is None:
        return "—"
    return f"{value:.{decimals}f}{suffix}"


def _ensure_monitor_running():
    if "monitor_started" not in st.session_state:
        db.init_database()
        mon.start_monitoring()
        st.session_state["monitor_started"] = True


# ── Stress test ───────────────────────────────────────────────────────────────

def _stress_worker(duration: int = 30):
    """Burns CPU in a background daemon thread for `duration` seconds."""
    end = time.time() + duration
    while time.time() < end:
        _ = math.sqrt(999_999 ** 2)


def _start_stress_test(duration: int = 30):
    t = threading.Thread(target=_stress_worker, args=(duration,), daemon=True)
    t.start()
    st.session_state["stress_end"] = time.time() + duration


def _stress_seconds_left() -> int:
    end = st.session_state.get("stress_end", 0)
    return max(0, int(end - time.time()))


# ── Render helpers ────────────────────────────────────────────────────────────

def render_device_card(m: dict):
    status = m.get("status", "offline")
    dtype  = m.get("device_type", "server")
    icon   = "🖥️" if dtype == "server" else "📹"

    # FIX: escape user-controlled values before injecting into HTML
    device_name = html.escape(str(m.get("device_name", "")))
    device_ip   = html.escape(str(m.get("device_ip",   "")))

    cpu  = m.get("cpu_percent")
    ram  = m.get("ram_percent")
    disk = m.get("disk_percent")
    lat  = m.get("latency_ms")

    card_class  = f"metric-card card-{status}"
    badge_class = f"status-badge badge-{status}"

    if dtype == "server":
        pills_html = f"""
        <div class="metric-row">
          <div class="metric-pill"><div class="pill-label">CPU</div><div class="pill-value{_pill_class(cpu)}">{_fmt(cpu,'%')}</div></div>
          <div class="metric-pill"><div class="pill-label">RAM</div><div class="pill-value{_pill_class(ram)}">{_fmt(ram,'%')}</div></div>
          <div class="metric-pill"><div class="pill-label">Disk</div><div class="pill-value{_pill_class(disk)}">{_fmt(disk,'%')}</div></div>
          <div class="metric-pill"><div class="pill-label">Latency</div><div class="pill-value{_pill_class(lat,100,200)}">{_fmt(lat,' ms')}</div></div>
        </div>"""
    else:
        pills_html = f"""
        <div class="metric-row">
          <div class="metric-pill"><div class="pill-label">Latency</div><div class="pill-value{_pill_class(lat,100,200)}">{_fmt(lat,' ms')}</div></div>
        </div>"""

    st.markdown(f"""
    <div class="{card_class}">
      <div class="device-name">{icon} {device_name}</div>
      <div class="device-ip">{device_ip}</div>
      <span class="{badge_class}">{status_emoji(status)} {status}</span>
      {pills_html}
    </div>
    """, unsafe_allow_html=True)


def render_latency_chart(history_df: pd.DataFrame):
    df = history_df[history_df["latency_ms"].notna()].copy()
    if df.empty:
        st.info("No latency data yet.")
        return

    fig = go.Figure()
    for dev in df["device_name"].unique():
        ddf = df[df["device_name"] == dev]
        fig.add_trace(go.Scatter(
            x=ddf["timestamp"], y=ddf["latency_ms"],
            mode="lines", name=dev,
        ))
    fig.update_layout(**_plotly_dark("Latency (ms)", 280))
    # FIX: correct parameter name
    st.plotly_chart(fig, use_container_width=True)


# ── Sidebar ───────────────────────────────────────────────────────────────────

def render_sidebar(config: dict, refresh_rate_default: int = 10) -> int:
    with st.sidebar:
        st.markdown("## 🛰️ NETWATCH")
        refresh_rate = st.slider("Auto-refresh (s)", 5, 60, refresh_rate_default, step=5)

        # ── Existing devices ──────────────────────────────────────────────────
        st.markdown("### 📡 Devices")
        for dev in config.get("devices", []):
            st.caption(f"{dev['name']} — {dev['ip']}")

        st.markdown("---")

        # ── Add device form ───────────────────────────────────────────────────
        st.markdown("### ➕ Add Device")
        with st.form("add_device_form", clear_on_submit=True):
            new_name = st.text_input("Device name", placeholder="e.g. Router-01")
            new_ip   = st.text_input("IP address",  placeholder="e.g. 192.168.1.1")
            new_type = st.selectbox("Type", ["server", "camera"])
            submitted = st.form_submit_button("Add Device")

            if submitted:
                if new_name.strip() and new_ip.strip():
                    try:
                        db.add_device(new_name.strip(), new_ip.strip(), new_type)
                        st.success(f"✅ Added {new_name}")
                        st.rerun()
                    except Exception as e:
                        st.error(f"Failed to add device: {e}")
                else:
                    st.warning("Please fill in both name and IP.")

        st.markdown("---")

        # ── Stress test ───────────────────────────────────────────────────────
        st.markdown("### 🔥 Stress Test")
        stress_left = _stress_seconds_left()

        if stress_left > 0:
            st.markdown(
                f'<div class="stress-banner">⚡ RUNNING — {stress_left}s left</div>',
                unsafe_allow_html=True,
            )
        else:
            duration = st.select_slider(
                "Duration", options=[15, 30, 60, 120], value=30,
                format_func=lambda v: f"{v}s",
            )
            st.caption("Burns CPU to trigger alert thresholds — safe, stops automatically.")
            if st.button("🔥 Start Stress Test", use_container_width=True):
                _start_stress_test(duration)
                st.rerun()

    return refresh_rate


# ── Main ──────────────────────────────────────────────────────────────────────

def main():
    _ensure_monitor_running()

    config = load_config()

    # Sidebar — returns chosen refresh rate
    refresh_rate = render_sidebar(config)

    # FIX: non-blocking auto-refresh (replaces time.sleep + st.rerun at bottom)
    st_autorefresh(interval=refresh_rate * 1000, key="dashboard_autorefresh")

    # ── Fetch data with error handling ────────────────────────────────────────
    try:
        latest_metrics = db.get_latest_metrics()
    except Exception as e:
        st.error(f"Database error (metrics): {e}")
        latest_metrics = []

    try:
        history_rows = db.get_all_device_history(hours=6)
    except Exception as e:
        st.error(f"Database error (history): {e}")
        history_rows = []

    history_df = pd.DataFrame(history_rows)
    if not history_df.empty:
        history_df["timestamp"] = pd.to_datetime(history_df["timestamp"])

    # ── Summary stats ─────────────────────────────────────────────────────────
    total    = len(latest_metrics)
    online   = sum(1 for m in latest_metrics if m.get("status") == "online")
    offline  = sum(1 for m in latest_metrics if m.get("status") == "offline")
    degraded = sum(1 for m in latest_metrics if m.get("status") == "degraded")

    st.markdown("## 🛰️ Network Operations Center")

    # Stress test banner (main area)
    stress_left = _stress_seconds_left()
    if stress_left > 0:
        st.markdown(
            f'<div class="stress-banner">⚡ STRESS TEST RUNNING — {stress_left}s remaining — monitoring alerts now</div>',
            unsafe_allow_html=True,
        )

    c1, c2, c3, c4 = st.columns(4)
    with c1:
        st.markdown(f'<div class="stat-box"><div class="stat-value">{total}</div><div class="stat-label">Total</div></div>', unsafe_allow_html=True)
    with c2:
        st.markdown(f'<div class="stat-box"><div class="stat-value" style="color:#22c55e">{online}</div><div class="stat-label">Online</div></div>', unsafe_allow_html=True)
    with c3:
        st.markdown(f'<div class="stat-box"><div class="stat-value" style="color:#ef4444">{offline}</div><div class="stat-label">Offline</div></div>', unsafe_allow_html=True)
    with c4:
        st.markdown(f'<div class="stat-box"><div class="stat-value" style="color:#f59e0b">{degraded}</div><div class="stat-label">Degraded</div></div>', unsafe_allow_html=True)

    # ── Device cards ──────────────────────────────────────────────────────────
    st.markdown('<div class="section-header">Live Device Status</div>', unsafe_allow_html=True)
    if latest_metrics:
        cols = st.columns(3)
        for i, m in enumerate(latest_metrics):
            with cols[i % 3]:
                render_device_card(m)
    else:
        st.info("No devices found. Add one from the sidebar.")

    # ── Latency chart ─────────────────────────────────────────────────────────
    st.markdown('<div class="section-header">Latency Trends</div>', unsafe_allow_html=True)
    render_latency_chart(history_df)

    st.markdown(
        f"<div style='text-align:right;font-size:10px;color:#334155;'>Updated: {datetime.now().strftime('%H:%M:%S')}</div>",
        unsafe_allow_html=True,
    )


if __name__ == "__main__":
    main()
