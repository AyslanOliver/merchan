import streamlit as st
import requests
from bs4 import BeautifulSoup
import re
import json
import html
import random
from datetime import datetime
from pathlib import Path
from urllib.parse import quote, urlparse, parse_qsl, urlencode, urlunparse

st.set_page_config(
    page_title="Gerador de anÃƒÂºncios para WhatsApp",
    page_icon=":material/campaign:",
    layout="wide",
)

PLATFORM_NAMES = {"mercado_livre": "Mercado Livre", "shopee": "Shopee"}
HISTORY_FILE = Path(__file__).with_name("historico_anuncios.json")
CONFIG_FILE = Path(__file__).with_name("config_app.json")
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
        # HistÃƒÂ³rico ÃƒÂ© conveniÃƒÂªncia; nÃƒÂ£o deve quebrar a geraÃƒÂ§ÃƒÂ£o do anÃƒÂºncio.
        pass


def _add_history_entry(entry: dict) -> list[dict]:
    entries = _load_history()
    entries.insert(0, entry)
    entries = entries[:MAX_HISTORY]
    _save_history(entries)
    return entries


def _load_config() -> dict:
    if not CONFIG_FILE.exists():
        return {}
    try:
        data = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save_config(cfg: dict) -> None:
    try:
        CONFIG_FILE.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass


def _wa_link(text: str) -> str:
    return "https://wa.me/?text=" + quote(text, safe="")


def _apply_utm(url: str, source: str = "", medium: str = "", campaign: str = "") -> str:
    if not url:
        return url
    params = {}
    if (source or "").strip():
        params["utm_source"] = source.strip()
    if (medium or "").strip():
        params["utm_medium"] = medium.strip()
    if (campaign or "").strip():
        params["utm_campaign"] = campaign.strip()
    if not params:
        return url
    try:
        parts = urlparse(url)
        q = dict(parse_qsl(parts.query, keep_blank_values=True))
        for k, v in params.items():
            q.setdefault(k, v)  # preserva parâmetros existentes (inclui afiliado)
        return urlunparse(parts._replace(query=urlencode(q, doseq=True)))
    except Exception:
        sep = "&" if "?" in url else "?"
        return url + sep + urlencode(params)

# ---------- DetecÃƒÂ§ÃƒÂ£o / extraÃƒÂ§ÃƒÂ£o ----------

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


def _extract_jsonld_product(soup: BeautifulSoup) -> dict:
    """Try to extract product data from JSON-LD blocks."""
    out = {"title": "", "price": "", "original_price": "", "image": ""}
    for script in soup.find_all("script", attrs={"type": "application/ld+json"}):
        raw = (script.string or script.get_text() or "").strip()
        if not raw:
            continue
        try:
            data = json.loads(raw)
        except Exception:
            continue
        candidates = data if isinstance(data, list) else [data]
        if isinstance(data, dict) and isinstance(data.get("@graph"), list):
            candidates = data["@graph"] + candidates
        for item in candidates:
            if not isinstance(item, dict):
                continue
            typ = item.get("@type")
            types = typ if isinstance(typ, list) else [typ]
            types = [str(t).lower() for t in types if t]
            if not any(t in {"product", "individualproduct", "productmodel"} for t in types):
                if "name" not in item or "offers" not in item:
                    continue
            if not out["title"]:
                name = _clean_text(str(item.get("name") or ""))
                if name:
                    out["title"] = name
            if not out["image"]:
                img = item.get("image")
                if isinstance(img, list) and img:
                    img = img[0]
                if isinstance(img, dict):
                    img = img.get("url") or img.get("contentUrl")
                if isinstance(img, str) and img.startswith("http"):
                    out["image"] = img.strip()
            offers = item.get("offers")
            offer_items = []
            if isinstance(offers, list):
                offer_items = [o for o in offers if isinstance(o, dict)]
            elif isinstance(offers, dict):
                if isinstance(offers.get("offers"), list):
                    offer_items = [o for o in offers["offers"] if isinstance(o, dict)]
                offer_items.append(offers)
            for offer in offer_items:
                if not out["price"]:
                    p = offer.get("price") or offer.get("lowPrice")
                    if isinstance(p, (int, float)):
                        out["price"] = str(p).replace(".", ",")
                    elif isinstance(p, str):
                        out["price"] = _parse_price(p)
                if not out["original_price"]:
                    hp = offer.get("highPrice")
                    if isinstance(hp, (int, float)):
                        cand = str(hp).replace(".", ",")
                        if cand != out["price"]:
                            out["original_price"] = cand
                    elif isinstance(hp, str):
                        cand = _parse_price(hp)
                        if cand and cand != out["price"]:
                            out["original_price"] = cand
            if out["title"] and out["price"]:
                return out
    return out


def _extract_og_meta(soup: BeautifulSoup) -> dict:
    out = {"title": "", "price": "", "original_price": "", "image": ""}
    og_title = soup.find("meta", property="og:title") or soup.find("meta", attrs={"name": "og:title"})
    if og_title and og_title.get("content"):
        out["title"] = _clean_text(og_title["content"])
    og_image = soup.find("meta", property="og:image") or soup.find("meta", attrs={"name": "og:image"})
    if og_image and og_image.get("content"):
        out["image"] = (og_image.get("content") or "").strip()
    for prop in ["product:price:amount", "og:price:amount"]:
        meta = soup.find("meta", property=prop) or soup.find("meta", attrs={"itemprop": "price"})
        if meta and meta.get("content"):
            out["price"] = _parse_price(meta.get("content", ""))
            if out["price"]:
                break
    return out


def _extract_ml_from_soup(soup: BeautifulSoup, final_url: str):
    """Extract title/price/original_price/image from a Mercado Livre page."""
    title = ""
    price = ""
    original_price = ""
    image = ""

    ld = _extract_jsonld_product(soup)
    title = title or ld.get("title", "")
    price = price or ld.get("price", "")
    original_price = original_price or ld.get("original_price", "")
    image = image or ld.get("image", "")

    og = _extract_og_meta(soup)
    title = title or og.get("title", "")
    price = price or og.get("price", "")
    image = image or og.get("image", "")

    title_candidates = [
        soup.select_one("h1.ui-pdp-title"),
        soup.select_one(".ui-pdp-title"),
        soup.select_one("h1.ui-hero__title"),
        soup.select_one(".ui-hero__title-text"),
        soup.select_one("h1"),
    ]
    for cand in title_candidates:
        if title:
            break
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
        if product_links and not title:
            for txt, href in product_links:
                if len(txt) >= 10 and "ir para produto" not in txt.lower():
                    title = txt
                    break
            if not title:
                title = product_links[0][0]

    if not price:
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

    if not original_price:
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

    if not image:
        for sel in [
            "img.ui-pdp-image",
            "figure.ui-pdp-gallery__figure img",
            "img[src*='http2.mlstatic.com']",
        ]:
            el = soup.select_one(sel)
            if not el:
                continue
            src = (el.get("src") or el.get("data-src") or "").strip()
            if src.startswith("http"):
                image = src
                break

    return title, price, original_price, image


