# SPDX-License-Identifier: AGPL-3.0-or-later
"""evento.ente_id diventa FK verso ente (01 § 7); parametro ipa_max_spariti (06 ENT-R03b).

SQLite ricostruisce la tabella e perde i trigger: si tolgono prima e si rimettono dopo.
Migrazione pre-rilascio: la colonna ente_id non aveva ancora dati da conservare.
"""

import django.db.models.deletion
import importlib

from django.db import migrations, models

m2 = importlib.import_module("aco.core.migrations.0002_evento_trigger_parametri")
PARAMETRO = """
INSERT OR IGNORE INTO parametro_istanza (nome, valore, spiegazione) VALUES
('ipa_max_spariti', 20,
 'Per mille: se in un import IndicePA sparisce più di questa quota di enti attivi, l''import si annulla (ENT-R03b).');
"""


class Migration(migrations.Migration):

    dependencies = [
        ('aco_core', '0002_evento_trigger_parametri'),
        ('aco_enti', '0001_initial'),
    ]

    operations = [
        migrations.RunSQL(m2.TRIGGER_INDIETRO, m2.TRIGGER),
        migrations.RemoveField(
            model_name='evento',
            name='ente_id',
        ),
        migrations.AddField(
            model_name='evento',
            name='ente',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='eventi', to='aco_enti.ente'),
        ),
        migrations.RunSQL(m2.TRIGGER, m2.TRIGGER_INDIETRO),
        migrations.RunSQL(PARAMETRO, "DELETE FROM parametro_istanza WHERE nome='ipa_max_spariti';"),
    ]
