"""
src/app.py
CRM Operativo Completo: Inserimento manuale + Import CSV con template.
"""
import streamlit as st
import pandas as pd
import folium
from streamlit_folium import st_folium
from pathlib import Path
import numpy as np
import io
import csv
import hmac
import os
from uuid import uuid4
from html import escape
from datetime import datetime, timedelta

import sys
sys.path.append(str(Path(__file__).resolve().parent.parent))
from src.db import (
    get_all_attivita, insert_attivita, delete_attivita, 
    log_chiamata, update_cliente_dettagli, DEFAULT_DB_PATH, initialize_db, SCHEMA_CRM
)

from src.operazioni import coordinate_valide, chiave_csv

st.set_page_config(page_title="CRM Attività BA", page_icon="💼", layout="wide")
# Cloud mode is explicit and fail-closed; no temporary SQLite fallback.
try:
    cloud = st.secrets.get("deployment", {})
except FileNotFoundError:
    cloud = {}
if cloud.get("mode") == "cloud" or os.getenv("GESTIONALE_CLOUD") == "1":
    from src.turso_db import TursoDatabase
    turso = st.secrets.get("turso", {})
    dsn = turso.get("database_url", "")
    token = turso.get("auth_token", "")
    password = cloud.get("password", "")
    if not dsn or not token or not password or len(password) < 16:
        st.error("Configurazione cloud incompleta.")
        st.stop()
    if not st.session_state.get("accesso_autorizzato", False):
        with st.form("accesso_gestionale"):
            entered = st.text_input("Password", type="password")
            if st.form_submit_button("Accedi"):
                if hmac.compare_digest(entered.encode(), password.encode()):
                    st.session_state.accesso_autorizzato = True
                    st.rerun()
                else:
                    st.error("Password non valida.")
        st.stop()
    if st.sidebar.button("Esci"):
        st.session_state.clear()
        st.rerun()
    try:
        DEFAULT_DB_PATH = TursoDatabase(dsn, token)
    except ValueError:
        st.error("Configurazione Turso non valida.")
        st.stop()
try:
    initialize_db(DEFAULT_DB_PATH)
except Exception:
    st.error("Database non disponibile. Nessun dato modificato dall'interfaccia.")
    st.stop()

# ----------------------------------------------------------------------------
# COSTANTI
# ----------------------------------------------------------------------------
CATEGORIE_VALIDE = ["bar", "pasticcerie", "gelaterie", "panifici", "ristoranti", 
                    "pizzerie", "hotel_bb", "lidi", "sale_ricevimento", "creperie", "jogurterie"]
COMUNI_VALIDI = ["Monopoli", "Polignano a Mare"]

# ----------------------------------------------------------------------------
# STATO SESSIONE
# ----------------------------------------------------------------------------
if "selected_cliente" not in st.session_state:
    st.session_state.selected_cliente = None

def open_scheda(place_id):
    st.session_state.selected_cliente = place_id

def close_scheda():
    st.session_state.selected_cliente = None

# ----------------------------------------------------------------------------
# FUNZIONI
# ----------------------------------------------------------------------------
def haversine(lat1, lon1, lat2, lon2):
    R = 6371
    dlat = np.radians(lat2 - lat1)
    dlon = np.radians(lon2 - lon1)
    a = np.sin(dlat/2)**2 + np.cos(np.radians(lat1)) * np.cos(np.radians(lat2)) * np.sin(dlon/2)**2
    c = 2 * np.arcsin(np.sqrt(a))
    return R * c

def load_data():
    data = get_all_attivita(DEFAULT_DB_PATH)
    if data:
        return pd.DataFrame(data)
    from src.db import get_connection
    with get_connection(DEFAULT_DB_PATH) as conn:
        cursor = conn.execute("SELECT * FROM attivita WHERE 1=0")
        return pd.DataFrame(columns=[col[0] for col in cursor.description])

def genera_id_manuale():
    """Genera un ID univoco per inserimenti manuali."""
    return f"manuale_{uuid4().hex}"

