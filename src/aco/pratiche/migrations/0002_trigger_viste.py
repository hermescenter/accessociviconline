# SPDX-License-Identifier: AGPL-3.0-or-later
"""Trigger e viste di 01 per le tabelle di dominio (copia congelata di aco/pratiche/trigger.py).

Se trigger.py cambia serve una migrazione nuova: test_schema confronta il database con trigger.py.
"""
from django.db import migrations

AVANTI = [
    "CREATE TRIGGER trg_rappresentanza_tipi BEFORE INSERT ON rappresentanza\nWHEN (SELECT tipo FROM richiedente WHERE id = NEW.persona_fisica_id) IS NOT 'persona_fisica'\n  OR (SELECT tipo FROM richiedente WHERE id = NEW.persona_giuridica_id) IS NOT 'persona_giuridica'\nBEGIN SELECT RAISE(ABORT, 'RAPPRESENTANZA_TIPI'); END;",
    "CREATE TRIGGER trg_rappresentanza_tipi_agg BEFORE UPDATE OF persona_fisica_id, persona_giuridica_id ON rappresentanza\nWHEN (SELECT tipo FROM richiedente WHERE id = NEW.persona_fisica_id) IS NOT 'persona_fisica'\n  OR (SELECT tipo FROM richiedente WHERE id = NEW.persona_giuridica_id) IS NOT 'persona_giuridica'\nBEGIN SELECT RAISE(ABORT, 'RAPPRESENTANZA_TIPI'); END;",
    "CREATE TRIGGER trg_richiedente_tipo_immutabile BEFORE UPDATE OF tipo ON richiedente\nWHEN NEW.tipo IS NOT OLD.tipo\nBEGIN SELECT RAISE(ABORT, 'RICHIEDENTE_TIPO_IMMUTABILE'); END;",
    "CREATE TRIGGER trg_template_versione_immutabile BEFORE UPDATE ON template_versione\nWHEN OLD.approvato_il IS NOT NULL\nBEGIN SELECT RAISE(ABORT, 'TEMPLATE_APPROVATO_IMMUTABILE'); END;",
    "CREATE TRIGGER trg_campagna_approvazione BEFORE UPDATE OF stato ON campagna\nWHEN NEW.stato = 'approvata' AND OLD.stato IS NOT 'approvata' AND (\n  NOT EXISTS (SELECT 1 FROM evento e WHERE e.campagna_id = NEW.id AND e.tipo = 'campagna.prova_a_secco'\n              AND json_extract(e.dati, '$.esito') = 'ok')\n  OR (SELECT approvato_il FROM template_versione WHERE id = NEW.template_versione_id) IS NULL)\nBEGIN SELECT RAISE(ABORT, 'CAMPAGNA_NON_APPROVABILE'); END;",
    "CREATE TRIGGER trg_pratica_nasce_bozza BEFORE INSERT ON pratica\nWHEN NEW.stato IS NOT 'bozza'\nBEGIN SELECT RAISE(ABORT, 'PRATICA_NASCE_BOZZA'); END;",
    "CREATE TRIGGER trg_pratica_transizione BEFORE UPDATE OF stato ON pratica\nWHEN NEW.stato IS NOT OLD.stato\n  AND NOT (OLD.stato = 'da_classificare' AND NEW.stato IS OLD.stato_precedente)\n  AND (OLD.stato, NEW.stato) NOT IN (VALUES\n    ('accettata','chiusa'),\n    ('accettata','consegnata'),\n    ('accettata','da_classificare'),\n    ('accettata','errore_invio'),\n    ('approvata','annullata'),\n    ('approvata','in_coda'),\n    ('bozza','annullata'),\n    ('bozza','approvata'),\n    ('chiarimento_richiesto','chiusa'),\n    ('chiarimento_richiesto','da_classificare'),\n    ('chiarimento_richiesto','in_coda'),\n    ('chiusa','da_classificare'),\n    ('consegnata','chiusa'),\n    ('consegnata','in_attesa_risposta'),\n    ('da_classificare','chiarimento_richiesto'),\n    ('da_classificare','chiusa'),\n    ('da_classificare','escalation_da_decidere'),\n    ('da_classificare','riesame_da_decidere'),\n    ('da_classificare','sospesa_controinteressati'),\n    ('difensore_civico','chiusa'),\n    ('difensore_civico','escalation_da_decidere'),\n    ('errore_invio','chiusa'),\n    ('errore_invio','in_attesa_risposta'),\n    ('errore_invio','in_coda'),\n    ('escalation_da_decidere','chiusa'),\n    ('escalation_da_decidere','da_classificare'),\n    ('escalation_da_decidere','difensore_civico'),\n    ('in_attesa_risposta','chiusa'),\n    ('in_attesa_risposta','da_classificare'),\n    ('in_attesa_risposta','potere_sostitutivo'),\n    ('in_attesa_risposta','riesame_da_decidere'),\n    ('in_attesa_risposta','sollecitata'),\n    ('in_coda','annullata'),\n    ('in_coda','da_classificare'),\n    ('in_coda','inviata'),\n    ('inviata','accettata'),\n    ('inviata','chiusa'),\n    ('inviata','consegnata'),\n    ('inviata','da_classificare'),\n    ('inviata','errore_invio'),\n    ('potere_sostitutivo','chiusa'),\n    ('potere_sostitutivo','da_classificare'),\n    ('potere_sostitutivo','escalation_da_decidere'),\n    ('riesame_da_decidere','chiusa'),\n    ('riesame_da_decidere','difensore_civico'),\n    ('riesame_da_decidere','potere_sostitutivo'),\n    ('riesame_da_decidere','riesame_inviato'),\n    ('riesame_inviato','chiusa'),\n    ('riesame_inviato','da_classificare'),\n    ('riesame_inviato','escalation_da_decidere'),\n    ('sollecitata','chiusa'),\n    ('sollecitata','da_classificare'),\n    ('sollecitata','potere_sostitutivo'),\n    ('sollecitata','riesame_da_decidere'),\n    ('sospesa_controinteressati','chiusa'),\n    ('sospesa_controinteressati','da_classificare'),\n    ('sospesa_controinteressati','in_attesa_risposta'))\nBEGIN SELECT RAISE(ABORT, 'TRANSIZIONE_NON_AMMESSA'); END;",
    "CREATE TRIGGER trg_pratica_semplice_no_riesame BEFORE UPDATE OF stato ON pratica\nWHEN NEW.tipo_accesso = 'semplice' AND NEW.stato = 'riesame_inviato' AND OLD.stato IS NOT 'riesame_inviato'\nBEGIN SELECT RAISE(ABORT, 'SEMPLICE_NO_RIESAME'); END;",
    "CREATE TRIGGER trg_pratica_potere_sostitutivo_solo_semplice BEFORE UPDATE OF stato ON pratica\nWHEN NEW.tipo_accesso = 'generalizzato' AND NEW.stato = 'potere_sostitutivo'\n  AND OLD.stato IS NOT 'potere_sostitutivo'\nBEGIN SELECT RAISE(ABORT, 'POTERE_SOSTITUTIVO_SOLO_SEMPLICE'); END;",
    "CREATE TRIGGER trg_pratica_tipo_immutabile BEFORE UPDATE OF tipo_accesso ON pratica\nWHEN NEW.tipo_accesso IS NOT OLD.tipo_accesso\nBEGIN SELECT RAISE(ABORT, 'PRATICA_TIPO_IMMUTABILE'); END;",
    "CREATE TRIGGER trg_pratica_stato_precedente BEFORE UPDATE OF stato, stato_precedente ON pratica\nWHEN NEW.stato = 'da_classificare' AND (\n  (OLD.stato IS NOT 'da_classificare' AND NEW.stato_precedente IS NOT OLD.stato)\n  OR (OLD.stato = 'da_classificare' AND NEW.stato_precedente IS NOT OLD.stato_precedente))\nBEGIN SELECT RAISE(ABORT, 'STATO_PRECEDENTE_NON_VALIDO'); END;",
    "CREATE TRIGGER trg_pratica_stato_con_evento BEFORE UPDATE OF stato ON pratica\nWHEN NEW.stato IS NOT OLD.stato AND NOT EXISTS (\n  SELECT 1 FROM evento e\n  WHERE e.id = (SELECT max(id) FROM evento WHERE pratica_id = NEW.id)\n    AND e.tipo = 'pratica.stato_cambiato'\n    AND json_extract(e.dati, '$.da') = OLD.stato AND json_extract(e.dati, '$.a') = NEW.stato)\nBEGIN SELECT RAISE(ABORT, 'STATO_SENZA_EVENTO'); END;",
    "CREATE TRIGGER trg_documento_pubblico BEFORE INSERT ON documento_ricevuto\nWHEN NEW.pubblico = 1 AND NOT EXISTS (SELECT 1 FROM campagna c WHERE c.pubblica = 1 AND c.id = coalesce(NULL,\n  (SELECT p.campagna_id FROM pratica p WHERE p.id = NEW.pratica_id)))\nBEGIN SELECT RAISE(ABORT, 'DOCUMENTO_NON_PUBBLICABILE'); END;",
    "CREATE TRIGGER trg_documento_pubblico_agg BEFORE UPDATE OF pubblico, pratica_id ON documento_ricevuto\nWHEN NEW.pubblico = 1 AND NOT EXISTS (SELECT 1 FROM campagna c WHERE c.pubblica = 1 AND c.id = coalesce(NULL,\n  (SELECT p.campagna_id FROM pratica p WHERE p.id = NEW.pratica_id)))\nBEGIN SELECT RAISE(ABORT, 'DOCUMENTO_NON_PUBBLICABILE'); END;",
    "CREATE TRIGGER trg_slot_n_giorni BEFORE INSERT ON slot_invio\nWHEN EXISTS (SELECT 1 FROM slot_invio s\n             WHERE (s.ente_id = NEW.ente_id OR s.pec_norm = NEW.pec_norm)\n               AND abs(julianday(NEW.giorno) - julianday(s.giorno)) <\n                   (SELECT valore FROM parametro_istanza WHERE nome = 'giorni_fra_richieste_per_ente'))\nBEGIN SELECT RAISE(ABORT, 'LIMITE_PER_ENTE'); END;",
    "CREATE TRIGGER trg_slot_immutabile BEFORE DELETE ON slot_invio\nBEGIN SELECT RAISE(ABORT, 'SLOT_NON_CANCELLABILE'); END;",
    "CREATE TRIGGER trg_slot_chiave_immutabile BEFORE UPDATE OF ente_id, pec_norm, giorno, pratica_id ON slot_invio\nWHEN NEW.ente_id IS NOT OLD.ente_id OR NEW.pec_norm IS NOT OLD.pec_norm\n  OR NEW.giorno IS NOT OLD.giorno OR NEW.pratica_id IS NOT OLD.pratica_id\nBEGIN SELECT RAISE(ABORT, 'SLOT_IMMUTABILE'); END;",
    "CREATE TRIGGER trg_evento_pubblico BEFORE INSERT ON evento\nWHEN NEW.pubblico = 1 AND NOT EXISTS (SELECT 1 FROM campagna c WHERE c.pubblica = 1 AND c.id = coalesce(NEW.campagna_id,\n  (SELECT p.campagna_id FROM pratica p WHERE p.id = NEW.pratica_id)))\nBEGIN SELECT RAISE(ABORT, 'EVENTO_NON_PUBBLICABILE'); END;",
    "CREATE VIEW v_pratica_ritardo AS\nSELECT p.id AS pratica_id, s.tipo, s.scade_il,\n       CAST(julianday(date('now','localtime')) - julianday(s.scade_il) AS INTEGER) AS giorni_ritardo\nFROM pratica p JOIN scadenza s ON s.pratica_id = p.id\nWHERE s.stato = 'aperta' AND s.scade_il < date('now','localtime');",
]

