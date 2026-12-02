# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tabelle di dominio di 01 § 5-6: transizioni della pratica (CA-05, CA-16), trigger
rifiutati anche con SQL diretto, slot per ente (CA-03 in un processo, CA-04, CA-17),
documenti pubblici (CA-12), codici e ruoli (CA-15), RICH-R01, TPL-R01, CAMP-R03, EVT-R03."""
from collections import deque
from datetime import date, datetime, timezone

import pytest
from django.db import IntegrityError, connection, transaction

from aco.core import eventi
from aco.core.models import Blob, Evento, ParametroIstanza, Utente
from aco.enti.models import Ente
from aco.pratiche import transizioni as tr
from aco.pratiche.models import (Campagna, CasellaPec, DocumentoRicevuto, FirmaAutografa, Pratica,
                                 Rappresentanza, Richiedente, RuoloUtente, SlotInvio, Template,
                                 TemplateVersione)
from aco.pratiche.models import _STATI_CON_CONSEGNA
from aco.pratiche.servizi import crea_pratica

pytestmark = pytest.mark.django_db
ORA = datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)


def _sql(sql, params=()):
    with transaction.atomic(), connection.cursor() as c:
        c.execute(sql, params)


@pytest.fixture
def base():
    u = Utente.objects.create(email="a@esempio.it", nome_visibile="A", creato_il=ORA)
    r = Richiedente.objects.create(utente=u, tipo="persona_fisica", denominazione="Mario Rossi",
                                   codice_fiscale="RSSMRA80A01H501U", creato_il=ORA)
    cas = CasellaPec.objects.create(richiedente=r, indirizzo="ricerca@pec.esempio.it", smtp_host="smtp.x",
                                    imap_host="imap.x", utente="ricerca@pec.esempio.it", password="p")
    ente = Ente.objects.create(codice_ipa="c_x000", denominazione="Comune di Esempio",
                               pec_istituzionale="protocollo@pec.comune.esempio.it")
    blob = Blob.objects.create(sha256="a" * 64, byte=1, tipo_mime="text/plain", creato_il=ORA)
    t = Template.objects.create(codice="foia-base", tipo="richiesta_generalizzato")
    tv = TemplateVersione.objects.create(template=t, versione=1, corpo_blob=blob, schema_variabili={})
    return dict(utente=u, richiedente=r, casella=cas, ente=ente, blob=blob, tv=tv)


def _pratica(base, tipo="generalizzato", campagna=None):
    return crea_pratica(ente=base["ente"], richiedente=base["richiedente"], casella=base["casella"],
                        template_versione=base["tv"], tipo_accesso=tipo, oggetto="Contratti cloud",
                        variabili={}, pec_destinatario=base["ente"].pec_istituzionale,
                        motivo_instradamento="pec IndicePA", campagna=campagna)


def _campi(a):
    campi = {}
    if a == "chiusa":
        campi["esito"] = "ritirata"
    if a in _STATI_CON_CONSEGNA:
        campi["data_consegna"] = ORA
    return campi


def _percorso(a, tipo):
    """Cammino più breve da bozza ad «a» sulla tabella, rispettando il tipo di accesso."""
    vietati = tr.SOLO_GENERALIZZATO if tipo == "semplice" else tr.SOLO_SEMPLICE
    prec, coda = {"bozza": None}, deque(["bozza"])
    while coda:
        s = coda.popleft()
        for da, b in tr.COPPIE:
            if da == s and b not in prec and b not in vietati:
                prec[b] = s
                coda.append(b)
    passi, s = [], a
    while prec[s] is not None:
        passi.append(s)
        s = prec[s]
    return passi[::-1]


def _porta(p, a):
    for s in _percorso(a, p.tipo_accesso):
        tr.transita(p, s, "test", **_campi(s))
    return p


def _tipo_per(da, a):
    return "semplice" if "potere_sostitutivo" in (da, a) else "generalizzato"


@pytest.mark.parametrize("da,a", tr.COPPIE, ids=[f"{d}->{a}" for d, a in tr.COPPIE])
def test_ca05_ogni_transizione_aggiorna_pratica_e_scrive_evento(base, da, a):
    p = _porta(_pratica(base, _tipo_per(da, a)), da)
    assert p.stato == da
    tr.transita(p, a, "test", **_campi(a))
    p.refresh_from_db()
    assert p.stato == a
    ev = Evento.objects.filter(pratica_id=p.id).order_by("-id").first()
    assert ev.tipo == "pratica.stato_cambiato" and (ev.dati["da"], ev.dati["a"]) == (da, a)
    assert eventi.verifica_catena() == []


def test_t11_ritorno_solo_allo_stato_precedente(base):
    p = _porta(_pratica(base), "sollecitata")
    tr.transita(p, "da_classificare", "messaggio dell'ente")
    assert p.stato_precedente == "sollecitata"
    with pytest.raises(tr.TransizioneNonAmmessa):
        tr.transita(p, "in_attesa_risposta", "ricevuta di protocollo")
    tr.transita(p, "sollecitata", "ricevuta di protocollo")
    assert Pratica.objects.get(id=p.id).stato == "sollecitata"


def test_transizione_fuori_tabella_rifiutata_anche_con_sql(base):
    p = _pratica(base)
    with pytest.raises(tr.TransizioneNonAmmessa):
        tr.transita(p, "consegnata", "salto")
    # anche con l'evento scritto, l'UPDATE diretto bozza -> consegnata è rifiutato dal trigger
    eventi.scrivi("pratica.stato_cambiato", dati={"da": "bozza", "a": "consegnata"}, pratica_id=p.id)
    with pytest.raises(IntegrityError, match="TRANSIZIONE_NON_AMMESSA"):
        _sql("UPDATE pratica SET stato='consegnata', data_consegna='2026-12-01 09:00:00' WHERE id=%s", [p.id])
    assert Pratica.objects.get(id=p.id).stato == "bozza"


def test_stato_senza_evento_rifiutato(base):
    p = _pratica(base)
    with pytest.raises(IntegrityError, match="STATO_SENZA_EVENTO"):
        _sql("UPDATE pratica SET stato='approvata' WHERE id=%s", [p.id])


def test_terminale_e_nascita_in_bozza(base):
    p = _porta(_pratica(base), "annullata")
    eventi.scrivi("pratica.stato_cambiato", dati={"da": "annullata", "a": "bozza"}, pratica_id=p.id)
    with pytest.raises(IntegrityError, match="TRANSIZIONE_NON_AMMESSA"):
        _sql("UPDATE pratica SET stato='bozza' WHERE id=%s", [p.id])
    with pytest.raises(IntegrityError, match="PRATICA_NASCE_BOZZA"):
        _sql("INSERT INTO pratica (codice, ente_id, richiedente_id, casella_id, template_versione_id, tipo_accesso,"
             " oggetto, variabili, pec_destinatario, motivo_instradamento, stato, richiede_revisione, creata_il)"
             " SELECT 'ACO-2026-ZZZZZZ', ente_id, richiedente_id, casella_id, template_versione_id, tipo_accesso,"
             " oggetto, variabili, pec_destinatario, motivo_instradamento, 'in_coda', 0, creata_il"
             " FROM pratica WHERE id=%s", [p.id])


def test_chiusa_richiede_esito(base):
    p = _porta(_pratica(base), "errore_invio")
    with pytest.raises(IntegrityError, match="pratica_chiusa_con_esito"):
        tr.transita(p, "chiusa", "abbandono")


def test_ca16_semplice_niente_riesame(base):
    p = _porta(_pratica(base, "semplice"), "riesame_da_decidere")
    with pytest.raises(tr.TransizioneNonAmmessa):
        tr.transita(p, "riesame_inviato", "riesame")
    eventi.scrivi("pratica.stato_cambiato", dati={"da": "riesame_da_decidere", "a": "riesame_inviato"},
                  pratica_id=p.id)
    with pytest.raises(IntegrityError, match="SEMPLICE_NO_RIESAME"):
        _sql("UPDATE pratica SET stato='riesame_inviato' WHERE id=%s", [p.id])
    tr.transita(p, "potere_sostitutivo", "silenzio")  # al posto del riesame (PRA-R05)
    with pytest.raises(IntegrityError, match="PRATICA_TIPO_IMMUTABILE"):
        _sql("UPDATE pratica SET tipo_accesso='generalizzato' WHERE id=%s", [p.id])


def test_generalizzato_niente_potere_sostitutivo(base):
    p = _porta(_pratica(base), "riesame_da_decidere")
    with pytest.raises(tr.TransizioneNonAmmessa):
        tr.transita(p, "potere_sostitutivo", "silenzio")


def test_stato_precedente_non_manomissibile(base):
    p = _porta(_pratica(base), "in_attesa_risposta")
    tr.transita(p, "da_classificare", "messaggio")
    with pytest.raises(IntegrityError, match="STATO_PRECEDENTE_NON_VALIDO"):
        _sql("UPDATE pratica SET stato_precedente='bozza' WHERE id=%s", [p.id])


def test_codice_pratica_ed_evento_creata(base):
    p = _pratica(base)
    assert p.codice.startswith("ACO-2026-") and len(p.codice) == 15
    assert Evento.objects.get(pratica_id=p.id).tipo == "pratica.creata"


# ------------------------------------------------------------------ slot per ente (§ 6)

def _slot(base, p, giorno, pec=None, ente=None):
    return SlotInvio.objects.create(ente=ente or base["ente"], giorno=giorno, pratica=p,
                                    pec_norm=pec or "protocollo@pec.comune.esempio.it", prenotato_il=ORA)


def test_ca03_limite_per_ente_n_giorni(base):
    p1, p2 = _pratica(base), _pratica(base)
    _slot(base, p1, date(2026, 12, 4))
    with pytest.raises(IntegrityError, match="LIMITE_PER_ENTE"):
        with transaction.atomic():
            _slot(base, p2, date(2026, 12, 7))  # settimane ISO diverse: conta solo N giorni
    _slot(base, p2, date(2026, 12, 11))
    # stessa PEC su un'altra riga ente (doppione IndicePA): stesso ente
    altro = Ente.objects.create(codice_ipa="c_x001", denominazione="Doppione",
                                pec_istituzionale="protocollo@pec.comune.esempio.it")
    with pytest.raises(IntegrityError, match="LIMITE_PER_ENTE"):
        with transaction.atomic():
            _slot(base, p2, date(2026, 12, 12), ente=altro)


def test_parametro_n_letto_dal_trigger(base):
    ParametroIstanza.objects.filter(nome="giorni_fra_richieste_per_ente").update(valore=14)
    p = _pratica(base)
    _slot(base, p, date(2026, 12, 4))
    with pytest.raises(IntegrityError, match="LIMITE_PER_ENTE"):
        with transaction.atomic():
            _slot(base, p, date(2026, 12, 14))
    _slot(base, p, date(2026, 12, 18))


def test_ca17_nuovo_tentativo_stessa_pratica(base):
    p = _pratica(base)
    _slot(base, p, date(2026, 12, 4))
    with pytest.raises(IntegrityError, match="LIMITE_PER_ENTE"):
        with transaction.atomic():
            _slot(base, p, date(2026, 12, 10))
    _slot(base, p, date(2026, 12, 11))
    assert SlotInvio.objects.filter(pratica=p).count() == 2


@pytest.mark.parametrize("sql,errore", [
    ("UPDATE slot_invio SET giorno='2026-11-01'", "SLOT_IMMUTABILE"),
    ("UPDATE slot_invio SET ente_id=ente_id+1", "SLOT_IMMUTABILE"),
    ("DELETE FROM slot_invio", "SLOT_NON_CANCELLABILE"),
])
def test_ca03_ca04_slot_non_si_aggira(base, sql, errore):
    _slot(base, _pratica(base), date(2026, 12, 4))
    with pytest.raises(IntegrityError, match=errore):
        _sql(sql)
    _sql("UPDATE slot_invio SET stato='usato'")  # lo stato invece si aggiorna


@pytest.mark.django_db(transaction=True, serialized_rollback=True)
def test_ca03_venti_thread_un_solo_slot(base):
    import threading

    p = [_pratica(base) for _ in range(20)]
    esiti, barriera = [], threading.Barrier(20)

    def prova(i):
        barriera.wait()
        try:
            with transaction.atomic():
                _slot(base, p[i], date(2026, 12, 4))
            esiti.append("ok")
        except IntegrityError as e:
            esiti.append(str(e))
        finally:
            connection.close()

    th = [threading.Thread(target=prova, args=(i,)) for i in range(20)]
    for t in th:
        t.start()
    for t in th:
        t.join()
    try:
        assert esiti.count("ok") == 1 and SlotInvio.objects.count() == 1
        assert all("LIMITE_PER_ENTE" in e for e in esiti if e != "ok")
    finally:
        _svuota_append_only()


def _svuota_append_only():
    """Il flush di fine test non può cancellare evento e slot_invio: si tolgono i trigger di
    cancellazione solo per pulire e si rimettono subito (le tabelle vuote non li fanno scattare)."""
    with connection.cursor() as c:
        sql = dict(c.execute("SELECT name, sql FROM sqlite_schema WHERE type='trigger' AND name IN "
                             "('trg_evento_no_delete','trg_slot_immutabile','audit_no_delete')").fetchall())
        for nome in sql:
            c.execute(f"DROP TRIGGER {nome}")
        c.execute("DELETE FROM slot_invio")
        c.execute("DELETE FROM evento")
        c.execute("DELETE FROM audit_ip")
        c.execute("DELETE FROM audit")
        for testo in sql.values():
            c.execute(testo)


# ------------------------------------------------------------------ altre regole

def test_rich_r01_rappresentanza_tipi(base):
    pg = Richiedente.objects.create(utente=base["utente"], tipo="persona_giuridica",
                                    denominazione="Associazione Esempio APS", codice_fiscale="01234567890",
                                    creato_il=ORA)
    Rappresentanza.objects.create(persona_fisica=base["richiedente"], persona_giuridica=pg,
                                  rapporto="legale_rappresentante", valido_dal=date(2026, 1, 1))
    with pytest.raises(IntegrityError, match="RAPPRESENTANZA_TIPI"):
        with transaction.atomic():
            Rappresentanza.objects.create(persona_fisica=pg, persona_giuridica=base["richiedente"],
                                          rapporto="delegato", valido_dal=date(2026, 1, 1))
    with pytest.raises(IntegrityError, match="RICHIEDENTE_TIPO_IMMUTABILE"):
        _sql("UPDATE richiedente SET tipo='persona_fisica' WHERE id=%s", [pg.id])


def test_tpl_r01_versione_approvata_immutabile(base):
    tv = base["tv"]
    tv.approvato_il, tv.approvato_da = ORA, base["utente"]
    tv.save()
    with pytest.raises(IntegrityError, match="TEMPLATE_APPROVATO_IMMUTABILE"):
        _sql("UPDATE template_versione SET max_documenti=3 WHERE id=%s", [tv.id])


def _campagna(base, codice="contratti-cloud-2026", pubblica=False):
    return Campagna.objects.create(codice=codice, titolo="T", pubblica=pubblica, creata_da=base["utente"],
                                   richiedente=base["richiedente"], casella=base["casella"],
                                   template_versione=base["tv"], limiti={}, creata_il=ORA)


def test_ca15_codice_campagna_e_ruoli(base):
    with pytest.raises(IntegrityError, match="campagna_codice"):
        with transaction.atomic():
            _campagna(base, codice="Ab_!")
    RuoloUtente.objects.create(utente=base["utente"], ruolo="utente")
    with pytest.raises(IntegrityError):
        with transaction.atomic():
            RuoloUtente.objects.create(utente=base["utente"], ruolo="utente")
    with pytest.raises(IntegrityError, match="ruolo_utente_ruolo"):
        with transaction.atomic():
            RuoloUtente.objects.create(utente=base["utente"], ruolo="operatore")


def test_camp_r03_approvazione_solo_dopo_prova_e_template_approvato(base):
    c = _campagna(base)
    with pytest.raises(IntegrityError, match="CAMPAGNA_NON_APPROVABILE"):
        _sql("UPDATE campagna SET stato='approvata' WHERE id=%s", [c.id])
    eventi.scrivi("campagna.prova_a_secco", dati={"esito": "ok"}, campagna_id=c.id)
    with pytest.raises(IntegrityError, match="CAMPAGNA_NON_APPROVABILE"):  # template non approvato
        _sql("UPDATE campagna SET stato='approvata' WHERE id=%s", [c.id])
    TemplateVersione.objects.filter(id=base["tv"].id).update(approvato_il=ORA)
    _sql("UPDATE campagna SET stato='approvata' WHERE id=%s", [c.id])


def test_ca12_documento_pubblico_solo_campagna_pubblica_e_oscurato(base):
    privata = _pratica(base, campagna=_campagna(base))
    with pytest.raises(IntegrityError, match="DOCUMENTO_NON_PUBBLICABILE"):
        with transaction.atomic():
            DocumentoRicevuto.objects.create(pratica=privata, tipo="link", url="https://x", pubblico=True,
                                             oscuramento="non_serve")
    pubblica = _pratica(base, campagna=_campagna(base, "pubblica-1", pubblica=True))
    with pytest.raises(IntegrityError, match="documento_pubblico_oscurato"):
        with transaction.atomic():
            DocumentoRicevuto.objects.create(pratica=pubblica, tipo="link", url="https://x", pubblico=True)
    d = DocumentoRicevuto.objects.create(pratica=pubblica, tipo="link", url="https://x", pubblico=True,
                                         oscuramento="non_serve")
    d2 = DocumentoRicevuto.objects.create(pratica=privata, tipo="link", url="https://x", oscuramento="fatto")
    with pytest.raises(IntegrityError, match="DOCUMENTO_NON_PUBBLICABILE"):
        _sql("UPDATE documento_ricevuto SET pubblico=1 WHERE id=%s", [d2.id])
    assert d.pubblico


def test_evt_r03_evento_pubblico_solo_campagna_pubblica(base):
    p = _pratica(base)
    with pytest.raises(IntegrityError, match="EVENTO_NON_PUBBLICABILE"):
        eventi.scrivi("pec.inviata", pratica_id=p.id, pubblico=True)
    pub = _pratica(base, campagna=_campagna(base, "pubblica-2", pubblica=True))
    assert Evento.objects.filter(pratica_id=pub.id, pubblico=True).count() == 1  # pratica.creata
    tr.transita(pub, "approvata", "test")
    assert Evento.objects.filter(pratica_id=pub.id, pubblico=True).count() == 2


def test_firma_attiva_unica_e_limiti_casella(base):
    r = base["richiedente"]
    FirmaAutografa.objects.create(richiedente=r, sha256_png="b" * 64, soglia=128, creata_il=ORA)
    with pytest.raises(IntegrityError, match="firma_autografa"):
        with transaction.atomic():
            FirmaAutografa.objects.create(richiedente=r, sha256_png="c" * 64, soglia=128, creata_il=ORA)
    with pytest.raises(IntegrityError, match="casella_max_giorno"):
        _sql("UPDATE casella_pec SET max_per_giorno=0")
