"""
src/db.py
---------
Modulo CRUD per la gestione delle attività nel database SQLite.
Tutte le funzioni sono pure (tranne quelle di I/O) e sollevano eccezioni
specifiche in caso di errore, mai errori silenziosi.
"""

from __future__ import annotations

import sqlite3
from .turso_db import TursoDatabase, turso_connection
from .cloud_db import CloudDatabase, cloud_connection, postgres_schema
from .operazioni import coordinate_valide
from contextlib import contextmanager
# Cambia questa riga:
# from datetime import datetime
# Con questa:
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator, Optional

# Percorso default del database (relativo alla root del progetto)
DEFAULT_DB_PATH = Path(__file__).resolve().parent.parent / "data" / "attivita.db"


# ============================================================================
# ECCEZIONI CUSTOM
# ============================================================================
class DbError(Exception):
    """Errore generico del database."""


class InvalidStatoVisitaError(DbError):
    """Stato visita non valido."""


# ============================================================================
# COSTANTI
# ============================================================================
STATI_VISITA_VALIDI = ("nuovo", "da_visitare", "visitato", "non_interessa", "cliente", "cestino")


# ============================================================================
# CONNESSIONE
# ============================================================================
@contextmanager
def get_connection(db_path: Path = DEFAULT_DB_PATH) -> Iterator[sqlite3.Connection]:
    """
    Context manager per una connessione SQLite sicura.
    - Apre la connessione
    - Abilita foreign keys
    - Imposta row_factory per dict-like access
    - Commit automatico se nessun errore, rollback altrimenti
    - Chiude sempre la connessione
    """
    if isinstance(db_path, TursoDatabase):
        with turso_connection(db_path) as conn:
            yield conn
        return
    if isinstance(db_path, CloudDatabase):
        with cloud_connection(db_path) as conn:
            yield conn
        return
    db_path = Path(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)

    conn = sqlite3.connect(str(db_path), timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA journal_mode = WAL;")  # migliore concorrenza

    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


# ============================================================================
# LOG OPERAZIONI
# ============================================================================
def _log_operazione(
    conn: sqlite3.Connection,
    operazione: str,
    dettagli: str = "",
) -> None:
    """Inserisce una riga nella tabella log_operazioni."""
    conn.execute(
        "INSERT INTO log_operazioni (operazione, dettagli) VALUES (?, ?)",
        (operazione, dettagli),
    )


# ============================================================================
# CRUD: INSERT / UPSERT
# ============================================================================
def insert_attivita(
    db_path: Path,
    place_id: str,
    nome: str,
    categoria: str,
    comune: str,
    lat: float,
    lng: float,
    indirizzo: Optional[str] = None,
    telefono: Optional[str] = None,
    sito_web: Optional[str] = None,
    rating: Optional[float] = None,
    n_recensioni: Optional[int] = None,
    place_url: Optional[str] = None,
    fonte: str = "manuale",
    *,
    stato_iniziale: str = "da_visitare",
    note_iniziali: str = "",
) -> str:
    """
    Inserisce un'attività. Se l'ID esiste già, aggiorna i campi (UPSERT),
    MA mantiene inalterati: stato_visita, note, data_rilevamento.
    Restituisce il place_id.
    """
    if not place_id or not nome or not categoria or not comune:
        raise DbError("place_id, nome, categoria e comune sono obbligatori")

    if not coordinate_valide(lat, lng):
        raise DbError("Coordinate non valide")
    lat, lng = float(lat), float(lng)

    if stato_iniziale not in STATI_VISITA_VALIDI:
        raise InvalidStatoVisitaError(stato_iniziale)

    with get_connection(db_path) as conn:
        # Cambia questa riga:
        # now = datetime.now(datetime.UTC).isoformat(timespec="seconds")
        # Con questa:
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")

        conn.execute(
            """
            INSERT INTO attivita (
                id, nome, categoria, comune, indirizzo, lat, lng,
                telefono, sito_web, rating, n_recensioni, place_url,
                fonte, data_aggiornamento, stato_visita, note_visita
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                nome           = excluded.nome,
                categoria      = excluded.categoria,
                comune         = excluded.comune,
                indirizzo      = excluded.indirizzo,
                lat            = excluded.lat,
                lng            = excluded.lng,
                telefono       = excluded.telefono,
                sito_web       = excluded.sito_web,
                rating         = excluded.rating,
                n_recensioni   = excluded.n_recensioni,
                place_url      = excluded.place_url,
                fonte          = excluded.fonte,
                data_aggiornamento = excluded.data_aggiornamento
            """,
            (
                place_id, nome, categoria, comune, indirizzo, lat, lng,
                telefono, sito_web, rating, n_recensioni, place_url, fonte, now, stato_iniziale, note_iniziali,
            ),
        )
        _log_operazione(conn, "UPSERT_ATTIVITA", f"id={place_id} nome={nome}")

    return place_id


# ============================================================================
# CRUD: READ
# ============================================================================
def get_attivita_by_id(db_path: Path, place_id: str) -> Optional[dict]:
    """Restituisce un'attività come dict, oppure None se non esiste."""
    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM attivita WHERE id = ?", (place_id,)
        ).fetchone()
    return dict(row) if row else None


