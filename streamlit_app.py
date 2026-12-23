"""Painel de rastreamento da frota. Nenhum dado nem senha fica neste repositório: os dados estão no Neon e as senhas nos Secrets."""
import datetime as dt
import hmac
import html
import re
import time

import folium
import pandas as pd
import psycopg
import streamlit as st
from folium.plugins import MarkerCluster
from psycopg.rows import dict_row
from streamlit_folium import st_folium

st.set_page_config(page_title="Frota CREA-MS", page_icon="🚗", layout="wide")
INICIO, FIM = dt.time(5, 0), dt.time(21, 0)  # horário permitido de uso


def segredo(nome):
    try:
        return str(st.secrets.get(nome, ""))
    except Exception:  # nenhum arquivo/painel de Secrets configurado
        return ""


def sql(comando, params=()):
    with psycopg.connect(segredo("DATABASE_URL"), row_factory=dict_row, connect_timeout=15) as con:
        cur = con.execute(comando, params)
        return cur.fetchall() if cur.description else []


def confere(digitada, nome):
    certa = segredo(nome)
    return bool(certa) and hmac.compare_digest(digitada.encode(), certa.encode())


def tela_login():
    st.title("Painel da Frota — CREA-MS")
    if not segredo("SENHA") or not segredo("DATABASE_URL"):
        st.error("Falta configurar SENHA e DATABASE_URL nos Secrets do Streamlit.")
        return
    with st.form("login"):
        senha = st.text_input("Senha", type="password")
        if st.form_submit_button("Entrar"):
            if confere(senha, "SENHA_ADMIN"):
                st.session_state.papel = "admin"
                st.rerun()
            elif confere(senha, "SENHA"):
                st.session_state.papel = "leitor"
                st.rerun()
            else:
                time.sleep(2)  # atrasa tentativas em sequência
                st.error("Senha incorreta.")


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


# Cor do círculo de agrupamento pela ignição (o padrão do mapa colore pela quantidade, o que confundiria):
# vermelho = todos desligados, verde = todos ligados, metade de cada = há os dois.
COR_DO_GRUPO = """
function(cluster) {
  var m = cluster.getAllChildMarkers();
  var on = m.filter(function(x) { return x.options.icon.options.markerColor === 'green'; }).length;
  var cor = on === 0 ? '#d63e2a' : on === m.length ? '#3c9a2c' : 'linear-gradient(90deg,#3c9a2c 50%,#d63e2a 50%)';
  return L.divIcon({className: '', iconSize: [36, 36], html: '<div style="width:32px;height:32px;line-height:32px;' +
    'border-radius:50%;border:2px solid #fff;text-align:center;color:#fff;font-weight:700;background:' + cor + '">' +
    m.length + '</div>'});
}
"""


def csv(df):
    return df.to_csv(index=False, sep=";", decimal=",").encode("utf-8-sig")


if "papel" not in st.session_state:
    tela_login()
    st.stop()

try:
    veic = pd.DataFrame(sql("select * from frota_veiculos order by placa"))
    alertas = sql("select placa, inicio, fim, km::float8 as km from frota_alertas order by inicio desc")
except Exception:
    st.error("Não consegui ler o banco. Confira o DATABASE_URL nos Secrets e recarregue a página.")
    st.stop()

with st.sidebar:
    if st.button("Sair"):
        st.session_state.clear()
        st.rerun()

if veic.empty:
    st.error("O banco está sem veículos cadastrados.")
    st.stop()
admin = st.session_state.papel == "admin"

resp = dict(zip(veic.placa, veic.responsavel))
veic["atualizado_em"] = pd.to_datetime(veic.atualizado_em)
ref = veic.atualizado_em.max()
veic["horas_sem"] = ((ref - veic.atualizado_em).dt.total_seconds() / 3600).round(1)

st.title("Painel da Frota — CREA-MS")
st.caption(f"Dados até {ref:%d/%m/%Y %H:%M} (não é tempo real)")
# Seletor em vez de st.tabs: o mapa só pode ser desenhado quando está visível. Numa aba escondida ele
# nasce com tamanho zero e o enquadramento vai para o zoom máximo, num ponto vazio.
secoes = ["Veículos", "Alertas de horário", "Mapa"] + (["Administração"] if admin else [])
secao = st.radio("Seção", secoes, horizontal=True, key="secao", label_visibility="collapsed",
                 format_func=lambda x: f"{x} ({len(alertas)})" if x == "Alertas de horário" else x)

if secao == "Veículos":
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

if secao == "Alertas de horário":
    st.info(f"Horário permitido: {INICIO:%H:%M} às {FIM:%H:%M}. Base: deslocamentos de 23/11 a 23/12/2026, "
            "mais o que for colado na Administração. Ignição ligada com o carro parado pode não aparecer.")
    linhas = []
    for a in alertas:
        i, f = a["inicio"], a["fim"]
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

if secao == "Mapa":
    st.caption("Verde: ligado · Vermelho: desligado · Círculo com número: vários carros próximos (clique para separar); metade de cada cor indica ligados e desligados.")
    pontos = veic.dropna(subset=["lat", "lng"])
    mapa = folium.Map(tiles="https://server.arcgisonline.com/ArcGIS/rest/services/World_Street_Map/MapServer/tile/{z}/{y}/{x}", attr="Mapa © Esri")
    grupo = MarkerCluster(icon_create_function=COR_DO_GRUPO,
                          options={"maxClusterRadius": 30, "spiderfyDistanceMultiplier": 2}).add_to(mapa)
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

if secao == "Administração" and admin:
    st.subheader("Atualizar ignição e horário")
    st.caption("Na tela Início do rastreador, role até o fim, Ctrl+A, Ctrl+C e cole aqui. A posição no mapa não muda.")
    texto = st.text_area("Texto copiado", height=150)
    if st.button("Atualizar dados"):
        novos = [n for n in ler_colagem(texto) if n["placa"] in resp]
        for n in novos:
            q = n["atualizado_em"]
            sql("update frota_veiculos set ignicao=%s, atualizado_em=%s where placa=%s", (n["ignicao"], q, n["placa"]))
            if n["ignicao"] == "Ligado" and not (INICIO <= q.time() <= FIM):
                sql("insert into frota_alertas (placa, inicio, fim) values (%s, %s, %s) on conflict (placa, inicio) do nothing",
                    (n["placa"], q, q))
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
            sql("update frota_veiculos set responsavel=%s where placa=%s", (r.responsavel, r.placa))
        st.success(f"{len(mudou)} alteração(ões) salva(s).")
        st.button("Recarregar")
