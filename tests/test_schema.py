# SPDX-License-Identifier: AGPL-3.0-or-later
"""CA-01: dopo migrate, tabelle, colonne, indici, viste e trigger corrispondono a 01;
CA-07: una migrazione che ricrea pratica non perde i trigger (con trigger.ricrea)."""
import json
import re
from pathlib import Path

import pytest
from django.db import connection

from aco.pratiche import trigger

pytestmark = pytest.mark.django_db
RADICE = Path(__file__).resolve().parent.parent
ATTESO = json.loads((RADICE / "tests/dati/schema_atteso.json").read_text(encoding="utf-8"))


def _blocchi_sql() -> str:
    testo = (RADICE / "docs/spec/01-dominio-dati.md").read_text(encoding="utf-8")
    return "\n".join(re.findall(r"```sql\n(.*?)```", testo, re.S))


def _spezza(corpo: str) -> list[str]:
    parti, prof, cur = [], 0, ""
    for ch in corpo:
        prof += (ch == "(") - (ch == ")")
        if ch == "," and prof == 0:
            parti.append(cur)
            cur = ""
        else:
            cur += ch
    return parti + [cur]


def schema_spec() -> dict:
    sql = re.sub(r"--[^\n]*", "", _blocchi_sql())
    tabelle = {}
    for nome, corpo in re.findall(r"CREATE TABLE (\w+) \((.*?)\n\);", sql, re.S):
        colonne = set()
        for parte in _spezza(corpo):
            tok = parte.split()
            if tok and tok[0].upper() not in ("CHECK", "UNIQUE", "PRIMARY", "CONSTRAINT", "FOREIGN"):
                colonne.add(tok[0])
        tabelle[nome] = colonne
    return {
        "tabelle": tabelle,
        "virtuali": set(re.findall(r"CREATE VIRTUAL TABLE (\w+)", sql)),
        "indici": set(re.findall(r"CREATE (?:UNIQUE )?INDEX (\w+)", sql)),
        "viste": set(re.findall(r"CREATE VIEW (\w+)", sql)),
        "trigger": set(re.findall(r"CREATE TRIGGER (\w+)", sql)),
    }


def schema_db() -> dict:
    with connection.cursor() as c:
        righe = c.execute("SELECT type, name, tbl_name FROM sqlite_schema WHERE name NOT LIKE 'sqlite_%'").fetchall()
        tabelle = {n: {r[1] for r in c.execute(f'PRAGMA table_xinfo("{n}")')} for t, n, _ in righe if t == "table"}
    per_tipo = lambda tipo: {n for t, n, _ in righe if t == tipo}  # noqa: E731
    return {"tabelle": tabelle, "indici": per_tipo("index"), "viste": per_tipo("view"),
            "trigger": per_tipo("trigger"), "indice_tabella": {n: tb for t, n, tb in righe if t == "index"}}


def test_ca01_spec_e_elenco_atteso_coerenti():
    """Ogni oggetto di 01 è nell'elenco atteso o fra i rinviati con il motivo: niente si perde."""
    spec, rinv = schema_spec(), ATTESO["rinviati"]
    assert set(spec["tabelle"]) | spec["virtuali"] == set(ATTESO["tabelle"]) | set(rinv["tabelle"])
    assert spec["indici"] == set(ATTESO["indici"]) | set(rinv["indici"])
    assert spec["viste"] == set(ATTESO["viste"])
    assert spec["trigger"] <= set(ATTESO["trigger"])


def test_ca01_database_come_spec():
    spec, db = schema_spec(), schema_db()
    for nome in ATTESO["tabelle"]:
        assert nome in db["tabelle"], nome
        in_piu = set(ATTESO["colonne_in_piu"].get(nome, []))
        assert db["tabelle"][nome] == spec["tabelle"][nome] | in_piu, nome
    assert set(ATTESO["indici"]) <= db["indici"]
    assert set(ATTESO["viste"]) <= db["viste"]
    assert set(ATTESO["trigger"]) <= db["trigger"]
    # Nessun indice in più sulle tabelle di 01 (Django non aggiunge indici sulle FK)
    sulle_tabelle = {n for n, tb in db["indice_tabella"].items() if tb in ATTESO["tabelle"]}
    assert sulle_tabelle <= set(ATTESO["indici"]) | set(ATTESO["indici_vincoli"])


def test_trigger_nel_db_come_nel_codice():
    """Se trigger.py o la tabella delle transizioni cambiano serve una migrazione nuova."""
    with connection.cursor() as c:
        nel_db = dict(c.execute("SELECT name, sql FROM sqlite_schema WHERE type IN ('trigger','view')"))
    for nome, sql in {**trigger.tutti(), **trigger.VISTE}.items():
        assert nel_db.get(nome) == sql.strip().rstrip(";"), nome


@pytest.mark.django_db(transaction=True, serialized_rollback=True)
def test_ca07_tabella_ricreata_e_trigger_rimessi():
    from django.db import models

    from aco.pratiche.models import Pratica

    def presenti():
        with connection.cursor() as c:
            return {r[0] for r in c.execute("SELECT name FROM sqlite_schema WHERE type='trigger' AND tbl_name='pratica'")}

    attesi = set(trigger.TRIGGER["pratica"])
    assert presenti() == attesi
    vecchio = Pratica._meta.get_field("esito")
    nuovo = models.TextField(null=True, blank=True, db_default="x")  # come un nuovo valore di esito
    nuovo.set_attributes_from_name("esito")
    nuovo.model = Pratica
    tutti_prima = schema_db()["trigger"]
    with connection.schema_editor() as se, connection.cursor() as c:
        with trigger.sospesi(c, "pratica"):
            se.alter_field(Pratica, vecchio, nuovo)  # in SQLite ricrea la tabella
    assert presenti() == attesi and schema_db()["trigger"] == tutti_prima
    with connection.schema_editor() as se, connection.cursor() as c:
        with trigger.sospesi(c, "pratica"):
            se.alter_field(Pratica, nuovo, vecchio)
    assert presenti() == attesi and schema_db()["trigger"] == tutti_prima
