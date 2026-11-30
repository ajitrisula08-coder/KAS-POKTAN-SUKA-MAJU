"""Tema visual bernuansa teknologi (neon di atas latar gelap)."""

from __future__ import annotations

import html

import plotly.graph_objects as go
import plotly.io as pio

NEON = ["#22d3ee", "#34d399", "#a78bfa", "#f472b6", "#facc15", "#60a5fa", "#fb923c", "#2dd4bf"]

CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Orbitron:wght@500;700&family=Inter:wght@400;500;600&family=JetBrains+Mono:wght@500&display=swap');

:root {
  --bg: #050b18;
  --panel: rgba(13, 27, 52, 0.72);
  --line: rgba(34, 211, 238, 0.22);
  --cyan: #22d3ee;
  --green: #34d399;
  --violet: #a78bfa;
  --red: #f87171;
  --text: #e2e8f0;
  --muted: #94a3b8;
}

html, body, [class*="css"], .stApp { font-family: 'Inter', sans-serif; }

.stApp {
  background:
    radial-gradient(1200px 600px at 85% -10%, rgba(34,211,238,0.10), transparent 60%),
    radial-gradient(900px 500px at -10% 110%, rgba(52,211,153,0.08), transparent 60%),
    linear-gradient(rgba(34,211,238,0.035) 1px, transparent 1px) 0 0 / 34px 34px,
    linear-gradient(90deg, rgba(34,211,238,0.035) 1px, transparent 1px) 0 0 / 34px 34px,
    var(--bg);
  color: var(--text);
}

