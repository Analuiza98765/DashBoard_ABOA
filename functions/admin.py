import pandas as pd
import streamlit as st

from auth import hash_password, normalize_username, validate_password
from storage import (
    ADMIN_ROLE,
    USER_ROLE,
    add_catalog_item,
    create_account,
    delete_account,
    delete_catalog_item,
    list_accounts,
    list_catalog_items,
    set_account_password,
    update_catalog_item,
)


def render_admin_page(
    authenticated_role, authenticated_username, session_cookies
):
    st.header("Admin")
    st.caption("Gerencie acessos e cadastros usados pelas operações.")
    admin_notice = st.session_state.pop("admin_notice", None)
    catalog_notice = st.session_state.pop("catalog_notice", None)
    if admin_notice:
        st.success(admin_notice)
    if catalog_notice:
        st.success(catalog_notice)

    access_tab, catalogs_tab = st.tabs(["Acessos", "Cadastros"])
    with access_tab:
        st.subheader("Logins cadastrados")
        st.caption("As senhas são armazenadas como hashes e aparecem mascaradas.")
        accounts_frame = pd.DataFrame(
            list_accounts(), columns=["Usuário", "Senha", "Permissão"]
        )
        st.dataframe(accounts_frame, width="stretch", hide_index=True)

        account_names = accounts_frame["Usuário"].tolist()
        create_column, change_column, delete_column = st.columns(3)

        with create_column:
            with st.container(border=True):
                st.subheader("Cadastrar login")
                with st.form("create_account_form", clear_on_submit=True):
                    new_username = st.text_input("Nome de usuário *")
                    new_role = st.selectbox(
                        "Nível de acesso *", [USER_ROLE, ADMIN_ROLE]
                    )
                    new_password = st.text_input(
                        "Senha *",
                        type="password",
                        help="Use de 8 a 128 caracteres.",
                    )
                    password_confirmation = st.text_input(
                        "Confirme a senha *", type="password"
                    )
                    create_submitted = st.form_submit_button(
                        "Criar login", type="primary"
                    )

            if create_submitted:
                try:
                    normalized_username = normalize_username(new_username)
                    validate_password(new_password)
                    if new_password != password_confirmation:
                        raise ValueError("As senhas não conferem.")
                    create_account(
                        normalized_username,
                        hash_password(new_password),
                        new_role,
                        actor_role=authenticated_role,
                    )
                except (PermissionError, ValueError, OSError) as error:
                    st.error("Não foi possível criar o login: {}".format(error))
                else:
                    st.session_state["admin_notice"] = "Login criado."
                    st.rerun()

        with change_column:
            with st.container(border=True):
                st.subheader("Alterar senha")
                with st.form("change_password_form", clear_on_submit=True):
                    target_username = st.selectbox(
                        "Usuário", account_names, key="password_target"
                    )
                    replacement_password = st.text_input(
                        "Nova senha *",
                        type="password",
                        help="Use de 8 a 128 caracteres.",
                    )
                    replacement_confirmation = st.text_input(
                        "Confirme a nova senha *", type="password"
                    )
                    change_submitted = st.form_submit_button(
                        "Salvar nova senha", type="primary"
                    )

            if change_submitted:
                try:
                    validate_password(replacement_password)
                    if replacement_password != replacement_confirmation:
                        raise ValueError("As senhas não conferem.")
                    set_account_password(
                        target_username,
                        hash_password(replacement_password),
                        actor_role=authenticated_role,
                    )
                except (PermissionError, ValueError, OSError) as error:
                    st.error("Não foi possível alterar a senha: {}".format(error))
                else:
                    if target_username == authenticated_username:
                        st.session_state["auth_notice"] = (
                            "Sua senha foi alterada. Entre novamente com a nova senha."
                        )
                        if session_cookies.get("aboa_session"):
                            session_cookies.remove("aboa_session")
                            session_cookies.refresh()
                        st.session_state.pop("authenticated_username", None)
                        st.session_state.pop("authenticated_role", None)
                        st.session_state.pop("session_token", None)
                        st.stop()
                    st.session_state["admin_notice"] = (
                        "Senha de '{}' alterada.".format(target_username)
                    )
                    st.rerun()

        with delete_column:
            with st.container(border=True):
                st.subheader("Excluir usuário")
                deletable_account_names = [
                    username
                    for username in account_names
                    if username != authenticated_username
                ]
                if deletable_account_names:
                    with st.form("delete_account_form"):
                        account_to_delete = st.selectbox(
                            "Usuário para excluir",
                            deletable_account_names,
                            key="delete_account_target",
                        )
                        confirm_delete_account = st.checkbox(
                            "Confirmo a exclusão deste usuário"
                        )
                        delete_account_submitted = st.form_submit_button(
                            "Excluir usuário", type="secondary"
                        )
                    if delete_account_submitted:
                        if not confirm_delete_account:
                            st.error("Confirme a exclusão antes de continuar.")
                        else:
                            try:
                                deleted_username = delete_account(
                                    account_to_delete,
                                    actor_role=authenticated_role,
                                    actor_username=authenticated_username,
                                )
                            except (
                                PermissionError,
                                ValueError,
                                OSError,
                            ) as error:
                                st.error(
                                    "Não foi possível excluir o usuário: {}".format(
                                        error
                                    )
                                )
                            else:
                                st.session_state["admin_notice"] = (
                                    "Usuário '{}' excluído.".format(
                                        deleted_username
                                    )
                                )
                                st.rerun()
                else:
                    st.caption("Não há outros usuários para excluir.")

    with catalogs_tab:
        st.subheader("Cadastros operacionais")
        st.caption(
            "Itens cadastrados aqui ficam disponíveis nos formulários de doação. "
            "Renomear um item atualiza as doações existentes; itens usados não podem "
            "ser excluídos."
        )
        catalog_definitions = [
            ("poles", "Polos", "Novo polo"),
            ("donation_types", "Tipos de doação", "Novo tipo"),
            ("categories", "Categorias", "Nova categoria"),
        ]
        catalog_columns = st.columns(3)
        for column, (catalog_key, title, input_label) in zip(
            catalog_columns, catalog_definitions
        ):
            with column:
                st.markdown("#### {}".format(title))
                records = list_catalog_items(catalog_key)
                st.dataframe(
                    pd.DataFrame(records, columns=["ID", "Nome"]),
                    width="stretch",
                    hide_index=True,
                )
                with st.form("add_{}_form".format(catalog_key), clear_on_submit=True):
                    new_item_name = st.text_input(input_label)
                    add_submitted = st.form_submit_button(
                        "Adicionar", type="primary"
                    )
                if add_submitted:
                    try:
                        add_catalog_item(
                            catalog_key,
                            new_item_name,
                            actor_role=authenticated_role,
                        )
                    except (PermissionError, ValueError, OSError) as error:
                        st.error("Não foi possível adicionar: {}".format(error))
                    else:
                        st.session_state["catalog_notice"] = (
                            "{} cadastrado.".format(new_item_name.strip())
                        )
                        st.rerun()

                if records:
                    item_names = {
                        record["ID"]: record["Nome"] for record in records
                    }
                    with st.expander("Editar item"):
                        edit_item_id = st.selectbox(
                            "Cadastro para editar",
                            options=list(item_names),
                            format_func=lambda item_id: "{} - {}".format(
                                item_id, item_names[item_id]
                            ),
                            key="edit_catalog_item_{}".format(catalog_key),
                        )
                        with st.form(
                            "edit_{}_form".format(catalog_key),
                            clear_on_submit=False,
                        ):
                            edited_name = st.text_input(
                                "Novo nome",
                                value=item_names[edit_item_id],
                                key="edit_catalog_name_{}_{}".format(
                                    catalog_key, edit_item_id
                                ),
                            )
                            edit_submitted = st.form_submit_button(
                                "Salvar edição", type="primary"
                            )
                        if edit_submitted:
                            try:
                                update_catalog_item(
                                    catalog_key,
                                    edit_item_id,
                                    edited_name,
                                    actor_role=authenticated_role,
                                )
                            except (PermissionError, ValueError, OSError) as error:
                                st.error("Não foi possível editar: {}".format(error))
                            else:
                                st.session_state["catalog_notice"] = (
                                    "{} atualizado.".format(edited_name.strip())
                                )
                                st.rerun()

                    with st.expander("Excluir item"):
                        delete_item_id = st.selectbox(
                            "Cadastro para excluir",
                            options=list(item_names),
                            format_func=lambda item_id: "{} - {}".format(
                                item_id, item_names[item_id]
                            ),
                            key="delete_catalog_item_{}".format(catalog_key),
                        )
                        with st.form("delete_{}_form".format(catalog_key)):
                            confirm_delete = st.checkbox(
                                "Confirmo a exclusão deste cadastro"
                            )
                            delete_submitted = st.form_submit_button(
                                "Excluir cadastro", type="secondary"
                            )
                        if delete_submitted:
                            if not confirm_delete:
                                st.error("Confirme a exclusão antes de continuar.")
                            else:
                                try:
                                    deleted_item = delete_catalog_item(
                                        catalog_key,
                                        delete_item_id,
                                        actor_role=authenticated_role,
                                    )
                                except (
                                    PermissionError,
                                    ValueError,
                                    OSError,
                                ) as error:
                                    st.error(
                                        "Não foi possível excluir: {}".format(error)
                                    )
                                else:
                                    st.session_state["catalog_notice"] = (
                                        "{} excluído.".format(deleted_item["Nome"])
                                    )
                                    st.rerun()
