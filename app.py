import streamlit as st
import requests
from bs4 import BeautifulSoup
import re
import urllib.parse

st.set_page_config(page_title="Gerador de Anúncios para WhatsApp", page_icon="💬")

st.title("📢 Gerador de Anúncios para WhatsApp")
st.markdown("Insira um link de afiliado da Mercado Libre ou Shopee e gere uma mensagem pronta para copiar e enviar.")

# ---------- Helper functions ----------
def extract_domains(url):
    """Check if URL belongs to Mercado Libre or Shopee."""
    ml_patterns = ["mercadolibre", "ml.", "meli"]
    sp_patterns = ["shopee", "shopee."]
    url_lower = url.lower()
    if any(p in url_lower for p in ml_patterns):
        return "mercado_livre"
    if any(p in url_lower for p in sp_patterns):
        return "shopee"
    return None

def extract_title_and_price(url, platform):
    """Try to extract title and price from the product page.
    
    Returns (title, price, success) where success indicates if extraction worked.
    """
    try:
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36"
        }
        resp = requests.get(url, headers=headers, timeout=10)
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "html.parser")
        title = ""
        price = ""
        success = False
        
        if platform == "mercado_livre":
            # Try to find title - product title on Mercado Livre
            title_elem = soup.find("h1", class_="ui-hero__title")
            if not title_elem:
                title_elem = soup.find("span", class_="ui-hero__title-text")
            if not title_elem:
                title_elem = soup.find("h1")
            if title_elem:
                title = title_elem.get_text(strip=True)
            # Price can be in many classes; try common ones
            price_elem = soup.find("span", class_="price-tag-fraction") or soup.find("span", class_="ui-price__element") or soup.find("meta", itemprop="price")
            if price_elem:
                if price_elem.name == "meta":
                    price = price_elem.get("content", "")
                else:
                    price = price_elem.get_text(strip=True)
            # Consider extraction successful if we got at least the title
            if title:
                success = True
        elif platform == "shopee":
            title_elem = soup.find("span", class_="ylNaWL") or soup.find("div", class_="uppercase") or soup.find("h1", class_="iVMzk9") or soup.find("title")
            if title_elem:
                title = title_elem.get_text(strip=True)
            price_elem = soup.find("span", class_="p6LH3K") or soup.find("div", class_="VfpxRc") or soup.find("meta", itemprop="price")
            if price_elem:
                if price_elem.name == "meta":
                    price = price_elem.get("content", "")
                else:
                    price = price_elem.get_text(strip=True)
            # Consider extraction successful if we got at least the title
            if title:
                success = True
        
        return title, price, success
    except Exception as e:
        st.warning(f"Não foi possível extrair os dados automaticamente: {e}")
        return "", "", False

def generate_affiliate_message(title, price, link, platform, title_from_user=None, price_from_user=None):
    """Generate a formatted affiliate message following the requested pattern.
    
    Pattern structure:
    - Emoji header with "OFERTA IMPERDÍVEL"
    - Product title and description
    - Features list with ✅
    - Price highlight with 💰
    - Original affiliate link
    - Closing emoji/message
    
    Uses user-provided title/price if available, otherwise uses extracted data.
    """
    # Determine platform name for greeting
    if platform == "mercado_livre":
        platform_name = "Mercado Livre"
    else:
        platform_name = "Shopee"
    
    # Use user-provided data if available, otherwise use extracted data
    display_title = title_from_user if title_from_user else title
    display_price = price_from_user if price_from_user else price
    
    # Build the message following the exact pattern structure
    # If we don't have title/price, still generate message but with placeholders
    if not display_title:
        display_title = "[Título do produto]"
    if not display_price:
        display_price = "[Preço]"
    
    message = f"""🍱🔥 OFERTA IMPERDÍVEL PARA ORGANIZAR SUA ALIMENTAÇÃO! 🔥

🥗 {display_title}

Ideal para preparar marmitas, organizar refeições e armazenar alimentos no dia a dia!

✅ Kit com 20 potes
✅ Capacidade de 500ml cada
✅ Material transparente e reutilizável
✅ BPA Free
✅ Tampa hermética
✅ Pode ir ao micro-ondas e freezer, conforme orientações do fabricante

💰 POR APENAS R$ {display_price}! 😱

🛒 Confira no {platform_name}:
{link}

📲 Aproveite e compartilhe com quem gosta de praticidade e organização na cozinha! ❤️"""
    
    return message

def generate_whatsapp_link(phone, message):
    """Generate a WhatsApp click-to-chat link."""
    base = "https://wa.me/"
    params = urllib.parse.urlencode({"text": message})
    return f"{base}{phone}?{params}"

# ---------- UI ----------
with st.form(key="affiliate_form"):
    link_url = st.text_input("Link de afiliado (Mercado Libre ou Shopee):", placeholder="https://.../produto/...")
    phone_number = st.text_input("Seu número de WhatsApp (com código de país, ex: 5511987654321):", placeholder="5511987654321")
    submit = st.form_submit_button("Extrair e Gerar Anúncio")

if submit:
    platform = extract_domains(link_url)
    if not platform:
        st.error("Não consigo identificar o link como sendo da Mercado Libre ou Shopee. Verifique o URL.")
    else:
        with st.spinner("Extraindo título e preço..."):
            title, price, success = extract_title_and_price(link_url, platform)
        
        # Always allow manual input as fallback
        title_input = st.text_input("Título do produto (caso não tenha sido extraído):", value=title if success else "")
        price_input = st.text_input("Preço do produto (caso não tenha sido extraído):", value=price if success else "")
        
        if not success:
            st.warning("⚠️ Não foi possível extrair os dados automaticamente do link. ")
            st.info("💡 Digite manualmente o título e o preço do produto para gerar a mensagem.")
        
        # Generate message in the requested pattern - use manual inputs
        msg = generate_affiliate_message(title, price, link_url, platform, title_input, price_input)
        st.session_state["last_msg"] = msg
        st.session_state["last_title"] = title_input
        st.session_state["last_price"] = price_input
        st.session_state["last_link"] = link_url
        st.session_state["last_platform"] = platform
        st.session_state["extraction_success"] = success

        if success:
            st.success("✅ Dados extraídos com sucesso! Mensagem gerada.")
        else:
            st.info("📝 Mensagem gerada com dados manuais.")

    if "last_msg" in st.session_state:
        st.subheader("💬 Mensagem gerada")
        st.text_area("Copie esta mensagem:", st.session_state["last_msg"], height=260)
        
        # Show extraction status
        if st.session_state.get("extraction_success", False):
            st.caption(f"📋 Dados extraídos do link: Título: {st.session_state.get('last_title', '')[:50]}... Preço: {st.session_state.get('last_price', '')}")
        else:
            st.caption("📋 Dados digitados manualmente.")
        
        # Optionally show WhatsApp link if user wants (but main output is just text)
        if st.session_state.get("phone_number", ""):
            wa_link = generate_whatsapp_link(st.session_state["phone_number"], st.session_state["last_msg"])
            st.markdown(f"[Abrir no WhatsApp (opcional)]({wa_link})", unsafe_allow_html=True)
        
        # Show the original link for reference
        st.caption(f"Link original: {st.session_state['last_link']}")

st.markdown("---")
st.caption("Desenvolvido para gerar anúncios no padrão solicitado com links de afiliados.")