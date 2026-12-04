import base64
from pathlib import Path

import streamlit as st


ASSET_DIRECTORY = Path(__file__).resolve().parent.parent / "assets"


def render_branding():
    styles = (ASSET_DIRECTORY / "theme.css").read_text(encoding="utf-8")
    logo_path = ASSET_DIRECTORY / "aboa-logo.png"
    logo_base64 = base64.b64encode(logo_path.read_bytes()).decode("ascii")

    st.markdown(styles, unsafe_allow_html=True)
    st.markdown(
        """
        <section class="brand-header">
          <img class="brand-logo" src="data:image/png;base64,{}" alt="Símbolo da ABOA">
          <div class="brand-copy">
            <p class="brand-eyebrow">Gestão de doações</p>
            <h1 class="brand-title">Painel operacional ABOA</h1>
            <p class="brand-description">Acompanhe entradas, polos e doadores em um só lugar.</p>
          </div>
          <span class="brand-badge">ONG · ABOA</span>
        </section>
        """.format(logo_base64),
        unsafe_allow_html=True,
    )
