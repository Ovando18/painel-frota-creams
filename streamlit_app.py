"""Painel de rastreamento da frota. Nenhum dado fica neste repositório: tudo vem do Supabase, após login."""
import datetime as dt
import html
import re

import folium
import pandas as pd
import streamlit as st
from folium.plugins import MarkerCluster
from streamlit_folium import st_folium
from supabase import create_client

st.set_page_config(page_title="Frota CREA-MS", page_icon="🚗", layout="wide")
INICIO, FIM = dt.time(5, 0), dt.time(21, 0)  # horário permitido de uso
# A chave "publishable" do Supabase é feita para ficar no aplicativo: quem protege os dados é o login + RLS.
# Nunca coloque aqui a chave secret / service_role.
SUPABASE_URL = "https://qpwjkqoiacfoipgoeoud.supabase.co"
SUPABASE_KEY = "sb_publishable_4Xn320-1y-YUEWO53dC1eA_qVJIgF3G"


def cliente():
    # um cliente por sessão: nunca usar cache global, senão um usuário herda o login do outro
    if "sb" not in st.session_state:
        st.session_state.sb = create_client(SUPABASE_URL, SUPABASE_KEY)
    return st.session_state.sb


def tela_login():
    st.title("Painel da Frota — CREA-MS")
    with st.form("login"):
        email = st.text_input("E-mail").strip().lower()
        senha = st.text_input("Senha", type="password")
        if st.form_submit_button("Entrar"):
            try:
                cliente().auth.sign_in_with_password({"email": email, "password": senha})
                st.session_state.email = email
                st.rerun()
            except Exception:
                st.error("Não foi possível entrar. Confira o e-mail e a senha.")


def fora_do_horario(inicio, fim):
    """Segundos do intervalo que caem antes das 05:00 ou depois das 21:00."""
    total, dia = 0.0, inicio.date()
    while dia <= fim.date():
        zero = dt.datetime.combine(dia, dt.time())
        for a, b in ((zero, dt.datetime.combine(dia, INICIO)),
                     (dt.datetime.combine(dia, FIM), zero + dt.timedelta(days=1))):
            total += max(0.0, (min(fim, b) - max(inicio, a)).total_seconds())
        dia += dt.timedelta(days=1)
    return int(total)


def duracao(s):
    if s >= 3600:
        return f"{s // 3600}h {s % 3600 // 60}min"
    return f"{s // 60}min {s % 60}s" if s >= 60 else f"{s}s"


def ler_colagem(texto):
    """Lê o texto copiado (Ctrl+A, Ctrl+C) da tela Início do rastreador."""
    linhas = [x.strip() for x in texto.splitlines() if x.strip()]
    placa = re.compile(r"^[A-Z]{3}\d[A-Z0-9]\d{2}$")
    saida = []
    for i, linha in enumerate(linhas):
        if not placa.match(linha):
            continue
        bloco = []
        for x in linhas[i + 1:]:
            if placa.match(x):
                break
            bloco.append(x)
            if "atualiza" in x.lower():
                break
        data = re.search(r"(\d\d/\d\d/\d{4}) (\d\d:\d\d:\d\d)", " ".join(bloco))
        ign = next((x for x in bloco if x.lower() in ("ligado", "desligado")), None)
        if data and ign:
            quando = dt.datetime.strptime(" ".join(data.groups()), "%d/%m/%Y %H:%M:%S")
            saida.append({"placa": linha, "ignicao": ign.capitalize(), "atualizado_em": quando})
    return saida


def csv(df):
    return df.to_csv(index=False, sep=";", decimal=",").encode("utf-8-sig")


if "email" not in st.session_state:
    tela_login()
    st.stop()

sb = cliente()
try:
    acesso = sb.table("frota_acesso").select("papel").execute().data
    veic = pd.DataFrame(sb.table("frota_veiculos").select("*").order("placa").execute().data)
    alertas = sb.table("frota_alertas").select("*").order("inicio", desc=True).execute().data
except Exception:
    st.session_state.clear()
    st.warning("Sua sessão expirou. Entre novamente.")
    tela_login()
    st.stop()

with st.sidebar:
    st.caption(st.session_state.email)
    if st.button("Sair"):
        sb.auth.sign_out()
        st.session_state.clear()
        st.rerun()

if not acesso or veic.empty:
    st.error("Seu login existe, mas ainda não foi autorizado a ver o painel. Fale com o administrador.")
    st.stop()
admin = acesso[0]["papel"] == "admin"

resp = dict(zip(veic.placa, veic.responsavel))
veic["atualizado_em"] = pd.to_datetime(veic.atualizado_em)
ref = veic.atualizado_em.max()
veic["horas_sem"] = ((ref - veic.atualizado_em).dt.total_seconds() / 3600).round(1)

st.title("Painel da Frota — CREA-MS")
st.caption(f"Dados até {ref:%d/%m/%Y %H:%M} (não é tempo real)")
abas = st.tabs(["Veículos", f"Alertas de horário ({len(alertas)})", "Mapa"] + (["Administração"] if admin else []))

