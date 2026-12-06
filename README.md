# Gerador de Anúncios para WhatsApp

Aplicativo Streamlit para gerar mensagens de divulgação de links de afiliado (**Shopee** e **Mercado Livre**) prontas para copiar e colar no WhatsApp.

## Funcionalidades

- Cola um link de afiliado da **Shopee** (`s.shopee.com.br`, `shopee.com.br`) ou **Mercado Livre** (`meli.la`, `mercadolivre`)
- Extrai automaticamente título e preço quando o site permite (Mercado Livre)
- Para a **Shopee**, campos de preenchimento manual (título, preço, cupom, frete, parcelamento, avaliação e loja), pois a Shopee bloqueia a leitura automática
- Mantém o **link de afiliado original** (com rastreamento) em todas as mensagens
- Gera **várias variações de anúncio** com estilos diferentes:
  - 🔥 Urgência / escassez
  - 💸 Economia / desconto
  - 🎯 Benefícios
  - ⭐ Prova social
  - ✨ Elegante / sofisticado
  - 😄 Divertido
  - ✅ Minimalista / direto
  - 📱 Story / redes sociais
  - 🎁 Presente
  - 👀 Curiosidade
- **60 modelos de anúncio** no total (6 variações por estilo), sem repetição ao gerar até 6 mensagens
- Calcula o percentual de desconto automaticamente
- Interface em etapas (link → produto → estilo) com tema visual quente
- Layout **responsivo** para celular, tablet e desktop
- Botão para **copiar cada variação** e **copiar todas** com um clique
- Botão **Gerar novas variações** para criar combinações diferentes

## Como rodar localmente

1. Crie e ative um ambiente virtual (opcional, mas recomendado):
   ```bash
   python -m venv .venv
   # Windows
   .venv\Scripts\activate
   # macOS/Linux
   source .venv/bin/activate
   ```

2. Instale as dependências:
   ```bash
   pip install -r requirements.txt
   ```

3. Execute o app:
   ```bash
   streamlit run app.py
   ```

4. Abra no navegador: `http://localhost:8501`

## Deploy no Streamlit Community Cloud

1. Suba este repositório para o GitHub (incluindo `app.py`, `requirements.txt` e `README.md`).
2. Acesse [share.streamlit.io](https://share.streamlit.io/) e faça login com sua conta GitHub.
3. Clique em **Create app**.
4. Selecione o repositório, branch e o arquivo principal: `app.py`.
5. Clique em **Deploy**.

O Streamlit Cloud instalará automaticamente as dependências do `requirements.txt`.

## Estrutura

```text
.
├── app.py
├── requirements.txt
├── README.md
├── .streamlit/
│   └── config.toml
└── .gitignore
```

## Observações

- A extração automática depende da estrutura pública das páginas.
- A Shopee carrega os produtos via JavaScript e exige login/verificação, então o título e o preço normalmente precisam ser preenchidos à mão.
- Prefira links diretos de produto para melhor extração automática no Mercado Livre.