def get_all_attivita(db_path: Path) -> list[dict]:
    """Restituisce tutte le attività ordinate per categoria, nome."""
    with get_connection(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM attivita ORDER BY categoria, nome"
        ).fetchall()
    return [dict(r) for r in rows]


def get_attivita_filtrate(
    db_path: Path,
    categoria: Optional[str] = None,
    comune: Optional[str] = None,
    stato_visita: Optional[str] = None,
) -> list[dict]:
    """Restituisce attività filtrate per categoria, comune, stato_visita."""
    if stato_visita and stato_visita not in STATI_VISITA_VALIDI:
        raise InvalidStatoVisitaError(
            f"Stato non valido: {stato_visita}. "
            f"Valori ammessi: {STATI_VISITA_VALIDI}"
        )

    query = "SELECT * FROM attivita WHERE 1=1"
    params: list = []

    if categoria:
        query += " AND categoria = ?"
        params.append(categoria)
    if comune:
        query += " AND comune = ?"
        params.append(comune)
    if stato_visita:
        query += " AND stato_visita = ?"
        params.append(stato_visita)

    query += " ORDER BY categoria, nome"

    with get_connection(db_path) as conn:
        rows = conn.execute(query, params).fetchall()
    return [dict(r) for r in rows]


def count_by_categoria(db_path: Path) -> dict[str, int]:
    """Conta le attività per categoria. Restituisce un dict {categoria: count}."""
    with get_connection(db_path) as conn:
        rows = conn.execute(
            "SELECT categoria, COUNT(*) as n FROM attivita GROUP BY categoria"
        ).fetchall()
    return {r["categoria"]: r["n"] for r in rows}


# ============================================================================
# CRUD: UPDATE STATO VISITA + NOTE
# ============================================================================
def update_stato_visita(
    db_path: Path,
    place_id: str,
    stato_visita: str,
    note: str = "",
) -> bool:
    """
    Aggiorna lo stato di visita e le note di un'attività.
    Restituisce True se l'attività esisteva ed è stata aggiornata, False altrimenti.
    Solleva InvalidStatoVisitaError se lo stato non è valido.
    """
    if stato_visita not in STATI_VISITA_VALIDI:
        raise InvalidStatoVisitaError(
            f"Stato non valido: {stato_visita}. "
            f"Valori ammessi: {STATI_VISITA_VALIDI}"
        )

    with get_connection(db_path) as conn:
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        cursor = conn.execute(
            """
            UPDATE attivita
            SET stato_visita = ?, note_visita = ?, data_aggiornamento = ?
            WHERE id = ?
            """,
            (stato_visita, note, now, place_id),
        )
        if cursor.rowcount > 0:
            _log_operazione(
                conn,
                "UPDATE_STATO",
                f"id={place_id} stato={stato_visita}",
            )
        return cursor.rowcount > 0


# ============================================================================
# CRUD: DELETE (per completezza, usato solo in test o reset)
# ============================================================================
def delete_attivita(db_path: Path, place_id: str) -> bool:
    """Elimina un'attività. Restituisce True se esisteva."""
    with get_connection(db_path) as conn:
        cursor = conn.execute("DELETE FROM attivita WHERE id = ?", (place_id,))
        if cursor.rowcount > 0:
            _log_operazione(conn, "DELETE_ATTIVITA", f"id={place_id}")
        return cursor.rowcount > 0


# ============================================================================
# CRUD: UPDATE CAMPI CRM (per Data Editor di Streamlit)
# ============================================================================
def update_crm_fields(
    db_path: Path,
    place_id: str,
    **kwargs
) -> bool:
    """
    Aggiorna dinamicamente i campi CRM di un'attività.
    Esempio: update_crm_fields(db, "id123", stato_archiviazione="cestino", alert="VIP")
    """
    allowed_fields = {
        "stato_visita", "note_visita", 
        "ultima_chiamata", "prossimo_appuntamento", "alert", "note_interne"
    }
    
    # Filtra solo i campi consentiti per sicurezza
    updates = {k: v for k, v in kwargs.items() if k in allowed_fields}
    if not updates:
        return False

    set_clause = ", ".join([f"{k} = ?" for k in updates.keys()])
    set_clause += ", data_aggiornamento = ?"
    
    params = list(updates.values())
    params.append(datetime.now(timezone.utc).isoformat(timespec="seconds"))
    params.append(place_id)

    with get_connection(db_path) as conn:
        query = f"UPDATE attivita SET {set_clause} WHERE id = ?"
        cursor = conn.execute(query, params)
        
        if cursor.rowcount > 0:
            _log_operazione(conn, "UPDATE_CRM", f"id={place_id} campi={list(updates.keys())}")
        return cursor.rowcount > 0

