# SPDX-License-Identifier: AGPL-3.0-or-later
"""02 PEC-R05b 0.11: default della casella 5 / 60 / 150 (docs/analisi/limiti-gestori-pec.md, #6).

I default sono solo lato Python (Django non li scrive nel DDL): si cambia lo stato, senza ricostruire la tabella
casella_pec su SQLite. Le caselle esistenti tengono i loro limiti.
"""
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('aco_pratiche', '0008_categorie_richiesta_ripiego'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(state_operations=[
            migrations.AlterField(model_name='casellapec', name='max_per_giorno', field=models.IntegerField(default=150)),
            migrations.AlterField(model_name='casellapec', name='max_per_minuto',
                                  field=models.IntegerField(blank=True, default=5, null=True)),
            migrations.AlterField(model_name='casellapec', name='max_per_ora',
                                  field=models.IntegerField(blank=True, default=60, null=True)),
        ]),
    ]
