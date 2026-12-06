import streamlit as st
import requests
from bs4 import BeautifulSoup
import re
import json
import random

st.set_page_config(
    page_title="Gerador de anúncios para WhatsApp",
    page_icon=":material/campaign:",
    layout="wide",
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
# Estilos: urgencia, economia, beneficios, prova_social, elegante,
#          divertido, minimalista, story, presente, curiosidade
# Cada estilo tem 6 variações para que o usuário não receba mensagens repetidas.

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


def tpl_urgencia_4(p, r):
    return _join(
        "⚡ *OFERTA RELÂMPAGO!*",
        f"📦 {p['title']}",
        _price_line(p),
        _extras(p),
        _link(p),
        "⏱️ Só enquanto durar o estoque!",
    )


def tpl_urgencia_5(p, r):
    return _join(
        "🔴 *ÚLTIMAS UNIDADES!*",
        f"📦 {p['title']}",
        _price_line(p),
        _extras(p),
        _link(p),
        "Não deixe para amanhã: amanhã pode ser tarde! 😬",
    )


def tpl_urgencia_6(p, r):
    return _join(
        "🚀 *CORRE QUE TÁ ACABANDO!*",
        f"📦 {p['title']}",
        _price_line(p),
        _extras(p),
        _link(p),
        "O preço pode voltar a qualquer momento. Garanta o seu! 🏃",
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


def tpl_economia_3(p, r):
    return _join(
        "💰 *PREÇO QUE CABE NO BOLSO*",
        f"📦 {p['title']}",
        _price_line(p),
        _extras(p),
        _link(p),
        "Economizar nunca foi tão fácil 😉",
    )


def tpl_economia_4(p, r):
    disc = _discount_pct(p)
    head = f"📉 *BAIXOU {disc}%!*" if disc else "📉 *PREÇO LÁ EM BAIXO!*"
    return _join(
        head,
        f"📦 {p['title']}",
        _price_line(p),
        _extras(p),
        _link(p),
        "Aproveite: desconto assim não dura muito.",
    )


def tpl_economia_5(p, r):
    return _join(
        "🧾 *CONTA QUE FECHA*",
        f"📦 {p['title']}",
        "Qualidade e economia no mesmo pedido.",
        _price_line(p),
        _extras(p),
        _link(p),
    )


def tpl_economia_6(p, r):
    return _join(
        "💵 *MELHOR PREÇO DO DIA*",
        f"📦 {p['title']}",
        _price_line(p),
        _extras(p),
        _link(p),
        "Compare e comprove: vale a pena! ✅",
    )


def tpl_beneficios_1(p, r):
    return _join(
        "🎯 *POR QUE VALE A PENA?*",
        f"📦 {p['title']}",
        "✔️ Praticidade no dia a dia\n✔️ Qualidade que você sente\n✔️ Custo-benefício de verdade",
        _price_line(p),
        _extras(p),
        _link(p),
    )


def tpl_beneficios_2(p, r):
    return _join(
        "✅ *ESCOLHA INTELIGENTE*",
        f"📦 {p['title']}",
        "Mais praticidade, menos preocupação.",
        _price_line(p),
        _extras(p),
        _link(p),
        "Seu dia a dia agradece! 🙌",
    )


def tpl_beneficios_3(p, r):
    return _join(
        "💡 *FEITO PARA FACILITAR*",
        f"📦 {p['title']}",
        "Uma solução simples para uma rotina mais leve.",
        _price_line(p),
        _extras(p),
        _link(p),
    )


def tpl_beneficios_4(p, r):
    return _join(
        "🏆 *QUALIDADE QUE SE NOTA*",
        f"📦 {p['title']}",
        "Material, acabamento e desempenho pensados para durar.",
        _price_line(p),
        _extras(p),
        _link(p),
    )


def tpl_beneficios_5(p, r):
    return _join(
        "⚙️ *CUSTO-BENEFÍCIO EXCELENTE*",
        f"📦 {p['title']}",
        "Entrega o que promete — e o preço ajuda.",
        _price_line(p),
        _extras(p),
        _link(p),
    )


def tpl_beneficios_6(p, r):
    return _join(
        "🌟 *VALE CADA CENTAVO*",
        f"📦 {p['title']}",
        "Um investimento pequeno para um resultado grande.",
        _price_line(p),
        _extras(p),
        _link(p),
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


def tpl_prova_social_3(p, r):
    return _join(
        "👏 *APROVADO POR QUEM JÁ COMPROU*",
        f"📦 {p['title']}",
        f'"{r.choice(QUOTES)}" — cliente verificado',
        _price_line(p),
        _extras(p),
        _link(p),
    )


def tpl_prova_social_4(p, r):
    return _join(
        "🌟 *NOTA ALTA E RECOMENDAÇÃO*",
        f"📦 {p['title']}",
        "Quem usa, indica. Quem indica, volta.",
        _price_line(p),
        _extras(p),
        _link(p),
    )


def tpl_prova_social_5(p, r):
    return _join(
        "❤️ *FAVORITO DA GALERA*",
        f"📦 {p['title']}",
        "Um dos produtos mais elogiados da loja.",
        _price_line(p),
        _extras(p),
        _link(p),
        "Vem fazer parte do time de quem aprovou! 😊",
    )


def tpl_prova_social_6(p, r):
    return _join(
        "🗣️ *TODO MUNDO FALA BEM*",
        f"📦 {p['title']}",
        f'"{r.choice(QUOTES)}"',
        _price_line(p),
        _extras(p),
        _link(p),
        "Depoimento de quem comprou e voltou para recomendar.",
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


def tpl_elegante_3(p, r):
    return _join(
        "🤍 *SIMPLESMENTE IRRESISTÍVEL*",
        f"📦 {p['title']}",
        "Um detalhe que faz diferença na rotina.",
        _price_line(p),
        _extras(p),
        _link(p),
    )


def tpl_elegante_4(p, r):
    return _join(
        "🖤 *ESCOLHA SOFISTICADA*",
        f"📦 {p['title']}",
        "Acabamento impecável e preço especial.",
        _price_line(p),
        _extras(p),
        _link(p),
        "Para quem não abre mão de qualidade. 🖤",
    )


def tpl_elegante_5(p, r):
    return _join(
        "💎 *DETALHE QUE ENCANTA*",
        f"📦 {p['title']}",
        "Elegância que cabe no orçamento.",
        _price_line(p),
        _extras(p),
        _link(p),
    )


def tpl_elegante_6(p, r):
    return _join(
        "🕊️ *LEVEZA E REFINAMENTO*",
        f"📦 {p['title']}",
        "Uma escolha pensada para o seu bem-estar.",
        _price_line(p),
        _extras(p),
        _link(p),
        "Curadoria especial para você. ✨",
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


def tpl_divertido_3(p, r):
    return _join(
        "😂 *ACHADO MILAGROSO!*",
        f"📦 {p['title']}",
        "Meu cartão até pediu calma 😅",
        _price_line(p),
        _extras(p),
        _link(p),
    )


def tpl_divertido_4(p, r):
    return _join(
        "🙈 *NÃO CONTA PRA NINGUÉM*",
        f"📦 {p['title']}",
        "Esse preço é quase um segredo 🤫",
        _price_line(p),
        _extras(p),
        _link(p),
        "Shhh... aproveita rapidinho!",
    )


def tpl_divertido_5(p, r):
    return _join(
        "🤯 *PREÇO SURREAL!*",
        f"📦 {p['title']}",
        "Parece erro, mas é oferta de verdade 😄",
        _price_line(p),
        _extras(p),
        _link(p),
    )


def tpl_divertido_6(p, r):
    return _join(
        "🛍️ *CLIQUE ANTES QUE EU COMPRE TUDO*",
        f"📦 {p['title']}",
        _price_line(p),
        _extras(p),
        _link(p),
        "Depois não diga que eu não avisei! 😜",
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


def tpl_minimalista_3(p, r):
    return _join(
        f"📦 *{p['title']}*",
        _price_line(p),
        _extras(p),
        f"🔗 {p['link']}",
        "Sem enrolação.",
    )


def tpl_minimalista_4(p, r):
    price = (p.get("price") or "").strip()
    orig = (p.get("original_price") or "").strip()
    if price and orig and orig != price:
        destaque = f"🏷️ De R$ {orig} por *R$ {price}*"
    elif price:
        destaque = f"💰 *R$ {price}*"
    else:
        destaque = "💰 Confira o preço no link"
    return _join(
        f"📦 *{p['title']}*",
        destaque,
        _extras(p),
        f"🔗 {p['link']}",
    )


def tpl_minimalista_5(p, r):
    return _join(
        f"📦 {p['title']}",
        _price_line(p),
        _extras(p),
        f"👉 {p['link']}",
        "Direto ao ponto.",
    )


def tpl_minimalista_6(p, r):
    return _join(
        "✅ *Oferta verificada*",
        f"📦 {p['title']}",
        _price_line(p),
        f"🔗 {p['link']}",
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


def tpl_story_3(p, r):
    return _join(
        "📲 *TÁ NO STORY, TÁ NO LINK*",
        "Olha o achado que separamos pra você 👇",
        f"📦 {p['title']}",
        _price_line(p),
        _extras(p),
        f"🛒 Tá aqui: {p['link']}",
    )


def tpl_story_4(p, r):
    return _join(
        "👀 *VIU AQUI PRIMEIRO*",
        "Essa ofertinha passou no story e veio parar aqui:",
        f"📦 {p['title']}",
        _price_line(p),
        _extras(p),
        f"🔗 {p['link']}",
        "Salva pra não perder! 📌",
    )


def tpl_story_5(p, r):
    return _join(
        "📱 *DIRETO DO STORY*",
        f"📦 {p['title']}",
        _price_line(p),
        _extras(p),
        f"👉 {p['link']}",
        "Toque no link e garanta o seu!",
    )


def tpl_story_6(p, r):
    return _join(
        "🔔 *PASSOU NO STORY...*",
        "Se interessou? Então corre:",
        f"📦 {p['title']}",
        _price_line(p),
        _extras(p),
        f"🛒 {p['link']}",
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


def tpl_presente_3(p, r):
    return _join(
        "🎁 *PRESENTE QUE VAI FAZER SUCESSO*",
        f"📦 {p['title']}",
        "Surpreenda quem você gosta com algo especial.",
        _price_line(p),
        _extras(p),
        _link(p),
    )


def tpl_presente_4(p, r):
    return _join(
        "💝 *LEMBRANÇA CERTA*",
        f"📦 {p['title']}",
        "Carinho que cabe no bolso e encanta.",
        _price_line(p),
        _extras(p),
        _link(p),
    )


def tpl_presente_5(p, r):
    return _join(
        "🎉 *PARA SURPREENDER*",
        f"📦 {p['title']}",
        _price_line(p),
        _extras(p),
        _link(p),
        "Presente com carinho e preço especial. 🎀",
    )


def tpl_presente_6(p, r):
    return _join(
        "🧡 *QUEM AMA, PRESENTEIA*",
        f"📦 {p['title']}",
        "Escolha certeira para qualquer ocasião.",
        _price_line(p),
        _extras(p),
        _link(p),
    )


def tpl_curiosidade_1(p, r):
    return _join(
        "👀 *VOCÊ JÁ VIU ISSO?*",
        f"📦 {p['title']}",
        "Esse é o tipo de achado que a gente não espera encontrar.",
        _price_line(p),
        _extras(p),
        _link(p),
    )


def tpl_curiosidade_2(p, r):
    return _join(
        "🤔 *SABIA QUE EXISTIA?*",
        f"📦 {p['title']}",
        "Descobri e vim compartilhar com você.",
        _price_line(p),
        _extras(p),
        _link(p),
    )


def tpl_curiosidade_3(p, r):
    return _join(
        "😮 *ACHEI SEM QUERER...*",
        "E o preço me surpreendeu de um jeito!",
        f"📦 {p['title']}",
        _price_line(p),
        _extras(p),
        _link(p),
    )


def tpl_curiosidade_4(p, r):
    return _join(
        "🔎 *ACHADO DA SEMANA*",
        f"📦 {p['title']}",
        "Fui procurar uma coisa e encontrei essa oferta.",
        _price_line(p),
        _extras(p),
        _link(p),
    )


def tpl_curiosidade_5(p, r):
    return _join(
        "👀 *OLHA O QUE EU ENCONTREI*",
        f"📦 {p['title']}",
        "Se eu não mostrasse, ia ser egoísmo 😅",
        _price_line(p),
        _extras(p),
        _link(p),
    )


def tpl_curiosidade_6(p, r):
    return _join(
        "💡 *DICA DE ACHADO*",
        f"📦 {p['title']}",
        "Uma daquelas descobertas que valem o clique.",
        _price_line(p),
        _extras(p),
        _link(p),
    )


TEMPLATES = [
    ("urgencia", tpl_urgencia_1),
    ("urgencia", tpl_urgencia_2),
    ("urgencia", tpl_urgencia_3),
    ("urgencia", tpl_urgencia_4),
    ("urgencia", tpl_urgencia_5),
    ("urgencia", tpl_urgencia_6),
    ("economia", tpl_economia_1),
    ("economia", tpl_economia_2),
    ("economia", tpl_economia_3),
    ("economia", tpl_economia_4),
    ("economia", tpl_economia_5),
    ("economia", tpl_economia_6),
    ("beneficios", tpl_beneficios_1),
    ("beneficios", tpl_beneficios_2),
    ("beneficios", tpl_beneficios_3),
    ("beneficios", tpl_beneficios_4),
    ("beneficios", tpl_beneficios_5),
    ("beneficios", tpl_beneficios_6),
    ("prova_social", tpl_prova_social_1),
    ("prova_social", tpl_prova_social_2),
    ("prova_social", tpl_prova_social_3),
    ("prova_social", tpl_prova_social_4),
    ("prova_social", tpl_prova_social_5),
    ("prova_social", tpl_prova_social_6),
    ("elegante", tpl_elegante_1),
    ("elegante", tpl_elegante_2),
    ("elegante", tpl_elegante_3),
    ("elegante", tpl_elegante_4),
    ("elegante", tpl_elegante_5),
    ("elegante", tpl_elegante_6),
    ("divertido", tpl_divertido_1),
    ("divertido", tpl_divertido_2),
    ("divertido", tpl_divertido_3),
    ("divertido", tpl_divertido_4),
    ("divertido", tpl_divertido_5),
    ("divertido", tpl_divertido_6),
    ("minimalista", tpl_minimalista_1),
    ("minimalista", tpl_minimalista_2),
    ("minimalista", tpl_minimalista_3),
    ("minimalista", tpl_minimalista_4),
    ("minimalista", tpl_minimalista_5),
    ("minimalista", tpl_minimalista_6),
    ("story", tpl_story_1),
    ("story", tpl_story_2),
    ("story", tpl_story_3),
    ("story", tpl_story_4),
    ("story", tpl_story_5),
    ("story", tpl_story_6),
    ("presente", tpl_presente_1),
    ("presente", tpl_presente_2),
    ("presente", tpl_presente_3),
    ("presente", tpl_presente_4),
    ("presente", tpl_presente_5),
    ("presente", tpl_presente_6),
    ("curiosidade", tpl_curiosidade_1),
    ("curiosidade", tpl_curiosidade_2),
    ("curiosidade", tpl_curiosidade_3),
    ("curiosidade", tpl_curiosidade_4),
    ("curiosidade", tpl_curiosidade_5),
    ("curiosidade", tpl_curiosidade_6),
]


STYLE_LABELS = {
    "auto": "🎲 Aleatório",
    "urgencia": "🔥 Urgência",
    "economia": "💸 Economia",
    "beneficios": "🎯 Benefícios",
    "prova_social": "⭐ Prova social",
    "elegante": "✨ Elegante",
    "divertido": "😄 Divertido",
    "minimalista": "✅ Minimalista",
    "story": "📱 Story",
    "presente": "🎁 Presente",
    "curiosidade": "👀 Curiosidade",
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

def _copy_button_html(text, btn_id, label, align="flex-start"):
    text_json = json.dumps(text)
    return f"""
    <div style="display:flex;align-items:center;justify-content:{align};flex-wrap:wrap;gap:0.6rem;width:100%;margin:0.15rem 0 0.35rem 0;">
      <button id="{btn_id}" aria-label="{label}" style="
        background:#C2410C;color:#FFFFFF;border:none;padding:0.55rem 1.05rem;border-radius:999px;
        font-size:clamp(0.82rem, 1.6vw, 0.88rem);font-weight:700;cursor:pointer;font-family:inherit;line-height:1.2;
        max-width:100%;box-shadow:0 2px 8px rgba(194,65,12,0.28);">{label}</button>
      <span id="{btn_id}-status" role="status" aria-live="polite"
        style="color:#15803D;font-size:0.85rem;font-weight:600;"></span>
    </div>
    <script>
    (function() {{
      const btn = document.getElementById('{btn_id}');
      const status = document.getElementById('{btn_id}-status');
      const original = btn ? btn.textContent : '';
      const msg = {text_json};
      if (!btn) return;
      btn.addEventListener('click', async () => {{
        try {{
          await navigator.clipboard.writeText(msg);
          status.textContent = 'Copiado!';
          btn.textContent = 'Copiado!';
          setTimeout(() => {{ status.textContent = ''; btn.textContent = original; }}, 2000);
        }} catch (e) {{
          status.style.color = '#B91C1C';
          status.textContent = 'Use o ícone de copiar no bloco abaixo.';
        }}
      }});
    }})();
    </script>
    """


st.html(
    """
    <style>
      .st-key-app-shell {
        width: 100%;
        max-width: clamp(736px, 84vw, 1080px);
        margin-inline: auto;
        overflow-wrap: anywhere;
      }
      @media (max-width: 640px) {
        .st-key-app-shell h1 {
          font-size: 1.9rem !important;
          line-height: 1.15 !important;
        }
      }
    </style>
    """
)

with st.container(key="app-shell"):
    st.title("Gerador de anúncios para WhatsApp", icon=":material/campaign:")
    st.markdown(
        "Cole seu link de afiliado, ajuste os detalhes e receba **várias mensagens prontas** "
        "para copiar e enviar."
    )
    st.markdown(":orange-badge[Shopee] :blue-badge[Mercado Livre] :green-badge[Pronto para WhatsApp]")

    with st.container(border=True):
        st.subheader("1. Cole o link", icon=":material/link:")
        with st.form(key="affiliate_form", border=False):
            link_col, submit_col = st.columns([3, 1], vertical_alignment="bottom")
            with link_col:
                link_url = st.text_input(
                    "Link de afiliado",
                    key="link_input",
                    placeholder="https://s.shopee.com.br/... ou https://meli.la/...",
                    help="Funciona com links curtos da Shopee e do Mercado Livre.",
                )
            with submit_col:
                submitted = st.form_submit_button(
                    "Analisar link", icon=":material/search:", type="primary", width="stretch"
                )

    if submitted:
        link_url = (link_url or "").strip()
        if not link_url:
            st.error("Cole um link para continuar.", icon=":material/link_off:")
        else:
            platform = detect_platform(link_url)
            if not platform:
                st.error(
                    "Não consegui identificar a plataforma. Cole um link da Shopee "
                    "(s.shopee.com.br / shopee.com.br) ou do Mercado Livre (meli.la / mercadolivre).",
                    icon=":material/error:",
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
            st.success(
                "Confira e ajuste o que precisar.",
                title="Dados encontrados no link",
                icon=":material/check_circle:",
            )
        elif platform == "shopee":
            st.info(
                "A Shopee não libera a leitura automática. Preencha o título e o preço abaixo — "
                "ou deixe em branco para uma mensagem genérica. Seu link de afiliado é mantido.",
                title="Preencha os detalhes do produto",
                icon=":material/edit_note:",
            )
        else:
            st.warning(
                "Preencha ou ajuste os campos abaixo.",
                title="Extração incompleta",
                icon=":material/warning:",
            )

        with st.container(border=True):
            header_left, header_right = st.columns([3, 1], vertical_alignment="center")
            with header_left:
                st.subheader("2. Detalhes do produto", icon=":material/shopping_bag:")
            with header_right:
                with st.container(horizontal_alignment="right"):
                    st.badge(
                        platform_name,
                        icon=":material/storefront:",
                        color="orange" if platform == "shopee" else "blue",
                    )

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

            disc = _discount_pct({"price": price, "original_price": original_price})
            if disc:
                st.caption(f"Desconto calculado: **{disc}%**")

            with st.expander("Mais detalhes (opcional)", icon=":material/tune:"):
                col3, col4 = st.columns(2)
                with col3:
                    coupon = st.text_input(
                        "Cupom",
                        key=f"coupon_{eid}",
                        placeholder="Ex: SHOPEE10",
                    )
                with col4:
                    installments = st.text_input(
                        "Parcelamento",
                        key=f"install_{eid}",
                        placeholder="Ex: em até 3x sem juros",
                    )

                col5, col6 = st.columns(2)
                with col5:
                    rating = st.text_input(
                        "Avaliação",
                        key=f"rating_{eid}",
                        placeholder="Ex: 4,9 (2.300 avaliações)",
                    )
                with col6:
                    shop = st.text_input(
                        "Loja / vendedor",
                        key=f"shop_{eid}",
                        placeholder="Ex: Loja Oficial",
                    )

                free_shipping = st.toggle("Frete grátis", key=f"free_{eid}")

        with st.container(border=True):
            st.subheader("3. Escolha o estilo", icon=":material/palette:")
            style = st.pills(
                "Estilo do anúncio",
                options=list(STYLE_LABELS.keys()),
                default="auto",
                format_func=lambda k: STYLE_LABELS[k],
                key=f"style_{eid}",
                required=True,
                wrap=True,
            )
            style = style or "auto"

            col_q, col_btn = st.columns([1, 1], vertical_alignment="bottom")
            with col_q:
                count = st.segmented_control(
                    "Quantidade de variações",
                    options=[1, 2, 3, 4, 5, 6],
                    default=3,
                    format_func=lambda n: str(n),
                    key=f"count_{eid}",
                    required=True,
                    width="stretch",
                    wrap=True,
                )
            with col_btn:
                if st.button(
                    "Gerar novas variações",
                    icon=":material/refresh:",
                    type="primary",
                    width="stretch",
                    key=f"regen_{eid}",
                ):
                    st.session_state["seed"] = random.randint(0, 10**9)
            count = count or 3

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

        msgs_left, msgs_right = st.columns([2, 1], vertical_alignment="center")
        with msgs_left:
            st.subheader("Mensagens prontas", icon=":material/chat:")
            st.caption("Seu link de afiliado original (com rastreamento) aparece em todas as variações.")
        with msgs_right:
            with st.container(horizontal_alignment="right"):
                st.html(
                    _copy_button_html(
                        "\n\n———\n\n".join(messages),
                        f"copyall-{eid}-{seed}",
                        "Copiar todas",
                        align="flex-end",
                    ),
                    unsafe_allow_javascript=True,
                )

        for i, msg in enumerate(messages, start=1):
            with st.container(border=True):
                st.markdown(f"**Variação {i}**")
                st.html(
                    _copy_button_html(msg, f"copy-{eid}-{seed}-{i}", f"Copiar variação {i}"),
                    unsafe_allow_javascript=True,
                )
                st.code(msg, language=None, wrap_lines=True)

        st.caption(f"Plataforma: {platform_name} • Link: {data.get('original_url', '')}")
        if data.get("final_url") and data.get("final_url") != data.get("original_url"):
            with st.expander("Ver link de destino", icon=":material/open_in_new:"):
                st.write(data["final_url"])

    else:
        st.info(
            "Links curtos da Shopee (s.shopee.com.br) normalmente pedem título e preço preenchidos "
            "à mão, porque a Shopee bloqueia a leitura automática. O restante é automático.",
            title="Dica rápida",
            icon=":material/lightbulb:",
        )
