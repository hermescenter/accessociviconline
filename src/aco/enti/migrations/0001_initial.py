# SPDX-License-Identifier: AGPL-3.0-or-later


import aco.enti.models
import django.db.models.deletion
import django.db.models.expressions
import django.db.models.functions.text
import django.utils.timezone
from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = [
    ]

    operations = [
        migrations.CreateModel(
            name='ImportFonte',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('fonte', models.CharField(max_length=32)),
                ('url', models.TextField()),
                ('sha256', models.CharField(blank=True, default='', max_length=64)),
                ('scaricato_il', models.DateTimeField(auto_now_add=True)),
                ('righe', models.IntegerField(default=0)),
                ('esito', models.CharField(choices=[('in_corso', 'in corso'), ('ok', 'ok'), ('invariato', 'invariato'), ('annullato', 'annullato'), ('errore', 'errore')], default='in_corso', max_length=16)),
                ('nota', models.TextField(blank=True, default='')),
            ],
            options={
                'db_table': 'import_fonte',
            },
        ),
        migrations.CreateModel(
            name='Ente',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('codice_ipa', models.TextField(unique=True)),
                ('codice_fiscale', models.TextField(blank=True, null=True)),
                ('denominazione', models.TextField()),
                ('categoria_ipa', models.TextField(blank=True, null=True)),
                ('regione', models.TextField(blank=True, null=True)),
                ('provincia', models.TextField(blank=True, null=True)),
                ('comune_istat', models.TextField(blank=True, null=True)),
                ('pec_istituzionale', models.TextField(blank=True, db_collation='NOCASE', null=True)),
                ('dominio_pec', models.GeneratedField(db_persist=True, expression=django.db.models.functions.text.Lower(django.db.models.functions.text.Substr(models.F('pec_istituzionale'), django.db.models.expressions.CombinedExpression(aco.enti.models._Instr(models.F('pec_istituzionale'), models.Value('@')), '+', models.Value(1)))), output_field=models.TextField(null=True))),
                ('ente_locale_o_regione', models.BooleanField(default=False)),
                ('url_amministrazione_trasparente', models.TextField(blank=True, null=True)),
                ('attivo', models.BooleanField(default=True)),
                ('aggiornato_da_ipa_il', models.DateTimeField(default=django.utils.timezone.now)),
                ('sito_url', models.TextField(blank=True, default='')),
                ('pec_tipo', models.CharField(blank=True, default='', max_length=32)),
                ('fonte', models.CharField(choices=[('indicepa', 'IndicePA'), ('inipec', 'INI-PEC'), ('manuale', 'manuale')], default='indicepa', max_length=16)),
                ('cessato_il', models.DateTimeField(blank=True, null=True)),
            ],
            options={
                'db_table': 'ente',
                'indexes': [models.Index(fields=['dominio_pec'], name='ix_ente_dominio_pec'), models.Index(fields=['regione', 'categoria_ipa'], name='ix_ente_regione')],
                'constraints': [models.CheckConstraint(condition=models.Q(('ente_locale_o_regione__in', [0, 1])), name='ente_locale_bool'), models.CheckConstraint(condition=models.Q(('attivo__in', [0, 1])), name='ente_attivo_bool'), models.CheckConstraint(condition=models.Q(models.Q(('attivo', True), ('cessato_il__isnull', True)), models.Q(('attivo', False), ('cessato_il__isnull', False)), _connector='OR'), name='ente_attivo_coerente')],
            },
        ),
        migrations.CreateModel(
            name='EnteStorico',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('campo', models.CharField(max_length=32)),
                ('valore_prima', models.TextField(null=True)),
                ('valore_dopo', models.TextField(null=True)),
                ('ts', models.DateTimeField(auto_now_add=True)),
                ('ente', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='storico', to='aco_enti.ente')),
                ('import_fonte', models.ForeignKey(db_column='import_id', on_delete=django.db.models.deletion.PROTECT, to='aco_enti.importfonte')),
            ],
            options={
                'db_table': 'ente_storico',
            },
        ),
    ]
