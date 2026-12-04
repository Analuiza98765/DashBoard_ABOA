BRAND_COLORS = [
    "#7027A5",
    "#A23AC7",
    "#D43C9A",
    "#BF65D8",
    "#583078",
    "#E77BB7",
]
BRAND_PURPLE = "#7027A5"


def style_chart(chart):
    return chart.update_layout(
        template="plotly_white",
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font={"family": "Arial, sans-serif", "color": "#493659", "size": 13},
        margin={"l": 12, "r": 12, "t": 24, "b": 12},
    ).update_xaxes(showgrid=False, linecolor="#eadcf2").update_yaxes(
        gridcolor="#f0e9f4", zerolinecolor="#eadcf2"
    )
