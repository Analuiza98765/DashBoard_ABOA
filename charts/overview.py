import plotly.express as px
import streamlit as st

from charts.style import BRAND_COLORS, BRAND_PURPLE, style_chart


def render_overview(filtered, financial_donations):
    financial_total = financial_donations["Quantidade"].sum()
    donor_count = filtered["Nome do Doador"].nunique()

    metric_a, metric_b, metric_c = st.columns(3)
    metric_a.metric(
        "Doações no período",
        "{:,}".format(len(filtered)).replace(",", "."),
    )
    metric_b.metric("Doadores", "{:,}".format(donor_count).replace(",", "."))
    metric_c.metric(
        "Doações financeiras",
        "R$ {:,.2f}".format(financial_total)
        .replace(",", "X")
        .replace(".", ",")
        .replace("X", "."),
    )

    st.subheader("Quantidade recebida por unidade")
    unit_totals = (
        filtered.dropna(subset=["Quantidade", "Unidade"])
        .groupby("Unidade", as_index=False)["Quantidade"]
        .sum()
    )
    unit_totals = unit_totals[
        ~unit_totals["Unidade"].astype(str).str.strip().str.upper().eq("R$")
    ]
    if unit_totals.empty:
        st.info("Não há doações de itens para os filtros selecionados.")
    else:
        st.caption(
            "As unidades são apresentadas separadamente e não devem ser somadas entre si."
        )
        st.plotly_chart(
            style_chart(
                px.bar(
                    unit_totals,
                    x="Unidade",
                    y="Quantidade",
                    color="Unidade",
                    color_discrete_sequence=BRAND_COLORS,
                    text_auto=".2f",
                    labels={
                        "Quantidade": "Quantidade recebida",
                        "Unidade": "Unidade",
                    },
                ).update_layout(showlegend=False)
            ),
            width="stretch",
        )

    chart_left, chart_right = st.columns(2)
    with chart_left:
        st.subheader("Doações por tipo")
        by_type = filtered.groupby("Tipo de Doação", as_index=False).size().rename(
            columns={"size": "Doações"}
        )
        if by_type.empty:
            st.info("Sem registros para exibir.")
        else:
            st.plotly_chart(
                style_chart(
                    px.bar(
                        by_type,
                        x="Tipo de Doação",
                        y="Doações",
                        color="Tipo de Doação",
                        color_discrete_sequence=BRAND_COLORS,
                        text="Doações",
                    ).update_layout(showlegend=False)
                ),
                width="stretch",
            )

    with chart_right:
        st.subheader("Doações por polo")
        by_pole = filtered.groupby("Polo de Destino", as_index=False).size().rename(
            columns={"size": "Doações"}
        )
        if by_pole.empty:
            st.info("Sem registros para exibir.")
        else:
            st.plotly_chart(
                style_chart(
                    px.bar(
                        by_pole,
                        x="Polo de Destino",
                        y="Doações",
                        color="Polo de Destino",
                        color_discrete_sequence=BRAND_COLORS,
                        text="Doações",
                    ).update_layout(showlegend=False)
                ),
                width="stretch",
            )

    st.subheader("Entradas ao longo do tempo")
    by_day = (
        filtered.dropna(subset=["Data de Entrada"])
        .assign(Data=lambda frame: frame["Data de Entrada"].dt.date)
        .groupby("Data", as_index=False)
        .size()
        .rename(columns={"size": "Doações"})
    )
    if by_day.empty:
        st.info("Sem datas válidas para exibir no período selecionado.")
    else:
        st.plotly_chart(
            style_chart(
                px.line(
                    by_day,
                    x="Data",
                    y="Doações",
                    markers=True,
                    color_discrete_sequence=[BRAND_PURPLE],
                    labels={"Data": "Data de entrada"},
                ).update_traces(line={"width": 3}, marker={"size": 8})
            ),
            width="stretch",
        )
