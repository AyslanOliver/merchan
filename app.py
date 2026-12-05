import streamlit as st
import requests
from bs4 import BeautifulSoup
import re
import json
import random

st.set_page_config(page_title="Gerador de Anúncios para WhatsApp", page_icon="📢", layout="centered")

st.title("📢 Gerador de Anúncios para WhatsApp")
st.markdown(
    "Cole um link de afiliado da **Shopee** ou **Mercado Livre**, ajuste os detalhes e "
    "gere várias mensagens prontas para copiar e enviar."
)

PLATFORM_NAMES = {"mercado_livre": "Mercado Livre", "shopee": "Shopee"}

# ---------- Detecção / extração ----------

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
    if getattr(el, "name", None) == "meta":
        return _parse_price(el.get("content", ""))
    frac = el.select_one(".andes-money-amount__fraction")
    if frac:
        fraction = _clean_text(frac.get_text())
        cents_el = el.select_one(".andes-money-amount__cents")
        cents = _clean_text(cents_el.get_text()) if cents_el else ""
        if fraction:
            return f"{fraction},{cents}" if cents else fraction
    return _parse_price(el.get_text(" ", strip=True))


def _extract_ml_from_soup(soup: BeautifulSoup, final_url: str):
    """Extract title/price/original_price from a Mercado Livre page."""
    title = ""
    price = ""
    original_price = ""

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
            if t and len(t) > 4 and t.lower() not in {"mercado livre", "mercado livre brasil"}:
                if "perfil social" not in t.lower():
                    title = t
                    break

    is_profile = "/social/" in final_url or "perfil" in soup.get_text(" ", strip=True).lower()[:300]
    if is_profile or not title:
        product_links = []
        for a in soup.find_all("a", href=True):
            href = a.get("href", "")
            txt = _clean_text(a.get_text(" ", strip=True))
            if not txt or len(txt) < 8:
                continue
            if any(x in href for x in ["/up/MLB", "/p/MLB", "/MLB-"]):
                if txt.lower() in {"ir para produto", "ver mais"}:
                    continue
                product_links.append((txt, href))
        if product_links:
            for txt, href in product_links:
                if len(txt) >= 10 and "ir para produto" not in txt.lower():
                    title = txt
                    break
            if not title:
                title = product_links[0][0]

    price_selectors = [
        ".ui-pdp-price__second-line .andes-money-amount:not(.andes-money-amount--previous)",
        ".ui-pdp-price__main-container .andes-money-amount:not(.andes-money-amount--previous)",
        ".poly-price__current .andes-money-amount",
        ".andes-money-amount:not(.andes-money-amount--previous)",
    ]
    for sel in price_selectors:
        for el in soup.select(sel):
            p = _extract_price_from_element(el)
            if p:
                price = p
                break
        if price:
            break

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

    if not price:
        meta_price = soup.find("meta", itemprop="price") or soup.find("meta", property="product:price:amount")
        if meta_price:
            price = _parse_price(meta_price.get("content", ""))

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
        # A Shopee costuma bloquear a leitura; não vale a pena esperar muito.
        timeout = 6 if platform == "shopee" else 12
        resp = requests.get(url, headers=headers, timeout=timeout, allow_redirects=True)
        resp.raise_for_status()
        final_url = resp.url
        soup = BeautifulSoup(resp.text, "html.parser")

        if platform == "mercado_livre":
            title, price, original_price = _extract_ml_from_soup(soup, final_url)
        else:
            title, price, original_price = _extract_shopee_from_soup(soup, final_url)

        title = re.sub(r"\s*\|\s*Mercado Livre.*$", "", title, flags=re.I).strip()
        title = re.sub(r"\s*-\s*Shopee.*$", "", title, flags=re.I).strip()

        success = bool(title) and len(title) > 5
        return title, price, original_price, final_url, success
    except Exception:
        return "", "", "", url, False


