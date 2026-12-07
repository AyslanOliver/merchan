import json
from pathlib import Path
from collections import Counter

import streamlit as st

ROOT_DIR = Path(__file__).resolve().parent.parent
HISTORY_FILE = ROOT_DIR / "historico_anuncios.json"

STYLE_LABELS = {
    "auto": "Aleatório",
    "urgencia": "Urgência",
    "economia": "Economia",
    "beneficios": "Benefícios",
    "prova_social": "Prova social",
    "elegante": "Elegante",
    "divertido": "Divertido",
    "minimalista": "Minimalista",
    "story": "Story",
    "presente": "Presente",
    "curiosidade": "Curiosidade",
}


def load_history() -> list[dict]:
    if not HISTORY_FILE.exists():
        return []
    try:
        data = json.loads(HISTORY_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except Exception:
        return []


history = load_history()

st.markdown("## Visão geral")
st.caption("Acompanhe os anúncios gerados, categorias mais usadas e últimos resultados.")

total = len(history)
platform_counts = Counter((item.get("platform") or "Não informado") for item in history)
style_counts = Counter((item.get("style") or "auto") for item in history)
total_messages = sum(len(item.get("messages") or []) for item in history)

c1, c2, c3, c4 = st.columns(4)
c1.metric("Anúncios salvos", total)
c2.metric("Mensagens geradas", total_messages)
c3.metric("Plataformas", len(platform_counts))
c4.metric("Estilos usados", len([k for k, v in style_counts.items() if v > 0]))

st.divider()

left, right = st.columns([1, 1])

with left:
    with st.container(border=True):
        st.subheader("Categorias / estilos", icon=":material/category:")
        if not history:
            st.info("Nenhum dado ainda. Gere e salve anúncios para ver as categorias aqui.", icon=":material/info:")
        else:
            rows = []
            for style_key, count in style_counts.most_common():
                rows.append({
                    "Estilo": STYLE_LABELS.get(style_key, style_key),
                    "Quantidade": count,
                })
            st.dataframe(rows, width="stretch", hide_index=True)

with right:
    with st.container(border=True):
        st.subheader("Plataformas", icon=":material/storefront:")
        if not history:
            st.info("Sem dados de plataforma ainda.", icon=":material/info:")
        else:
            rows = [{"Plataforma": name, "Quantidade": count} for name, count in platform_counts.most_common()]
            st.dataframe(rows, width="stretch", hide_index=True)

with st.container(border=True):
    st.subheader("Últimos resultados", icon=":material/history:")
    if not history:
        st.warning("Você ainda não salvou nenhum anúncio. Vá em **Gerador** para criar o primeiro.", icon=":material/lightbulb:")
    else:
        # filters
        f1, f2, f3 = st.columns([2, 1, 1])
        with f1:
            query = st.text_input("Buscar por título/link", placeholder="Ex: fone, shopee, mercado livre")
        with f2:
            platforms = ["Todas"] + sorted(platform_counts.keys())
            platform_filter = st.selectbox("Plataforma", platforms)
        with f3:
            styles = ["Todos"] + [STYLE_LABELS.get(k, k) for k in sorted(style_counts.keys())]
            style_filter = st.selectbox("Estilo", styles)

        filtered = []
        for item in history:
            title = (item.get("title") or "")
            link = (item.get("link") or "")
            platform = (item.get("platform") or "Não informado")
            style_name = STYLE_LABELS.get(item.get("style", "auto"), item.get("style", "auto"))
            hay = f"{title} {link}".lower()
            if query and query.lower().strip() not in hay:
                continue
            if platform_filter != "Todas" and platform != platform_filter:
                continue
            if style_filter != "Todos" and style_name != style_filter:
                continue
            filtered.append(item)

        st.caption(f"{len(filtered)} resultado(s)")

        for idx, item in enumerate(filtered[:20]):
            title = item.get("title") or "(sem título)"
            ts = item.get("ts") or ""
            platform = item.get("platform") or "Não informado"
            style_name = STYLE_LABELS.get(item.get("style", "auto"), item.get("style", "auto"))
            price = item.get("price") or ""
            link = item.get("link") or ""
            messages = item.get("messages") or []

            with st.expander(f"{ts} · {platform} · {title}"):
                meta_cols = st.columns([1, 1, 2])
                with meta_cols[0]:
                    st.write(f"**Estilo:** {style_name}")
                    if price:
                        st.write(f"**Preço:** R$ {price}")
                with meta_cols[1]:
                    st.write(f"**Variações:** {len(messages)}")
                with meta_cols[2]:
                    if link:
                        st.write("**Link:**")
                        st.code(link, language=None)

                if messages:
                    preview = messages[0]
                    st.markdown("**Prévia da primeira mensagem**")
                    st.code(preview, language=None, wrap_lines=True)
                else:
                    st.caption("Sem mensagens salvas neste item.")
