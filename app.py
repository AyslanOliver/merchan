import streamlit as st
import requests
from bs4 import BeautifulSoup
import re
import json
import random
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

st.set_page_config(
    page_title="Gerador de anÃºncios para WhatsApp",
    page_icon=":material/campaign:",
    layout="wide",
)

PLATFORM_NAMES = {"mercado_livre": "Mercado Livre", "shopee": "Shopee"}
HISTORY_FILE = Path(__file__).with_name("historico_anuncios.json")
MAX_HISTORY = 50


def _load_history() -> list[dict]:
    if not HISTORY_FILE.exists():
        return []
    try:
        data = json.loads(HISTORY_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except Exception:
        return []


def _save_history(entries: list[dict]) -> None:
    try:
        HISTORY_FILE.write_text(
            json.dumps(entries[:MAX_HISTORY], ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    except Exception:
        # HistÃ³rico Ã© conveniÃªncia; nÃ£o deve quebrar a geraÃ§Ã£o do anÃºncio.
        pass


def _add_history_entry(entry: dict) -> list[dict]:
    entries = _load_history()
    entries.insert(0, entry)
    entries = entries[:MAX_HISTORY]
    _save_history(entries)
    return entries


def _wa_link(text: str) -> str:
    return "https://wa.me/?text=" + quote(text, safe="")

# ---------- DetecÃ§Ã£o / extraÃ§Ã£o ----------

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
        # A Shopee costuma bloquear a leitura; nÃ£o vale a pena esperar muito.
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


# ---------- GeraÃ§Ã£o das mensagens ----------

QUOTES = [
    "Vale cada centavo!",
    "Chegou rÃ¡pido e Ã© Ã³timo!",
    "Melhor compra do mÃªs!",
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
        return f"ðŸ·ï¸ De R$ {orig} por *R$ {price}*"
    if price:
        return f"ðŸ’° Por apenas *R$ {price}*"
    return "ðŸ’° Confira o preÃ§o especial no link!"


def _extras(p):
    out = []
    if p.get("free_shipping"):
        out.append("ðŸšš *Frete grÃ¡tis*")
    if p.get("coupon"):
        out.append(f"ðŸŽŸï¸ Cupom: *{p['coupon']}*")
    if p.get("installments"):
        out.append(f"ðŸ’³ {p['installments']}")
    if p.get("rating"):
        out.append(f"â­ {p['rating']}")
    if p.get("shop"):
        out.append(f"ðŸ¬ Loja: {p['shop']}")
    return "\n".join(out)


def _link(p):
    return f"ðŸ›’ *{p['platform_name']}*:\n{p['link']}"


# Cada template recebe (dados, random) e devolve uma mensagem completa.
# Estilos: urgencia, economia, beneficios, prova_social, elegante,
#          divertido, minimalista, story, presente, curiosidade
# Cada estilo tem 6 variaÃ§Ãµes para que o usuÃ¡rio nÃ£o receba mensagens repetidas.

def tpl_urgencia_1(p, r):
    return _join(
        "ðŸ”¥ *OFERTA IMPERDÃVEL!* ðŸ”¥",
        f"ðŸ“¦ {p['title']}",
        _price_line(p),
        _extras(p),
        _link(p),
        "â³ Corre, Ã© por tempo limitado!",
    )


def tpl_urgencia_2(p, r):
    return _join(
        "â° *Ã‰ AGORA OU NUNCA!*",
        f"ðŸ“¦ {p['title']}",
        _price_line(p),
        _extras(p),
        f"ðŸ‘‰ Garanta o seu: {p['link']}",
        "NÃ£o deixe para depois ðŸ˜‰",
    )


def tpl_urgencia_3(p, r):
    return _join(
        "ðŸš¨ *ACHADO DO DIA* ðŸš¨",
        f"ðŸ“¦ {p['title']}",
        _price_line(p),
        _extras(p),
        _link(p),
        "Quando acabar, acabou! ðŸƒðŸ’¨",
    )


def tpl_urgencia_4(p, r):
    return _join(
        "âš¡ *OFERTA RELÃ‚MPAGO!*",
        f"ðŸ“¦ {p['title']}",
        _price_line(p),
        _extras(p),
        _link(p),
        "â±ï¸ SÃ³ enquanto durar o estoque!",
    )


def tpl_urgencia_5(p, r):
    return _join(
        "ðŸ”´ *ÃšLTIMAS UNIDADES!*",
        f"ðŸ“¦ {p['title']}",
        _price_line(p),
        _extras(p),
        _link(p),
        "NÃ£o deixe para amanhÃ£: amanhÃ£ pode ser tarde! ðŸ˜¬",
    )


def tpl_urgencia_6(p, r):
    return _join(
        "ðŸš€ *CORRE QUE TÃ ACABANDO!*",
        f"ðŸ“¦ {p['title']}",
        _price_line(p),
        _extras(p),
        _link(p),
        "O preÃ§o pode voltar a qualquer momento. Garanta o seu! ðŸƒ",
    )


def tpl_economia_1(p, r):
    disc = _discount_pct(p)
    head = f"ðŸ’¸ *ECONOMIZE {disc}%*" if disc else "ðŸ’¸ *ECONOMIA DE VERDADE*"
    return _join(
        head,
        f"ðŸ“¦ {p['title']}",
        _price_line(p),
        _extras(p),
        _link(p),
        "Seu bolso agradece! ðŸ™Œ",
    )


def tpl_economia_2(p, r):
    return _join(
        "ðŸ¤‘ *DESCONTO BOM Ã‰ ASSIM*",
        f"ðŸ“¦ {p['title']}",
        _price_line(p),
        _extras(p),
        _link(p),
        "Aproveite antes que o preÃ§o volte! â¬†ï¸",
    )


def tpl_economia_3(p, r):
    return _join(
        "ðŸ’° *PREÃ‡O QUE CABE NO BOLSO*",
        f"ðŸ“¦ {p['title']}",
        _price_line(p),
        _extras(p),
        _link(p),
        "Economizar nunca foi tÃ£o fÃ¡cil ðŸ˜‰",
    )


def tpl_economia_4(p, r):
    disc = _discount_pct(p)
    head = f"ðŸ“‰ *BAIXOU {disc}%!*" if disc else "ðŸ“‰ *PREÃ‡O LÃ EM BAIXO!*"
    return _join(
        head,
        f"ðŸ“¦ {p['title']}",
        _price_line(p),
        _extras(p),
        _link(p),
        "Aproveite: desconto assim nÃ£o dura muito.",
    )


def tpl_economia_5(p, r):
    return _join(
        "ðŸ§¾ *CONTA QUE FECHA*",
        f"ðŸ“¦ {p['title']}",
        "Qualidade e economia no mesmo pedido.",
        _price_line(p),
        _extras(p),
        _link(p),
    )


def tpl_economia_6(p, r):
    return _join(
        "ðŸ’µ *MELHOR PREÃ‡O DO DIA*",
        f"ðŸ“¦ {p['title']}",
        _price_line(p),
        _extras(p),
        _link(p),
        "Compare e comprove: vale a pena! âœ…",
    )


def tpl_beneficios_1(p, r):
    return _join(
        "ðŸŽ¯ *POR QUE VALE A PENA?*",
        f"ðŸ“¦ {p['title']}",
        "âœ”ï¸ Praticidade no dia a dia\nâœ”ï¸ Qualidade que vocÃª sente\nâœ”ï¸ Custo-benefÃ­cio de verdade",
        _price_line(p),
        _extras(p),
        _link(p),
    )


def tpl_beneficios_2(p, r):
    return _join(
        "âœ… *ESCOLHA INTELIGENTE*",
        f"ðŸ“¦ {p['title']}",
        "Mais praticidade, menos preocupaÃ§Ã£o.",
        _price_line(p),
        _extras(p),
        _link(p),
        "Seu dia a dia agradece! ðŸ™Œ",
    )


def tpl_beneficios_3(p, r):
    return _join(
        "ðŸ’¡ *FEITO PARA FACILITAR*",
        f"ðŸ“¦ {p['title']}",
        "Uma soluÃ§Ã£o simples para uma rotina mais leve.",
        _price_line(p),
        _extras(p),
        _link(p),
    )


def tpl_beneficios_4(p, r):
    return _join(
        "ðŸ† *QUALIDADE QUE SE NOTA*",
        f"ðŸ“¦ {p['title']}",
        "Material, acabamento e desempenho pensados para durar.",
        _price_line(p),
        _extras(p),
        _link(p),
    )


def tpl_beneficios_5(p, r):
    return _join(
        "âš™ï¸ *CUSTO-BENEFÃCIO EXCELENTE*",
        f"ðŸ“¦ {p['title']}",
        "Entrega o que promete â€” e o preÃ§o ajuda.",
        _price_line(p),
        _extras(p),
        _link(p),
    )


def tpl_beneficios_6(p, r):
    return _join(
        "ðŸŒŸ *VALE CADA CENTAVO*",
        f"ðŸ“¦ {p['title']}",
        "Um investimento pequeno para um resultado grande.",
        _price_line(p),
        _extras(p),
        _link(p),
    )


def tpl_prova_social_1(p, r):
    return _join(
        "â­ *MUITO BEM AVALIADO!* â­",
        f"ðŸ“¦ {p['title']}",
        f'"{r.choice(QUOTES)}" â€” quem jÃ¡ comprou',
        _price_line(p),
        _extras(p),
        _link(p),
    )


def tpl_prova_social_2(p, r):
    return _join(
        "ðŸ† *UM DOS MAIS VENDIDOS*",
        f"ðŸ“¦ {p['title']}",
        "Quem compra, recomenda e volta pra comprar mais â¤ï¸",
        _price_line(p),
        _extras(p),
        _link(p),
    )


def tpl_prova_social_3(p, r):
    return _join(
        "ðŸ‘ *APROVADO POR QUEM JÃ COMPROU*",
        f"ðŸ“¦ {p['title']}",
        f'"{r.choice(QUOTES)}" â€” cliente verificado',
        _price_line(p),
        _extras(p),
        _link(p),
    )


def tpl_prova_social_4(p, r):
    return _join(
        "ðŸŒŸ *NOTA ALTA E RECOMENDAÃ‡ÃƒO*",
        f"ðŸ“¦ {p['title']}",
        "Quem usa, indica. Quem indica, volta.",
        _price_line(p),
        _extras(p),
        _link(p),
    )


def tpl_prova_social_5(p, r):
    return _join(
        "â¤ï¸ *FAVORITO DA GALERA*",
        f"ðŸ“¦ {p['title']}",
        "Um dos produtos mais elogiados da loja.",
        _price_line(p),
        _extras(p),
        _link(p),
        "Vem fazer parte do time de quem aprovou! ðŸ˜Š",
    )


def tpl_prova_social_6(p, r):
    return _join(
        "ðŸ—£ï¸ *TODO MUNDO FALA BEM*",
        f"ðŸ“¦ {p['title']}",
        f'"{r.choice(QUOTES)}"',
        _price_line(p),
        _extras(p),
        _link(p),
        "Depoimento de quem comprou e voltou para recomendar.",
    )


def tpl_elegante_1(p, r):
    return _join(
        "âœ¨ *SELEÃ‡ÃƒO ESPECIAL* âœ¨",
        f"ðŸ“¦ {p['title']}",
        "Uma escolha certeira para o seu dia a dia.",
        _price_line(p),
        _extras(p),
        _link(p),
        "Qualidade que vocÃª merece. ðŸ¤",
    )


def tpl_elegante_2(p, r):
    return _join(
        "ðŸ–¤ *PARA QUEM VALORIZA O MELHOR*",
        f"ðŸ“¦ {p['title']}",
        "Design, qualidade e um preÃ§o que surpreende.",
        _price_line(p),
        _extras(p),
        _link(p),
    )


def tpl_elegante_3(p, r):
    return _join(
        "ðŸ¤ *SIMPLESMENTE IRRESISTÃVEL*",
        f"ðŸ“¦ {p['title']}",
        "Um detalhe que faz diferenÃ§a na rotina.",
        _price_line(p),
        _extras(p),
        _link(p),
    )


def tpl_elegante_4(p, r):
    return _join(
        "ðŸ–¤ *ESCOLHA SOFISTICADA*",
        f"ðŸ“¦ {p['title']}",
        "Acabamento impecÃ¡vel e preÃ§o especial.",
        _price_line(p),
        _extras(p),
        _link(p),
        "Para quem nÃ£o abre mÃ£o de qualidade. ðŸ–¤",
    )


def tpl_elegante_5(p, r):
    return _join(
        "ðŸ’Ž *DETALHE QUE ENCANTA*",
        f"ðŸ“¦ {p['title']}",
        "ElegÃ¢ncia que cabe no orÃ§amento.",
        _price_line(p),
        _extras(p),
        _link(p),
    )


def tpl_elegante_6(p, r):
    return _join(
        "ðŸ•Šï¸ *LEVEZA E REFINAMENTO*",
        f"ðŸ“¦ {p['title']}",
        "Uma escolha pensada para o seu bem-estar.",
        _price_line(p),
        _extras(p),
        _link(p),
        "Curadoria especial para vocÃª. âœ¨",
    )


def tpl_divertido_1(p, r):
    return _join(
        "ðŸ¤© *ACHADINHO DO DIA!*",
        f"ðŸ“¦ {p['title']}",
        "Eu nÃ£o podia guardar esse preÃ§o sÃ³ pra mim ðŸ˜…",
        _price_line(p),
        _extras(p),
        _link(p),
        "Depois nÃ£o diz que nÃ£o avisei! ðŸ˜œ",
    )


def tpl_divertido_2(p, r):
    return _join(
        "ðŸ›’ *JÃ PRO CARRINHO!*",
        f"ðŸ“¦ {p['title']}",
        _price_line(p),
        _extras(p),
        _link(p),
        "Bora garantir antes que alguÃ©m leve o Ãºltimo! ðŸ˜„",
    )


def tpl_divertido_3(p, r):
    return _join(
        "ðŸ˜‚ *ACHADO MILAGROSO!*",
        f"ðŸ“¦ {p['title']}",
        "Meu cartÃ£o atÃ© pediu calma ðŸ˜…",
        _price_line(p),
        _extras(p),
        _link(p),
    )


def tpl_divertido_4(p, r):
    return _join(
        "ðŸ™ˆ *NÃƒO CONTA PRA NINGUÃ‰M*",
        f"ðŸ“¦ {p['title']}",
        "Esse preÃ§o Ã© quase um segredo ðŸ¤«",
        _price_line(p),
        _extras(p),
        _link(p),
        "Shhh... aproveita rapidinho!",
    )


def tpl_divertido_5(p, r):
    return _join(
        "ðŸ¤¯ *PREÃ‡O SURREAL!*",
        f"ðŸ“¦ {p['title']}",
        "Parece erro, mas Ã© oferta de verdade ðŸ˜„",
        _price_line(p),
        _extras(p),
        _link(p),
    )


def tpl_divertido_6(p, r):
    return _join(
        "ðŸ›ï¸ *CLIQUE ANTES QUE EU COMPRE TUDO*",
        f"ðŸ“¦ {p['title']}",
        _price_line(p),
        _extras(p),
        _link(p),
        "Depois nÃ£o diga que eu nÃ£o avisei! ðŸ˜œ",
    )


def tpl_minimalista_1(p, r):
    return _join(
        f"ðŸ“¦ *{p['title']}*",
        _price_line(p),
        _extras(p),
        f"ðŸ”— {p['link']}",
    )


def tpl_minimalista_2(p, r):
    price_txt = f"ðŸ’° R$ {p['price']}" if p.get("price") else "ðŸ’° PreÃ§o no link"
    return _join(
        f"ðŸ“¦ {p['title']}",
        price_txt,
        _extras(p),
        f"ðŸ‘‰ {p['link']}",
    )


def tpl_minimalista_3(p, r):
    return _join(
        f"ðŸ“¦ *{p['title']}*",
        _price_line(p),
        _extras(p),
        f"ðŸ”— {p['link']}",
        "Sem enrolaÃ§Ã£o.",
    )


def tpl_minimalista_4(p, r):
    price = (p.get("price") or "").strip()
    orig = (p.get("original_price") or "").strip()
    if price and orig and orig != price:
        destaque = f"ðŸ·ï¸ De R$ {orig} por *R$ {price}*"
    elif price:
        destaque = f"ðŸ’° *R$ {price}*"
    else:
        destaque = "ðŸ’° Confira o preÃ§o no link"
    return _join(
        f"ðŸ“¦ *{p['title']}*",
        destaque,
        _extras(p),
        f"ðŸ”— {p['link']}",
    )


def tpl_minimalista_5(p, r):
    return _join(
        f"ðŸ“¦ {p['title']}",
        _price_line(p),
        _extras(p),
        f"ðŸ‘‰ {p['link']}",
        "Direto ao ponto.",
    )


def tpl_minimalista_6(p, r):
    return _join(
        "âœ… *Oferta verificada*",
        f"ðŸ“¦ {p['title']}",
        _price_line(p),
        f"ðŸ”— {p['link']}",
    )


def tpl_story_1(p, r):
    return _join(
        "ðŸ“± *STORY DE OFERTA*",
        "Olha o que eu encontrei ðŸ‘‡",
        f"ðŸ“¦ {p['title']}",
        _price_line(p),
        _extras(p),
        f"ðŸ›’ TÃ¡ aqui: {p['link']}",
        "Salva pra nÃ£o perder! ðŸ“Œ",
    )


def tpl_story_2(p, r):
    return _join(
        "ðŸ“² *VIU NO STORY, VEIO PRO LINK!*",
        f"ðŸ“¦ {p['title']}",
        _price_line(p),
        _extras(p),
        f"ðŸ”— {p['link']}",
        "Corre que essa Ã© rapidinha! âš¡",
    )


def tpl_story_3(p, r):
    return _join(
        "ðŸ“² *TÃ NO STORY, TÃ NO LINK*",
        "Olha o achado que separamos pra vocÃª ðŸ‘‡",
        f"ðŸ“¦ {p['title']}",
        _price_line(p),
        _extras(p),
        f"ðŸ›’ TÃ¡ aqui: {p['link']}",
    )


def tpl_story_4(p, r):
    return _join(
        "ðŸ‘€ *VIU AQUI PRIMEIRO*",
        "Essa ofertinha passou no story e veio parar aqui:",
        f"ðŸ“¦ {p['title']}",
        _price_line(p),
        _extras(p),
        f"ðŸ”— {p['link']}",
        "Salva pra nÃ£o perder! ðŸ“Œ",
    )


def tpl_story_5(p, r):
    return _join(
        "ðŸ“± *DIRETO DO STORY*",
        f"ðŸ“¦ {p['title']}",
        _price_line(p),
        _extras(p),
        f"ðŸ‘‰ {p['link']}",
        "Toque no link e garanta o seu!",
    )


def tpl_story_6(p, r):
    return _join(
        "ðŸ”” *PASSOU NO STORY...*",
        "Se interessou? EntÃ£o corre:",
        f"ðŸ“¦ {p['title']}",
        _price_line(p),
        _extras(p),
        f"ðŸ›’ {p['link']}",
    )


def tpl_presente_1(p, r):
    return _join(
        "ðŸŽ *PARA PRESENTEAR (OU SE PRESENTEAR)*",
        f"ðŸ“¦ {p['title']}",
        "Presente bom Ã© presente que cabe no bolso ðŸ˜‰",
        _price_line(p),
        _extras(p),
        _link(p),
    )


def tpl_presente_2(p, r):
    return _join(
        "ðŸ’ *PRESENTE CERTO, PREÃ‡O MELHOR AINDA*",
        f"ðŸ“¦ {p['title']}",
        _price_line(p),
        _extras(p),
        _link(p),
        "Quem recebe, ama. Quem paga, economiza! â¤ï¸",
    )


def tpl_presente_3(p, r):
    return _join(
        "ðŸŽ *PRESENTE QUE VAI FAZER SUCESSO*",
        f"ðŸ“¦ {p['title']}",
        "Surpreenda quem vocÃª gosta com algo especial.",
        _price_line(p),
        _extras(p),
        _link(p),
    )


def tpl_presente_4(p, r):
    return _join(
        "ðŸ’ *LEMBRANÃ‡A CERTA*",
        f"ðŸ“¦ {p['title']}",
        "Carinho que cabe no bolso e encanta.",
        _price_line(p),
        _extras(p),
        _link(p),
    )


def tpl_presente_5(p, r):
    return _join(
        "ðŸŽ‰ *PARA SURPREENDER*",
        f"ðŸ“¦ {p['title']}",
        _price_line(p),
        _extras(p),
        _link(p),
        "Presente com carinho e preÃ§o especial. ðŸŽ€",
    )


def tpl_presente_6(p, r):
    return _join(
        "ðŸ§¡ *QUEM AMA, PRESENTEIA*",
        f"ðŸ“¦ {p['title']}",
        "Escolha certeira para qualquer ocasiÃ£o.",
        _price_line(p),
        _extras(p),
        _link(p),
    )


def tpl_curiosidade_1(p, r):
    return _join(
        "ðŸ‘€ *VOCÃŠ JÃ VIU ISSO?*",
        f"ðŸ“¦ {p['title']}",
        "Esse Ã© o tipo de achado que a gente nÃ£o espera encontrar.",
        _price_line(p),
        _extras(p),
        _link(p),
    )


def tpl_curiosidade_2(p, r):
    return _join(
        "ðŸ¤” *SABIA QUE EXISTIA?*",
        f"ðŸ“¦ {p['title']}",
        "Descobri e vim compartilhar com vocÃª.",
        _price_line(p),
        _extras(p),
        _link(p),
    )


def tpl_curiosidade_3(p, r):
    return _join(
        "ðŸ˜® *ACHEI SEM QUERER...*",
        "E o preÃ§o me surpreendeu de um jeito!",
        f"ðŸ“¦ {p['title']}",
        _price_line(p),
        _extras(p),
        _link(p),
    )


def tpl_curiosidade_4(p, r):
    return _join(
        "ðŸ”Ž *ACHADO DA SEMANA*",
        f"ðŸ“¦ {p['title']}",
        "Fui procurar uma coisa e encontrei essa oferta.",
        _price_line(p),
        _extras(p),
        _link(p),
    )


def tpl_curiosidade_5(p, r):
    return _join(
        "ðŸ‘€ *OLHA O QUE EU ENCONTREI*",
        f"ðŸ“¦ {p['title']}",
        "Se eu nÃ£o mostrasse, ia ser egoÃ­smo ðŸ˜…",
        _price_line(p),
        _extras(p),
        _link(p),
    )


def tpl_curiosidade_6(p, r):
    return _join(
        "ðŸ’¡ *DICA DE ACHADO*",
        f"ðŸ“¦ {p['title']}",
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
    "auto": "ðŸŽ² AleatÃ³rio",
    "urgencia": "ðŸ”¥ UrgÃªncia",
    "economia": "ðŸ’¸ Economia",
    "beneficios": "ðŸŽ¯ BenefÃ­cios",
    "prova_social": "â­ Prova social",
    "elegante": "âœ¨ Elegante",
    "divertido": "ðŸ˜„ Divertido",
    "minimalista": "âœ… Minimalista",
    "story": "ðŸ“± Story",
    "presente": "ðŸŽ Presente",
    "curiosidade": "ðŸ‘€ Curiosidade",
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
          status.textContent = 'Use o Ã­cone de copiar no bloco abaixo.';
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

st.session_state.setdefault("data", None)
st.session_state.setdefault("eid", 0)
st.session_state.setdefault("seed", random.randint(0, 10**9))
st.session_state.setdefault("history", _load_history())
st.session_state.setdefault("signature", "")

with st.container(key="app-shell"):
    st.title("Gerador de anÃºncios para WhatsApp", icon=":material/campaign:")
    st.markdown(
        "Cole seu link de afiliado, ajuste os detalhes e receba **vÃ¡rias mensagens prontas** "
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
                    "NÃ£o consegui identificar a plataforma. Cole um link da Shopee "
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
                "A Shopee nÃ£o libera a leitura automÃ¡tica. Preencha o tÃ­tulo e o preÃ§o abaixo â€” "
                "ou deixe em branco para uma mensagem genÃ©rica. Seu link de afiliado Ã© mantido.",
                title="Preencha os detalhes do produto",
                icon=":material/edit_note:",
            )
        else:
            st.warning(
                "Preencha ou ajuste os campos abaixo.",
                title="ExtraÃ§Ã£o incompleta",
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
                "TÃ­tulo do produto",
                value=data.get("title", ""),
                key=f"title_{eid}",
                placeholder="Ex: Fone de Ouvido Bluetooth Sem Fio",
            )

            col1, col2 = st.columns(2)
            with col1:
                original_price = st.text_input(
                    "PreÃ§o original (de) â€” opcional",
                    value=data.get("original_price", ""),
                    key=f"orig_{eid}",
                    placeholder="Ex: 129,90",
                )
            with col2:
                price = st.text_input(
                    "PreÃ§o atual (por)",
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
                        placeholder="Ex: em atÃ© 3x sem juros",
                    )

                col5, col6 = st.columns(2)
                with col5:
                    rating = st.text_input(
                        "AvaliaÃ§Ã£o",
                        key=f"rating_{eid}",
                        placeholder="Ex: 4,9 (2.300 avaliaÃ§Ãµes)",
                    )
                with col6:
                    shop = st.text_input(
                        "Loja / vendedor",
                        key=f"shop_{eid}",
                        placeholder="Ex: Loja Oficial",
                    )

                free_shipping = st.toggle("Frete grÃ¡tis", key=f"free_{eid}")


                signature = st.text_input(
                    "Assinatura / rodapé (opcional)",
                    key=f"sig_{eid}",
                    placeholder="Ex: Siga @minhaloja para mais achadinhos",
                    help="Texto acrescentado ao final de cada mensagem.",
                )
        with st.container(border=True):
            st.subheader("3. Escolha o estilo", icon=":material/palette:")
            style = st.pills(
                "Estilo do anÃºncio",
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
                    "Quantidade de variaÃ§Ãµes",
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
                    "Gerar novas variaÃ§Ãµes",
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
            "signature": (locals().get("signature", "") or "").strip(),
        }

        seed = st.session_state.get("seed", 0)
        messages = build_variations(fields, style, int(count), seed)
        sig = (fields.get("signature") or "").strip()
        if sig:
            messages = [m.rstrip() + "\n\n" + sig for m in messages]

        msgs_left, msgs_right = st.columns([2, 1], vertical_alignment="center")
        with msgs_left:
            st.subheader("Mensagens prontas", icon=":material/chat:")
            st.caption("Seu link de afiliado original (com rastreamento) aparece em todas as varia??es.")
        with msgs_right:
            all_text = "\n\n---\n\n".join(messages)
            with st.container(horizontal_alignment="right"):
                st.html(
                    _copy_button_html(
                        all_text,
                        f"copyall-{eid}-{seed}",
                        "Copiar todas",
                        align="flex-end",
                    ),
                    unsafe_allow_javascript=True,
                )
                st.link_button(
                    "Abrir no WhatsApp (1? msg)",
                    _wa_link(messages[0]),
                    icon=":material/send:",
                    width="stretch",
                )

        save_col, hist_col = st.columns([1, 1])
        with save_col:
            if st.button("Salvar no hist?rico", icon=":material/save:", key=f"save_{eid}_{seed}", width="stretch"):
                entry = {
                    "ts": datetime.now().strftime("%Y-%m-%d %H:%M"),
                    "platform": platform_name,
                    "title": fields["title"],
                    "price": fields.get("price", ""),
                    "original_price": fields.get("original_price", ""),
                    "link": fields.get("link", ""),
                    "style": style,
                    "messages": messages,
                }
                st.session_state["history"] = _add_history_entry(entry)
                st.success("Salvo no hist?rico.", icon=":material/check_circle:")
        with hist_col:
            st.caption("O hist?rico fica salvo localmente neste computador (arquivo historico_anuncios.json).")

        for i, msg in enumerate(messages, start=1):
            with st.container(border=True):
                st.markdown(f"**Variação {i}**")
                action_left, action_right = st.columns([2, 1], vertical_alignment="center")
                with action_left:
                    st.html(
                        _copy_button_html(msg, f"copy-{eid}-{seed}-{i}", f"Copiar variação {i}"),
                        unsafe_allow_javascript=True,
                    )
                with action_right:
                    st.link_button(
                        "Abrir no WhatsApp",
                        _wa_link(msg),
                        icon=":material/send:",
                        width="stretch",
                    )
                st.code(msg, language=None, wrap_lines=True)
        st.caption(f"Plataforma: {platform_name} â€¢ Link: {data.get('original_url', '')}")
        if data.get("final_url") and data.get("final_url") != data.get("original_url"):
            with st.expander("Ver link de destino", icon=":material/open_in_new:"):
                st.write(data["final_url"])

    else:
        st.info(
            "Links curtos da Shopee (s.shopee.com.br) normalmente pedem t?tulo e pre?o preenchidos "
            "? m?o, porque a Shopee bloqueia a leitura autom?tica. O restante ? autom?tico.",
            title="Dica r?pida",
            icon=":material/lightbulb:",
        )

    history = st.session_state.get("history", [])
    with st.expander("Hist?rico local", icon=":material/history:"):
        if not history:
            st.caption("Nenhum an?ncio salvo ainda. Gere mensagens e clique em \"Salvar no hist?rico\".")
        else:
            st.caption(f"{len(history)} item(ns) salvo(s) localmente.")
            for idx, item in enumerate(history[:15]):
                label = f"{item.get('ts', '')} ? {item.get('platform', '')} ? {item.get('title', '(sem t?tulo)')}"
                with st.container(border=True):
                    st.markdown(f"**{label}**")
                    meta = []
                    if item.get("price"):
                        meta.append(f"Pre?o: R$ {item['price']}")
                    if item.get("style"):
                        meta.append(f"Estilo: {STYLE_LABELS.get(item.get('style', ''), item.get('style'))}")
                    if meta:
                        st.caption(" ? ".join(meta))
                    cols = st.columns([1, 1, 2])
                    with cols[0]:
                        if st.button("Carregar", key=f"hist_load_{idx}", icon=":material/upload:", width="stretch"):
                            platform_guess = "shopee" if item.get("platform") == "Shopee" else "mercado_livre"
                            st.session_state["data"] = {
                                "title": item.get("title", ""),
                                "price": item.get("price", ""),
                                "original_price": item.get("original_price", ""),
                                "final_url": item.get("link", ""),
                                "original_url": item.get("link", ""),
                                "platform": platform_guess,
                                "success": bool(item.get("title")),
                            }
                            st.session_state["eid"] = st.session_state.get("eid", 0) + 1
                            st.session_state["seed"] = random.randint(0, 10**9)
                            st.rerun()
                    with cols[1]:
                        if st.button("Excluir", key=f"hist_del_{idx}", icon=":material/delete:", width="stretch"):
                            st.session_state["history"] = [h for j, h in enumerate(history) if j != idx]
                            _save_history(st.session_state["history"])
                            st.rerun()
                    with cols[2]:
                        if item.get("link"):
                            st.caption(item.get("link"))
            if st.button("Limpar hist?rico", icon=":material/delete_sweep:"):
                st.session_state["history"] = []
                _save_history([])
                st.rerun()