def _extract_shopee_from_soup(soup: BeautifulSoup, final_url: str):
    title = ""
    price = ""
    original_price = ""
    image = ""

    ld = _extract_jsonld_product(soup)
    title = title or ld.get("title", "")
    price = price or ld.get("price", "")
    original_price = original_price or ld.get("original_price", "")
    image = image or ld.get("image", "")

    og = _extract_og_meta(soup)
    title = title or og.get("title", "")
    price = price or og.get("price", "")
    image = image or og.get("image", "")

    title_candidates = [
        soup.select_one("div.attM6y span"),
        soup.select_one("h1"),
        soup.find("meta", property="og:title"),
        soup.find("title"),
    ]
    for cand in title_candidates:
        if title:
            break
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
        if price:
            break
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
        if original_price:
            break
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

    return title, price, original_price, image


def extract_product_info(url: str, platform: str):
    """Fetch URL and extract (title, price, original_price, image_url, final_url, success)."""
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36",
        "Accept-Language": "pt-BR,pt;q=0.9,en-US;q=0.8,en;q=0.7",
    }
    try:
        timeout = 6 if platform == "shopee" else 12
        resp = requests.get(url, headers=headers, timeout=timeout, allow_redirects=True)
        resp.raise_for_status()
        final_url = resp.url
        soup = BeautifulSoup(resp.text, "html.parser")

        if platform == "mercado_livre":
            title, price, original_price, image_url = _extract_ml_from_soup(soup, final_url)
        else:
            title, price, original_price, image_url = _extract_shopee_from_soup(soup, final_url)

        title = re.sub(r"\s*\|\s*Mercado Livre.*$", "", title, flags=re.I).strip()
        title = re.sub(r"\s*-\s*Shopee.*$", "", title, flags=re.I).strip()

        success = bool(title) and len(title) > 5
        return title, price, original_price, image_url, final_url, success
    except Exception:
        return "", "", "", "", url, False


# ---------- GeraÃƒÂ§ÃƒÂ£o das mensagens ----------

