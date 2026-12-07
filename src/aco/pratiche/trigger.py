# SPDX-License-Identifier: AGPL-3.0-or-later
"""Trigger e viste di 01 per le tabelle di dominio, per tabella.

Un registro unico serve due volte: la migrazione 0002 li crea, e ``ricrea(tabella)``
``sospesi(tabella)`` li toglie e li rimette intorno a una migrazione che ricrea la
tabella (01 MIG-R03, CA-07).
"""
import re
from contextlib import contextmanager

from aco.pratiche.transizioni import sql_trigger_transizione

_IN_CAMPAGNA_PUBBLICA = """EXISTS (SELECT 1 FROM campagna c WHERE c.pubblica = 1 AND c.id = coalesce({campagna},
  (SELECT p.campagna_id FROM pratica p WHERE p.id = {pratica})))"""

TRIGGER: dict[str, dict[str, str]] = {
    "rappresentanza": {
        # RICH-R01
        "trg_rappresentanza_tipi": """
CREATE TRIGGER trg_rappresentanza_tipi BEFORE INSERT ON rappresentanza
WHEN (SELECT tipo FROM richiedente WHERE id = NEW.persona_fisica_id) IS NOT 'persona_fisica'
  OR (SELECT tipo FROM richiedente WHERE id = NEW.persona_giuridica_id) IS NOT 'persona_giuridica'
BEGIN SELECT RAISE(ABORT, 'RAPPRESENTANZA_TIPI'); END;""",
        "trg_rappresentanza_tipi_agg": """
CREATE TRIGGER trg_rappresentanza_tipi_agg BEFORE UPDATE OF persona_fisica_id, persona_giuridica_id ON rappresentanza
WHEN (SELECT tipo FROM richiedente WHERE id = NEW.persona_fisica_id) IS NOT 'persona_fisica'
  OR (SELECT tipo FROM richiedente WHERE id = NEW.persona_giuridica_id) IS NOT 'persona_giuridica'
BEGIN SELECT RAISE(ABORT, 'RAPPRESENTANZA_TIPI'); END;""",
    },
    "richiedente": {
        # RICH-R01: il tipo non cambia, altrimenti una rappresentanza diventerebbe incoerente
        "trg_richiedente_tipo_immutabile": """
CREATE TRIGGER trg_richiedente_tipo_immutabile BEFORE UPDATE OF tipo ON richiedente
WHEN NEW.tipo IS NOT OLD.tipo
BEGIN SELECT RAISE(ABORT, 'RICHIEDENTE_TIPO_IMMUTABILE'); END;""",
    },
    "template_versione": {
        # TPL-R01
        "trg_template_versione_immutabile": """
CREATE TRIGGER trg_template_versione_immutabile BEFORE UPDATE ON template_versione
WHEN OLD.approvato_il IS NOT NULL
BEGIN SELECT RAISE(ABORT, 'TEMPLATE_APPROVATO_IMMUTABILE'); END;""",
    },
    "schema_estrazione_versione": {
        # 20 ANR-R11: una versione dello schema di estrazione non cambia mai; se ne crea una nuova
        "trg_schema_estrazione_versione_immutabile": """
CREATE TRIGGER trg_schema_estrazione_versione_immutabile BEFORE UPDATE ON schema_estrazione_versione
BEGIN SELECT RAISE(ABORT, 'SCHEMA_ESTRAZIONE_VERSIONE_IMMUTABILE'); END;""",
    },
    "categoria_richiesta_versione": {
        # 17 CAT-R03: una versione della categoria non cambia mai; se ne crea una nuova
        "trg_categoria_versione_immutabile": """
CREATE TRIGGER trg_categoria_versione_immutabile BEFORE UPDATE ON categoria_richiesta_versione
BEGIN SELECT RAISE(ABORT, 'CATEGORIA_VERSIONE_IMMUTABILE'); END;""",
    },
    "campagna": {
        # CAMP-R03 (seconda): prova a secco riuscita e template approvato
        "trg_campagna_approvazione": """
CREATE TRIGGER trg_campagna_approvazione BEFORE UPDATE OF stato ON campagna
WHEN NEW.stato = 'approvata' AND OLD.stato IS NOT 'approvata' AND (
  NOT EXISTS (SELECT 1 FROM evento e WHERE e.campagna_id = NEW.id AND e.tipo = 'campagna.prova_a_secco'
              AND json_extract(e.dati, '$.esito') = 'ok')
  OR (SELECT approvato_il FROM template_versione WHERE id = NEW.template_versione_id) IS NULL)
BEGIN SELECT RAISE(ABORT, 'CAMPAGNA_NON_APPROVABILE'); END;""",
    },
    "pratica": {
        "trg_pratica_nasce_bozza": """
CREATE TRIGGER trg_pratica_nasce_bozza BEFORE INSERT ON pratica
WHEN NEW.stato IS NOT 'bozza'
BEGIN SELECT RAISE(ABORT, 'PRATICA_NASCE_BOZZA'); END;""",
        # PRA-R01, generato dalla tabella delle transizioni
        "trg_pratica_transizione": sql_trigger_transizione(),
        # PRA-R05
        "trg_pratica_semplice_no_riesame": """
CREATE TRIGGER trg_pratica_semplice_no_riesame BEFORE UPDATE OF stato ON pratica
WHEN NEW.tipo_accesso = 'semplice' AND NEW.stato = 'riesame_inviato' AND OLD.stato IS NOT 'riesame_inviato'
BEGIN SELECT RAISE(ABORT, 'SEMPLICE_NO_RIESAME'); END;""",
        "trg_pratica_potere_sostitutivo_solo_semplice": """
CREATE TRIGGER trg_pratica_potere_sostitutivo_solo_semplice BEFORE UPDATE OF stato ON pratica
WHEN NEW.tipo_accesso = 'generalizzato' AND NEW.stato = 'potere_sostitutivo'
  AND OLD.stato IS NOT 'potere_sostitutivo'
BEGIN SELECT RAISE(ABORT, 'POTERE_SOSTITUTIVO_SOLO_SEMPLICE'); END;""",
        "trg_pratica_tipo_immutabile": """
CREATE TRIGGER trg_pratica_tipo_immutabile BEFORE UPDATE OF tipo_accesso ON pratica
WHEN NEW.tipo_accesso IS NOT OLD.tipo_accesso
BEGIN SELECT RAISE(ABORT, 'PRATICA_TIPO_IMMUTABILE'); END;""",
        # T10/T11: stato_precedente è lo stato da cui si è entrati in da_classificare
        "trg_pratica_stato_precedente": """
CREATE TRIGGER trg_pratica_stato_precedente BEFORE UPDATE OF stato, stato_precedente ON pratica
WHEN NEW.stato = 'da_classificare' AND (
  (OLD.stato IS NOT 'da_classificare' AND NEW.stato_precedente IS NOT OLD.stato)
  OR (OLD.stato = 'da_classificare' AND NEW.stato_precedente IS NOT OLD.stato_precedente))
BEGIN SELECT RAISE(ABORT, 'STATO_PRECEDENTE_NON_VALIDO'); END;""",
        # EVT-R02: nessun cambio di stato senza l'evento che lo descrive (scritto subito prima)
        "trg_pratica_stato_con_evento": """
CREATE TRIGGER trg_pratica_stato_con_evento BEFORE UPDATE OF stato ON pratica
WHEN NEW.stato IS NOT OLD.stato AND NOT EXISTS (
  SELECT 1 FROM evento e
  WHERE e.id = (SELECT max(id) FROM evento WHERE pratica_id = NEW.id)
    AND e.tipo = 'pratica.stato_cambiato'
    AND json_extract(e.dati, '$.da') = OLD.stato AND json_extract(e.dati, '$.a') = NEW.stato)
BEGIN SELECT RAISE(ABORT, 'STATO_SENZA_EVENTO'); END;""",
    },
    "documento_ricevuto": {
        # DOC-R01, CA-12
        "trg_documento_pubblico": """
CREATE TRIGGER trg_documento_pubblico BEFORE INSERT ON documento_ricevuto
WHEN NEW.pubblico = 1 AND NOT """ + _IN_CAMPAGNA_PUBBLICA.format(campagna="NULL", pratica="NEW.pratica_id") + """
BEGIN SELECT RAISE(ABORT, 'DOCUMENTO_NON_PUBBLICABILE'); END;""",
        "trg_documento_pubblico_agg": """
CREATE TRIGGER trg_documento_pubblico_agg BEFORE UPDATE OF pubblico, pratica_id ON documento_ricevuto
WHEN NEW.pubblico = 1 AND NOT """ + _IN_CAMPAGNA_PUBBLICA.format(campagna="NULL", pratica="NEW.pratica_id") + """
BEGIN SELECT RAISE(ABORT, 'DOCUMENTO_NON_PUBBLICABILE'); END;""",
    },
    "slot_invio": {
        # § 6, LIM-R02: almeno N giorni dall'ultimo slot dello stesso ente (o della stessa PEC)
        "trg_slot_n_giorni": """
CREATE TRIGGER trg_slot_n_giorni BEFORE INSERT ON slot_invio
WHEN EXISTS (SELECT 1 FROM slot_invio s
             WHERE (s.ente_id = NEW.ente_id OR s.pec_norm = NEW.pec_norm)
               AND abs(julianday(NEW.giorno) - julianday(s.giorno)) <
                   (SELECT valore FROM parametro_istanza WHERE nome = 'giorni_fra_richieste_per_ente'))
BEGIN SELECT RAISE(ABORT, 'LIMITE_PER_ENTE'); END;""",
        "trg_slot_immutabile": """
CREATE TRIGGER trg_slot_immutabile BEFORE DELETE ON slot_invio
BEGIN SELECT RAISE(ABORT, 'SLOT_NON_CANCELLABILE'); END;""",
        "trg_slot_chiave_immutabile": """
CREATE TRIGGER trg_slot_chiave_immutabile BEFORE UPDATE OF ente_id, pec_norm, giorno, pratica_id ON slot_invio
WHEN NEW.ente_id IS NOT OLD.ente_id OR NEW.pec_norm IS NOT OLD.pec_norm
  OR NEW.giorno IS NOT OLD.giorno OR NEW.pratica_id IS NOT OLD.pratica_id
BEGIN SELECT RAISE(ABORT, 'SLOT_IMMUTABILE'); END;""",
    },
    "evento": {
        # EVT-R03: pubblico solo per pratiche o campagne pubbliche; in più l'ancora giornaliera dell'audit
        # (07 SEC-R15), che non riguarda pratiche né campagne e contiene solo un hash e una data
        "trg_evento_pubblico": """
CREATE TRIGGER trg_evento_pubblico BEFORE INSERT ON evento
WHEN NEW.pubblico = 1 AND NOT (NEW.tipo = 'audit.ancora' AND NEW.pratica_id IS NULL AND NEW.campagna_id IS NULL)
  AND NOT """ + _IN_CAMPAGNA_PUBBLICA.format(campagna="NEW.campagna_id", pratica="NEW.pratica_id") + """
BEGIN SELECT RAISE(ABORT, 'EVENTO_NON_PUBBLICABILE'); END;""",
    },
}

