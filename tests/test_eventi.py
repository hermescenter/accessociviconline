# SPDX-License-Identifier: AGPL-3.0-or-later
"""Eventi: catena di hash (EVT-R01) e append-only (trigger, CA-07)."""
import pytest
from datetime import datetime
from zoneinfo import ZoneInfo

from django.db import IntegrityError, connection, transaction

from aco.core import eventi
from aco.core.models import Evento, ParametroIstanza

pytestmark = pytest.mark.django_db


def test_catena_e_primo_hash_zero():
    a = eventi.scrivi("pratica.creata", dati={"codice": "ACO-2026-X"}, pratica_id=1)
    b = eventi.scrivi("archivio.verificato", dati={"blob": 0, "errori": 0})
    assert a.hash_prec == eventi.HASH_ZERO
    assert b.hash_prec == a.hash and b.id == a.id + 1
    assert eventi.verifica_catena() == []


def test_tipo_sconosciuto_rifiutato():
    with pytest.raises(ValueError):
        eventi.scrivi("inventato.tipo")


@pytest.mark.parametrize("sql", ["UPDATE evento SET attore='x'", "DELETE FROM evento"])
def test_trigger_append_only(sql):
    eventi.scrivi("pratica.creata", pratica_id=1)
    with pytest.raises(IntegrityError, match="EVENTO_APPEND_ONLY"):
        with transaction.atomic(), connection.cursor() as c:
            c.execute(sql)
    assert Evento.objects.count() == 1


def test_manomissione_rilevata():
    eventi.scrivi("pratica.creata", pratica_id=1)
    ev = eventi.scrivi("pratica.creata", pratica_id=2)
    with connection.cursor() as c:  # si aggira il trigger solo per il test
        c.execute("DROP TRIGGER trg_evento_no_update")
        c.execute("UPDATE evento SET attore='falso' WHERE id=%s", [ev.id])
    assert eventi.verifica_catena() == [ev.id]


def test_idempotenza_riferimento():
    """WF-R28: lo stesso (pratica, tipo, riferimento) restituisce l'evento esistente."""
    a = eventi.scrivi("pec.consegnata", pratica_id=5, riferimento="<m1@x>")
    b = eventi.scrivi("pec.consegnata", pratica_id=5, riferimento="<m1@x>")
    assert a.id == b.id and Evento.objects.count() == 1
    # Il vincolo unico resta come rete di sicurezza contro inserimenti diretti
    with pytest.raises(IntegrityError), transaction.atomic():
        Evento.objects.create(avvenuto_il=a.avvenuto_il, tipo=a.tipo, pratica_id=5, riferimento="<m1@x>",
                              attore="x", dati={}, pubblico=False, hash_prec="0" * 64, hash="1" * 64)


def test_idempotenza_non_annulla_la_transazione_esterna():
    with transaction.atomic():
        eventi.scrivi("pec.consegnata", pratica_id=6, riferimento="r")
        eventi.scrivi("pec.consegnata", pratica_id=6, riferimento="r")
        eventi.scrivi("pec.accettata", pratica_id=6, riferimento="r")
    assert Evento.objects.count() == 2 and eventi.verifica_catena() == []


def test_datetime_naive_rifiutato():
    with pytest.raises(ValueError):
        eventi.scrivi("pratica.creata", avvenuto_il=datetime(2026, 1, 1, 12, 0))


def test_dati_non_json_puri_restano_verificabili():
    from decimal import Decimal

    eventi.scrivi("pratica.creata", dati={"t": (1, 2), "f": 1.0, "d": Decimal("0.93")})
    assert eventi.verifica_catena() == []


def test_fuso_diverso_stesso_hash():
    ev = eventi.scrivi("pratica.creata", avvenuto_il=datetime(2026, 3, 29, 1, 30, tzinfo=ZoneInfo("America/New_York")))
    assert eventi.verifica_catena() == []
    assert Evento.objects.get(id=ev.id).hash == ev.hash


@pytest.mark.django_db(transaction=True, serialized_rollback=True)
def test_scritture_concorrenti_da_due_thread():
    """CA-18: due connessioni scrivono insieme, la catena resta integra."""
    import threading

    from django.db import connections

    errori = []

    def lavora():
        try:
            for _ in range(50):
                with transaction.atomic():
                    eventi.scrivi("pratica.creata")
        except Exception as e:  # noqa: BLE001
            errori.append(e)
        finally:
            connections.close_all()

    t = [threading.Thread(target=lavora) for _ in range(2)]
    [x.start() for x in t]
    [x.join() for x in t]
    try:
        assert errori == []
        assert Evento.objects.count() == 100 and eventi.verifica_catena() == []
    finally:
        # Il flush di fine test cancellerebbe eventi: si tolgono i trigger solo per pulire
        import importlib

        m2 = importlib.import_module("aco.core.migrations.0002_evento_trigger_parametri")
        with connection.cursor() as c:
            for q in filter(str.strip, m2.TRIGGER_INDIETRO.split(";")):
                c.execute(q)
            c.execute("DELETE FROM evento")
            for q in ("CREATE TRIGGER trg_evento_no_update BEFORE UPDATE ON evento "
                      "BEGIN SELECT RAISE(ABORT, 'EVENTO_APPEND_ONLY'); END",
                      "CREATE TRIGGER trg_evento_no_delete BEFORE DELETE ON evento "
                      "BEGIN SELECT RAISE(ABORT, 'EVENTO_APPEND_ONLY'); END"):
                c.execute(q)


def test_trigger_presenti_e_parametro_default():
    with connection.cursor() as c:
        c.execute("SELECT name FROM sqlite_schema WHERE type='trigger'")
        nomi = {r[0] for r in c.fetchall()}
    assert {"trg_evento_no_update", "trg_evento_no_delete"} <= nomi
    assert ParametroIstanza.objects.get(nome="giorni_fra_richieste_per_ente").valore == 7