# ----------------------------------------------------------------------------
# HEADER
# ----------------------------------------------------------------------------
st.title("💼 CRM Gestionale Attività")
st.markdown("**Monopoli & Polignano a Mare** | Flusso: Nuovi ➔ Prospect ➔ Cliente / Cestino")

# ----------------------------------------------------------------------------
# SCHEDA CLIENTE (invariata)
# ----------------------------------------------------------------------------
if st.session_state.selected_cliente:
    df_all = load_data()
    cliente = df_all[df_all["id"] == st.session_state.selected_cliente]
    
    if not cliente.empty:
        c = cliente.iloc[0]
        st.markdown("---")
        st.subheader(f"📋 Scheda: {c['nome']}")
        
        col_btn_back, col_btn_call = st.columns([1, 2])
        with col_btn_back:
            if st.button("⬅️ Torna alla lista", type="primary"):
                close_scheda()
                st.rerun()
        with col_btn_call:
            if st.button("📞 Registra Chiamata Effettuata OGGI", type="secondary"):
                if log_chiamata(DEFAULT_DB_PATH, c["id"]):
                    st.success("✅ Chiamata registrata!")
                    st.cache_data.clear()
                    st.rerun()
        
        st.markdown("---")
        
        with st.form("form_scheda_cliente", clear_on_submit=False):
            col1, col2 = st.columns(2)
            with col1:
                st.markdown("**Dati Commerciali**")
                st.write(f"📍 *Indirizzo:* {c['indirizzo'] or 'N/D'}")
                st.write(f"📞 *Telefono:* {c['telefono'] or 'N/D'}")
                st.write(f"🌐 *Web:* {c['sito_web'] or 'N/D'}")
                st.write(f"⭐ *Rating:* {c['rating'] or 'N/D'} ({c['n_recensioni'] or 0} rec.)")
                
                st.markdown("**Stato Operativo**")
                stati_map = {
                    "🆕 NUOVO (da revisionare)": "nuovo",
                    "🎯 PROSPECT (Da Visitare)": "da_visitare",
                    "✅ Visitato": "visitato",
                    "🤝 CLIENTE": "cliente",
                    "🗑️ CESTINO": "cestino",
                    "❌ Non Interessa": "non_interessa"
                }
                current_ui_stato = next((k for k, v in stati_map.items() if v == c["stato_visita"]), "🎯 PROSPECT (Da Visitare)")
                new_ui_stato = st.selectbox("Stato Attuale", options=list(stati_map.keys()), index=list(stati_map.keys()).index(current_ui_stato))
                new_alert = st.text_input("⚠️ Alert (es. VIP, Scadenza)", value=c["alert"] or "")
                
            with col2:
                st.markdown("**Attività e Pianificazione**")
                st.write(f"📅 *Ultima chiamata:* {c['ultima_chiamata'] or 'Mai'}")
                
                default_date = None
                raw_date = c["prossimo_appuntamento"]
                if pd.notna(raw_date) and str(raw_date).strip() != "" and str(raw_date).lower() != "nat":
                    try:
                        default_date = pd.to_datetime(raw_date).date()
                    except Exception:
                        default_date = None
                        
                new_appuntamento_date = st.date_input(
                    "📆 Prossimo Appuntamento",
                    value=default_date,
                    min_value=min(datetime.now().date(), default_date) if default_date else datetime.now().date()
                )
                
                st.markdown("**Note**")
                new_note_visita = st.text_area("Note Visita", value=c["note_visita"] or "", height=70)
                new_note_interne = st.text_area("🔒 Note Interne", value=c["note_interne"] or "", height=70)
                
            submitted = st.form_submit_button("💾 Salva Modifiche Cliente", type="primary", width='stretch')
            
            if submitted:
                try:
                    db_stato = stati_map[new_ui_stato]
                    app_str = new_appuntamento_date.strftime("%Y-%m-%d") if new_appuntamento_date else None
                    
                    saved = update_cliente_dettagli(
                        db_path=DEFAULT_DB_PATH,
                        place_id=c["id"],
                        stato_visita=db_stato,
                        alert=new_alert,
                        prossimo_appuntamento=app_str,
                        note_visita=new_note_visita,
                        note_interne=new_note_interne,
                    )
                    if not saved:
                        st.error("Attività non più presente.")
                        st.stop()
                    st.success("✅ Cliente aggiornato con successo!")
                    st.cache_data.clear()
                    st.rerun()
                except Exception as e:
                    st.error(f"Errore salvataggio: {e}")
                    
        st.markdown("---")
        with st.expander("⚠️ Zona Pericolosa: Eliminazione Definitiva"):
            st.warning("Questo rimuove fisicamente il record. Usa 'Cestino' per nasconderlo.")
            if st.button("🗑️ ELIMINA PER SEMPRE DAL DATABASE", type="secondary"):
                if delete_attivita(DEFAULT_DB_PATH, c["id"]):
                    st.success("Eliminato definitivamente.")
                    close_scheda()
                    st.cache_data.clear()
                    st.rerun()
        st.stop()