# ============================================================================
# NUOVE FUNZIONI CRM OPERATIVE
# ============================================================================
def log_chiamata(db_path: Path, place_id: str, esito: str = "effettuata") -> bool:
    """
    Registra una chiamata effettuata oggi.
    Aggiorna il campo 'ultima_chiamata' e scrive un log.
    """
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    with get_connection(db_path) as conn:
        cursor = conn.execute(
            "UPDATE attivita SET ultima_chiamata = ?, data_aggiornamento = ? WHERE id = ?",
            (today, datetime.now(timezone.utc).isoformat(timespec="seconds"), place_id)
        )
        if cursor.rowcount > 0:
            _log_operazione(conn, "CHIAMATA", f"id={place_id} esito={esito}")
        return cursor.rowcount > 0


def update_cliente_dettagli(
    db_path: Path,
    place_id: str,
    stato_visita: str,
    alert: str,
    prossimo_appuntamento: str | None,
    note_visita: str,
    note_interne: str,
) -> bool:
    """Aggiorna tutti i campi operativi di un cliente."""
    if stato_visita not in STATI_VISITA_VALIDI:
        raise InvalidStatoVisitaError(f"Stato non valido: {stato_visita}")

    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    
    if prossimo_appuntamento == "" or prossimo_appuntamento is None:
        prossimo_appuntamento = None
        
    with get_connection(db_path) as conn:
        cursor = conn.execute(
            """
            UPDATE attivita SET
                stato_visita = ?,
                alert = ?,
                prossimo_appuntamento = ?,
                note_visita = ?,
                note_interne = ?,
                data_aggiornamento = ?
            WHERE id = ?
            """,
            (stato_visita, alert or "", prossimo_appuntamento, note_visita or "", note_interne or "", now, place_id)
        )
        if cursor.rowcount > 0:
            _log_operazione(conn, "UPDATE_CLIENTE", f"id={place_id} stato={stato_visita}")
        return cursor.rowcount > 0


def delete_attivita_permanently(db_path: Path, place_id: str) -> bool:
    """Elimina fisicamente un record dal database (azione irreversibile)."""
    with get_connection(db_path) as conn:
        cursor = conn.execute("DELETE FROM attivita WHERE id = ?", (place_id,))
        if cursor.rowcount > 0:
            _log_operazione(conn, "DELETE_PERMANENTE", f"id={place_id}")
        return cursor.rowcount > 0

def reset_db(db_path: Path) -> None:
    """
    SVUOTA completamente le tabelle attivita e log_operazioni.
    DA USARE SOLO NEI TEST. Non chiamare in produzione.
    """
    with get_connection(db_path) as conn:
        conn.execute("DELETE FROM attivita;")
        conn.execute("DELETE FROM log_operazioni;")

SCHEMA_CRM = "CREATE TABLE IF NOT EXISTS attivita (\n    id                  TEXT PRIMARY KEY,\n    nome                TEXT NOT NULL,\n    categoria           TEXT NOT NULL,\n    comune              TEXT NOT NULL,\n    indirizzo           TEXT,\n    lat                 REAL NOT NULL,\n    lng                 REAL NOT NULL,\n    telefono            TEXT,\n    sito_web            TEXT,\n    rating              REAL,\n    n_recensioni        INTEGER,\n    place_url           TEXT,\n    fonte               TEXT NOT NULL DEFAULT 'manuale'\n                        CHECK (fonte IN ('dummy','api','csv','manuale')),\n    stato_visita        TEXT NOT NULL DEFAULT 'da_visitare' \n                        CHECK (stato_visita IN ('nuovo','da_visitare','visitato','non_interessa','cliente','cestino')),\n    note_visita         TEXT DEFAULT '',\n    ultima_chiamata     DATE,\n    prossimo_appuntamento DATETIME,\n    alert               TEXT DEFAULT '',\n    note_interne        TEXT DEFAULT '',\n    data_rilevamento    TEXT NOT NULL DEFAULT (date('now')),\n    data_aggiornamento  TEXT NOT NULL DEFAULT (datetime('now'))\n);\nCREATE TABLE IF NOT EXISTS log_operazioni (\n    id          INTEGER PRIMARY KEY AUTOINCREMENT,\n    ts          TEXT NOT NULL DEFAULT (datetime('now')),\n    operazione  TEXT NOT NULL,\n    dettagli    TEXT\n);"

def initialize_db(db_path: Path = DEFAULT_DB_PATH) -> None:
    """Create missing tables without deleting existing records."""
    with get_connection(db_path) as conn:
        conn.executescript(postgres_schema(SCHEMA_CRM) if isinstance(db_path, CloudDatabase) else SCHEMA_CRM)
        conn.execute("CREATE INDEX IF NOT EXISTS idx_stato ON attivita(stato_visita)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_fonte ON attivita(fonte)")
