import logging
import os
import secrets
import time
from datetime import datetime, timezone

import streamlit as st
from streamlit_cookies_controller import CookieController

from auth import (
    SESSION_TIMEOUT_SECONDS,
    create_session_token,
    hash_password,
    normalize_username,
    read_session_token,
    validate_password,
    verify_password,
)
from storage import (
    ADMIN_ROLE,
    create_account,
    get_account_for_auth,
    list_accounts,
)


@st.cache_resource
def get_session_secret():
    configured_secret = os.environ.get("ABOA_SESSION_SECRET")
    if configured_secret:
        secret = configured_secret.encode("utf-8")
        if len(secret) < 32:
            raise ValueError("ABOA_SESSION_SECRET deve ter pelo menos 32 bytes.")
        return secret
    return secrets.token_bytes(32)


def _set_session_cookie(cookie_controller, token, expires_at):
    remaining_seconds = max(0, expires_at - time.time())
    cookie_controller.set(
        "aboa_session",
        token,
        expires=datetime.fromtimestamp(expires_at, timezone.utc),
        max_age=remaining_seconds,
        same_site="lax",
    )


def authenticate_user():
    try:
        session_cookies = CookieController(key="aboa_cookies")
        session_secret = get_session_secret()
    except ValueError as error:
        st.error("Não foi possível preparar a sessão: {}".format(error))
        st.stop()

    try:
        accounts = list_accounts()
        if not accounts:
            initial_password = os.environ.get("ABOA_ADMIN_PASSWORD")
            if not initial_password:
                st.info(
                    "Configure o primeiro administrador para habilitar o acesso ao painel. "
                    "A senha deve ter pelo menos 8 caracteres e não será salva em texto puro."
                )
                st.code(
                    '$env:ABOA_ADMIN_USERNAME = "kaua.pereira"\n'
                    '$secure = Read-Host "Senha admin (mínimo 8 caracteres)" -AsSecureString\n'
                    '$env:ABOA_ADMIN_PASSWORD = [System.Net.NetworkCredential]::new("", $secure).Password\n'
                    "python -m streamlit run app.py",
                    language="powershell",
                )
                st.stop()

            initial_username = normalize_username(
                os.environ.get("ABOA_ADMIN_USERNAME", "kaua.pereira")
            )
            create_account(
                initial_username,
                hash_password(validate_password(initial_password)),
                ADMIN_ROLE,
                bootstrap=True,
            )
            accounts = list_accounts()
    except (FileNotFoundError, OSError, PermissionError, ValueError) as error:
        logging.exception("Falha ao preparar contas no Google Sheets.")
        st.error("Não foi possível preparar as contas de acesso: {}".format(error))
        st.stop()

    current_account = None
    cookie_token = session_cookies.get("aboa_session")
    current_time = time.time()
    session_claims = read_session_token(
        cookie_token, current_time, session_secret
    )
    if session_claims is None:
        state_token = st.session_state.get("session_token")
        session_claims = read_session_token(
            state_token, current_time, session_secret
        )
        if session_claims is not None:
            cookie_token = state_token
            _set_session_cookie(
                session_cookies, state_token, session_claims["expires_at"]
            )

    authenticated_username = None
    if session_claims is not None:
        authenticated_username = session_claims["username"]
        st.session_state["authenticated_username"] = authenticated_username
        st.session_state["session_token"] = cookie_token
    else:
        had_session = bool(
            st.session_state.get("authenticated_username") or cookie_token
        )
        for session_key in (
            "authenticated_username",
            "authenticated_role",
            "session_token",
        ):
            st.session_state.pop(session_key, None)
        if cookie_token:
            session_cookies.remove("aboa_session")
        if had_session:
            st.session_state["auth_notice"] = (
                "Sua sessão expirou ou não pôde ser validada. Entre novamente."
            )

    if authenticated_username:
        try:
            current_account = get_account_for_auth(authenticated_username)
        except (FileNotFoundError, OSError, ValueError) as error:
            st.error("Não foi possível validar a sessão: {}".format(error))
            st.stop()
        if current_account is None:
            if session_cookies.get("aboa_session"):
                session_cookies.remove("aboa_session")
            for session_key in (
                "authenticated_username",
                "authenticated_role",
                "session_token",
            ):
                st.session_state.pop(session_key, None)
        else:
            st.session_state["authenticated_role"] = current_account["Permissão"]

    if not current_account:
        with st.container(key="login-panel"):
            st.subheader("Acesso ao painel")
            auth_notice = st.session_state.pop("auth_notice", None)
            if auth_notice:
                st.success(auth_notice)
            with st.form("login_form"):
                login_username = st.text_input("Usuário")
                login_password = st.text_input("Senha", type="password")
                login_submitted = st.form_submit_button(
                    "Entrar", type="primary"
                )

            if login_submitted:
                try:
                    account = get_account_for_auth(login_username)
                except (FileNotFoundError, OSError, ValueError) as error:
                    st.error(
                        "Não foi possível validar o acesso: {}".format(error)
                    )
                    st.stop()
                if account and verify_password(
                    login_password, account["Hash da senha"]
                ):
                    expires_at = int(time.time()) + SESSION_TIMEOUT_SECONDS
                    session_token = create_session_token(
                        account["Usuário"], expires_at, session_secret
                    )
                    _set_session_cookie(
                        session_cookies, session_token, expires_at
                    )
                    session_cookies.refresh()
                    st.session_state["authenticated_username"] = account[
                        "Usuário"
                    ]
                    st.session_state["authenticated_role"] = account[
                        "Permissão"
                    ]
                    st.session_state["session_token"] = session_token
                    st.info("Entrando...")
                    st.stop()
                st.error("Usuário ou senha inválidos.")

        if not current_account:
            st.stop()

    return session_cookies, current_account