# ----------------------------------------------------------------------------
# SIDEBAR: FILTRI
# ----------------------------------------------------------------------------
df_all = load_data()

st.sidebar.header("🔍 Filtri Globali")
search_term = st.sidebar.text_input("🔎 Ricerca globale", "")
filtro_comune = st.sidebar.selectbox("Comune", ["Tutti"] + COMUNI_VALIDI)
filtro_categoria = st.sidebar.selectbox("Categoria", ["Tutte"] + CATEGORIE_VALIDE)

st.sidebar.markdown("---")
st.sidebar.subheader("📍 Geolocalizzazione")
use_geo = st.sidebar.checkbox("Filtro raggio (km)")
if use_geo:
    ref_lat = st.sidebar.number_input("Lat. riferimento", value=40.9525, format="%.6f")
    ref_lng = st.sidebar.number_input("Lng. riferimento", value=17.3013, format="%.6f")
    max_km = st.sidebar.slider("Raggio max (km)", 1, 20, 5)

# Applicazione filtri
df = df_all.copy()
if filtro_comune != "Tutti": df = df[df["comune"] == filtro_comune]
if filtro_categoria != "Tutte": df = df[df["categoria"] == filtro_categoria]
if search_term:
    mask = df.astype(str).apply(lambda x: x.str.contains(search_term, case=False, na=False, regex=False)).any(axis=1)
    df = df[mask]
if use_geo and not df.empty:
    df = df[df.apply(lambda row: coordinate_valide(row["lat"], row["lng"]), axis=1)].copy()
if use_geo and not df.empty:
    df['distanza_km'] = df.apply(lambda row: haversine(ref_lat, ref_lng, row['lat'], row['lng']), axis=1)
    df = df[df['distanza_km'] <= max_km].sort_values('distanza_km')

# ----------------------------------------------------------------------------
# HELPER LISTA
# ----------------------------------------------------------------------------
def render_lista(df_view, empty_msg):
    if df_view.empty:
        st.info(empty_msg)
        return
    for _, row in df_view.iterrows():
        with st.container(border=True):
            c1, c2, c3 = st.columns([3, 2, 1])
            with c1:
                st.markdown(f"**{row['nome']}** - *{row['comune']}*")
                st.caption(f"{row['categoria']} | 📞 {row['telefono'] or 'N/D'}")
            with c2:
                if row['alert']:
                    st.warning(f"⚠️ {row['alert']}")
                if row['ultima_chiamata']:
                    st.caption(f"📞 Ultima chiamata: {row['ultima_chiamata']}")
            with c3:
                if st.button("📝 Apri Scheda", key=f"open_{row['id']}"):
                    open_scheda(row["id"])
                    st.rerun()

