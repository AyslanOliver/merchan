import streamlit as st
import requests
from bs4 import BeautifulSoup
import re
import textwrap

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
    Tenta extrair título e preço do Mercado Livre.
    Faz múltiplas tentativas com diferentes headers para contornar bloqueios.
    Retorna (titulo, preco, erro) ou (None, None, mensagem_erro).
    """
    # Headers variados para tentar contornar bloqueios
    user_agents = [
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Safari/605.1.15",
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    ]

    headers_base = {
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
        "Accept-Language": "pt-BR,pt;q=0.9,en-US;q=0.8,en;q=0.7",
        "Cache-Control": "no-cache",
    }

    def fazer_request(url, headers):
        """Faz request com tratamento de erro"""
        try:
            r = requests.get(url, headers=headers, timeout=12, allow_redirects=True)
            return r
        except Exception:
            return None

    try:
        # Resolve short link
        url_resolvida = url
        if "meli.la" in url or "mercadolivre.com" in url:
            url_resolvida = resolver_link_curto(url)

        # Tenta várias combinações de headers
        r = fazer_request(url_resolvida, headers_base)
        
        # Se falhou, tenta com outro User-Agent
        if r is None:
            for ua in user_agents[1:]:
                r = fazer_request(url_resolvida, {**headers_base, "User-Agent": ua})
                if r is not None:
                    break

        # Se ainda assim falhar ou for bloqueado
        if r is None or r.status_code != 200:
            return None, None, "Não foi possível conectar ao Mercado Livre. Verifique o link."

        # Verifica se caiu em página de verificação/block
        if "account-verification" in r.url or "verify" in r.url.lower():
            return None, None, "O Mercado Livre bloqueou a automação (verificação de conta)."

        soup = BeautifulSoup(r.text, "html.parser")

        # === EXTRAÇÃO DE TÍTULO ===
        titulo = None

        # Tentativa 1: og:title (melhor para compartilhamentos)
        title_tag = soup.find("meta", property="og:title")
        if title_tag and title_tag.get("content"):
            titulo = title_tag["content"].strip()
        
        # Tentativa 2: meta name="twitter:title"
        if not titulo:
            twitter_title = soup.find("meta", attrs={"name": "twitter:title"})
            if twitter_title and twitter_title.get("content"):
                titulo = twitter_title["content"].strip()
        
        # Tentativa 3: title da página
        if not titulo:
            title_tag = soup.find("title")
            if title_tag:
                titulo = title_tag.get_text().split("|")[0].strip()

        # Limpa o título se encontrou
        if titulo:
            titulo = re.sub(r"\s+", " ", titulo).strip()

        # === EXTRAÇÃO DE PREÇO ===
        preco = None

        # Tentativa 1: product:price:amount (formato estruturado)
        price_meta = soup.find("meta", property="product:price:amount") or soup.find("meta", {"itemprop": "price"})
        if price_meta and price_meta.get("content"):
            try:
                preco = str(price_meta["content"]).strip()
                # Remove casas decimais extras se for necessário
                if "." in preco:
                    preco = preco.split(".")[0]  # Apenas parte inteira
            except:
                preco = None

        # Tentativa 2: Busca por texto com R$ (padrão brasileiro)
        if not preco:
            texto_completo = soup.get_text()
            # Padrões: R$ 1.234,56 ou R$ 1234,56 ou R$ 1234
            patterns = [
                r"R\$\s*([\d.,]+)",           # R$ 1.234,56 ou R$ 1234,56
                r"R\$\s*([\d\.]+,\d{2})",     # R$ 1.234,56 formatado
                r"R\$\s*([\d]+)",             # R$ 1234 (sem decimais)
            ]
            for pattern in patterns:
                match = re.search(pattern, texto_completo)
                if match:
                    preco = match.group(1)
                    break

        # Tentativa 3: Busca em elementos específicos de preço
        if not preco:
            price_elements = soup.find_all(["span", "div"], string=re.compile(r"R\$\s*[\d.,]+"))
            for el in price_elements:
                match = re.search(r"R\$\s*([\d.,]+)", el.get_text())
                if match:
                    preco = match.group(1)
                    break

        # Se tem título mas não preço, preço fica None (isto é ok)
        if titulo and preco is None:
            return titulo, None, None  # Título ok, preço não encontrado (comum)
        
        if titulo:
            titulo = re.sub(r"\s+", " ", titulo).strip()
            return titulo, preco, None
        else:
            return None, None, "Não consegui encontrar o título na página."

    except Exception as e:
        error_msg = f"Erro na extração: {str(e)[:100]}"
        return None, None, error_msg

# ====================== INTERFACE ======================

# Campo principal: só o link
link = st.text_input(
    "Cole o link do produto aqui",
    placeholder="https://meli.la/xxxxx  ou  link completo do Mercado Livre",
    help="Pode ser o link curto ou o link completo"
)

col_btn1, col_btn2 = st.columns([2, 1])

with col_btn1:
    extrair = st.button("🔍 Tentar Extrair + Gerar", type="primary", use_container_width=True)

with col_btn2:
    limpar = st.button("Limpar", use_container_width=True)

if limpar:
    st.rerun()

# Estado
if "titulo" not in st.session_state:
    st.session_state.titulo = ""
if "preco" not in st.session_state:
    st.session_state.preco = ""
if "beneficios" not in st.session_state:
    st.session_state.beneficios = "Modelagem Oversized\nEstampa de qualidade\nEstilo streetwear\nIdeal para looks modernos"
if "mensagem_erro" not in st.session_state:
    st.session_state.mensagem_erro = ""

# Quando clicar em extrair
if extrair and link:
    with st.spinner("Tentando extrair dados do produto..."):
        titulo_extraido, preco_extraido, erro = extrair_info_mercado_livre(link)

        if titulo_extraido:
            st.session_state.titulo = titulo_extraido
            if preco_extraido:
                st.session_state.preco = preco_extraido
            st.session_state.mensagem_erro = ""
            st.success("Dados extraídos com sucesso! Revise e clique em Gerar.")
        else:
            st.session_state.mensagem_erro = erro or "Não foi possível extrair automaticamente."
            st.warning("Extração automática falhou (comum no Mercado Livre). Preencha manualmente abaixo.")

# Mostra erro se houver
if st.session_state.mensagem_erro:
    st.info(f"ℹ️ {st.session_state.mensagem_erro}")

st.divider()
st.subheader("📝 Dados do Produto (revise ou complete)")

titulo = st.text_input("Título do produto", value=st.session_state.titulo, key="input_titulo")
preco = st.text_input("Preço (ex: 27,51)", value=st.session_state.preco, key="input_preco")

beneficios = st.text_area(
    "Benefícios (um por linha)",
    value=st.session_state.beneficios,
    height=110,
    key="input_beneficios"
)

# Estilo
estilo = st.selectbox(
    "Estilo do texto",
    ["Streetwear / Estiloso", "Agressivo / Urgência", "Curto e Direto", "Divertido"]
)

gerar_final = st.button("🚀 Gerar Texto Pronto", type="primary", use_container_width=True)

# ====================== GERAÇÃO DO TEXTO ======================

if gerar_final:
    if not titulo or not preco or not link:
        st.error("Preencha Título, Preço e Link.")
    else:
        # Formata benefícios
        linhas = [l.strip() for l in beneficios.strip().split("\n") if l.strip()]
        beneficios_formatados = "\n".join([f"✅ {l}" for l in linhas])

        if estilo == "Streetwear / Estiloso":
            texto = f"""🐉🔥 ESTILO E PERSONALIDADE POR UM PREÇO IMPERDÍVEL! 🔥

