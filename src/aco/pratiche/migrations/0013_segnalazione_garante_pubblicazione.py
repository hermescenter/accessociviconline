# SPDX-License-Identifier: AGPL-3.0-or-later
"""Lacune emerse dalla demo (16 § 14.1, #21).

- ``pratica.segnalata_anac`` e ``segnalazione_riferimento`` (03 T27, WF-R43): ALTER TABLE ADD COLUMN, perché Django
  ricreerebbe ``pratica`` con i trigger e le viste che la nominano (01 MIG-R03);
- tipo di interpretazione ``parere_garante`` (05 § 3): comunicazione del RPCT che ha chiesto il parere del Garante
  (art. 5 c. 7), con la proroga del termine del riesame (T22);
- ``revisione.ricevuta_id``: la revisione di una ricevuta orfana (01 PEC-R04) punta alla ricevuta;
- ``documento_ricevuto``: stati ``proposto`` e ``fallito`` (15 § 5), file d'origine, registro degli oscuramenti e
  revisione umana. Il CHECK nuovo ricrea la tabella: i suoi due trigger (DOC-R01) si tolgono e si rimettono con lo
  stesso SQL (copia congelata di ``aco/pratiche/trigger.py``: test_schema la confronta).
"""
import django.db.models.deletion
from django.db import migrations, models

TRIGGER_DOCUMENTO = [
    "CREATE TRIGGER trg_documento_pubblico BEFORE INSERT ON documento_ricevuto\n"
    "WHEN NEW.pubblico = 1 AND NOT EXISTS (SELECT 1 FROM campagna c WHERE c.pubblica = 1 AND c.id = coalesce(NULL,\n"
    "  (SELECT p.campagna_id FROM pratica p WHERE p.id = NEW.pratica_id)))\n"
    "BEGIN SELECT RAISE(ABORT, 'DOCUMENTO_NON_PUBBLICABILE'); END;",
    "CREATE TRIGGER trg_documento_pubblico_agg BEFORE UPDATE OF pubblico, pratica_id ON documento_ricevuto\n"
    "WHEN NEW.pubblico = 1 AND NOT EXISTS (SELECT 1 FROM campagna c WHERE c.pubblica = 1 AND c.id = coalesce(NULL,\n"
    "  (SELECT p.campagna_id FROM pratica p WHERE p.id = NEW.pratica_id)))\n"
    "BEGIN SELECT RAISE(ABORT, 'DOCUMENTO_NON_PUBBLICABILE'); END;",
]
TOGLI_TRIGGER = ["DROP TRIGGER IF EXISTS trg_documento_pubblico;", "DROP TRIGGER IF EXISTS trg_documento_pubblico_agg;"]
TIPI_PRIMA = ['documenti', 'link', 'chiarimenti', 'diniego', 'diniego_parziale', 'differimento', 'controinteressati',
              'incompetenza', 'ricevuta_protocollo', 'richiesta_pagamento', 'risposta_automatica', 'altro']
TIPI_DOPO = TIPI_PRIMA[:-1] + ['parere_garante', 'altro']
OSCURAMENTO_PRIMA = ['da_fare', 'non_serve', 'fatto', 'non_pubblicabile']
OSCURAMENTO_DOPO = ['da_fare', 'proposto', 'fatto', 'non_serve', 'fallito', 'non_pubblicabile']


class Migration(migrations.Migration):

    dependencies = [
        ('aco_core', '0003_evento_fk_ente'),
        ('aco_pratiche', '0012_firme_ignorate_metadati_documento'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(
                ["ALTER TABLE pratica ADD COLUMN segnalata_anac INTEGER NOT NULL DEFAULT 0 "
                 "CHECK (segnalata_anac IN (0,1))",
                 "ALTER TABLE pratica ADD COLUMN segnalazione_riferimento TEXT"],
                ["ALTER TABLE pratica DROP COLUMN segnalazione_riferimento",
                 "ALTER TABLE pratica DROP COLUMN segnalata_anac"])],
            state_operations=[
                migrations.AddField(model_name='pratica', name='segnalata_anac',
                                    field=models.BooleanField(default=False)),
                migrations.AddField(model_name='pratica', name='segnalazione_riferimento',
                                    field=models.TextField(blank=True, null=True)),
            ]),
        migrations.RemoveConstraint(model_name='interpretazione', name='interpretazione_tipo'),
        migrations.AddConstraint(
            model_name='interpretazione',
            constraint=models.CheckConstraint(condition=models.Q(('tipo__in', TIPI_DOPO)), name='interpretazione_tipo'),
        ),
        migrations.AddField(
            model_name='revisione',
            name='ricevuta',
            field=models.ForeignKey(blank=True, db_index=False, null=True,
                                    on_delete=django.db.models.deletion.PROTECT, related_name='+',
                                    to='aco_pratiche.ricevutapec'),
        ),
        migrations.RunSQL(TOGLI_TRIGGER, TRIGGER_DOCUMENTO),
        migrations.AddField(
            model_name='documentoricevuto',
            name='documento',
            field=models.ForeignKey(blank=True, db_index=False, null=True,
                                    on_delete=django.db.models.deletion.PROTECT, related_name='+',
                                    to='aco_pratiche.testodocumento'),
        ),
        migrations.AddField(
            model_name='documentoricevuto',
            name='oscuramenti',
            field=models.JSONField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='documentoricevuto',
            name='revisionato_da',
            field=models.ForeignKey(blank=True, db_column='revisionato_da', db_index=False, null=True,
                                    on_delete=django.db.models.deletion.PROTECT, related_name='+',
                                    to='aco_core.utente'),
        ),
        migrations.AddField(
            model_name='documentoricevuto',
            name='revisionato_il',
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.RemoveConstraint(model_name='documentoricevuto', name='documento_oscuramento'),
        migrations.AddConstraint(
            model_name='documentoricevuto',
            constraint=models.CheckConstraint(condition=models.Q(('oscuramento__in', OSCURAMENTO_DOPO)),
                                              name='documento_oscuramento'),
        ),
        migrations.RunSQL(TRIGGER_DOCUMENTO, TOGLI_TRIGGER),
    ]
