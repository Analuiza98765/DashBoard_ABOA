import streamlit as st


def _filter_options(donations, column):
    return sorted(donations[column].dropna().astype(str).unique().tolist())


def render_donation_filters(donations):
    valid_dates = donations["Data de Entrada"].dropna()
    if len(valid_dates) != len(donations):
        st.warning(
            "{} registro(s) têm data inválida ou vazia. Eles continuam visíveis na tabela."
            .format(len(donations) - len(valid_dates))
        )

    date_selection = None
    with st.container(border=True):
        st.markdown("#### Filtros da operação")
        _, period_column, _ = st.columns([1, 1.2, 1])
        if not valid_dates.empty:
            min_date = valid_dates.min().date()
            max_date = valid_dates.max().date()
            with period_column:
                date_selection = st.date_input(
                    "Período de entrada",
                    value=(min_date, max_date),
                    min_value=min_date,
                    max_value=max_date,
                )
        else:
            with period_column:
                st.caption("Não há datas válidas para filtrar.")

        first_filter_left, first_filter_right = st.columns(2)
        with first_filter_left:
            selected_poles = st.multiselect(
                "Polo de destino",
                _filter_options(donations, "Polo de Destino"),
                default=_filter_options(donations, "Polo de Destino"),
            )
        with first_filter_right:
            selected_types = st.multiselect(
                "Tipo de doação",
                _filter_options(donations, "Tipo de Doação"),
                default=_filter_options(donations, "Tipo de Doação"),
            )

        second_filter_left, second_filter_right = st.columns(2)
        with second_filter_left:
            selected_categories = st.multiselect(
                "Categoria",
                _filter_options(donations, "Categoria"),
                default=_filter_options(donations, "Categoria"),
            )
        with second_filter_right:
            selected_units = st.multiselect(
                "Unidade",
                _filter_options(donations, "Unidade"),
                default=_filter_options(donations, "Unidade"),
            )

    filtered = donations.copy()
    if date_selection:
        if isinstance(date_selection, (tuple, list)):
            if len(date_selection) == 2:
                start_date, end_date = date_selection
            elif len(date_selection) == 1:
                start_date = end_date = date_selection[0]
            else:
                start_date = end_date = None
        else:
            start_date = end_date = date_selection
        if start_date is not None and end_date is not None:
            entry_dates = filtered["Data de Entrada"].dt.date
            filtered = filtered[
                (entry_dates >= start_date)
                & (entry_dates <= end_date)
                | entry_dates.isna()
            ]

    for column, selected in [
        ("Polo de Destino", selected_poles),
        ("Tipo de Doação", selected_types),
        ("Categoria", selected_categories),
        ("Unidade", selected_units),
    ]:
        filtered = filtered[filtered[column].astype(str).isin(selected)]
    return filtered