# ---------- Geração das mensagens ----------

QUOTES = [
    "Vale cada centavo!",
    "Chegou rápido e é ótimo!",
    "Melhor compra do mês!",
    "Superou minhas expectativas!",
    "Qualidade excelente!",
    "Comprei e recomendo!",
]


def _join(*parts):
    return "\n\n".join([str(x).strip() for x in parts if x and str(x).strip()])


def _to_float(s):
    s = (s or "").strip()
    s = re.sub(r"[^\d,\.]", "", s)
    if not s:
        return None
    if "," in s:
        s = s.replace(".", "").replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return None


def _discount_pct(p):
    price = _to_float(p.get("price"))
    orig = _to_float(p.get("original_price"))
    if price and orig and orig > price > 0:
        return round((orig - price) / orig * 100)
    return None


def _price_line(p):
    price = (p.get("price") or "").strip()
    orig = (p.get("original_price") or "").strip()
    if price and orig and orig != price:
        return f"🏷️ De R$ {orig} por *R$ {price}*"
    if price:
        return f"💰 Por apenas *R$ {price}*"
    return "💰 Confira o preço especial no link!"


def _extras(p):
    out = []
    if p.get("free_shipping"):
        out.append("🚚 *Frete grátis*")
    if p.get("coupon"):
        out.append(f"🎟️ Cupom: *{p['coupon']}*")
    if p.get("installments"):
        out.append(f"💳 {p['installments']}")
    if p.get("rating"):
        out.append(f"⭐ {p['rating']}")
    if p.get("shop"):
        out.append(f"🏬 Loja: {p['shop']}")
    return "\n".join(out)


def _link(p):
    return f"🛒 *{p['platform_name']}*:\n{p['link']}"


# Cada template recebe (dados, random) e devolve uma mensagem completa.
# Estilos: urgencia, economia, prova_social, elegante, divertido,
#          minimalista, story, presente

def tpl_urgencia_1(p, r):
    return _join(
        "🔥 *OFERTA IMPERDÍVEL!* 🔥",
        f"📦 {p['title']}",
        _price_line(p),
        _extras(p),
        _link(p),
        "⏳ Corre, é por tempo limitado!",
    )


def tpl_urgencia_2(p, r):
    return _join(
        "⏰ *É AGORA OU NUNCA!*",
        f"📦 {p['title']}",
        _price_line(p),
        _extras(p),
        f"👉 Garanta o seu: {p['link']}",
        "Não deixe para depois 😉",
    )


def tpl_urgencia_3(p, r):
    return _join(
        "🚨 *ACHADO DO DIA* 🚨",
        f"📦 {p['title']}",
        _price_line(p),
        _extras(p),
        _link(p),
        "Quando acabar, acabou! 🏃💨",
    )


def tpl_economia_1(p, r):
    disc = _discount_pct(p)
    head = f"💸 *ECONOMIZE {disc}%*" if disc else "💸 *ECONOMIA DE VERDADE*"
    return _join(
        head,
        f"📦 {p['title']}",
        _price_line(p),
        _extras(p),
        _link(p),
        "Seu bolso agradece! 🙌",
    )


def tpl_economia_2(p, r):
    return _join(
        "🤑 *DESCONTO BOM É ASSIM*",
        f"📦 {p['title']}",
        _price_line(p),
        _extras(p),
        _link(p),
        "Aproveite antes que o preço volte! ⬆️",
    )


def tpl_prova_social_1(p, r):
    return _join(
        "⭐ *MUITO BEM AVALIADO!* ⭐",
        f"📦 {p['title']}",
        f'"{r.choice(QUOTES)}" — quem já comprou',
        _price_line(p),
        _extras(p),
        _link(p),
    )


def tpl_prova_social_2(p, r):
    return _join(
        "🏆 *UM DOS MAIS VENDIDOS*",
        f"📦 {p['title']}",
        "Quem compra, recomenda e volta pra comprar mais ❤️",
        _price_line(p),
        _extras(p),
        _link(p),
    )