# ----------------------------------------------------------------------------
# MAIN: TABS
# ----------------------------------------------------------------------------
tab_prospect, tab_nuovi, tab_clienti, tab_cestino, tab_agenda, tab_mappa, tab_stampa, tab_inserisci = st.tabs([
    "🎯 Prospect", "🆕 Nuovi Prospect", "🤝 Clienti", "🗑️ Cestino", "📅 Agenda", "🗺️ Mappa", "🖨️ Stampa", "➕ Inserisci"
])

# --- TAB 1-6: invariati ---
with tab_prospect:
    st.subheader("🎯 Prospect (pronti per il contatto)")
    st.caption("Qui trovi TUTTI i prospect validati.")
    df_prospect = df[df["stato_visita"].isin(["da_visitare", "visitato"])].copy()
    render_lista(df_prospect, "Nessun prospect con i filtri attuali.")

with tab_nuovi:
    st.subheader("🆕 Nuovi Prospect (coda di ingresso)")
    st.caption("Qui finiscono i prospect appena importati. Aprili e spostali in 'Prospect', 'Cliente' o 'Cestino'.")
    df_nuovi = df[df["stato_visita"] == "nuovo"].copy()
    render_lista(df_nuovi, "Nessun nuovo prospect in coda. Vai nella tab '➕ Inserisci' per aggiungerne.")

with tab_clienti:
    st.subheader("🤝 Portfolio Clienti")
    df_clienti = df[df["stato_visita"] == "cliente"].copy()
    render_lista(df_clienti, "Nessun cliente attivo.")

with tab_cestino:
    st.subheader("🗑️ Cestino (Recuperabili)")
    df_cestino = df[df["stato_visita"] == "cestino"].copy()
    render_lista(df_cestino, "Il cestino è vuoto.")
    with st.expander("Non interessati (recuperabili)"):
        render_lista(df[df["stato_visita"] == "non_interessa"], "Nessuna attività non interessata.")

with tab_agenda:
    st.subheader("Agenda e Scadenze")
    if df.empty:
        st.info("Nessun dato.")
    else:
        today_dt = pd.Timestamp(datetime.now().replace(hour=0, minute=0, second=0, microsecond=0))
        next_week_dt = today_dt + pd.Timedelta(days=7)
        df_temp = df[~df["stato_visita"].isin(["cestino", "non_interessa"])].copy()
        df_temp['prossimo_appuntamento_dt'] = pd.to_datetime(df_temp['prossimo_appuntamento'], errors='coerce')
        df_con_data = df_temp[df_temp['prossimo_appuntamento_dt'].notna()]
        df_scaduti = df_con_data[df_con_data['prossimo_appuntamento_dt'] < today_dt]
        df_prossimi = df_con_data[(df_con_data['prossimo_appuntamento_dt'] >= today_dt) & (df_con_data['prossimo_appuntamento_dt'] <= next_week_dt)]
        
        col1, col2 = st.columns(2)
        with col1:
            st.metric("🔴 Appuntamenti Scaduti", len(df_scaduti))
            if not df_scaduti.empty:
                for _, row in df_scaduti.iterrows():
                    st.error(f"**{row['nome']}** - Scaduto il {row['prossimo_appuntamento_dt'].strftime('%d/%m/%Y')}")
                    if st.button("Apri", key=f"scad_{row['id']}"):
                        open_scheda(row["id"]); st.rerun()
        with col2:
            st.metric("📆 Prossimi 7 Giorni", len(df_prossimi))
            if not df_prossimi.empty:
                for _, row in df_prossimi.sort_values('prossimo_appuntamento_dt').iterrows():
                    st.warning(f"**{row['prossimo_appuntamento_dt'].strftime('%d/%m %H:%M')}** - {row['nome']}")
                    if st.button("Apri", key=f"pros_{row['id']}"):
                        open_scheda(row["id"]); st.rerun()

