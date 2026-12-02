# SPDX-License-Identifier: AGPL-3.0-or-later
"""Pool di caselle di invio per campagna, casella di ricezione dedicata, ruolo e taratura della casella
(decisione di Fabio del 2/12/2026, D-27; 02 PEC-R03f, PEC-R05d; 04 CAM-R03b, CAM-R03c).

``ruolo`` si aggiunge con ALTER TABLE ADD COLUMN (default e CHECK costanti): Django ricreerebbe casella_pec,
con i trigger e le viste che la nominano (01 MIG-R03).
"""

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('aco_pratiche', '0009_casella_default_limiti'),
    ]

    operations = [
        migrations.AddField(
            model_name='campagna',
            name='casella_ricezione',
            field=models.ForeignKey(blank=True, db_index=False, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='+', to='aco_pratiche.casellapec'),
        ),
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(
                "ALTER TABLE casella_pec ADD COLUMN ruolo TEXT NOT NULL DEFAULT 'invio_ricezione' "
                "CHECK (ruolo IN ('invio','ricezione','invio_ricezione'))",
                reverse_sql="ALTER TABLE casella_pec DROP COLUMN ruolo")],
            state_operations=[
                migrations.AddField(model_name='casellapec', name='ruolo',
                                    field=models.TextField(default='invio_ricezione')),
                migrations.AddConstraint(model_name='casellapec', constraint=models.CheckConstraint(
                    condition=models.Q(('ruolo__in', ['invio', 'ricezione', 'invio_ricezione'])),
                    name='casella_ruolo')),
            ]),
        migrations.AddField(
            model_name='casellapec',
            name='taratura',
            field=models.JSONField(blank=True, null=True),
        ),
        migrations.CreateModel(
            name='CampagnaCasella',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('aggiunta_il', models.DateTimeField()),
                ('campagna', models.ForeignKey(db_index=False, on_delete=django.db.models.deletion.PROTECT, related_name='pool', to='aco_pratiche.campagna')),
                ('casella', models.ForeignKey(db_index=False, on_delete=django.db.models.deletion.PROTECT, related_name='+', to='aco_pratiche.casellapec')),
            ],
            options={
                'db_table': 'campagna_casella',
                'constraints': [models.UniqueConstraint(fields=('campagna', 'casella'), name='ux_campagna_casella')],
            },
        ),
    ]
