# Painel de rastreamento da frota

App Streamlit com login (Supabase). Este repositório **não contém dados**.

## Publicar
1. share.streamlit.io > Create app > este repositório, branch `main`, arquivo `streamlit_app.py`.
2. Em Secrets, preencha conforme `.streamlit/secrets.toml.example`.

## Liberar uma pessoa
1. Supabase > Authentication > Users > Add user (e-mail e senha).
2. SQL Editor: `insert into frota_acesso values ('email@exemplo.com','leitor');`  (`admin` pode editar)

Para retirar o acesso: `delete from frota_acesso where email = 'email@exemplo.com';`
