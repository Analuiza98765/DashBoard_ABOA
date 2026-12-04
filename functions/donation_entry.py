from datetime import date

import streamlit as st

from storage import append_donation, list_catalog_items


def render_donation_entry():
    st.subheader("Registrar uma doação")
    st.caption("O registro será acrescentado à aba “Doações” da planilha Google.")
    pole_choices = [item["Nome"] for item in list_catalog_items("poles")]
    donation_type_choices = [
        item["Nome"] for item in list_catalog_items("donation_types")
    ]
    category_choices = [
        item["Nome"]
        for item in list_catalog_items("categories")
        if item["Nome"].casefold() != "financeira"
    ]
    if not pole_choices:
        st.warning("Cadastre um polo em Admin > Cadastros para registrar doações.")
    if not category_choices:
        st.warning("Cadastre uma categoria de doação em Admin > Cadastros.")

    with st.form("new_donation", clear_on_submit=True):
        donor_name = st.text_input("Nome do doador *")
        contact_left, contact_right = st.columns(2)
        with contact_left:
            phone = st.text_input("Telefone")
        with contact_right:
            email = st.text_input("E-mail")

        pole_choice = st.selectbox(
            "Polo de destino *",
            pole_choices or ["Nenhum polo cadastrado"],
            disabled=not pole_choices,
        )
        entered_date = st.date_input("Data de entrada *", value=date.today())
        donation_type = st.selectbox(
            "Tipo de doação *",
            donation_type_choices or ["Nenhum tipo cadastrado"],
            disabled=not donation_type_choices,
        )
        if donation_type == "Dinheiro":
            category = "Financeira"
            unit = "R$"
            st.text_input("Categoria", value=category, disabled=True)
            st.text_input("Unidade", value=unit, disabled=True)
        else:
            category = st.selectbox(
                "Categoria *",
                category_choices or ["Nenhuma categoria cadastrada"],
                disabled=not category_choices,
            )
            unit_choice = st.selectbox("Unidade *", ["kg", "un", "L", "Outra"])
            unit = unit_choice
            if unit_choice == "Outra":
                unit = st.text_input("Informe a unidade *")

        quantity = st.number_input(
            "Quantidade *", min_value=0.01, value=1.0, step=1.0
        )
        submitted = st.form_submit_button("Salvar doação", type="primary")

    if not submitted:
        return
    if not pole_choices or not donation_type_choices:
        st.error("Cadastre polo e tipo de doação antes de registrar.")
    elif donation_type != "Dinheiro" and not category_choices:
        st.error("Cadastre uma categoria antes de registrar doações.")
    elif not donor_name.strip():
        st.error("Informe o nome do doador.")
    elif donation_type != "Dinheiro" and not unit.strip():
        st.error("Informe a unidade da doação.")
    else:
        donation = {
            "Nome do Doador": donor_name.strip(),
            "Telefone": phone.strip(),
            "E-mail": email.strip(),
            "Polo de Destino": pole_choice,
            "Data de Entrada": entered_date,
            "Tipo de Doação": donation_type,
            "Categoria": category,
            "Quantidade": quantity,
            "Unidade": unit,
        }
        try:
            append_donation(donation)
        except (OSError, ValueError, ImportError) as error:
            st.error("Não foi possível salvar a doação: {}".format(error))
        else:
            st.success("Doação salva na planilha.")
            st.rerun()
