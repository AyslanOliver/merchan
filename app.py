import streamlit as st
import requests
from bs4 import BeautifulSoup
import re
import urllib.parse

st.set_page_config(page_title="Gerador de Anúncios para WhatsApp", page_icon="📢", layout="centered")

st.title("📢 Gerador de Anúncios para WhatsApp")
st.markdown("Cole um link de afiliado da **Mercado Livre** ou **Shopee** e gere uma mensagem pronta para copiar e enviar.")

# ---------- Helpers ----------

def detect_platform(url: str):
    url_lower = (url or "").lower()
    if any(p in url_lower for p in ["mercadolibre", "mercadolivre", "meli.la", "/mlb", "meli."]):
        return "mercado_livre"
    if any(p in url_lower for p in ["shopee", "shp.ee"]):
        return "shopee"
    return None


def _clean_text(value: str) -> str:
    if not value:
        return ""
    return re.sub(r"\s+", " ", value).strip()


def _parse_price(text: str) -> str:
    """Normalize price text to a readable BRL string like 77,70 or 1.299,90."""
    if not text:
        return ""
    t = _clean_text(text)
    # If it's already a number like 77.70 or 77,70
    m = re.search(r"R\$\s*([\d\.\,]+)", t, re.I)
    if m:
        return m.group(1).strip().rstrip(".,")
    m = re.search(r"([\d]{1,3}(?:\.[\d]{3})*,[\d]{2}|[\d]+,[\d]{2}|[\d]+(?:\.[\d]{2})?)", t)
    if m:
        return m.group(1).strip().rstrip(".,")
    return ""


def _extract_price_from_element(el) -> str:
    if not el:
        return ""
    # Meta tag
    if getattr(el, "name", None) == "meta":
        return _parse_price(el.get("content", ""))
    # Andes money amount structure (ML): fraction + cents
    frac = el.select_one(".andes-money-amount__fraction")
    if frac:
        fraction = _clean_text(frac.get_text())
        cents_el = el.select_one(".andes-money-amount__cents")
        cents = _clean_text(cents_el.get_text()) if cents_el else ""
        if fraction:
            return f"{fraction},{cents}" if cents else fraction
    # Generic
    return _parse_price(el.get_text(" ", strip=True))


def _extract_ml_from_soup(soup: BeautifulSoup, final_url: str):
    """Extract title/price/original_price from a Mercado Livre page (product or profile/social)."""
    title = ""
    price = ""
    original_price = ""

    # 1) Direct product page selectors
    title_candidates = [
        soup.select_one("h1.ui-pdp-title"),
        soup.select_one(".ui-pdp-title"),
        soup.select_one("h1.ui-hero__title"),
        soup.select_one(".ui-hero__title-text"),
        soup.select_one("h1"),
    ]
    for cand in title_candidates:
        if cand:
            t = _clean_text(cand.get_text())
            # Avoid generic site/profile titles
            if t and len(t) > 4 and t.lower() not in {"mercado livre", "mercado livre brasil"}:
                # Skip profile name-only titles if it looks like just a store name
                if "perfil social" not in t.lower():
                    title = t
                    break

    # 2) If it's a profile/social page, pick the featured/first product card
    is_profile = "/social/" in final_url or "perfil" in soup.get_text(" ", strip=True).lower()[:300]
    if is_profile or not title:
        # Look for first product card link with meaningful text
        product_links = []
        for a in soup.find_all("a", href=True):
            href = a.get("href", "")
            txt = _clean_text(a.get_text(" ", strip=True))
            if not txt or len(txt) < 8:
                continue
            if any(x in href for x in ["/up/MLB", "/p/MLB", "/MLB-"]):
                # filter out nav junk
                if txt.lower() in {"ir para produto", "ver mais"}:
                    continue
                product_links.append((txt, href))
        if product_links:
            # Prefer the first one that looks like a product title (not just "Ir para produto")
            for txt, href in product_links:
                if len(txt) >= 10 and "ir para produto" not in txt.lower():
                    title = txt
                    break
            if not title:
                title = product_links[0][0]

    # 3) Price extraction - current price
    price_selectors = [
        ".ui-pdp-price__second-line .andes-money-amount:not(.andes-money-amount--previous)",
        ".ui-pdp-price__main-container .andes-money-amount:not(.andes-money-amount--previous)",
        ".poly-price__current .andes-money-amount",
        ".andes-money-amount:not(.andes-money-amount--previous)",
    ]
    for sel in price_selectors:
        els = soup.select(sel)
        for el in els:
            p = _extract_price_from_element(el)
            if p:
                price = p
                break
        if price:
            break

    # Original/previous price (discount)
    original_selectors = [
        ".ui-pdp-price__original-value .andes-money-amount",
        ".andes-money-amount--previous",
        "s .andes-money-amount",
        ".poly-price__original .andes-money-amount",
    ]
    for sel in original_selectors:
        el = soup.select_one(sel)
        if el:
            op = _extract_price_from_element(el)
            if op and op != price:
                original_price = op
                break

    # Meta fallback
    if not price:
        meta_price = soup.find("meta", itemprop="price") or soup.find("meta", property="product:price:amount")
        if meta_price:
            price = _parse_price(meta_price.get("content", ""))

    # OG title fallback
    if not title:
        og = soup.find("meta", property="og:title")
        if og and og.get("content"):
            t = _clean_text(og["content"])
            if "mercado livre" not in t.lower():
                title = t

    return title, price, original_price


