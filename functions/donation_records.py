from datetime import date

import pandas as pd
import streamlit as st

from storage import (
    DONATION_ID_COLUMN,
    delete_donation,
    list_catalog_items,
    update_donation,
)


def _edit_options(options, current_value, fallback):
    if current_value and current_value not in options:
        return [current_value] + options
    return options or [fallback]


def _selected_text(record, column):
    value = record[column]
    return "" if pd.isna(value) else str(value)


def _donation_label(records_by_id, donation_id):
    record = records_by_id[donation_id]
    donor = _selected_text(record, "Nome do Doador")
    entered = record["Data de Entrada"]
    entered = entered.strftime("%d/%m/%Y") if pd.notna(entered) else "sem data"
    return "#{} | {} | {}".format(donation_id, donor, entered)


def _render_donation_editor(record, donation_id, poles, types, categories):
    current_pole = _selected_text(record, "Polo de Destino")
    current_type = _selected_text(record, "Tipo de Doação")
    current_category = _selected_text(record, "Categoria")
    pole_options = _edit_options(
        poles, current_pole, "Nenhum polo cadastrado"
    )
    type_options = _edit_options(
        types, current_type, "Nenhum tipo cadastrado"
    )
    category_options = _edit_options(
        categories, current_category, "Nenhuma categoria cadastrada"
    )
    current_pole = current_pole if current_pole in pole_options else pole_options[0]
    current_type = current_type if current_type in type_options else type_options[0]
    current_category = (
        current_category
        if current_category in category_options
        else category_options[0]
    )

    current_date = record["Data de Entrada"]
    current_date = date.today() if pd.isna(current_date) else current_date.date()
    current_quantity = record["Quantidade"]
    if pd.isna(current_quantity) or current_quantity <= 0:
        current_quantity = 1.0
    current_unit = record["Unidade"]
    current_unit = "" if pd.isna(current_unit) else str(current_unit)

    with st.form("edit_donation_form"):
        donor = st.text_input(
            "Nome do doador *",
            value=_selected_text(record, "Nome do Doador"),
            key="edit_donor_{}".format(donation_id),
        )
        contact_left, contact_right = st.columns(2)
        with contact_left:
            phone = st.text_input(
                "Telefone",
                value=_selected_text(record, "Telefone"),
                key="edit_phone_{}".format(donation_id),
            )
        with contact_right:
            email = st.text_input(
                "E-mail",
                value=_selected_text(record, "E-mail"),
                key="edit_email_{}".format(donation_id),
            )
        pole = st.selectbox(
            "Polo de destino *",
            pole_options,
            index=pole_options.index(current_pole),
            disabled=not poles,
            key="edit_pole_{}".format(donation_id),
        )
        entered_date = st.date_input(
            "Data de entrada *",
            value=current_date,
            key="edit_date_{}".format(donation_id),
        )
        donation_type = st.selectbox(
            "Tipo de doação *",
            type_options,
            index=type_options.index(current_type),
            disabled=not types,
            key="edit_type_{}".format(donation_id),
        )
        category = st.selectbox(
            "Categoria *",
            category_options,
            index=category_options.index(current_category),
            disabled=not categories,
            key="edit_category_{}".format(donation_id),
        )
        unit = st.text_input(
            "Unidade *",
            value=current_unit,
            key="edit_unit_{}".format(donation_id),
        )
        if donation_type == "Dinheiro":
            st.caption(
                "Doações em dinheiro usam automaticamente a categoria "
                "Financeira e a unidade R$."
            )
        quantity = st.number_input(
            "Quantidade *",
            min_value=0.01,
            value=float(current_quantity),
            step=1.0,
            key="edit_quantity_{}".format(donation_id),
        )
        submitted = st.form_submit_button("Salvar alterações", type="primary")

    if not submitted:
        return
    if not donor.strip():
        st.error("Informe o nome do doador.")
    elif donation_type != "Dinheiro" and not unit.strip():
        st.error("Informe a unidade da doação.")
    elif donation_type != "Dinheiro" and category.casefold() == "financeira":
        st.error("Escolha uma categoria não financeira para este tipo.")
    elif not poles or not types:
        st.error("Cadastre polo e tipo de doação antes de editar.")
    elif not categories:
        st.error("Cadastre uma categoria antes de editar doações.")
    else:
        donation = {
            "Nome do Doador": donor.strip(),
            "Telefone": phone.strip(),
            "E-mail": email.strip(),
            "Polo de Destino": pole,
            "Data de Entrada": entered_date,
            "Tipo de Doação": donation_type,
            "Categoria": "Financeira" if donation_type == "Dinheiro" else category,
            "Quantidade": quantity,
            "Unidade": "R$" if donation_type == "Dinheiro" else unit.strip(),
        }
        try:
            update_donation(donation_id, donation)
        except (OSError, ValueError, ImportError) as error:
            st.error("Não foi possível editar a doação: {}".format(error))
        else:
            st.success("Doação atualizada.")
            st.rerun()


