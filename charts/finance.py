import plotly.express as px
import streamlit as st

from charts.style import BRAND_COLORS, BRAND_PURPLE, style_chart


def render_finance(financial_donations):
    st.subheader("Acompanhamento das doações em dinheiro")
    st.caption("Valores em reais, considerando os filtros selecionados.")

    if financial_donations.empty:
        st.info("Não há doações em dinheiro para os filtros selecionados.")
        return

    valid_amounts = financial_donations["Quantidade"].dropna()
    total_received = valid_amounts.sum()
    average_donation = valid_amounts.mean() if not valid_amounts.empty else 0
    financial_donor_count = financial_donations["Nome do Doador"].nunique()

    finance_metric_a, finance_metric_b = st.columns(2)
    finance_metric_a.metric(
        "Total recebido",
        "R$ {:,.2f}".format(total_received)
        .replace(",", "X")
        .replace(".", ",")
        .replace("X", "."),
    )
    finance_metric_b.metric("Doações em dinheiro", len(financial_donations))
    finance_metric_c, finance_metric_d = st.columns(2)
    finance_metric_c.metric(
        "Valor médio",
        "R$ {:,.2f}".format(average_donation)
        .replace(",", "X")
        .replace(".", ",")
        .replace("X", "."),
    )
    finance_metric_d.metric("Doadores", financial_donor_count)

    finance_chart_left, finance_chart_right = st.columns(2)
    with finance_chart_left:
        st.subheader("Valores recebidos ao longo do tempo")
        financial_by_day = (
            financial_donations.dropna(
                subset=["Data de Entrada", "Quantidade"]
            )
            .assign(Data=lambda frame: frame["Data de Entrada"].dt.date)
            .groupby("Data", as_index=False)["Quantidade"]
            .sum()
        )
        if financial_by_day.empty:
            st.info("Não há datas válidas para exibir a evolução financeira.")
        else:
            trend_chart = px.line(
                financial_by_day,
                x="Data",
                y="Quantidade",
                markers=True,
                color_discrete_sequence=[BRAND_PURPLE],
                labels={
                    "Data": "Data de entrada",
                    "Quantidade": "Valor recebido (R$)",
                },
            ).update_traces(line={"width": 3}, marker={"size": 8})
            trend_chart.update_layout(separators=".,")
            trend_chart.update_yaxes(tickprefix="R$ ", tickformat=",.2f")
            st.plotly_chart(style_chart(trend_chart), width="stretch")

    with finance_chart_right:
        st.subheader("Valores recebidos por polo")
        financial_by_pole = (
            financial_donations.dropna(
                subset=["Polo de Destino", "Quantidade"]
            )
            .groupby("Polo de Destino", as_index=False)["Quantidade"]
            .sum()
            .sort_values("Quantidade", ascending=False)
        )
        if financial_by_pole.empty:
            st.info("Não há polos com valores financeiros para exibir.")
        else:
            pole_chart = px.bar(
                financial_by_pole,
                x="Polo de Destino",
                y="Quantidade",
                color="Polo de Destino",
                color_discrete_sequence=BRAND_COLORS,
                text_auto=".2f",
                labels={
                    "Polo de Destino": "Polo",
                    "Quantidade": "Valor recebido (R$)",
                },
            ).update_layout(showlegend=False, separators=".,")
            pole_chart.update_yaxes(tickprefix="R$ ", tickformat=",.2f")
            st.plotly_chart(style_chart(pole_chart), width="stretch")

    st.subheader("Detalhamento financeiro")
    financial_records = (
        financial_donations.sort_values(
            "Data de Entrada", ascending=False, na_position="last"
        )[
            [
                "Data de Entrada",
                "Nome do Doador",
                "Polo de Destino",
                "Quantidade",
            ]
        ]
        .rename(columns={"Quantidade": "Valor (R$)"})
    )
    st.dataframe(
        financial_records,
        width="stretch",
        hide_index=True,
        column_config={
            "Data de Entrada": st.column_config.DateColumn(
                "Data de Entrada", format="DD/MM/YYYY"
            ),
            "Valor (R$)": st.column_config.NumberColumn(
                "Valor recebido", format="R$ %.2f"
            ),
        },
    )