INDIETRO = [
    'DROP TRIGGER IF EXISTS trg_rappresentanza_tipi;',
    'DROP TRIGGER IF EXISTS trg_rappresentanza_tipi_agg;',
    'DROP TRIGGER IF EXISTS trg_richiedente_tipo_immutabile;',
    'DROP TRIGGER IF EXISTS trg_template_versione_immutabile;',
    'DROP TRIGGER IF EXISTS trg_campagna_approvazione;',
    'DROP TRIGGER IF EXISTS trg_pratica_nasce_bozza;',
    'DROP TRIGGER IF EXISTS trg_pratica_transizione;',
    'DROP TRIGGER IF EXISTS trg_pratica_semplice_no_riesame;',
    'DROP TRIGGER IF EXISTS trg_pratica_potere_sostitutivo_solo_semplice;',
    'DROP TRIGGER IF EXISTS trg_pratica_tipo_immutabile;',
    'DROP TRIGGER IF EXISTS trg_pratica_stato_precedente;',
    'DROP TRIGGER IF EXISTS trg_pratica_stato_con_evento;',
    'DROP TRIGGER IF EXISTS trg_documento_pubblico;',
    'DROP TRIGGER IF EXISTS trg_documento_pubblico_agg;',
    'DROP TRIGGER IF EXISTS trg_slot_n_giorni;',
    'DROP TRIGGER IF EXISTS trg_slot_immutabile;',
    'DROP TRIGGER IF EXISTS trg_slot_chiave_immutabile;',
    'DROP TRIGGER IF EXISTS trg_evento_pubblico;',
    'DROP VIEW IF EXISTS v_pratica_ritardo;',
]


class Migration(migrations.Migration):
    dependencies = [("aco_pratiche", "0001_schema_01"), ("aco_core", "0003_evento_fk_ente")]
    operations = [migrations.RunSQL(AVANTI, INDIETRO)]
