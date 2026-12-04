import html

import streamlit as st

from charts.finance import render_finance
from charts.overview import render_overview
from functions.admin import render_admin_page
from functions.authentication import authenticate_user
from functions.branding import render_branding
from functions.donation_entry import render_donation_entry
from functions.donation_records import render_donation_records
from functions.filters import render_donation_filters
from storage import ADMIN_ROLE, ensure_catalogs, load_donations

st.set_page_config(
    page_title="ABOA | Painel operacional",
    page_icon="💜",
    layout="wide",
)

render_branding()

session_cookies, current_account = authenticate_user()
authenticated_username = current_account["Usuário"]
authenticated_role = current_account["Permissão"]
is_admin = authenticated_role == ADMIN_ROLE

try:
    ensure_catalogs()
except (FileNotFoundError, OSError, ValueError) as error:
    st.error("Não foi possível preparar os cadastros operacionais: {}".format(error))
    st.stop()

st.sidebar.divider()
st.sidebar.markdown(
    """
    <div class="account-profile-card">
        <p class="account-profile-greeting">Olá, seja bem-vindo(a)!</p>
        <p class="account-profile-name">{}</p>
        <span class="account-profile-role">Permissão: {}</span>
    </div>
    """.format(
        html.escape(authenticated_username),
        html.escape(authenticated_role),
    ),
    unsafe_allow_html=True,
)
if st.sidebar.button("Sair", type="primary", width="stretch"):
    if session_cookies.get("aboa_session"):
        session_cookies.remove("aboa_session")
        session_cookies.refresh()
    for session_key in (
        "authenticated_username",
        "authenticated_role",
        "session_token",
    ):
        st.session_state.pop(session_key, None)
    st.info("Sessão encerrada.")
    st.stop()

main_pages = ["Operação"]
if is_admin:
    main_pages.append("Admin")
if st.session_state.get("main_page") not in main_pages:
    st.session_state["main_page"] = "Operação"
selected_page = st.sidebar.radio("Páginas", main_pages, key="main_page")
if selected_page == "Admin" and is_admin:
    render_admin_page(authenticated_role, authenticated_username, session_cookies)
    st.stop()

st.header("Operação")

try:
    donations = load_donations()
except (FileNotFoundError, ValueError, OSError, ImportError) as error:
    st.error("Não foi possível carregar a planilha: {}".format(error))
    st.stop()

filtered = render_donation_filters(donations)
financial_mask = filtered["Unidade"].astype(str).str.strip().str.upper().eq("R$")
financial_donations = filtered.loc[financial_mask].copy()

overview_tab, finance_tab, records_tab, entry_tab = st.tabs(
    ["Visão geral", "Financeiro", "Doações", "Nova doação"]
)

with overview_tab:
    render_overview(filtered, financial_donations)

with finance_tab:
    render_finance(financial_donations)

with records_tab:
    render_donation_records(
        filtered, is_admin, authenticated_role
    )

with entry_tab:
    render_donation_entry()