def _extract_shopee_from_soup(soup: BeautifulSoup, final_url: str):
    title = ""
    price = ""
    original_price = ""

    # Shopee often renders with JS; try common selectors/meta
    title_candidates = [
        soup.select_one("div.attM6y span"),
        soup.select_one("h1"),
        soup.find("meta", property="og:title"),
        soup.find("title"),
    ]
    for cand in title_candidates:
        if not cand:
            continue
        if getattr(cand, "name", None) == "meta":
            t = _clean_text(cand.get("content", ""))
        else:
            t = _clean_text(cand.get_text())
        if t and "shopee" not in t.lower()[:20]:
            title = t
            break

    price_candidates = [
        soup.select_one(".pmmxKx"),
        soup.select_one(".pqTWkA"),
        soup.find("meta", property="product:price:amount"),
        soup.find("meta", itemprop="price"),
    ]
    for cand in price_candidates:
        if not cand:
            continue
        if getattr(cand, "name", None) == "meta":
            p = _parse_price(cand.get("content", ""))
        else:
            p = _parse_price(cand.get_text(" ", strip=True))
        if p:
            price = p
            break

    # Try to find original/strikethrough price
    orig_candidates = [
        soup.select_one("del"),
        soup.select_one(".F8I5pG"),
        soup.select_one("[class*=original]"),
    ]
    for cand in orig_candidates:
        if not cand:
            continue
        op = _parse_price(cand.get_text(" ", strip=True))
        if op and op != price:
            original_price = op
            break

    # Try to find price in text
    if not price:
        m = re.search(r"R\$\s*([\d\.\,]+)", soup.get_text(" ", strip=True))
        if m:
            price = m.group(1)

    return title, price, original_price


def extract_product_info(url: str, platform: str):
    """Fetch URL and extract (title, price, original_price, final_url, success)."""
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36",
        "Accept-Language": "pt-BR,pt;q=0.9,en-US;q=0.8,en;q=0.7",
    }
    try:
        resp = requests.get(url, headers=headers, timeout=15, allow_redirects=True)
        resp.raise_for_status()
        final_url = resp.url
        soup = BeautifulSoup(resp.text, "html.parser")

        if platform == "mercado_livre":
            title, price, original_price = _extract_ml_from_soup(soup, final_url)
        else:
            title, price, original_price = _extract_shopee_from_soup(soup, final_url)

        # Cleanup title noise
        title = re.sub(r"\s*\|\s*Mercado Livre.*$", "", title, flags=re.I).strip()
        title = re.sub(r"\s*-\s*Shopee.*$", "", title, flags=re.I).strip()

        success = bool(title) and len(title) > 5
        return title, price, original_price, final_url, success
    except Exception as e:
        return "", "", "", url, False


def build_message(title: str, price: str, original_price: str, link: str, platform: str) -> str:
    platform_name = "Mercado Livre" if platform == "mercado_livre" else "Shopee"
    title = _clean_text(title) or "Produto imperdível"
    price = _clean_text(price)
    original_price = _clean_text(original_price)

    # Style inspired by the example: emoji header, product, highlights, price, link, CTA
    # Content is dynamic based on the actual product.
    if original_price and price and original_price != price:
        price_line = f"💰 De R$ {original_price} por R$ {price}! 😱"
    elif price:
        price_line = f"💰 POR APENAS R$ {price}! 😱"
    else:
        price_line = "💰 Confira o preço especial! 😱"

    message = f"""🔥🛒 OFERTA IMPERDÍVEL! 🔥

📦 {title}

✨ Confira os destaques:
✅ Produto com ótima avaliação e alta procura
✅ Ótima opção para quem busca qualidade e custo-benefício
✅ Aproveite enquanto está disponível

{price_line}

🛒 Confira no {platform_name}:
{link}

📲 Aproveite e compartilhe com quem também vai gostar! ❤️"""
    return message