with abas[0]:
    ligados = int((veic.ignicao == "Ligado").sum())
    c = st.columns(4)
    c[0].metric("Veículos", len(veic))
    c[1].metric("Ignição ligada", ligados)
    c[2].metric("Ignição desligada", len(veic) - ligados)
    c[3].metric("Sem comunicar há +24h", int((veic.horas_sem > 24).sum()))
    busca = st.text_input("Buscar placa, responsável ou modelo").lower()
    t = veic[["placa", "responsavel", "modelo", "ignicao", "atualizado_em", "horas_sem"]]
    if busca:
        t = t[t[["placa", "responsavel", "modelo"]].fillna("").agg(" ".join, axis=1).str.lower().str.contains(busca, regex=False)]
    t = t.rename(columns={"placa": "Placa", "responsavel": "Responsável", "modelo": "Modelo", "ignicao": "Ignição",
                          "atualizado_em": "Última atualização", "horas_sem": "Horas sem comunicar"})
    st.dataframe(t, hide_index=True, height=780,
                 column_config={"Última atualização": st.column_config.DatetimeColumn(format="DD/MM/YYYY HH:mm")})
    st.download_button("Baixar CSV", csv(t), "frota.csv", "text/csv")

with abas[1]:
    st.info(f"Horário permitido: {INICIO:%H:%M} às {FIM:%H:%M}. Base: deslocamentos de 23/11 a 23/12/2026, "
            "mais o que for colado na Administração. Ignição ligada com o carro parado pode não aparecer.")
    linhas = []
    for a in alertas:
        i, f = dt.datetime.fromisoformat(a["inicio"]), dt.datetime.fromisoformat(a["fim"])
        linhas.append({"Placa": a["placa"], "Responsável": resp.get(a["placa"], "-"), "Dia": f"{i:%d/%m/%Y}",
                       "Início": f"{i:%H:%M:%S}", "Fim": f"{f:%H:%M:%S}",
                       "Fora do horário": duracao(fora_do_horario(i, f)) if f > i else "ligado neste momento",
                       "Km do trajeto": a["km"]})
    ta = pd.DataFrame(linhas)
    if ta.empty:
        st.success("Nenhum registro fora do horário.")
    else:
        placa = st.selectbox("Placa", ["Todas"] + sorted(ta.Placa.unique()))
        if placa != "Todas":
            ta = ta[ta.Placa == placa]
        st.error(f"⚠️ {len(ta)} registro(s) fora do horário em {ta.Placa.nunique()} veículo(s)")
        st.dataframe(ta, hide_index=True)
        st.download_button("Baixar alertas (CSV)", csv(ta), "alertas_horario.csv", "text/csv")

with abas[2]:
    st.caption("Verde: ligado · Vermelho: desligado · Número: vários carros no mesmo ponto (clique para separar).")
    pontos = veic.dropna(subset=["lat", "lng"])
    mapa = folium.Map(tiles="https://server.arcgisonline.com/ArcGIS/rest/services/World_Street_Map/MapServer/tile/{z}/{y}/{x}", attr="Mapa © Esri")
    grupo = MarkerCluster(options={"maxClusterRadius": 30, "spiderfyDistanceMultiplier": 2}).add_to(mapa)
    for v in pontos.itertuples():
        nome = html.escape(f"{v.placa} · {v.responsavel or '-'}")
        pos = pd.to_datetime(v.posicao_em)
        quando = f"<br>Posição de {pos:%d/%m %H:%M}" if pd.notna(pos) else ""
        cor = "green" if v.ignicao == "Ligado" else "red"
        folium.Marker([v.lat, v.lng], tooltip=nome, icon=folium.Icon(color=cor, icon="car", prefix="fa"),
                      popup=folium.Popup(f"<b>{nome}</b><br>{html.escape(v.modelo or '')}<br>Ignição: {v.ignicao}"
                                         f"<br>{html.escape(v.endereco or '')}{quando}", max_width=280)).add_to(grupo)
    if not pontos.empty:
        mapa.fit_bounds([[pontos.lat.min(), pontos.lng.min()], [pontos.lat.max(), pontos.lng.max()]], padding=(30, 30))
    st_folium(mapa, height=600, use_container_width=True, returned_objects=[])

if admin:
    with abas[3]:
        st.subheader("Atualizar ignição e horário")
        st.caption("Na tela Início do rastreador, role até o fim, Ctrl+A, Ctrl+C e cole aqui. A posição no mapa não muda.")
        texto = st.text_area("Texto copiado", height=150)
        if st.button("Atualizar dados"):
            novos = [n for n in ler_colagem(texto) if n["placa"] in resp]
            for n in novos:
                q = n["atualizado_em"]
                sb.table("frota_veiculos").update({"ignicao": n["ignicao"], "atualizado_em": q.isoformat()}).eq("placa", n["placa"]).execute()
                if n["ignicao"] == "Ligado" and not (INICIO <= q.time() <= FIM):
                    sb.table("frota_alertas").upsert({"placa": n["placa"], "inicio": q.isoformat(), "fim": q.isoformat()},
                                                     on_conflict="placa,inicio", ignore_duplicates=True).execute()
            if novos:
                st.success(f"{len(novos)} veículos atualizados.")
                st.button("Recarregar painel")
            else:
                st.warning("Não reconheci nenhum veículo. Nada foi alterado.")
        st.subheader("Responsáveis")
        edit = st.data_editor(veic[["placa", "responsavel"]], hide_index=True, disabled=["placa"], key="ed")
        if st.button("Salvar responsáveis"):
            mudou = edit[edit.responsavel.fillna("") != veic.responsavel.fillna("")]
            for r in mudou.itertuples():
                sb.table("frota_veiculos").update({"responsavel": r.responsavel}).eq("placa", r.placa).execute()
            st.success(f"{len(mudou)} alteração(ões) salva(s).")
            st.button("Recarregar")