QUOTES = [
    "Vale cada centavo!",
    "Chegou rÃƒÂ¡pido e ÃƒÂ© ÃƒÂ³timo!",
    "Melhor compra do mÃƒÂªs!",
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
        return f"Ã°Å¸ÂÂ·Ã¯Â¸Â De R$ {orig} por *R$ {price}*"
    if price:
        return f"Ã°Å¸â€™Â° Por apenas *R$ {price}*"
    return "Ã°Å¸â€™Â° Confira o preÃƒÂ§o especial no link!"


def _extras(p):
    out = []
    if p.get("free_shipping"):
        out.append("Ã°Å¸Å¡Å¡ *Frete grÃƒÂ¡tis*")
    if p.get("coupon"):
        out.append(f"Ã°Å¸Å½Å¸Ã¯Â¸Â Cupom: *{p['coupon']}*")
    if p.get("installments"):
        out.append(f"Ã°Å¸â€™Â³ {p['installments']}")
    if p.get("rating"):
        out.append(f"Ã¢Â­Â {p['rating']}")
    if p.get("shop"):
        out.append(f"Ã°Å¸ÂÂ¬ Loja: {p['shop']}")
    return "\n".join(out)


def _link(p):
    return f"Ã°Å¸â€ºâ€™ *{p['platform_name']}*:\n{p['link']}"


# Cada template recebe (dados, random) e devolve uma mensagem completa.
# Estilos: urgencia, economia, beneficios, prova_social, elegante,
#          divertido, minimalista, story, presente, curiosidade
# Cada estilo tem 6 variaÃƒÂ§ÃƒÂµes para que o usuÃƒÂ¡rio nÃƒÂ£o receba mensagens repetidas.

def tpl_urgencia_1(p, r):
    return _join(
        "Ã°Å¸â€Â¥ *OFERTA IMPERDÃƒÂVEL!* Ã°Å¸â€Â¥",
        f"Ã°Å¸â€œÂ¦ {p['title']}",
        _price_line(p),
        _extras(p),
        _link(p),
        "Ã¢ÂÂ³ Corre, ÃƒÂ© por tempo limitado!",
    )


def tpl_urgencia_2(p, r):
    return _join(
        "Ã¢ÂÂ° *Ãƒâ€° AGORA OU NUNCA!*",
        f"Ã°Å¸â€œÂ¦ {p['title']}",
        _price_line(p),
        _extras(p),
        f"Ã°Å¸â€˜â€° Garanta o seu: {p['link']}",
        "NÃƒÂ£o deixe para depois Ã°Å¸Ëœâ€°",
    )


def tpl_urgencia_3(p, r):
    return _join(
        "Ã°Å¸Å¡Â¨ *ACHADO DO DIA* Ã°Å¸Å¡Â¨",
        f"Ã°Å¸â€œÂ¦ {p['title']}",
        _price_line(p),
        _extras(p),
        _link(p),
        "Quando acabar, acabou! Ã°Å¸ÂÆ’Ã°Å¸â€™Â¨",
    )


def tpl_urgencia_4(p, r):
    return _join(
        "Ã¢Å¡Â¡ *OFERTA RELÃƒâ€šMPAGO!*",
        f"Ã°Å¸â€œÂ¦ {p['title']}",
        _price_line(p),
        _extras(p),
        _link(p),
        "Ã¢ÂÂ±Ã¯Â¸Â SÃƒÂ³ enquanto durar o estoque!",
    )


def tpl_urgencia_5(p, r):
    return _join(
        "Ã°Å¸â€Â´ *ÃƒÅ¡LTIMAS UNIDADES!*",
        f"Ã°Å¸â€œÂ¦ {p['title']}",
        _price_line(p),
        _extras(p),
        _link(p),
        "NÃƒÂ£o deixe para amanhÃƒÂ£: amanhÃƒÂ£ pode ser tarde! Ã°Å¸ËœÂ¬",
    )


def tpl_urgencia_6(p, r):
    return _join(
        "Ã°Å¸Å¡â‚¬ *CORRE QUE TÃƒÂ ACABANDO!*",
        f"Ã°Å¸â€œÂ¦ {p['title']}",
        _price_line(p),
        _extras(p),
        _link(p),
        "O preÃƒÂ§o pode voltar a qualquer momento. Garanta o seu! Ã°Å¸ÂÆ’",
    )


def tpl_economia_1(p, r):
    disc = _discount_pct(p)
    head = f"Ã°Å¸â€™Â¸ *ECONOMIZE {disc}%*" if disc else "Ã°Å¸â€™Â¸ *ECONOMIA DE VERDADE*"
    return _join(
        head,
        f"Ã°Å¸â€œÂ¦ {p['title']}",
        _price_line(p),
        _extras(p),
        _link(p),
        "Seu bolso agradece! Ã°Å¸â„¢Å’",
    )


def tpl_economia_2(p, r):
    return _join(
        "Ã°Å¸Â¤â€˜ *DESCONTO BOM Ãƒâ€° ASSIM*",
        f"Ã°Å¸â€œÂ¦ {p['title']}",
        _price_line(p),
        _extras(p),
        _link(p),
        "Aproveite antes que o preÃƒÂ§o volte! Ã¢Â¬â€ Ã¯Â¸Â",
    )


def tpl_economia_3(p, r):
    return _join(
        "Ã°Å¸â€™Â° *PREÃƒâ€¡O QUE CABE NO BOLSO*",
        f"Ã°Å¸â€œÂ¦ {p['title']}",
        _price_line(p),
        _extras(p),
        _link(p),
        "Economizar nunca foi tÃƒÂ£o fÃƒÂ¡cil Ã°Å¸Ëœâ€°",
    )


def tpl_economia_4(p, r):
    disc = _discount_pct(p)
    head = f"Ã°Å¸â€œâ€° *BAIXOU {disc}%!*" if disc else "Ã°Å¸â€œâ€° *PREÃƒâ€¡O LÃƒÂ EM BAIXO!*"
    return _join(
        head,
        f"Ã°Å¸â€œÂ¦ {p['title']}",
        _price_line(p),
        _extras(p),
        _link(p),
        "Aproveite: desconto assim nÃƒÂ£o dura muito.",
    )


def tpl_economia_5(p, r):
    return _join(
        "Ã°Å¸Â§Â¾ *CONTA QUE FECHA*",
        f"Ã°Å¸â€œÂ¦ {p['title']}",
        "Qualidade e economia no mesmo pedido.",
        _price_line(p),
        _extras(p),
        _link(p),
    )


def tpl_economia_6(p, r):
    return _join(
        "Ã°Å¸â€™Âµ *MELHOR PREÃƒâ€¡O DO DIA*",
        f"Ã°Å¸â€œÂ¦ {p['title']}",
        _price_line(p),
        _extras(p),
        _link(p),
        "Compare e comprove: vale a pena! Ã¢Å“â€¦",
    )


def tpl_beneficios_1(p, r):
    return _join(
        "Ã°Å¸Å½Â¯ *POR QUE VALE A PENA?*",
        f"Ã°Å¸â€œÂ¦ {p['title']}",
        "Ã¢Å“â€Ã¯Â¸Â Praticidade no dia a dia\nÃ¢Å“â€Ã¯Â¸Â Qualidade que vocÃƒÂª sente\nÃ¢Å“â€Ã¯Â¸Â Custo-benefÃƒÂ­cio de verdade",
        _price_line(p),
        _extras(p),
        _link(p),
    )


def tpl_beneficios_2(p, r):
    return _join(
        "Ã¢Å“â€¦ *ESCOLHA INTELIGENTE*",
        f"Ã°Å¸â€œÂ¦ {p['title']}",
        "Mais praticidade, menos preocupaÃƒÂ§ÃƒÂ£o.",
        _price_line(p),
        _extras(p),
        _link(p),
        "Seu dia a dia agradece! Ã°Å¸â„¢Å’",
    )


def tpl_beneficios_3(p, r):
    return _join(
        "Ã°Å¸â€™Â¡ *FEITO PARA FACILITAR*",
        f"Ã°Å¸â€œÂ¦ {p['title']}",
        "Uma soluÃƒÂ§ÃƒÂ£o simples para uma rotina mais leve.",
        _price_line(p),
        _extras(p),
        _link(p),
    )


def tpl_beneficios_4(p, r):
    return _join(
        "Ã°Å¸Ââ€  *QUALIDADE QUE SE NOTA*",
        f"Ã°Å¸â€œÂ¦ {p['title']}",
        "Material, acabamento e desempenho pensados para durar.",
        _price_line(p),
        _extras(p),
        _link(p),
    )


def tpl_beneficios_5(p, r):
    return _join(
        "Ã¢Å¡â„¢Ã¯Â¸Â *CUSTO-BENEFÃƒÂCIO EXCELENTE*",
        f"Ã°Å¸â€œÂ¦ {p['title']}",
        "Entrega o que promete Ã¢â‚¬â€ e o preÃƒÂ§o ajuda.",
        _price_line(p),
        _extras(p),
        _link(p),
    )


def tpl_beneficios_6(p, r):
    return _join(
        "Ã°Å¸Å’Å¸ *VALE CADA CENTAVO*",
        f"Ã°Å¸â€œÂ¦ {p['title']}",
        "Um investimento pequeno para um resultado grande.",
        _price_line(p),
        _extras(p),
        _link(p),
    )


def tpl_prova_social_1(p, r):
    return _join(
        "Ã¢Â­Â *MUITO BEM AVALIADO!* Ã¢Â­Â",
        f"Ã°Å¸â€œÂ¦ {p['title']}",
        f'"{r.choice(QUOTES)}" Ã¢â‚¬â€ quem jÃƒÂ¡ comprou',
        _price_line(p),
        _extras(p),
        _link(p),
    )


def tpl_prova_social_2(p, r):
    return _join(
        "Ã°Å¸Ââ€  *UM DOS MAIS VENDIDOS*",
        f"Ã°Å¸â€œÂ¦ {p['title']}",
        "Quem compra, recomenda e volta pra comprar mais Ã¢ÂÂ¤Ã¯Â¸Â",
        _price_line(p),
        _extras(p),
        _link(p),
    )


def tpl_prova_social_3(p, r):
    return _join(
        "Ã°Å¸â€˜Â *APROVADO POR QUEM JÃƒÂ COMPROU*",
        f"Ã°Å¸â€œÂ¦ {p['title']}",
        f'"{r.choice(QUOTES)}" Ã¢â‚¬â€ cliente verificado',
        _price_line(p),
        _extras(p),
        _link(p),
    )


def tpl_prova_social_4(p, r):
    return _join(
        "Ã°Å¸Å’Å¸ *NOTA ALTA E RECOMENDAÃƒâ€¡ÃƒÆ’O*",
        f"Ã°Å¸â€œÂ¦ {p['title']}",
        "Quem usa, indica. Quem indica, volta.",
        _price_line(p),
        _extras(p),
        _link(p),
    )


def tpl_prova_social_5(p, r):
    return _join(
        "Ã¢ÂÂ¤Ã¯Â¸Â *FAVORITO DA GALERA*",
        f"Ã°Å¸â€œÂ¦ {p['title']}",
        "Um dos produtos mais elogiados da loja.",
        _price_line(p),
        _extras(p),
        _link(p),
        "Vem fazer parte do time de quem aprovou! Ã°Å¸ËœÅ ",
    )


def tpl_prova_social_6(p, r):
    return _join(
        "Ã°Å¸â€”Â£Ã¯Â¸Â *TODO MUNDO FALA BEM*",
        f"Ã°Å¸â€œÂ¦ {p['title']}",
        f'"{r.choice(QUOTES)}"',
        _price_line(p),
        _extras(p),
        _link(p),
        "Depoimento de quem comprou e voltou para recomendar.",
    )


def tpl_elegante_1(p, r):
    return _join(
        "Ã¢Å“Â¨ *SELEÃƒâ€¡ÃƒÆ’O ESPECIAL* Ã¢Å“Â¨",
        f"Ã°Å¸â€œÂ¦ {p['title']}",
        "Uma escolha certeira para o seu dia a dia.",
        _price_line(p),
        _extras(p),
        _link(p),
        "Qualidade que vocÃƒÂª merece. Ã°Å¸Â¤Â",
    )


def tpl_elegante_2(p, r):
    return _join(
        "Ã°Å¸â€“Â¤ *PARA QUEM VALORIZA O MELHOR*",
        f"Ã°Å¸â€œÂ¦ {p['title']}",
        "Design, qualidade e um preÃƒÂ§o que surpreende.",
        _price_line(p),
        _extras(p),
        _link(p),
    )


def tpl_elegante_3(p, r):
    return _join(
        "Ã°Å¸Â¤Â *SIMPLESMENTE IRRESISTÃƒÂVEL*",
        f"Ã°Å¸â€œÂ¦ {p['title']}",
        "Um detalhe que faz diferenÃƒÂ§a na rotina.",
        _price_line(p),
        _extras(p),
        _link(p),
    )


def tpl_elegante_4(p, r):
    return _join(
        "Ã°Å¸â€“Â¤ *ESCOLHA SOFISTICADA*",
        f"Ã°Å¸â€œÂ¦ {p['title']}",
        "Acabamento impecÃƒÂ¡vel e preÃƒÂ§o especial.",
        _price_line(p),
        _extras(p),
        _link(p),
        "Para quem nÃƒÂ£o abre mÃƒÂ£o de qualidade. Ã°Å¸â€“Â¤",
    )


def tpl_elegante_5(p, r):
    return _join(
        "Ã°Å¸â€™Å½ *DETALHE QUE ENCANTA*",
        f"Ã°Å¸â€œÂ¦ {p['title']}",
        "ElegÃƒÂ¢ncia que cabe no orÃƒÂ§amento.",
        _price_line(p),
        _extras(p),
        _link(p),
    )


def tpl_elegante_6(p, r):
    return _join(
        "Ã°Å¸â€¢Å Ã¯Â¸Â *LEVEZA E REFINAMENTO*",
        f"Ã°Å¸â€œÂ¦ {p['title']}",
        "Uma escolha pensada para o seu bem-estar.",
        _price_line(p),
        _extras(p),
        _link(p),
        "Curadoria especial para vocÃƒÂª. Ã¢Å“Â¨",
    )


def tpl_divertido_1(p, r):
    return _join(
        "Ã°Å¸Â¤Â© *ACHADINHO DO DIA!*",
        f"Ã°Å¸â€œÂ¦ {p['title']}",
        "Eu nÃƒÂ£o podia guardar esse preÃƒÂ§o sÃƒÂ³ pra mim Ã°Å¸Ëœâ€¦",
        _price_line(p),
        _extras(p),
        _link(p),
        "Depois nÃƒÂ£o diz que nÃƒÂ£o avisei! Ã°Å¸ËœÅ“",
    )


def tpl_divertido_2(p, r):
    return _join(
        "Ã°Å¸â€ºâ€™ *JÃƒÂ PRO CARRINHO!*",
        f"Ã°Å¸â€œÂ¦ {p['title']}",
        _price_line(p),
        _extras(p),
        _link(p),
        "Bora garantir antes que alguÃƒÂ©m leve o ÃƒÂºltimo! Ã°Å¸Ëœâ€ž",
    )


def tpl_divertido_3(p, r):
    return _join(
        "Ã°Å¸Ëœâ€š *ACHADO MILAGROSO!*",
        f"Ã°Å¸â€œÂ¦ {p['title']}",
        "Meu cartÃƒÂ£o atÃƒÂ© pediu calma Ã°Å¸Ëœâ€¦",
        _price_line(p),
        _extras(p),
        _link(p),
    )


def tpl_divertido_4(p, r):
    return _join(
        "Ã°Å¸â„¢Ë† *NÃƒÆ’O CONTA PRA NINGUÃƒâ€°M*",
        f"Ã°Å¸â€œÂ¦ {p['title']}",
        "Esse preÃƒÂ§o ÃƒÂ© quase um segredo Ã°Å¸Â¤Â«",
        _price_line(p),
        _extras(p),
        _link(p),
        "Shhh... aproveita rapidinho!",
    )


def tpl_divertido_5(p, r):
    return _join(
        "Ã°Å¸Â¤Â¯ *PREÃƒâ€¡O SURREAL!*",
        f"Ã°Å¸â€œÂ¦ {p['title']}",
        "Parece erro, mas ÃƒÂ© oferta de verdade Ã°Å¸Ëœâ€ž",
        _price_line(p),
        _extras(p),
        _link(p),
    )


def tpl_divertido_6(p, r):
    return _join(
        "Ã°Å¸â€ºÂÃ¯Â¸Â *CLIQUE ANTES QUE EU COMPRE TUDO*",
        f"Ã°Å¸â€œÂ¦ {p['title']}",
        _price_line(p),
        _extras(p),
        _link(p),
        "Depois nÃƒÂ£o diga que eu nÃƒÂ£o avisei! Ã°Å¸ËœÅ“",
    )


def tpl_minimalista_1(p, r):
    return _join(
        f"Ã°Å¸â€œÂ¦ *{p['title']}*",
        _price_line(p),
        _extras(p),
        f"Ã°Å¸â€â€” {p['link']}",
    )


def tpl_minimalista_2(p, r):
    price_txt = f"Ã°Å¸â€™Â° R$ {p['price']}" if p.get("price") else "Ã°Å¸â€™Â° PreÃƒÂ§o no link"
    return _join(
        f"Ã°Å¸â€œÂ¦ {p['title']}",
        price_txt,
        _extras(p),
        f"Ã°Å¸â€˜â€° {p['link']}",
    )


def tpl_minimalista_3(p, r):
    return _join(
        f"Ã°Å¸â€œÂ¦ *{p['title']}*",
        _price_line(p),
        _extras(p),
        f"Ã°Å¸â€â€” {p['link']}",
        "Sem enrolaÃƒÂ§ÃƒÂ£o.",
    )


def tpl_minimalista_4(p, r):
    price = (p.get("price") or "").strip()
    orig = (p.get("original_price") or "").strip()
    if price and orig and orig != price:
        destaque = f"Ã°Å¸ÂÂ·Ã¯Â¸Â De R$ {orig} por *R$ {price}*"
    elif price:
        destaque = f"Ã°Å¸â€™Â° *R$ {price}*"
    else:
        destaque = "Ã°Å¸â€™Â° Confira o preÃƒÂ§o no link"
    return _join(
        f"Ã°Å¸â€œÂ¦ *{p['title']}*",
        destaque,
        _extras(p),
        f"Ã°Å¸â€â€” {p['link']}",
    )


def tpl_minimalista_5(p, r):
    return _join(
        f"Ã°Å¸â€œÂ¦ {p['title']}",
        _price_line(p),
        _extras(p),
        f"Ã°Å¸â€˜â€° {p['link']}",
        "Direto ao ponto.",
    )


def tpl_minimalista_6(p, r):
    return _join(
        "Ã¢Å“â€¦ *Oferta verificada*",
        f"Ã°Å¸â€œÂ¦ {p['title']}",
        _price_line(p),
        f"Ã°Å¸â€â€” {p['link']}",
    )


def tpl_story_1(p, r):
    return _join(
        "Ã°Å¸â€œÂ± *STORY DE OFERTA*",
        "Olha o que eu encontrei Ã°Å¸â€˜â€¡",
        f"Ã°Å¸â€œÂ¦ {p['title']}",
        _price_line(p),
        _extras(p),
        f"Ã°Å¸â€ºâ€™ TÃƒÂ¡ aqui: {p['link']}",
        "Salva pra nÃƒÂ£o perder! Ã°Å¸â€œÅ’",
    )


def tpl_story_2(p, r):
    return _join(
        "Ã°Å¸â€œÂ² *VIU NO STORY, VEIO PRO LINK!*",
        f"Ã°Å¸â€œÂ¦ {p['title']}",
        _price_line(p),
        _extras(p),
        f"Ã°Å¸â€â€” {p['link']}",
        "Corre que essa ÃƒÂ© rapidinha! Ã¢Å¡Â¡",
    )


def tpl_story_3(p, r):
    return _join(
        "Ã°Å¸â€œÂ² *TÃƒÂ NO STORY, TÃƒÂ NO LINK*",
        "Olha o achado que separamos pra vocÃƒÂª Ã°Å¸â€˜â€¡",
        f"Ã°Å¸â€œÂ¦ {p['title']}",
        _price_line(p),
        _extras(p),
        f"Ã°Å¸â€ºâ€™ TÃƒÂ¡ aqui: {p['link']}",
    )


def tpl_story_4(p, r):
    return _join(
        "Ã°Å¸â€˜â‚¬ *VIU AQUI PRIMEIRO*",
        "Essa ofertinha passou no story e veio parar aqui:",
        f"Ã°Å¸â€œÂ¦ {p['title']}",
        _price_line(p),
        _extras(p),
        f"Ã°Å¸â€â€” {p['link']}",
        "Salva pra nÃƒÂ£o perder! Ã°Å¸â€œÅ’",
    )


def tpl_story_5(p, r):
    return _join(
        "Ã°Å¸â€œÂ± *DIRETO DO STORY*",
        f"Ã°Å¸â€œÂ¦ {p['title']}",
        _price_line(p),
        _extras(p),
        f"Ã°Å¸â€˜â€° {p['link']}",
        "Toque no link e garanta o seu!",
    )


def tpl_story_6(p, r):
    return _join(
        "Ã°Å¸â€â€ *PASSOU NO STORY...*",
        "Se interessou? EntÃƒÂ£o corre:",
        f"Ã°Å¸â€œÂ¦ {p['title']}",
        _price_line(p),
        _extras(p),
        f"Ã°Å¸â€ºâ€™ {p['link']}",
    )


def tpl_presente_1(p, r):
    return _join(
        "Ã°Å¸Å½Â *PARA PRESENTEAR (OU SE PRESENTEAR)*",
        f"Ã°Å¸â€œÂ¦ {p['title']}",
        "Presente bom ÃƒÂ© presente que cabe no bolso Ã°Å¸Ëœâ€°",
        _price_line(p),
        _extras(p),
        _link(p),
    )


def tpl_presente_2(p, r):
    return _join(
        "Ã°Å¸â€™Â *PRESENTE CERTO, PREÃƒâ€¡O MELHOR AINDA*",
        f"Ã°Å¸â€œÂ¦ {p['title']}",
        _price_line(p),
        _extras(p),
        _link(p),
        "Quem recebe, ama. Quem paga, economiza! Ã¢ÂÂ¤Ã¯Â¸Â",
    )


def tpl_presente_3(p, r):
    return _join(
        "Ã°Å¸Å½Â *PRESENTE QUE VAI FAZER SUCESSO*",
        f"Ã°Å¸â€œÂ¦ {p['title']}",
        "Surpreenda quem vocÃƒÂª gosta com algo especial.",
        _price_line(p),
        _extras(p),
        _link(p),
    )


def tpl_presente_4(p, r):
    return _join(
        "Ã°Å¸â€™Â *LEMBRANÃƒâ€¡A CERTA*",
        f"Ã°Å¸â€œÂ¦ {p['title']}",
        "Carinho que cabe no bolso e encanta.",
        _price_line(p),
        _extras(p),
        _link(p),
    )


def tpl_presente_5(p, r):
    return _join(
        "Ã°Å¸Å½â€° *PARA SURPREENDER*",
        f"Ã°Å¸â€œÂ¦ {p['title']}",
        _price_line(p),
        _extras(p),
        _link(p),
        "Presente com carinho e preÃƒÂ§o especial. Ã°Å¸Å½â‚¬",
    )


def tpl_presente_6(p, r):
    return _join(
        "Ã°Å¸Â§Â¡ *QUEM AMA, PRESENTEIA*",
        f"Ã°Å¸â€œÂ¦ {p['title']}",
        "Escolha certeira para qualquer ocasiÃƒÂ£o.",
        _price_line(p),
        _extras(p),
        _link(p),
    )


def tpl_curiosidade_1(p, r):
    return _join(
        "Ã°Å¸â€˜â‚¬ *VOCÃƒÅ  JÃƒÂ VIU ISSO?*",
        f"Ã°Å¸â€œÂ¦ {p['title']}",
        "Esse ÃƒÂ© o tipo de achado que a gente nÃƒÂ£o espera encontrar.",
        _price_line(p),
        _extras(p),
        _link(p),
    )


def tpl_curiosidade_2(p, r):
    return _join(
        "Ã°Å¸Â¤â€ *SABIA QUE EXISTIA?*",
        f"Ã°Å¸â€œÂ¦ {p['title']}",
        "Descobri e vim compartilhar com vocÃƒÂª.",
        _price_line(p),
        _extras(p),
        _link(p),
    )


def tpl_curiosidade_3(p, r):
    return _join(
        "Ã°Å¸ËœÂ® *ACHEI SEM QUERER...*",
        "E o preÃƒÂ§o me surpreendeu de um jeito!",
        f"Ã°Å¸â€œÂ¦ {p['title']}",
        _price_line(p),
        _extras(p),
        _link(p),
    )


def tpl_curiosidade_4(p, r):
    return _join(
        "Ã°Å¸â€Å½ *ACHADO DA SEMANA*",
        f"Ã°Å¸â€œÂ¦ {p['title']}",
        "Fui procurar uma coisa e encontrei essa oferta.",
        _price_line(p),
        _extras(p),
        _link(p),
    )


def tpl_curiosidade_5(p, r):
    return _join(
        "Ã°Å¸â€˜â‚¬ *OLHA O QUE EU ENCONTREI*",
        f"Ã°Å¸â€œÂ¦ {p['title']}",
        "Se eu nÃƒÂ£o mostrasse, ia ser egoÃƒÂ­smo Ã°Å¸Ëœâ€¦",
        _price_line(p),
        _extras(p),
        _link(p),
    )


def tpl_curiosidade_6(p, r):
    return _join(
        "Ã°Å¸â€™Â¡ *DICA DE ACHADO*",
        f"Ã°Å¸â€œÂ¦ {p['title']}",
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
    "auto": "Ã°Å¸Å½Â² AleatÃƒÂ³rio",
    "urgencia": "Ã°Å¸â€Â¥ UrgÃƒÂªncia",
    "economia": "Ã°Å¸â€™Â¸ Economia",
    "beneficios": "Ã°Å¸Å½Â¯ BenefÃƒÂ­cios",
    "prova_social": "Ã¢Â­Â Prova social",
    "elegante": "Ã¢Å“Â¨ Elegante",
    "divertido": "Ã°Å¸Ëœâ€ž Divertido",
    "minimalista": "Ã¢Å“â€¦ Minimalista",
    "story": "Ã°Å¸â€œÂ± Story",
    "presente": "Ã°Å¸Å½Â Presente",
    "curiosidade": "Ã°Å¸â€˜â‚¬ Curiosidade",
}


_EMOJI_RE = re.compile(
    "["
    "\U0001F300-\U0001F5FF"
    "\U0001F600-\U0001F64F"
    "\U0001F680-\U0001F6FF"
    "\U0001F700-\U0001F77F"
    "\U0001F780-\U0001F7FF"
    "\U0001F800-\U0001F8FF"
    "\U0001F900-\U0001F9FF"
    "\U0001FA00-\U0001FAFF"
    "\U00002700-\U000027BF"
    "\U00002600-\U000026FF"
    "\U0001F1E6-\U0001F1FF"
    "\U00002300-\U000023FF"
    "\U0000FE0F"
    "\u200d"
    "]+",
    flags=re.UNICODE,
)


def _strip_emojis(text: str) -> str:
    if not text:
        return ""
    t = _EMOJI_RE.sub("", text)
    t = re.sub(r"[ \t]{2,}", " ", t)
    t = re.sub(r" *\n *", "\n", t)
    t = re.sub(r"\n{3,}", "\n\n", t)
    cleaned = []
    for line in t.split("\n"):
        s = line.strip()
        if not s:
            cleaned.append("")
            continue
        s = re.sub(r"^[\-*??|]+\s*", "", s).strip()
        s = re.sub(r"\s{2,}", " ", s).strip()
        if s:
            cleaned.append(s)
    t = "\n".join(cleaned)
    t = re.sub(r"\n{3,}", "\n\n", t).strip()
    return t


def _apply_size(text: str, size: str) -> str:
    if not text or size == "medio":
        return text
    blocks = [b.strip() for b in re.split(r"\n\s*\n", text.strip()) if b.strip()]
    if not blocks:
        return text
    if size == "curto":
        link_blocks = [b for b in blocks if "http" in b.lower()]
        core = [b for b in blocks if "http" not in b.lower()]
        kept = core[:2]
        if len(core) > 2:
            kept.append(core[-1])
        if link_blocks:
            if len(kept) >= 2:
                kept.insert(-1, link_blocks[0])
            else:
                kept.append(link_blocks[0])
        out = []
        seen = set()
        for b in kept:
            key = b.strip()
            if key and key not in seen:
                seen.add(key)
                out.append(b)
        return "\n\n".join(out).strip()
    if size == "longo":
        if len(blocks) < 5:
            extra = "Aproveite enquanto essa oferta est? dispon?vel."
            if extra.lower() not in text.lower():
                return text.rstrip() + "\n\n" + extra
        return text
    return text


def _post_process_message(text: str, size: str, use_emojis: bool) -> str:
    t = _apply_size(text, size)
    if not use_emojis:
        t = _strip_emojis(t)
    return t.strip()


def build_variations(p, style, count, seed, recent_keys=None):
    r = random.Random(seed)
    recent = set(recent_keys or [])
    pool = [(st_name, fn) for st_name, fn in TEMPLATES if style == "auto" or st_name == style]
    if not pool:
        pool = [(st_name, fn) for st_name, fn in TEMPLATES]

    def key_of(item):
        st_name, fn = item
        return f"{st_name}:{fn.__name__}"

    msgs = []
    used_keys = []
    attempts = 0
    while len(msgs) < count and attempts < 30:
        attempts += 1
        batch = pool[:]
        r.shuffle(batch)
        fresh = [x for x in batch if key_of(x) not in recent]
        rest = [x for x in batch if key_of(x) in recent]
        ordered = fresh + rest
        for item in ordered:
            if len(msgs) >= count:
                break
            k = key_of(item)
            if k in used_keys:
                continue
            _, fn = item
            msgs.append(fn(p, r))
            used_keys.append(k)
        if len(msgs) < count and len(used_keys) >= len(pool):
            used_keys = []
            recent = set()
    return msgs, used_keys


# ---------- UI ----------

def _wa_preview_html(text: str) -> str:
    safe = html.escape(text or "").replace("\n", "<br>")
    return f"""
    <div style="max-width:420px;padding:12px 14px;border-radius:14px 14px 4px 14px;background:#DCF8C6;border:1px solid #cfe9ba;color:#1f2937;font-size:0.92rem;line-height:1.45;white-space:normal;word-wrap:break-word;">
      {safe}
    </div>
    """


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
          status.textContent = 'Use o ÃƒÂ­cone de copiar no bloco abaixo.';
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

st.session_state.setdefault("config", _load_config())
cfg = st.session_state.get("config", {})
st.session_state.setdefault("data", None)
st.session_state.setdefault("eid", 0)
st.session_state.setdefault("seed", random.randint(0, 10**9))
st.session_state.setdefault("history", _load_history())
st.session_state.setdefault("signature", cfg.get("signature", ""))
st.session_state.setdefault("recent_tpl_keys", [])
st.session_state.setdefault("last_gen_sig", None)
st.session_state.setdefault("batch_out", "")

with st.container(key="app-shell"):
    st.title("Gerador de anÃƒÂºncios para WhatsApp", icon=":material/campaign:")
    st.markdown(
        "Cole seu link de afiliado, ajuste os detalhes e receba **vÃƒÂ¡rias mensagens prontas** "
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
                    "NÃƒÂ£o consegui identificar a plataforma. Cole um link da Shopee "
                    "(s.shopee.com.br / shopee.com.br) ou do Mercado Livre (meli.la / mercadolivre).",
                    icon=":material/error:",
                )
            else:
                with st.spinner("Analisando o link..."):
                    title, price, original_price, image_url, final_url, success = extract_product_info(link_url, platform)

                st.session_state["data"] = {
                    "title": title,
                    "price": price,
                    "original_price": original_price,
                    "image_url": image_url,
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
                "A Shopee nÃƒÂ£o libera a leitura automÃƒÂ¡tica. Preencha o tÃƒÂ­tulo e o preÃƒÂ§o abaixo Ã¢â‚¬â€ "
                "ou deixe em branco para uma mensagem genÃƒÂ©rica. Seu link de afiliado ÃƒÂ© mantido.",
                title="Preencha os detalhes do produto",
                icon=":material/edit_note:",
            )
        else:
            st.warning(
                "Preencha ou ajuste os campos abaixo.",
                title="ExtraÃƒÂ§ÃƒÂ£o incompleta",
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

            if data.get("image_url"):
                st.image(data["image_url"], caption="Imagem detectada (pr?via)", width=220)

            title = st.text_input(
                "TÃƒÂ­tulo do produto",
                value=data.get("title", ""),
                key=f"title_{eid}",
                placeholder="Ex: Fone de Ouvido Bluetooth Sem Fio",
            )

            col1, col2 = st.columns(2)
            with col1:
                original_price = st.text_input(
                    "PreÃƒÂ§o original (de) Ã¢â‚¬â€ opcional",
                    value=data.get("original_price", ""),
                    key=f"orig_{eid}",
                    placeholder="Ex: 129,90",
                )
            with col2:
                price = st.text_input(
                    "PreÃƒÂ§o atual (por)",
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
                        placeholder="Ex: em atÃƒÂ© 3x sem juros",
                    )

                col5, col6 = st.columns(2)
                with col5:
                    rating = st.text_input(
                        "AvaliaÃƒÂ§ÃƒÂ£o",
                        key=f"rating_{eid}",
                        placeholder="Ex: 4,9 (2.300 avaliaÃƒÂ§ÃƒÂµes)",
                    )
                with col6:
                    shop = st.text_input(
                        "Loja / vendedor",
                        key=f"shop_{eid}",
                        placeholder="Ex: Loja Oficial",
                    )

                free_shipping = st.toggle("Frete grÃƒÂ¡tis", key=f"free_{eid}")


                signature = st.text_input(
                    "Assinatura / rodap? (opcional)",
                    key=f"sig_{eid}",
                    placeholder="Ex: Siga @minhaloja para mais achadinhos",
                    help="Texto acrescentado ao final de cada mensagem.",
                )

                st.markdown("**UTM opcional (rastreamento)**")
                utm1, utm2, utm3 = st.columns(3)
                with utm1:
                    utm_source = st.text_input("utm_source", key=f"utm_source_{eid}", placeholder="ex: whatsapp")
                with utm2:
                    utm_medium = st.text_input("utm_medium", key=f"utm_medium_{eid}", placeholder="ex: grupo")
                with utm3:
                    utm_campaign = st.text_input("utm_campaign", key=f"utm_campaign_{eid}", placeholder="ex: oferta-semana")

        utm_source = locals().get("utm_source", "")
        utm_medium = locals().get("utm_medium", "")
        utm_campaign = locals().get("utm_campaign", "")
        share_link = _apply_utm(data.get("original_url", ""), utm_source, utm_medium, utm_campaign)

        link_cols = st.columns([3, 1], vertical_alignment="center")
        with link_cols[0]:
            st.caption(f"Link usado nas mensagens: {share_link}")
        with link_cols[1]:
            st.html(
                _copy_button_html(share_link, f"copylink-{eid}", "Copiar s? o link", align="flex-end"),
                unsafe_allow_javascript=True,
            )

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

            col_q, col_size, col_emoji = st.columns([2, 2, 1], vertical_alignment="bottom")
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
            with col_size:
                size = st.segmented_control(
                    "Tamanho da mensagem",
                    options=["curto", "medio", "longo"],
                    default="medio",
                    format_func=lambda x: {"curto": "Curto", "medio": "Médio", "longo": "Longo"}[x],
                    key=f"size_{eid}",
                    required=True,
                    width="stretch",
                )
            with col_emoji:
                use_emojis = st.toggle("Emojis", value=True, key=f"emoji_{eid}")

            col_btn, col_hint = st.columns([1, 2], vertical_alignment="bottom")
            with col_btn:
                if st.button(
                    "Gerar novas variações",
                    icon=":material/refresh:",
                    type="primary",
                    width="stretch",
                    key=f"regen_{eid}",
                ):
                    st.session_state["seed"] = random.randint(0, 10**9)
                    st.session_state["recent_tpl_keys"] = []
            with col_hint:
                st.caption("Dica: use \"Gerar novas variações\" para fugir de repetições.")
            count = count or 3
            size = size or "medio"
            use_emojis = bool(use_emojis)

        fields = {
            "title": (title or "").strip() or "Oferta especial",
            "price": (price or "").strip(),
            "original_price": (original_price or "").strip(),
            "link": share_link,
            "platform_name": platform_name,
            "coupon": (coupon or "").strip(),
            "installments": (installments or "").strip(),
            "rating": (rating or "").strip(),
            "shop": (shop or "").strip(),
            "free_shipping": bool(free_shipping),
            "signature": (locals().get("signature", "") or "").strip(),
        }

        seed = st.session_state.get("seed", 0)
        recent_keys = st.session_state.get("recent_tpl_keys", [])
        sig = (fields.get("signature") or "").strip()
        gen_sig = (seed, style, int(count), size, bool(use_emojis), fields.get("title"), fields.get("price"), fields.get("link"), sig)
        prev_sig = st.session_state.get("last_gen_sig")
        avoid_keys = recent_keys if prev_sig != gen_sig else []
        messages, used_keys = build_variations(fields, style, int(count), seed, recent_keys=avoid_keys)
        if prev_sig != gen_sig:
            st.session_state["recent_tpl_keys"] = (recent_keys + used_keys)[-30:]
            st.session_state["last_gen_sig"] = gen_sig
        messages = [_post_process_message(m, size, use_emojis) for m in messages]
        if sig:
            sig_clean = _strip_emojis(sig) if not use_emojis else sig
            sig_clean = sig_clean.strip()
            if sig_clean:
                messages = [m.rstrip() + "\n\n" + sig_clean for m in messages]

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

        save_col, export_col, hist_col = st.columns([1, 1, 2])
        with save_col:
            if st.button("Salvar no hist?rico", icon=":material/save:", key=f"save_{eid}_{seed}", width="stretch"):
                entry = {
                    "ts": datetime.now().strftime("%Y-%m-%d %H:%M"),
                    "platform": platform_name,
                    "title": fields["title"],
                    "price": fields.get("price", ""),
                    "original_price": fields.get("original_price", ""),
                    "image_url": data.get("image_url", ""),
                    "link": fields.get("link", ""),
                    "style": style,
                    "messages": messages,
                }
                st.session_state["history"] = _add_history_entry(entry)
                st.success("Salvo no hist?rico.", icon=":material/check_circle:")
        with export_col:
            export_name = f"anuncios_{datetime.now().strftime('%Y%m%d_%H%M%S')}.txt"
            st.download_button(
                "Exportar .txt",
                data=all_text,
                file_name=export_name,
                mime="text/plain",
                icon=":material/download:",
                width="stretch",
                key=f"dl_{eid}_{seed}",
            )
        with hist_col:
            st.caption("O hist?rico fica salvo localmente neste computador (arquivo historico_anuncios.json).")

        for i, msg in enumerate(messages, start=1):
            with st.container(border=True):
                st.markdown(f"**Varia??o {i}**")
                action_left, action_right = st.columns([2, 1], vertical_alignment="center")
                with action_left:
                    st.html(
                        _copy_button_html(msg, f"copy-{eid}-{seed}-{i}", f"Copiar varia??o {i}"),
                        unsafe_allow_javascript=True,
                    )
                with action_right:
                    st.link_button(
                        "Abrir no WhatsApp",
                        _wa_link(msg),
                        icon=":material/send:",
                        width="stretch",
                    )
                st.caption(f"{len(msg)} caracteres")
                prev_col, code_col = st.columns([1, 1])
                with prev_col:
                    st.markdown("**Pr?via (estilo WhatsApp)**")
                    st.html(_wa_preview_html(msg), unsafe_allow_javascript=False)
                with code_col:
                    st.markdown("**Texto para copiar**")
                    st.code(msg, language=None, wrap_lines=True)
        st.caption(f"Plataforma: {platform_name} Ã¢â‚¬Â¢ Link: {data.get('original_url', '')}")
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


    with st.expander("Modo lote (v?rios links)", icon=":material/playlist_add:"):
        st.caption("Cole um link por linha (m?x. 10). Gera 1 mensagem por link.")
        batch_links = st.text_area(
            "Links (um por linha)",
            key="batch_links",
            height=140,
            placeholder="https://meli.la/...\nhttps://s.shopee.com.br/...",
        )
        batch_col1, batch_col2 = st.columns([1, 1])
        with batch_col1:
            batch_style = st.selectbox(
                "Estilo do lote",
                options=list(STYLE_LABELS.keys()),
                format_func=lambda k: STYLE_LABELS[k],
                index=0,
                key="batch_style",
            )
        with batch_col2:
            batch_size = st.selectbox(
                "Tamanho do lote",
                options=["curto", "medio", "longo"],
                format_func=lambda x: {"curto": "Curto", "medio": "M?dio", "longo": "Longo"}[x],
                index=1,
                key="batch_size",
            )
        batch_emoji = st.toggle("Emojis no lote", value=True, key="batch_emoji")
        batch_sig = st.text_input("Assinatura do lote (opcional)", key="batch_sig", placeholder="Ex: Siga @minhaloja")
        if st.button("Gerar lote", icon=":material/bolt:", key="run_batch"):
            links = [l.strip() for l in (batch_links or "").splitlines() if l.strip()]
            links = links[:10]
            if not links:
                st.warning("Cole ao menos 1 link.", icon=":material/warning:")
            else:
                results = []
                prog = st.progress(0, text="Gerando lote...")
                for i, lk in enumerate(links, start=1):
                    platform = detect_platform(lk)
                    if not platform:
                        msg = f"Link n?o reconhecido: {lk}"
                    else:
                        title, price, original_price, image_url, final_url, success = extract_product_info(lk, platform)
                        p = {
                            "title": title or "Oferta especial",
                            "price": price or "",
                            "original_price": original_price or "",
                            "link": lk,
                            "platform_name": PLATFORM_NAMES.get(platform, "Loja"),
                            "coupon": "",
                            "installments": "",
                            "rating": "",
                            "shop": "",
                            "free_shipping": False,
                            "signature": "",
                        }
                        msgs, _ = build_variations(p, batch_style, 1, random.randint(0, 10**9), recent_keys=[])
                        msg = _post_process_message(msgs[0], batch_size, batch_emoji)
                        if batch_sig.strip():
                            sfx = _strip_emojis(batch_sig.strip()) if not batch_emoji else batch_sig.strip()
                            if sfx:
                                msg = msg.rstrip() + "\n\n" + sfx
                    results.append(msg)
                    prog.progress(i / len(links), text=f"Gerando lote... ({i}/{len(links)})")
                st.session_state["batch_out"] = "\n\n====================\n\n".join(results)
                st.success(f"Lote gerado: {len(results)} mensagem(ns).", icon=":material/check_circle:")
        if st.session_state.get("batch_out"):
            st.text_area("Resultado do lote", value=st.session_state["batch_out"], height=260, key="batch_out_view")
            st.download_button(
                "Exportar lote .txt",
                data=st.session_state["batch_out"],
                file_name=f"lote_{datetime.now().strftime('%Y%m%d_%H%M%S')}.txt",
                mime="text/plain",
                icon=":material/download:",
                key="batch_dl",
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
                                "image_url": item.get("image_url", ""),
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