# ---------- UI ----------
with st.form(key="affiliate_form"):
    link_url = st.text_input("Link de afiliado (Mercado Libre ou Shopee)", placeholder="https://meli.la/... ou https://shopee...")
    submit = st.form_submit_button("Gerar mensagem")

if submit:
    link_url = (link_url or "").strip()
    if not link_url:
        st.error("Cole um link para continuar.")
    else:
        platform = detect_platform(link_url)
        if not platform:
            st.error("Não consegui identificar se o link é da Mercado Livre ou Shopee. Verifique o URL.")
        else:
            with st.spinner("Extraindo informações do link..."):
                title, price, original_price, final_url, success = extract_product_info(link_url, platform)

            st.session_state["extracted"] = {
                "title": title,
                "price": price,
                "original_price": original_price,
                "final_url": final_url,
                "original_url": link_url,
                "platform": platform,
                "success": success,
            }
            st.session_state["extraction_id"] = st.session_state.get("extraction_id", 0) + 1

# Show editable fields and message if we have extraction
if "extracted" in st.session_state:
    data = st.session_state["extracted"]
    platform = data["platform"]
    platform_name = "Mercado Livre" if platform == "mercado_livre" else "Shopee"

    if data["success"]:
        st.success("Dados extraídos do link. Confira e ajuste se necessário.")
    else:
        st.warning("Não consegui extrair automaticamente todos os dados desse link. Preencha/ajuste os campos abaixo.")

    eid = st.session_state.get("extraction_id", 0)
    edited_title = st.text_input("Título do produto", value=data.get("title", ""), key=f"edit_title_{eid}")
    col1, col2 = st.columns(2)
    with col1:
        edited_original_price = st.text_input(
            "Preço original (de) - opcional",
            value=data.get("original_price", ""),
            key=f"edit_original_price_{eid}",
            help="Preencha se o produto estiver com desconto (ex: 79,90)",
        )
    with col2:
        edited_price = st.text_input(
            "Preço promocional/atual (por)",
            value=data.get("price", ""),
            key=f"edit_price_{eid}",
            help="Preço atual do produto (ex: 59,28)",
        )

    # Always generate from current edits
    msg = build_message(edited_title, edited_price, edited_original_price, data.get("original_url", ""), platform)

    st.subheader("Mensagem gerada")

    # Copy button via HTML/JS (clipboard) + code block with built-in copy
    import json as _json
    _msg_json = _json.dumps(msg)
    copy_html = f"""
    <div style="margin: 0 0 0.5rem 0;">
      <button id="copy-wa-btn" style="
        background:#25D366;color:white;border:none;padding:0.6rem 1rem;border-radius:8px;
        font-size:0.95rem;font-weight:600;cursor:pointer;">📋 Copiar mensagem</button>
      <span id="copy-wa-status" style="margin-left:0.6rem;color:#555;font-size:0.9rem;"></span>
    </div>
    <script>
      const btn = document.getElementById('copy-wa-btn');
      const status = document.getElementById('copy-wa-status');
      const msg = {_msg_json};
      btn.addEventListener('click', async () => {{
        try {{
          await navigator.clipboard.writeText(msg);
          status.textContent = 'Copiado!';
          btn.textContent = '✅ Copiado!';
          setTimeout(() => {{ status.textContent = ''; btn.textContent = '📋 Copiar mensagem'; }}, 2000);
        }} catch (e) {{
          status.textContent = 'Não foi possível copiar automaticamente. Use o botão de copiar do bloco abaixo.';
        }}
      }});
    </script>
    """
    st.html(copy_html, unsafe_allow_javascript=True)

    st.code(msg, language=None, wrap_lines=True)

    st.caption(f"Plataforma: {platform_name} | Link: {data.get('original_url','')}")
    if data.get("final_url") and data.get("final_url") != data.get("original_url"):
        st.caption(f"Link resolvido: {data['final_url']}")

st.markdown("---")
st.caption("Dica: para melhor extração automática, prefira links diretos do produto. Links de perfil/loja podem exigir ajuste manual do título e preço.")