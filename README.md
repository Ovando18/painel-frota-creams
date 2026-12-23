# Painel de rastreamento da frota

App Streamlit protegido por senha, com banco no Neon. Este repositório **não contém dados nem senhas**.

## Publicar
1. share.streamlit.io > Create app > este repositório, branch `main`, arquivo `streamlit_app.py`.
2. Em Advanced settings > Secrets (ou depois, em Settings > Secrets), preencher:

```toml
DATABASE_URL = "endereço de conexão copiado do Neon (botão Connect)"
SENHA = "senha de quem só consulta"
SENHA_ADMIN = "senha de quem edita (opcional)"
```

Para trocar ou retirar o acesso, mude a senha nos Secrets. Quem já está com a página aberta continua até recarregar.
