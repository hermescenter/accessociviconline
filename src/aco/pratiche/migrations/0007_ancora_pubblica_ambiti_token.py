# SPDX-License-Identifier: AGPL-3.0-or-later
"""#12: ancora dell'audit nel log pubblico (07 SEC-R15) e ambiti dei token «api»/«mcp» (13 MCP-R13).

SQL congelato (come 0002): test_schema confronta il database con aco/pratiche/trigger.py.
"""
from django.db import migrations

NUOVO = (
    "CREATE TRIGGER trg_evento_pubblico BEFORE INSERT ON evento\n"
    "WHEN NEW.pubblico = 1 AND NOT (NEW.tipo = 'audit.ancora' AND NEW.pratica_id IS NULL AND NEW.campagna_id IS NULL)\n"
    "  AND NOT EXISTS (SELECT 1 FROM campagna c WHERE c.pubblica = 1 AND c.id = coalesce(NEW.campagna_id,\n"
    "  (SELECT p.campagna_id FROM pratica p WHERE p.id = NEW.pratica_id)))\n"
    "BEGIN SELECT RAISE(ABORT, 'EVENTO_NON_PUBBLICABILE'); END;"
)
VECCHIO = (
    "CREATE TRIGGER trg_evento_pubblico BEFORE INSERT ON evento\n"
    "WHEN NEW.pubblico = 1 AND NOT EXISTS (SELECT 1 FROM campagna c WHERE c.pubblica = 1 AND c.id = coalesce(NEW.campagna_id,\n"
    "  (SELECT p.campagna_id FROM pratica p WHERE p.id = NEW.pratica_id)))\n"
    "BEGIN SELECT RAISE(ABORT, 'EVENTO_NON_PUBBLICABILE'); END;"
)


def ambiti(apps, schema_editor):
    """I token creati prima valevano per tutto («campagne», «pratiche»): diventano «api» e «mcp»."""
    ApiToken = apps.get_model("aco_pratiche", "ApiToken")
    for t in ApiToken.objects.all():
        if not set(t.ambiti or []) <= {"api", "mcp"} or not t.ambiti:
            t.ambiti = ["api", "mcp"]
            t.save(update_fields=["ambiti"])


class Migration(migrations.Migration):
    dependencies = [("aco_pratiche", "0006_m4_audit_webhook")]

    operations = [
        migrations.RunSQL(["DROP TRIGGER IF EXISTS trg_evento_pubblico;", NUOVO],
                          ["DROP TRIGGER IF EXISTS trg_evento_pubblico;", VECCHIO]),
        migrations.RunPython(ambiti, migrations.RunPython.noop),
    ]