def _render_donation_deletion(donation_id, authenticated_role):
    with st.form("delete_donation_form"):
        confirmed = st.checkbox(
            "Confirmo a exclusão permanente desta doação",
            key="confirm_delete_donation_{}".format(donation_id),
        )
        submitted = st.form_submit_button(
            "Excluir doação", type="secondary"
        )
    if not submitted:
        return
    if not confirmed:
        st.error("Confirme a exclusão antes de continuar.")
        return
    try:
        delete_donation(donation_id, actor_role=authenticated_role)
    except (OSError, PermissionError, ValueError) as error:
        st.error("Não foi possível excluir a doação: {}".format(error))
    else:
        st.success("Doação excluída.")
        st.rerun()


def render_donation_records(filtered, is_admin, authenticated_role):
    st.subheader("Registros filtrados")
    st.caption("{} registro(s) encontrados.".format(len(filtered)))
    records_view = filtered.sort_values(
        "Data de Entrada", ascending=False, na_position="last"
    ).drop(columns=[DONATION_ID_COLUMN])
    st.dataframe(
        records_view,
        width="stretch",
        hide_index=True,
        column_config={
            "Data de Entrada": st.column_config.DateColumn(
                "Data de Entrada", format="DD/MM/YYYY"
            ),
            "Quantidade": st.column_config.NumberColumn(
                "Quantidade", format="%.2f"
            ),
        },
    )

    if "show_advanced_donations" not in st.session_state:
        st.session_state["show_advanced_donations"] = False
    if st.button(
        "Avançado", key="toggle_advanced_donations", type="secondary"
    ):
        st.session_state["show_advanced_donations"] = not st.session_state[
            "show_advanced_donations"
        ]

    if not st.session_state["show_advanced_donations"]:
        return
    st.divider()
    st.subheader("Editar ou excluir doação")
    if filtered.empty:
        st.info("Não há doações correspondentes aos filtros atuais.")
        return

    editor_records = filtered.sort_values(
        "Data de Entrada", ascending=False, na_position="last"
    )
    records_by_id = {
        int(record[DONATION_ID_COLUMN]): record
        for _, record in editor_records.iterrows()
    }
    if st.session_state.get("advanced_donation_id") not in records_by_id:
        st.session_state.pop("advanced_donation_id", None)
    selected_id = st.selectbox(
        "Selecione uma doação",
        options=list(records_by_id),
        format_func=lambda donation_id: _donation_label(
            records_by_id, donation_id
        ),
        key="advanced_donation_id",
    )
    selected_record = records_by_id[selected_id]
    poles = [item["Nome"] for item in list_catalog_items("poles")]
    types = [
        item["Nome"] for item in list_catalog_items("donation_types")
    ]
    categories = [
        item["Nome"] for item in list_catalog_items("categories")
    ]
    _render_donation_editor(
        selected_record, selected_id, poles, types, categories
    )
    if is_admin:
        _render_donation_deletion(selected_id, authenticated_role)