h1, h2, h3 { font-family: 'Orbitron', sans-serif !important; letter-spacing: .5px; }
h1 { font-size: 1.6rem !important; }
h2, h3 { color: #cffafe !important; font-size: 1.1rem !important; }

/* Sidebar */
section[data-testid="stSidebar"] {
  background: linear-gradient(180deg, #06142b 0%, #040a16 100%);
  border-right: 1px solid var(--line);
}
section[data-testid="stSidebar"] .block-container { padding-top: 1rem !important; }
section[data-testid="stSidebar"] h1 {
  font-size: 1.05rem !important; color: var(--cyan) !important;
  text-shadow: 0 0 12px rgba(34,211,238,.55); margin-top: 0 !important;
}

/* Kartu metrik */
div[data-testid="stMetric"] {
  background: var(--panel);
  border: 1px solid var(--line);
  border-radius: 14px;
  padding: 14px 16px;
  box-shadow: 0 0 0 1px rgba(34,211,238,0.05), 0 8px 24px rgba(0,0,0,.35),
              inset 0 1px 0 rgba(255,255,255,0.04);
  backdrop-filter: blur(6px);
  position: relative; overflow: hidden;
}
div[data-testid="stMetric"]::before {
  content: ""; position: absolute; left: 0; top: 0; height: 2px; width: 100%;
  background: linear-gradient(90deg, var(--cyan), var(--green), transparent);
}
div[data-testid="stMetricLabel"] p {
  color: var(--muted) !important; font-size: .78rem !important;
  text-transform: uppercase; letter-spacing: 1px;
}
div[data-testid="stMetricValue"] {
  font-family: 'JetBrains Mono', monospace; color: #f8fafc;
  font-size: 1.35rem !important;
}

/* Hero */
.hero {
  border: 1px solid var(--line); border-radius: 18px; padding: 18px 22px; margin-bottom: 18px;
  background: linear-gradient(120deg, rgba(34,211,238,.12), rgba(52,211,153,.06) 45%, rgba(167,139,250,.08));
  box-shadow: 0 0 30px rgba(34,211,238,.08);
}
.hero .eyebrow { font-family: 'JetBrains Mono', monospace; color: var(--cyan); font-size: .75rem; letter-spacing: 2px; }
.hero .title { font-family: 'Orbitron', sans-serif; font-size: 1.55rem; color: #f8fafc; margin: 4px 0; }
.hero .sub { color: var(--muted); font-size: .9rem; }
.badge {
  display: inline-block; padding: 2px 10px; border-radius: 999px; font-size: .75rem;
  font-family: 'JetBrains Mono', monospace; margin-right: 6px; margin-top: 6px;
  border: 1px solid var(--line); color: var(--cyan); background: rgba(34,211,238,.08);
}
.badge.green { color: var(--green); border-color: rgba(52,211,153,.35); background: rgba(52,211,153,.08); }
.badge.amber { color: #facc15; border-color: rgba(250,204,21,.35); background: rgba(250,204,21,.08); }
.badge.red { color: var(--red); border-color: rgba(248,113,113,.4); background: rgba(248,113,113,.08); }

/* Panel saldo besar */
.saldo-card {
  border-radius: 18px; padding: 20px 24px; margin: 6px 0 16px 0;
  border: 1px solid rgba(52,211,153,.45);
  background: linear-gradient(135deg, rgba(6,78,59,.55), rgba(8,47,73,.55));
  box-shadow: 0 0 28px rgba(52,211,153,.18);
}
.saldo-card .label { color: #a7f3d0; font-size: .8rem; letter-spacing: 2px; font-family: 'JetBrains Mono', monospace; }
.saldo-card .value { font-family: 'Orbitron', sans-serif; font-size: 2.1rem; color: #ecfeff;
  text-shadow: 0 0 18px rgba(34,211,238,.45); }
.saldo-card.minus { border-color: rgba(248,113,113,.5); background: linear-gradient(135deg, rgba(127,29,29,.5), rgba(8,47,73,.5)); }

/* Tombol */
.stButton > button, .stDownloadButton > button, div[data-testid="stFormSubmitButton"] > button, .stLinkButton > a {
  border-radius: 10px !important; border: 1px solid rgba(34,211,238,.5) !important;
  background: linear-gradient(135deg, rgba(34,211,238,.18), rgba(52,211,153,.12)) !important;
  color: #ecfeff !important; font-weight: 600 !important;
  transition: box-shadow .2s ease, transform .1s ease;
}
.stButton > button:hover, .stDownloadButton > button:hover,
div[data-testid="stFormSubmitButton"] > button:hover, .stLinkButton > a:hover {
  box-shadow: 0 0 16px rgba(34,211,238,.45); transform: translateY(-1px);
}

/* Form, tab, expander, tabel */
div[data-testid="stForm"], div[data-testid="stExpander"] {
  background: var(--panel); border: 1px solid var(--line) !important; border-radius: 14px;
}
button[data-baseweb="tab"] { font-family: 'JetBrains Mono', monospace; }
button[data-baseweb="tab"][aria-selected="true"] { color: var(--cyan) !important; }
div[data-testid="stDataFrame"] { border: 1px solid var(--line); border-radius: 12px; overflow: hidden; }
hr { border-color: var(--line) !important; }

.footer-note { color: var(--muted); font-size: .72rem; font-family: 'JetBrains Mono', monospace; }
</style>
"""


def apply(st):
    st.markdown(CSS, unsafe_allow_html=True)


def hero(st, eyebrow: str, title: str, sub: str = "", badges: list | None = None):
    badge_html = "".join(
        f'<span class="badge {html.escape(cls)}">{html.escape(text)}</span>'
        for text, cls in (badges or [])
    )
    st.markdown(
        f"""<div class="hero"><div class="eyebrow">{html.escape(eyebrow)}</div>
        <div class="title">{html.escape(title)}</div>
        <div class="sub">{html.escape(sub)}</div>{badge_html}</div>""",
        unsafe_allow_html=True,
    )


def saldo_card(st, label: str, value_text: str, minus: bool = False):
    st.markdown(
        f"""<div class="saldo-card{' minus' if minus else ''}">
        <div class="label">{html.escape(label)}</div>
        <div class="value">{html.escape(value_text)}</div></div>""",
        unsafe_allow_html=True,
    )


def register_plotly_template():
    template = go.layout.Template(pio.templates["plotly_dark"])
    template.layout.update(
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        colorway=NEON,
        font=dict(family="Inter, sans-serif", color="#cbd5e1"),
        xaxis=dict(gridcolor="rgba(148,163,184,0.12)", zerolinecolor="rgba(148,163,184,0.2)"),
        yaxis=dict(gridcolor="rgba(148,163,184,0.12)", zerolinecolor="rgba(148,163,184,0.2)"),
        margin=dict(l=10, r=10, t=30, b=10),
        legend=dict(bgcolor="rgba(0,0,0,0)"),
    )
    pio.templates["kas_neon"] = template
    pio.templates.default = "kas_neon"
