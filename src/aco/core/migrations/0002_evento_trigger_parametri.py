# SPDX-License-Identifier: AGPL-3.0-or-later
"""Trigger append-only di evento (01 § 7) e parametro di istanza predefinito (01 § 6)."""
from django.db import migrations

TRIGGER = """
CREATE TRIGGER trg_evento_no_update BEFORE UPDATE ON evento
BEGIN SELECT RAISE(ABORT, 'EVENTO_APPEND_ONLY'); END;
CREATE TRIGGER trg_evento_no_delete BEFORE DELETE ON evento
BEGIN SELECT RAISE(ABORT, 'EVENTO_APPEND_ONLY'); END;
"""
TRIGGER_INDIETRO = """
DROP TRIGGER IF EXISTS trg_evento_no_update;
DROP TRIGGER IF EXISTS trg_evento_no_delete;
"""
PARAMETRO = """
INSERT OR IGNORE INTO parametro_istanza (nome, valore, spiegazione) VALUES
('giorni_fra_richieste_per_ente', 7,
 'Al massimo 1 richiesta ogni N giorni allo stesso ente, su tutta l''istanza: serve a non dare noia all''ente.');
"""


class Migration(migrations.Migration):
    dependencies = [("aco_core", "0001_blob_utente")]
    operations = [
        migrations.RunSQL(TRIGGER, TRIGGER_INDIETRO),
        migrations.RunSQL(PARAMETRO, "DELETE FROM parametro_istanza WHERE nome='giorni_fra_richieste_per_ente';"),
    ]
