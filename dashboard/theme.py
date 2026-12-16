import plotly.io as pio

CARD_BG = "#171a1d"  # site.css dark --surface
GRID = "#272c31"     # dark --border
TEXT = "#c9d1d9"
ACCENT = "#58a6ff"
ACCENT_2 = "#f0883e"
HOVER_BG = "#1f2327"  # dark --surface-2

# Semantic status colors (KPI cards, callouts)
POSITIVE = "#3fb950"  # best / improvement
NEGATIVE = "#f85149"  # worst / regression
WARNING = "#d29922"   # elevated / caution
 
SEVERITY_ORDER = ["Good", "Satisfactory", "Moderate", "Poor", "Very Poor", "Severe"]
SEVERITY_COLORS = {
    "Good": "#3fb950",
    "Satisfactory": "#7ee787",
    "Moderate": "#d29922",
    "Poor": "#db6d28",
    "Very Poor": "#f85149",
    "Severe": "#8b1a1a",
}
PERIOD_COLORS = {
    "rest of the year(Mar-Sep)": "#3fb950",
    "late_winter(Jan-Feb)": "#d29922",
    "stubble_season(Oct-Nov)": "#db6d28",
    "early_winter(Dec)": "#8b1a1a",
}
PERIOD_LABELS = {
    "early_winter(Dec)": "Early Winter (Dec)",
    "stubble_season(Oct-Nov)": "Stubble Season (Oct-Nov)",
    "late_winter(Jan-Feb)": "Late Winter (Jan-Feb)",
    "rest of the year(Mar-Sep)": "Rest of Year (Mar-Sep)",
}
 
 
def base_layout(fig, height, top_margin=60):
    fig.update_layout(
        template="plotly_dark",
        paper_bgcolor=CARD_BG,
        plot_bgcolor=CARD_BG,
        font=dict(family="Inter, Helvetica, Arial, sans-serif", color=TEXT, size=13),
        margin=dict(l=56, r=36, t=top_margin, b=56),
        height=height,
        hovermode="closest",
        hoverlabel=dict(bgcolor=HOVER_BG, bordercolor=ACCENT,
                         font=dict(family="Inter, Helvetica, Arial, sans-serif", color="#ffffff", size=12)),
        xaxis=dict(gridcolor=GRID, griddash="dot", gridwidth=1, zeroline=False),
        yaxis=dict(gridcolor=GRID, griddash="dot", gridwidth=1, zeroline=False),
        legend=dict(bgcolor="rgba(0,0,0,0)"),
    )
    return fig

def to_div(fig):
    return pio.to_html(fig, include_plotlyjs=False, full_html=False, config={"displaylogo": False})