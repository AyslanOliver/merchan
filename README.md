# Gerador de Anúncios para WhatsApp

Aplicativo Streamlit para gerar mensagens de divulgação de links de afiliado (Mercado Livre e Shopee) no estilo pronto para copiar e colar no WhatsApp.

## Funcionalidades

- Cola um link de afiliado da **Mercado Livre** ou **Shopee**
- Extrai automaticamente título e preço (quando possível, inclusive em links curtos/perfis do Mercado Livre)
- Permite ajustar título e preço manualmente
- Gera mensagem no padrão de oferta com emojis
- Botão para **copiar a mensagem** com um clique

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
└── .gitignore
```

## Observações

- A extração automática depende da estrutura pública das páginas; alguns links podem exigir ajuste manual de título/preço.
- Prefira links diretos de produto para melhor extração automática.
