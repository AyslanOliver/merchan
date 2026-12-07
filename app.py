import streamlit as st

st.set_page_config(
    page_title="Gerador de anúncios para WhatsApp",
    page_icon=":material/campaign:",
    layout="wide",
)

page = st.navigation(
    [
        st.Page(
            "app_pages/home.py",
            title="Home",
            icon=":material/home:",
            default=True,
            help=(
                "Visão geral dos anúncios salvos: totais, categorias/estilos mais usados "
                "e últimos resultados gerados."
            ),
        ),
        st.Page(
            "app_pages/gerador.py",
            title="Gerador",
            icon=":material/campaign:",
            help=(
                "Gere mensagens de divulgação para WhatsApp a partir de links de afiliado "
                "(Shopee e Mercado Livre), com estilos, variações e cópia rápida."
            ),
        ),
    ],
    position="top",
)

page.run()
