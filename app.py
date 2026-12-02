import streamlit as st
import requests
from bs4 import BeautifulSoup
import re
import textwrap
from urllib.parse import urlparse, parse_qs

st.set_page_config(
    page_title="Gerador Automático de Textos de Afiliados",
    page_icon="🔥",
    layout="centered",
    initial_sidebar_state="collapsed"
)

# CSS para mobile
st.markdown("""
<style>
    .stTextArea textarea { font-size: 16px !important; }
    .stTextInput input { font-size: 16px !important; }
    .stButton > button {
        width: 100%;
        border-radius: 10px;
        height: 3.2em;
        font-weight: 700;
        font-size: 16px;
    }
    .success-box {
        background: #0d3320;
        padding: 16px;
        border-radius: 12px;
        border: 1px solid #1a5c3a;
        margin-bottom: 16px;
    }
</style>
""", unsafe_allow_html=True)

st.title("🔥 Gerador de Textos")
st.caption("Cole o link → Tente extrair → Gere o texto pronto para WhatsApp")

# ====================== FUNÇÕES DE EXTRAÇÃO ======================

def resolver_link_curto(url):
    """Tenta seguir o redirecionamento do meli.la"""
    try:
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "Accept-Language": "pt-BR,pt;q=0.9",
        }
        r = requests.head(url, headers=headers, allow_redirects=True, timeout=8)
        return r.url
    except:
        return url

def extrair_info_mercado_livre(url):
    """
    Tenta extrair título e preço.
    O Mercado Livre costuma bloquear, então retorna None com frequência.
    """
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
        "Accept-Language": "pt-BR,pt;q=0.9,en-US;q=0.8,en;q=0.7",
        "Referer": "https://www.google.com/",
        "Cache-Control": "no-cache",
    }

    try:
        # Resolve short link
        if "meli.la" in url or "mercadolivre.com" in url:
            url = resolver_link_curto(url)

        r = requests.get(url, headers=headers, timeout=10, allow_redirects=True)

        # Se caiu na página de verificação de conta
        if "account-verification" in r.url or r.status_code != 200:
            return None, None, "O Mercado Livre pediu verificação de conta (bloqueio comum)."

        soup = BeautifulSoup(r.text, "html.parser")

        # Tentativa 1: og:title
        title_tag = soup.find("meta", property="og:title")
        titulo = title_tag["content"].strip() if title_tag and title_tag.get("content") else None

        # Tentativa 2: title da página
        if not titulo:
            title_tag = soup.find("title")
            if title_tag:
                titulo = title_tag.get_text().split("|")[0].strip()

        # Preço - várias tentativas
        preco = None

        # Meta price
        price_meta = soup.find("meta", property="product:price:amount") or soup.find("meta", {"itemprop": "price"})
        if price_meta and price_meta.get("content"):
            preco = price_meta["content"]

        # Busca por padrões comuns de preço
        if not preco:
            texto = soup.get_text()
            match = re.search(r"R\$\s*([\d.,]+)", texto)
            if match:
                preco = match.group(1)

        if titulo:
            # Limpa o título
            titulo = re.sub(r"\s+", " ", titulo).strip()
            return titulo, preco, None
        else:
            return None, None, "Não consegui encontrar o título na página."

    except Exception as e:
        return None, None, f"Erro na extração: {str(e)[:80]}"

# ====================== INTERFACE ======================

# Campo principal: só o link
link = st.text_input(
    "Cole o link do produto aqui",
    placeholder="https://meli.la/xxxxx  ou  link completo do Mercado Livre",
    help="Pode ser o link curto ou o link completo"
)

col_btn1, col_btn2 = st.columns([2, 1])

wi
...