def tpl_elegante_1(p, r):
    return _join(
        "✨ *SELEÇÃO ESPECIAL* ✨",
        f"📦 {p['title']}",
        "Uma escolha certeira para o seu dia a dia.",
        _price_line(p),
        _extras(p),
        _link(p),
        "Qualidade que você merece. 🤍",
    )


def tpl_elegante_2(p, r):
    return _join(
        "🖤 *PARA QUEM VALORIZA O MELHOR*",
        f"📦 {p['title']}",
        "Design, qualidade e um preço que surpreende.",
        _price_line(p),
        _extras(p),
        _link(p),
    )


def tpl_divertido_1(p, r):
    return _join(
        "🤩 *ACHADINHO DO DIA!*",
        f"📦 {p['title']}",
        "Eu não podia guardar esse preço só pra mim 😅",
        _price_line(p),
        _extras(p),
        _link(p),
        "Depois não diz que não avisei! 😜",
    )


def tpl_divertido_2(p, r):
    return _join(
        "🛒 *JÁ PRO CARRINHO!*",
        f"📦 {p['title']}",
        _price_line(p),
        _extras(p),
        _link(p),
        "Bora garantir antes que alguém leve o último! 😄",
    )


def tpl_minimalista_1(p, r):
    return _join(
        f"📦 *{p['title']}*",
        _price_line(p),
        _extras(p),
        f"🔗 {p['link']}",
    )


def tpl_minimalista_2(p, r):
    price_txt = f"💰 R$ {p['price']}" if p.get("price") else "💰 Preço no link"
    return _join(
        f"📦 {p['title']}",
        price_txt,
        _extras(p),
        f"👉 {p['link']}",
    )


def tpl_story_1(p, r):
    return _join(
        "📱 *STORY DE OFERTA*",
        "Olha o que eu encontrei 👇",
        f"📦 {p['title']}",
        _price_line(p),
        _extras(p),
        f"🛒 Tá aqui: {p['link']}",
        "Salva pra não perder! 📌",
    )


def tpl_story_2(p, r):
    return _join(
        "📲 *VIU NO STORY, VEIO PRO LINK!*",
        f"📦 {p['title']}",
        _price_line(p),
        _extras(p),
        f"🔗 {p['link']}",
        "Corre que essa é rapidinha! ⚡",
    )


def tpl_presente_1(p, r):
    return _join(
        "🎁 *PARA PRESENTEAR (OU SE PRESENTEAR)*",
        f"📦 {p['title']}",
        "Presente bom é presente que cabe no bolso 😉",
        _price_line(p),
        _extras(p),
        _link(p),
    )


def tpl_presente_2(p, r):
    return _join(
        "💝 *PRESENTE CERTO, PREÇO MELHOR AINDA*",
        f"📦 {p['title']}",
        _price_line(p),
        _extras(p),
        _link(p),
        "Quem recebe, ama. Quem paga, economiza! ❤️",
    )


TEMPLATES = [
    ("urgencia", tpl_urgencia_1),
    ("urgencia", tpl_urgencia_2),
    ("urgencia", tpl_urgencia_3),
    ("economia", tpl_economia_1),
    ("economia", tpl_economia_2),
    ("prova_social", tpl_prova_social_1),
    ("prova_social", tpl_prova_social_2),
    ("elegante", tpl_elegante_1),
    ("elegante", tpl_elegante_2),
    ("divertido", tpl_divertido_1),
    ("divertido", tpl_divertido_2),
    ("minimalista", tpl_minimalista_1),
    ("minimalista", tpl_minimalista_2),
    ("story", tpl_story_1),
    ("story", tpl_story_2),
    ("presente", tpl_presente_1),
    ("presente", tpl_presente_2),
]