👕 {titulo}

Um visual streetwear para quem gosta de peças estilosas e cheias de atitude!

{beneficios_formatados}

💰 POR APENAS R$ {preco}! 😱

🛒 Confira essa oferta:
{link}

📲 Gostou? Compartilhe com os amigos!"""

        elif estilo == "Agressivo / Urgência":
            texto = f"""🚨 OFERTA RELÂMPAGO! CORRE! 🚨

👕 {titulo}

{beneficios_formatados}

💥 PREÇO INSANO: R$ {preco} 💥

🔗 Garanta agora:
{link}

🔥 Marca alguém que precisa ver isso!"""

        elif estilo == "Curto e Direto":
            texto = f"""🔥 {titulo}

{beneficios_formatados}

💰 R$ {preco}

{link}"""

        else:  # Divertido
            texto = f"""🔥 Achado do dia!

👕 {titulo}

Olha o que tem:
{beneficios_formatados}

Tá saindo por só R$ {preco} 😍

Link:
{link}

Quem mais vai querer? Manda pro grupo! 🚀"""

        texto = textwrap.dedent(texto).strip()

        # Armazena na sessão para uso posterior (download, etc.)
        st.session_state.texto_gerado = True
        st.session_state.texto_completo = texto

        st.success("✅ Texto gerado!")
        st.markdown("### 📋 Copie e cole no WhatsApp:")

        st.code(texto, language=None)

        # Campo extra para facilitar cópia no celular
        st.text_area(
            "Área para copiar (toque e segure → Selecionar tudo → Copiar)",
            value=texto,
            height=260,
            label_visibility="collapsed"
        )

st.divider()

# Botão de download
if st.session_state.get("texto_gerado", False):
    st.download_button(
        label="📥 Baixar texto gerado",
        data=st.session_state.get("texto_completo", ""),
        file_name="texto_whatsapp.txt",
        mime="text/plain",
    )

st.caption("Obs: O Mercado Livre bloqueia muitas tentativas de extração automática. Quando falhar, é só preencher título e preço (leva 5 segundos).")