with tab_mappa:
    st.subheader("Mappa Generale")
    df_mappa = df[df["stato_visita"] != "cestino"].copy()
    if not df_mappa.empty:
        df_mappa = df_mappa[df_mappa.apply(lambda row: coordinate_valide(row["lat"], row["lng"]), axis=1)].copy()
    if df_mappa.empty:
        st.info("Nessun dato.")
    else:
        center_lat, center_lng = df_mappa["lat"].mean(), df_mappa["lng"].mean()
        m = folium.Map(location=[center_lat, center_lng], zoom_start=12, tiles="OpenStreetMap")
        color_map = {"nuovo": "orange", "da_visitare": "gray", "visitato": "blue", "non_interessa": "red", "cliente": "green", "cestino": "black"}
        for _, row in df_mappa.iterrows():
            popup = f"<b>{escape(str(row['nome']))}</b><br>{escape(str(row['indirizzo'] or 'N/D'))}<br>📞 {escape(str(row['telefono'] or 'N/D'))}"
            folium.Marker(
                location=[row["lat"], row["lng"]],
                popup=folium.Popup(popup, max_width=250),
                icon=folium.Icon(color=color_map.get(row["stato_visita"], "gray"))
            ).add_to(m)
        st_folium(m, use_container_width=True, height=500)

with tab_stampa:
    st.subheader("🖨️ Stampa Tabellare")
    if df.empty:
        st.warning("Nessun dato da stampare.")
    else:
        df_print = df.sort_values(["categoria", "nome"]).copy()
        stato_label = {
            "nuovo": "🆕 NUOVO", "da_visitare": "🎯 PROSPECT", "visitato": "✅ VISITATO",
            "cliente": "🤝 CLIENTE", "cestino": "🗑️ CESTINO", "non_interessa": "❌ NON INTERESSA"
        }
        html = """
<!DOCTYPE html><html lang="it"><head><meta charset="UTF-8"><title>Elenco Attività</title>
<style>
@page { size: A4; margin: 15mm; }
body { font-family: Arial, sans-serif; font-size: 10pt; padding: 15px; }
h1 { text-align: center; color: #1a5490; font-size: 18pt; border-bottom: 2px solid #1a5490; padding-bottom: 8px; }
.subtitle { text-align: center; color: #666; margin-bottom: 15px; }
.meta { font-size: 9pt; color: #555; text-align: right; margin-bottom: 15px; }
table { width: 100%; border-collapse: collapse; page-break-inside: auto; }
tr { page-break-inside: avoid; page-break-after: auto; }
thead { background-color: #1a5490; color: white; }
th { padding: 6px 4px; text-align: left; font-size: 9pt; border: 1px solid #1a5490; }
td { padding: 5px 4px; border: 1px solid #ccc; vertical-align: top; font-size: 9pt; }
tbody tr:nth-child(even) { background-color: #f7f9fc; }
.nome { font-weight: bold; color: #1a5490; }
.note { font-size: 8pt; max-width: 200px; word-wrap: break-word; }
.print-btn { display: block; margin: 20px auto; padding: 10px 25px; background: #1a5490; color: white; border: none; border-radius: 5px; font-size: 12pt; cursor: pointer; }
@media print { .print-btn { display: none; } body { padding: 0; } }
</style></head><body>
<h1>Elenco Attività Commerciali</h1>
<div class="subtitle">Monopoli &amp; Polignano a Mare - CRM</div>
<div class="meta">Stampato il: """ + datetime.now().strftime("%d/%m/%Y %H:%M") + f""" | Record: {len(df_print)}</div>
<table><thead><tr>
<th>#</th><th>Nome</th><th>Cat.</th><th>Comune</th><th>Indirizzo</th><th>Tel.</th><th>Web</th><th>Stato</th><th>Alert</th><th>Ult.Chiam.</th><th>Pross.App.</th><th>Note</th>
</tr></thead><tbody>
"""
        for idx, (_, row) in enumerate(df_print.iterrows(), start=1):
            html += f"""<tr>
<td>{idx}</td><td class="nome">{escape(str(row['nome']))}</td><td>{escape(str(row['categoria']))}</td><td>{escape(str(row['comune']))}</td>
<td>{escape(str(row['indirizzo'] or ''))}</td><td>{escape(str(row['telefono'] or ''))}</td><td>{escape(str(row['sito_web'] or ''))}</td>
<td>{escape(str(stato_label.get(row['stato_visita'], row['stato_visita'])))}</td><td>{escape(str(row['alert'] or ''))}</td>
<td>{escape(str(row['ultima_chiamata'] or ''))}</td><td>{escape(str(row['prossimo_appuntamento'] or ''))}</td>
<td class="note">{escape(str(row['note_visita'] or ''))}</td>
</tr>"""
        html += "</tbody></table><button class='print-btn' onclick='window.print()'>🖨️ Stampa / Salva PDF</button></body></html>"
        
        st.dataframe(df_print, hide_index=True, width='stretch')
        st.download_button("📥 Scarica HTML Stampabile", data=html,
                          file_name=f"elenco_{datetime.now().strftime('%Y%m%d_%H%M')}.html",
                          mime="text/html", type="primary")