STYLE_LABELS = {
    "auto": "🎲 Aleatório (todos os estilos)",
    "urgencia": "🔥 Urgência / escassez",
    "economia": "💸 Economia / desconto",
    "prova_social": "⭐ Prova social",
    "elegante": "✨ Elegante / sofisticado",
    "divertido": "😄 Divertido",
    "minimalista": "✅ Minimalista / direto",
    "story": "📱 Story / redes sociais",
    "presente": "🎁 Presente",
}


def build_variations(p, style, count, seed):
    r = random.Random(seed)
    pool = [fn for st_name, fn in TEMPLATES if style == "auto" or st_name == style]
    if not pool:
        pool = [fn for _, fn in TEMPLATES]
    msgs = []
    while len(msgs) < count:
        batch = pool[:]
        r.shuffle(batch)
        for fn in batch:
            if len(msgs) >= count:
                break
            msgs.append(fn(p, r))
    return msgs


# ---------- UI ----------

with st.form(key="affiliate_form"):
    link_url = st.text_input(
        "Link de afiliado (Shopee ou Mercado Livre)",
        key="link_input",
        placeholder="https://s.shopee.com.br/... ou https://meli.la/...",
    )
    submitted = st.form_submit_button("🔎 Analisar link", use_container_width=True)

if submitted:
    link_url = (link_url or "").strip()
    st.session_state["link_input"] = link_url
    if not link_url:
        st.error("Cole um link para continuar.")
    else:
        platform = detect_platform(link_url)
        if not platform:
            st.error(
                "Não consegui identificar a plataforma. Cole um link da Shopee "
                "(s.shopee.com.br / shopee.com.br) ou do Mercado Livre (meli.la / mercadolivre)."
            )
        else:
            with st.spinner("Analisando o link..."):
                title, price, original_price, final_url, success = extract_product_info(link_url, platform)

            st.session_state["data"] = {
                "title": title,
                "price": price,
                "original_price": original_price,
                "final_url": final_url,
                "original_url": link_url,
                "platform": platform,
                "success": success,
            }
            st.session_state["eid"] = st.session_state.get("eid", 0) + 1
            st.session_state["seed"] = random.randint(0, 10**9)

data = st.session_state.get("data")