VISTE = {
    # SCA-R03: il ritardo è una vista, non una colonna
    "v_pratica_ritardo": """
CREATE VIEW v_pratica_ritardo AS
SELECT p.id AS pratica_id, s.tipo, s.scade_il,
       CAST(julianday(date('now','localtime')) - julianday(s.scade_il) AS INTEGER) AS giorni_ritardo
FROM pratica p JOIN scadenza s ON s.pratica_id = p.id
WHERE s.stato = 'aperta' AND s.scade_il < date('now','localtime');""",
}


def tutti() -> dict[str, str]:
    return {nome: sql for per_tabella in TRIGGER.values() for nome, sql in per_tabella.items()}


def sql_avanti() -> list[str]:
    return [sql.strip() for sql in tutti().values()] + [sql.strip() for sql in VISTE.values()]


def sql_indietro() -> list[str]:
    return [f"DROP TRIGGER IF EXISTS {n};" for n in tutti()] + [f"DROP VIEW IF EXISTS {n};" for n in VISTE]


@contextmanager
def sospesi(cursor, tabella: str):
    """Per una migrazione che ricrea ``tabella`` (01 MIG-R03, CA-07).

    In SQLite Django ricrea la tabella (CREATE new__, copia, DROP, RENAME): i trigger della
    tabella spariscono e il RENAME fallisce se un trigger di un'altra tabella la nomina
    (es. trg_documento_pubblico interroga pratica). Si tolgono tutti i trigger e le viste
    che nominano la tabella, si esegue il blocco, e si rimettono con lo stesso SQL.
    """
    parola = re.compile(rf"\b{re.escape(tabella)}\b")
    righe = cursor.execute("SELECT type, name, tbl_name, sql FROM sqlite_schema "
                           "WHERE type IN ('trigger','view') ORDER BY type DESC").fetchall()
    tolti = [(t, n, sql) for t, n, tb, sql in righe if tb == tabella or parola.search(sql)]
    for t, n, _ in tolti:
        cursor.execute(f"DROP {t.upper()} {n}")
    try:
        yield
    finally:
        presenti = {r[0] for r in cursor.execute("SELECT name FROM sqlite_schema")}
        for _, n, sql in tolti:
            if n not in presenti:
                cursor.execute(sql)