# ============================================================================
# --- TAB 8: INSERISCI (NUOVA!) ---
# ============================================================================
with tab_inserisci:
    st.subheader("➕ Inserisci Nuovi Prospect")
    st.info("Tutti i dati inseriti qui andranno nella tab **'🆕 Nuovi Prospect'** con stato iniziale 'NUOVO'. Dovrai poi aprirli e spostarli in Prospect/Cliente/Cestino.")
    
    tab_manuale, tab_csv = st.tabs(["✍️ Inserimento Manuale", "📊 Import da CSV"])
    
    # ------------------------------------------------------------------------
    # SUB-TAB 1: INSERIMENTO MANUALE
    # ------------------------------------------------------------------------
    with tab_manuale:
        st.markdown("### ✍️ Aggiungi un prospect manualmente")
        with st.form("form_nuovo_prospect", clear_on_submit=True):
            col1, col2 = st.columns(2)
            with col1:
                nome = st.text_input("Nome Attività *", placeholder="es. Bar Sport")
                categoria = st.selectbox("Categoria *", CATEGORIE_VALIDE)
                comune = st.selectbox("Comune *", COMUNI_VALIDI)
                indirizzo = st.text_input("Indirizzo", placeholder="es. Via Roma, 1")
            with col2:
                telefono = st.text_input("Telefono", placeholder="es. 0801234567")
                sito_web = st.text_input("Sito Web", placeholder="es. http://...")
                lat = st.number_input("Latitudine *", format="%.6f", value=40.9525)
                lng = st.number_input("Longitudine *", format="%.6f", value=17.3013)
            
            note_iniziali = st.text_area("Note iniziali (opzionale)", height=80)
            
            submitted_manuale = st.form_submit_button("➕ Inserisci Nuovo Prospect", type="primary", width='stretch')
            
            if submitted_manuale:
                if not nome.strip() or not categoria or not comune:
                    st.error("❌ Compila i campi obbligatori: Nome, Categoria, Comune.")
                elif not coordinate_valide(lat, lng):
                    st.error("Coordinate non valide.")
                else:
                    try:
                        new_id = genera_id_manuale()
                        insert_attivita(
                            db_path=DEFAULT_DB_PATH,
                            place_id=new_id,
                            nome=nome.strip(),
                            categoria=categoria,
                            comune=comune,
                            lat=float(lat),
                            lng=float(lng),
                            indirizzo=indirizzo.strip() if indirizzo else None,
                            telefono=telefono.strip() if telefono else None,
                            sito_web=sito_web.strip() if sito_web else None,
                            fonte="manuale",
                            stato_iniziale="nuovo",
                            note_iniziali=note_iniziali.strip() if note_iniziali else "",
                        )

                        st.success(f"✅ Prospect '{nome}' inserito! Lo trovi nella tab '🆕 Nuovi Prospect'.")
                        st.cache_data.clear()
                    except Exception as e:
                        st.error(f"❌ Errore durante l'inserimento: {e}")
    
    # ------------------------------------------------------------------------
    # SUB-TAB 2: IMPORT CSV
    # ------------------------------------------------------------------------
    with tab_csv:
        st.markdown("### 📊 Importa prospect da file CSV")
        
        # STEP 1: Scarica il template
        st.markdown("**STEP 1: Scarica il modello e compilalo**")
        st.caption("Il file CSV deve avere ESATTAMENTE queste colonne. Le colonne con * sono obbligatorie.")
        
        # Genera template CSV
        template_buffer = io.StringIO()
        writer = csv.writer(template_buffer)
        writer.writerow([
            "nome*", "categoria*", "comune*", "indirizzo", "telefono", 
            "sito_web", "latitudine*", "longitudine*", "note_iniziali"
        ])
        # Righe di esempio
        writer.writerow(["Bar Sport", "bar", "Monopoli", "Via Roma, 1", "0801234567", "http://barsport.it", "40.9525", "17.3013", "Titolare simpatico"])
        writer.writerow(["Pizzeria Bella Napoli", "pizzerie", "Polignano a Mare", "Via Napoli, 5", "0809876543", "", "40.9947", "17.2188", ""])
        template_data = template_buffer.getvalue()
        
        col_t1, col_t2 = st.columns([2, 1])
        with col_t1:
            st.download_button(
                "📥 Scarica Modello CSV (template)",
                data=template_data,
                file_name="modello_nuovi_prospect.csv",
                mime="text/csv",
                type="secondary"
            )
        with col_t2:
            st.caption("💡 Aprilo con Excel o un editor di testo, compilalo e salvalo come CSV.")
        
        # Mostra le categorie valide
        with st.expander("📋 Categorie e Comuni validi"):
            st.write("**Categorie valide:** " + ", ".join(CATEGORIE_VALIDE))
            st.write("**Comuni validi:** " + ", ".join(COMUNI_VALIDI))
        
        st.markdown("---")
        
        # STEP 2: Upload del CSV compilato
        st.markdown("**STEP 2: Carica il CSV compilato**")
        uploaded_file = st.file_uploader("Seleziona il file CSV", type=["csv"])
        
        if uploaded_file is not None:
            try:
                # Leggi il CSV
                df_csv = pd.read_csv(uploaded_file, encoding='utf-8-sig', dtype=str, keep_default_na=False, sep=None, engine='python')
                
                # Normalizza nomi colonne (rimuovi spazi e asterischi)
                df_csv.columns = [c.strip().replace("*", "").lower() for c in df_csv.columns]
                
                # Mapping nomi colonne italiani -> interni
                mapping_colonne = {
                    "nome": "nome",
                    "categoria": "categoria",
                    "comune": "comune",
                    "indirizzo": "indirizzo",
                    "telefono": "telefono",
                    "sito_web": "sito_web",
                    "latitudine": "lat",
                    "longitudine": "lng",
                    "note_iniziali": "note_visita"
                }
                
                # Verifica colonne obbligatorie
                colonne_obbligatorie = ["nome", "categoria", "comune", "latitudine", "longitudine"]
                colonne_mancanti = [c for c in colonne_obbligatorie if c not in df_csv.columns]
                
                if colonne_mancanti:
                    st.error(f"❌ Colonne obbligatorie mancanti nel CSV: {', '.join(colonne_mancanti)}")
                    st.write("Colonne trovate:", list(df_csv.columns))
                else:
                    # Rinomina colonne
                    df_csv = df_csv.rename(columns=mapping_colonne)
                    
                    # Validazione riga per riga
                    risultati = {"ok": [], "errori": []}
                    
                    for idx, row in df_csv.iterrows():
                        riga_num = idx + 2  # +2 perché riga 1 è l'header
                        errori_riga = []
                        
                        # Validazione nome
                        if pd.isna(row.get("nome")) or str(row["nome"]).strip() == "":
                            errori_riga.append("nome vuoto")
                        
                        # Validazione categoria
                        cat = str(row.get("categoria", "")).strip().lower()
                        if cat not in CATEGORIE_VALIDE:
                            errori_riga.append(f"categoria '{cat}' non valida")
                        
                        # Validazione comune
                        com = str(row.get("comune", "")).strip()
                        if com not in COMUNI_VALIDI:
                            errori_riga.append(f"comune '{com}' non valido (usa 'Monopoli' o 'Polignano a Mare')")
                        
                        # Validazione coordinate
                        try:
                            lat_val = float(row.get("lat", ""))
                            lng_val = float(row.get("lng", ""))
                            if not (-90 <= lat_val <= 90) or not (-180 <= lng_val <= 180):
                                errori_riga.append("coordinate fuori range")
                        except (ValueError, TypeError):
                            errori_riga.append("coordinate non numeriche")
                            lat_val = lng_val = None
                        
                        if errori_riga:
                            risultati["errori"].append({
                                "riga": riga_num,
                                "nome": row.get("nome", "?"),
                                "errori": "; ".join(errori_riga)
                            })
                        else:
                            risultati["ok"].append({
                                "nome": str(row["nome"]).strip(),
                                "categoria": cat,
                                "comune": com,
                                "indirizzo": str(row.get("indirizzo", "")).strip() or None,
                                "telefono": str(row.get("telefono", "")).strip() or None,
                                "sito_web": str(row.get("sito_web", "")).strip() or None,
                                "lat": lat_val,
                                "lng": lng_val,
                                "note_visita": str(row.get("note_visita", "")).strip() or ""
                            })
                    
                    # Mostra anteprima
                    st.markdown(f"**Anteprima:** {len(df_csv)} righe nel file → **{len(risultati['ok'])}** valide, **{len(risultati['errori'])}** con errori")
                    
                    if risultati["ok"]:
                        st.dataframe(pd.DataFrame(risultati["ok"]).head(10), width='stretch')
                        if len(risultati["ok"]) > 10:
                            st.caption(f"... e altre {len(risultati['ok'])-10} righe")
                    
                    if risultati["errori"]:
                        st.warning("**Righe scartate:**")
                        st.dataframe(pd.DataFrame(risultati["errori"]), width='stretch')
                    
                    # Bottone di importazione definitiva
                    if risultati["ok"]:
                        st.markdown("---")
                        if st.button(f"✅ Importa {len(risultati['ok'])} prospect validi", type="primary", width='stretch'):
                            importati = 0
                            duplicati = 0
                            presenti = {chiave_csv(r) for r in get_all_attivita(DEFAULT_DB_PATH)} - {None}
                            errori_db = []
                            for r in risultati["ok"]:
                                try:
                                    chiave = chiave_csv(r)
                                    if chiave is not None and chiave in presenti:
                                        duplicati += 1
                                        continue
                                    new_id = genera_id_manuale()
                                    insert_attivita(
                                        db_path=DEFAULT_DB_PATH,
                                        place_id=new_id,
                                        nome=r["nome"],
                                        categoria=r["categoria"],
                                        comune=r["comune"],
                                        lat=r["lat"],
                                        lng=r["lng"],
                                        indirizzo=r["indirizzo"],
                                        telefono=r["telefono"],
                                        sito_web=r["sito_web"],
                                        fonte="csv",
                                        stato_iniziale="nuovo",
                                        note_iniziali=r["note_visita"],
                                    )
                                    importati += 1
                                    if chiave is not None:
                                        presenti.add(chiave)
                                except Exception as e:
                                    errori_db.append(f"{r['nome']}: {e}")
                            
                            st.success(f"✅ Importati {importati} prospect! Li trovi nella tab '🆕 Nuovi Prospect'.")
                            if duplicati:
                                st.info(f"Duplicati esatti non importati: {duplicati}")
                            if errori_db:
                                st.warning(f"⚠️ {len(errori_db)} righe hanno dato errori DB:")
                                for err in errori_db:
                                    st.write(f"- {err}")
                            st.cache_data.clear()
                            
            except Exception as e:
                st.error(f"❌ Errore nella lettura del file CSV: {e}")
                st.info("Assicurati che il file sia un CSV valido con encoding UTF-8.")