if data:
    platform = data["platform"]
    platform_name = PLATFORM_NAMES.get(platform, "Loja")
    eid = st.session_state.get("eid", 0)

    if data["success"]:
        st.success("Dados encontrados no link. Confira e ajuste o que precisar.")
    elif platform == "shopee":
        st.info(
            "A Shopee não libera a leitura automática do produto (a página carrega por JavaScript "
            "e exige login). Sem problema: preencha o título e o preço abaixo — ou deixe em branco "
            "para gerar uma mensagem genérica. O seu link de afiliado será mantido nas mensagens."
        )
    else:
        st.warning("Não consegui extrair todos os dados. Preencha/ajuste os campos abaixo.")

    with st.container(border=True):
        st.subheader("🛍️ Produto")

        title = st.text_input(
            "Título do produto",
            value=data.get("title", ""),
            key=f"title_{eid}",
            placeholder="Ex: Fone de Ouvido Bluetooth Sem Fio",
        )

        col1, col2 = st.columns(2)
        with col1:
            original_price = st.text_input(
                "Preço original (de) — opcional",
                value=data.get("original_price", ""),
                key=f"orig_{eid}",
                placeholder="Ex: 129,90",
            )
        with col2:
            price = st.text_input(
                "Preço atual (por)",
                value=data.get("price", ""),
                key=f"price_{eid}",
                placeholder="Ex: 79,90",
            )

        col3, col4 = st.columns(2)
        with col3:
            coupon = st.text_input(
                "Cupom — opcional",
                key=f"coupon_{eid}",
                placeholder="Ex: SHOPEE10",
            )
        with col4:
            installments = st.text_input(
                "Parcelamento — opcional",
                key=f"install_{eid}",
                placeholder="Ex: em até 3x sem juros",
            )

        col5, col6 = st.columns(2)
        with col5:
            rating = st.text_input(
                "Avaliação — opcional",
                key=f"rating_{eid}",
                placeholder="Ex: 4,9 (2.300 avaliações)",
            )
        with col6:
            shop = st.text_input(
                "Loja / vendedor — opcional",
                key=f"shop_{eid}",
                placeholder="Ex: Loja Oficial",
            )

        free_shipping = st.checkbox("Tem frete grátis", key=f"free_{eid}")

    st.subheader("✍️ Mensagens")
    col_a, col_b = st.columns([2, 1])
    with col_a:
        style = st.selectbox(
            "Estilo do anúncio",
            options=list(STYLE_LABELS.keys()),
            format_func=lambda k: STYLE_LABELS[k],
            key=f"style_{eid}",
        )
    with col_b:
        count = st.number_input(
            "Quantidade",
            min_value=1,
            max_value=6,
            value=3,
            step=1,
            key=f"count_{eid}",
        )

    if st.button("🔄 Gerar novas variações", use_container_width=True):
        st.session_state["seed"] = random.randint(0, 10**9)

    fields = {
        "title": (title or "").strip() or "Oferta especial",
        "price": (price or "").strip(),
        "original_price": (original_price or "").strip(),
        "link": data.get("original_url", ""),
        "platform_name": platform_name,
        "coupon": (coupon or "").strip(),
        "installments": (installments or "").strip(),
        "rating": (rating or "").strip(),
        "shop": (shop or "").strip(),
        "free_shipping": bool(free_shipping),
    }

    seed = st.session_state.get("seed", 0)
    messages = build_variations(fields, style, int(count), seed)

    st.caption(
        "O link usado nas mensagens é o seu link de afiliado original (com rastreamento). "
        "As mensagens usam *negrito* no padrão do WhatsApp."
    )

    for i, msg in enumerate(messages, start=1):
        st.markdown(f"**Variação {i}**")
        btn_id = f"copy-{eid}-{seed}-{i}"
        msg_json = json.dumps(msg)
        copy_html = f"""
        <div style="margin: 0 0 0.5rem 0;">
          <button id="{btn_id}" style="
            background:#25D366;color:white;border:none;padding:0.55rem 1rem;border-radius:8px;
            font-size:0.9rem;font-weight:600;cursor:pointer;">📋 Copiar esta variação</button>
          <span id="{btn_id}-status" style="margin-left:0.6rem;color:#555;font-size:0.85rem;"></span>
        </div>
        <script>
        (function() {{
          const btn = document.getElementById('{btn_id}');
          const status = document.getElementById('{btn_id}-status');
          const msg = {msg_json};
          if (!btn) return;
          btn.addEventListener('click', async () => {{
            try {{
              await navigator.clipboard.writeText(msg);
              status.textContent = 'Copiado!';
              const old = btn.textContent;
              btn.textContent = '✅ Copiado!';
              setTimeout(() => {{ status.textContent = ''; btn.textContent = old; }}, 2000);
            }} catch (e) {{
              status.textContent = 'Use o botão de copiar do bloco abaixo.';
            }}
          }});
        }})();
        </script>
        """
        st.html(copy_html, unsafe_allow_javascript=True)
        st.code(msg, language=None, wrap_lines=True)

    st.divider()
    st.caption(f"Plataforma: {platform_name} | Link de afiliado: {data.get('original_url', '')}")
    if data.get("final_url") and data.get("final_url") != data.get("original_url"):
        with st.expander("Link resolvido (destino)"):
            st.write(data["final_url"])

else:
    st.caption(
        "Dica: links curtos da Shopee (s.shopee.com.br) costumam exigir preenchimento manual "
        "do título e do preço, porque a Shopee bloqueia a leitura automática."
    )
