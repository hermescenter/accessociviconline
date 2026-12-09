# SPDX-License-Identifier: AGPL-3.0-or-later
"""Integrazione PEC con server SMTP e IMAP finti locali (16 TST-R20-R24, R51; 02 PEC-R73,
criteri 2-8, 10-13): invio, ricevute, risposte, limiti, pause, idempotenza."""
import hashlib
import random
from datetime import datetime, timedelta, timezone
from email import message_from_bytes, policy

import pytest
from django.db import connection

from aco.core.models import Blob, Evento
from aco.enti.models import Ente
from aco.pec import anomalie, caselle, invio, ricezione
from aco.pratiche import transizioni as tr
from aco.pratiche.models import (CasellaPec, MessaggioPec, Pratica, RicevutaPec, SlotInvio, Template,
                                 TemplateVersione)
from aco.pratiche.servizi import crea_pratica
from pec_finti import ORA_TEST, busta_trasporto, ricevuta

pytestmark = pytest.mark.django_db
RNG = random.Random(0)


def _ente(n=0):
    return Ente.objects.create(codice_ipa=f"c_x{n:03d}", denominazione=f"Comune {n}",
                               pec_istituzionale=f"protocollo{n}@pec.comune.esempio.it")


def _pratica(g, ente=None, stato="in_coda"):
    ente = ente or _ente(Ente.objects.count())
    blob = Blob.objects.get_or_create(sha256="a" * 64, defaults=dict(byte=1, tipo_mime="text/plain", creato_il=ORA_TEST))[0]
    t = Template.objects.get_or_create(codice="foia", tipo="richiesta_generalizzato")[0]
    tv = TemplateVersione.objects.get_or_create(template=t, versione=1, defaults=dict(corpo_blob=blob, schema_variabili={}))[0]
    p = crea_pratica(ente=ente, richiedente=g.richiedente, casella=g.casella, template_versione=tv,
                     tipo_accesso="generalizzato", oggetto="Istanza di accesso civico generalizzato", variabili={},
                     pec_destinatario=ente.pec_istituzionale, motivo_instradamento="pec IndicePA",
                     creata_il=ORA_TEST)
    for s in ("approvata", "in_coda")[: ("bozza", "approvata", "in_coda").index(stato)]:
        tr.transita(p, s, "test")
    return p


def _richiesta(g, ente=None, allegato=True):
    p = _pratica(g, ente)
    allegati = [("richiesta.pdf", "application/pdf", b"%PDF-1.7 finto")] if allegato else []
    return p, invio.prepara(p, "richiesta", "Si chiede l'accesso ai contratti cloud.", allegati=allegati, ora=ORA_TEST)


def _ric(g, m, tipo, **kw):
    kw.setdefault("consegna", m.a)
    return ricevuta(tipo, msgid=m.message_id, mittente=m.da, destinatario=m.a, oggetto=m.oggetto,
                    firmatario=kw.pop("firmatario", g.firmatario), **kw)


def _ricarica(*oggetti):
    for o in oggetti:
        o.refresh_from_db()


# ---------------------------------------------------------------- invio

@pytest.mark.parametrize("modo", ["ssl", "starttls"])
def test_invio_bytes_identici_e_slot(request, modo):
    request.node.add_marker(pytest.mark.tls(modo))
    g = request.getfixturevalue("gestore")
    p, m = _richiesta(g)
    stat = invio.invia_casella(g.casella, ora=ORA_TEST)
    assert stat["inviati"] == 1
    da, a, dati = g.smtp.ricevuti[0]
    assert (da, a) == ("ricerca@pec.esempio.it", [p.pec_destinatario])  # PEC-R15
    assert hashlib.sha256(dati).hexdigest() == m.eml_blob_id  # criterio 12
    msg = message_from_bytes(dati, policy=policy.default)
    assert msg["Message-ID"] == m.message_id and f"[{p.codice}]" in msg["Subject"]  # PEC-R11, R12
    assert msg["X-ACO-Pratica"] == p.codice and msg["X-TipoRicevuta"] == "completa"
    _ricarica(p, m)
    assert (p.stato, m.stato_pec, m.smtp_tentativi) == ("inviata", "inviato", 1)
    assert SlotInvio.objects.get(messaggio=m).stato == "usato"
    assert invio.invia_casella(g.casella, ora=ORA_TEST + timedelta(minutes=5))["inviati"] == 0  # nessun doppio invio


def test_ciclo_completo_ricevute(gestore):
    """Criteri 2 e 3: consegnato_il è la data di daticert; due letture = una ricevuta e un evento."""
    g = gestore
    p, m = _richiesta(g)
    invio.invia_casella(g.casella, ora=ORA_TEST)
    acc = _ric(g, m, "accettazione", data=datetime(2027, 3, 2, 10, 30, 5))
    con = _ric(g, m, "avvenuta-consegna", data=datetime(2027, 3, 2, 10, 31, 2))
    g.cas_imap.aggiungi(acc)
    g.cas_imap.aggiungi(con)
    g.cas_imap.aggiungi(con)  # ricevuta duplicata nella casella
    stat = ricezione.leggi_casella(g.casella, ora=ORA_TEST + timedelta(minutes=5))
    assert stat["letti"] == 3 and stat["esiti"] == {"registrata": 2, "duplicato": 1}
    _ricarica(p, m)
    assert m.stato_pec == "consegnato" and p.stato == "in_attesa_risposta"
    assert p.data_consegna == datetime(2027, 3, 2, 9, 31, 2, tzinfo=timezone.utc)  # +0100 dal daticert
    assert RicevutaPec.objects.filter(messaggio=m).count() == 2
    assert not hasattr(RicevutaPec, "firma_gestore")  # D-32: nessuna verifica né stato della firma
    # rilettura dello stesso .eml (worker riavviato): niente di nuovo
    prima = Evento.objects.count()
    assert ricezione.elabora(g.casella, con) == "duplicato"
    assert Evento.objects.count() == prima
    assert not p.richiede_revisione


def test_ricevute_in_ordine_invertito_e_monotone(gestore):
    g = gestore
    p, m = _richiesta(g)
    invio.invia_casella(g.casella, ora=ORA_TEST)
    ricezione.elabora(g.casella, _ric(g, m, "avvenuta-consegna"))
    ricezione.elabora(g.casella, _ric(g, m, "accettazione"))  # arriva dopo: non torna indietro (PEC-R55)
    _ricarica(p, m)
    assert m.stato_pec == "consegnato" and p.stato == "in_attesa_risposta"


def test_mancata_consegna_senza_nuovo_invio(gestore):
    """Criterio 7 e PEC-R56: errore_invio, slot consumato, nessun invio automatico."""
    g = gestore
    p, m = _richiesta(g)
    invio.invia_casella(g.casella, ora=ORA_TEST)
    ricezione.elabora(g.casella, _ric(g, m, "accettazione"))
    ricezione.elabora(g.casella, _ric(g, m, "errore-consegna", errore="no-dest", errore_esteso="5.1.1 - casella inesistente"))
    _ricarica(p, m)
    assert (m.stato_pec, p.stato, p.richiede_revisione) == ("mancata_consegna", "errore_invio", True)
    assert SlotInvio.objects.get(messaggio=m).stato == "fallito_consegna"
    assert Evento.objects.filter(tipo="pec.anomalia", dati__codice="A-INDICEPA").exists()
    invio.invia_casella(g.casella, ora=ORA_TEST + timedelta(minutes=30))
    assert len(g.smtp.ricevuti) == 1


def test_consegna_ad_alias_e_firma_ignorata(gestore):
    """PEC-R53 (A-DEST); D-32: una ricevuta firmata da una CA sconosciuta vale come le altre (la firma non si verifica)."""
    from pec_finti import Ca

    g = gestore
    p, m = _richiesta(g)
    invio.invia_casella(g.casella, ora=ORA_TEST)
    estraneo = Ca("CA sconosciuta").emetti("Altro gestore")
    ricezione.elabora(g.casella, _ric(g, m, "avvenuta-consegna", consegna="protocollo.generale@pec.comune.esempio.it",
                                      firmatario=estraneo))
    _ricarica(p, m)
    assert m.stato_pec == "consegnato" and m.richiede_revisione and p.richiede_revisione
    assert RicevutaPec.objects.filter(messaggio=m).count() == 1
    codici = set(Evento.objects.filter(tipo="pec.anomalia").values_list("dati__codice", flat=True))
    assert codici == {"A-DEST"}  # nessuna anomalia sulla firma
    assert not any("firma" in e.dati for e in Evento.objects.filter(tipo__startswith="pec."))


def test_ricevuta_orfana(gestore):
    g = gestore
    dati = ricevuta("accettazione", msgid="<sconosciuto@altrove.it>", mittente=g.casella.indirizzo,
                    destinatario="x@pec.y.it", firmatario=g.firmatario)
    assert ricezione.elabora(g.casella, dati) == "orfana"
    assert RicevutaPec.objects.get().messaggio is None
    assert Evento.objects.filter(tipo="pec.non_collegato", dati__motivo="ricevuta_orfana").exists()


# ---------------------------------------------------------------- risposte dell'ente

def test_risposta_ente_e_riapertura(gestore):
    """T10 su In-Reply-To; dopo la chiusura una nuova risposta riapre (T31, decisione di Fabio)."""
    g = gestore
    p, m = _richiesta(g)
    invio.invia_casella(g.casella, ora=ORA_TEST)
    ricezione.elabora(g.casella, _ric(g, m, "avvenuta-consegna"))
    risposta = busta_trasporto(da=p.pec_destinatario, a=g.casella.indirizzo, oggetto="Re: istanza",
                               testo="Si trasmettono i documenti.", in_reply_to=m.message_id, firmatario=g.firmatario,
                               allegati=[("contratti.pdf", "application/pdf", b"%PDF finto")])
    assert ricezione.elabora(g.casella, risposta) == "collegato"
    p.refresh_from_db()
    assert (p.stato, p.stato_precedente) == ("da_classificare", "in_attesa_risposta")
    entrata = MessaggioPec.objects.get(direzione="entrata")
    assert (entrata.tipo, entrata.pratica_id) == ("risposta_ente", p.id)
    assert entrata.postacert_blob_id
    tr.transita(p, "chiusa", "test", esito="accolta")
    tardiva = busta_trasporto(da=p.pec_destinatario, a=g.casella.indirizzo, oggetto=f"Integrazione [{p.codice}]",
                              testo="Ulteriori documenti.", firmatario=g.firmatario)
    assert ricezione.elabora(g.casella, tardiva) == "collegato"  # chiave 4: codice pratica
    p.refresh_from_db()
    assert (p.stato, p.esito, p.stato_precedente) == ("da_classificare", None, "chiusa")
    ultimo = Evento.objects.filter(tipo="pratica.stato_cambiato", pratica_id=p.id).latest("id")
    assert ultimo.dati["transizione"] == "T31"


def test_risposta_solo_dal_mittente_e_non_collegata(gestore):
    g = gestore
    p, m = _richiesta(g)
    invio.invia_casella(g.casella, ora=ORA_TEST)
    ricezione.elabora(g.casella, _ric(g, m, "avvenuta-consegna"))
    debole = busta_trasporto(da=p.pec_destinatario, a=g.casella.indirizzo, oggetto="Comunicazione",
                             testo="Vedi allegato.", firmatario=g.firmatario)
    assert ricezione.elabora(g.casella, debole) == "collegato_debole"
    p.refresh_from_db()
    assert p.stato == "in_attesa_risposta" and p.richiede_revisione  # PEC-R52
    estranea = busta_trasporto(da="newsletter@pec.altro.it", a=g.casella.indirizzo, oggetto="Offerta",
                               testo="...", firmatario=g.firmatario)
    assert ricezione.elabora(g.casella, estranea) == "da_smistare"
    assert MessaggioPec.objects.get(da="newsletter@pec.altro.it").pratica_id is None


# ---------------------------------------------------------------- limiti per casella (decisione I)

def _solleciti(g, n):
    """Seguiti senza slot (LIM-R04): misurano solo i limiti della casella."""
    out = []
    for _ in range(n):
        p = _pratica(g)
        out.append(invio.prepara(p, "sollecito", "Sollecito.", ora=ORA_TEST))
    return out


def test_limiti_minuto_ora_giorno(gestore):
    g = gestore
    CasellaPec.objects.filter(id=g.casella.id).update(max_per_minuto=2, max_per_ora=3, max_per_giorno=4)
    _solleciti(g, 6)
    t = ORA_TEST
    assert invio.invia_casella(g.casella, ora=t)["inviati"] == 2
    assert invio.invia_casella(g.casella, ora=t + timedelta(seconds=30))["motivo_stop"] == "limite per minuto"
    assert invio.invia_casella(g.casella, ora=t + timedelta(seconds=61))["inviati"] == 1
    assert invio.invia_casella(g.casella, ora=t + timedelta(minutes=5))["motivo_stop"] == "limite per ora"
    assert invio.invia_casella(g.casella, ora=t + timedelta(minutes=61))["inviati"] == 1
    assert invio.invia_casella(g.casella, ora=t + timedelta(hours=3))["motivo_stop"] == "limite per giorno"
    # mezzanotte Europe/Rome = 23:00 UTC in inverno
    assert invio.invia_casella(g.casella, ora=datetime(2027, 3, 2, 22, 59, tzinfo=timezone.utc))["inviati"] == 0
    assert invio.invia_casella(g.casella, ora=datetime(2027, 3, 2, 23, 0, tzinfo=timezone.utc))["inviati"] == 2
    assert len(g.smtp.ricevuti) == 6


def test_limite_del_fornitore_pausa_e_ripresa(gestore):
    """PEC-R18h (1)-(6)."""
    g = gestore
    p, m = _richiesta(g)
    _solleciti(g, 2)
    g.smtp.risposte = ["421 4.7.0 Too many messages, try again later"]
    t = ORA_TEST
    stat = invio.invia_casella(g.casella, ora=t, rng=RNG)
    assert stat["motivo_stop"] == "limite del fornitore"
    _ricarica(g.casella, m, p)
    assert g.casella.pause_consecutive == 1 and g.casella.stato == "attiva"
    assert timedelta(minutes=4.5) <= g.casella.pausa_fino_a - t <= timedelta(minutes=5.5)  # (1)
    assert (m.stato_pec, m.smtp_tentativi, p.stato) == ("in_coda", 0, "in_coda")  # (2)
    slot = SlotInvio.objects.get(messaggio=m)
    assert slot.stato == "prenotato"
    assert invio.invia_casella(g.casella, ora=t + timedelta(minutes=3))["motivo_stop"] == "pausa"  # (3)
    stat = invio.invia_casella(g.casella, ora=t + timedelta(minutes=6))  # (4) un solo messaggio di prova
    assert stat["inviati"] == 1
    _ricarica(g.casella, m)
    assert g.casella.pause_consecutive == 0 and m.stato_pec == "inviato"
    assert SlotInvio.objects.get(messaggio=m).id == slot.id  # stesso slot
    assert invio.invia_casella(g.casella, ora=t + timedelta(minutes=7))["inviati"] == 2  # ripresa piena
    assert not Evento.objects.filter(tipo="pec.errore").exists()  # (6) niente A-SMTP


def test_cinque_pause_sospendono(gestore):
    g = gestore
    _solleciti(g, 1)
    g.smtp.risposte = ["452 4.5.3 Too many recipients, rate limit"] * 5
    t = ORA_TEST
    for _ in range(5):
        invio.invia_casella(g.casella, ora=t, rng=RNG)
        g.casella.refresh_from_db()
        t = g.casella.pausa_fino_a + timedelta(seconds=1)
    assert (g.casella.stato, g.casella.motivo_sospensione) == ("sospesa", "limite_fornitore")  # (5)
    assert Evento.objects.filter(tipo="pec.limite_fornitore").count() == 5
    assert Evento.objects.filter(tipo="pec.casella_stato", dati__motivo="limite_fornitore").count() == 1
    assert MessaggioPec.objects.get().stato_pec == "in_coda"
    assert invio.invia_casella(g.casella, ora=t + timedelta(days=1))["motivo_stop"] == "casella sospesa"


def test_errori_4xx_ritentano_poi_a_smtp(gestore):
    g = gestore
    (m,) = _solleciti(g, 1)
    g.smtp.risposte = ["451 4.3.0 Errore temporaneo del server"] * 3
    t = ORA_TEST
    invio.invia_casella(g.casella, ora=t)
    m.refresh_from_db()
    assert m.stato_pec == "in_coda" and m.prossimo_tentativo_il == t + timedelta(minutes=5)
    assert invio.invia_casella(g.casella, ora=t + timedelta(minutes=2))["inviati"] == 0  # attende
    invio.invia_casella(g.casella, ora=t + timedelta(minutes=5))
    invio.invia_casella(g.casella, ora=t + timedelta(minutes=25))
    _ricarica(m, g.casella)
    assert m.stato_pec == "errore_invio" and m.smtp_tentativi == 3
    assert (g.casella.stato, g.casella.motivo_sospensione) == ("sospesa", "errori_smtp")


def test_4xx_esauriti_su_richiesta_t33_e_rigioca(gestore):
    """T33 anche dopo tre 4xx; la storia degli eventi resta coerente (01 CA-06)."""
    from aco.core.rigioca import rigioca

    g = gestore
    p, m = _richiesta(g)
    g.smtp.risposte = ["451 4.3.0 Errore temporaneo del server"] * 3
    for minuti in (0, 5, 25):
        invio.invia_casella(g.casella, ora=ORA_TEST + timedelta(minutes=minuti))
    _ricarica(p, m)
    assert (m.stato_pec, m.smtp_tentativi, p.stato, p.richiede_revisione) == ("errore_invio", 3, "errore_invio", True)
    ev = Evento.objects.filter(pratica_id=p.id, tipo="pratica.stato_cambiato").latest("id")
    assert ev.dati["transizione"] == "T33"
    assert rigioca()["ok"]


def test_errore_5xx_consuma_lo_slot(gestore):
    g = gestore
    p, m = _richiesta(g)
    g.smtp.risposte = ["550 5.1.1 Mailbox unavailable"]
    invio.invia_casella(g.casella, ora=ORA_TEST)
    _ricarica(p, m)
    # T33 (Fabio, 1/12/2026): la pratica passa a errore_invio
    assert m.stato_pec == "errore_invio" and p.richiede_revisione and p.stato == "errore_invio"
    assert SlotInvio.objects.get(messaggio=m).stato == "non_partito"  # D-07


def test_slot_per_ente_rinvia_la_seconda_richiesta(gestore):
    """Criterio 6 (in un processo): la seconda richiesta allo stesso ente entro N giorni non parte."""
    g = gestore
    ente = _ente(99)
    _richiesta(g, ente)
    p2, m2 = _richiesta(g, ente)
    stat = invio.invia_casella(g.casella, ora=ORA_TEST)
    assert (stat["inviati"], stat["rinviati"]) == (1, 1)
    assert Evento.objects.filter(tipo="invio.rinviato", pratica_id=p2.id, dati__motivo="LIMITE_PER_ENTE").exists()
    m2.refresh_from_db()
    assert m2.stato_pec == "in_coda" and not SlotInvio.objects.filter(messaggio=m2).exists()


def test_finestra_solo_per_le_richieste(gestore, settings, monkeypatch):
    g = gestore
    _richiesta(g)
    _solleciti(g, 1)
    # di default si invia 7 giorni su 7 (D-29); con l'esclusione del fine settimana accesa il sabato è fuori dai
    # giorni utili per la richiesta, non per il sollecito
    monkeypatch.setattr(settings.CONF, "invio_escludi_weekend", True)
    sabato = datetime(2027, 3, 6, 18, 0, tzinfo=timezone.utc)
    stat = invio.invia_casella(g.casella, ora=sabato)
    assert (stat["inviati"], stat["rinviati"]) == (1, 1)
    assert MessaggioPec.objects.get(tipo="richiesta").stato_pec == "in_coda"


def test_sabato_si_invia_di_default(gestore):
    """04 LIM-08 (D-29, 3/12/2026): senza esclusioni accese la richiesta parte anche di sabato."""
    g = gestore
    _richiesta(g)
    sabato = datetime(2027, 3, 6, 18, 0, tzinfo=timezone.utc)
    assert invio.invia_casella(g.casella, ora=sabato)["inviati"] == 1


def test_segnalazione_mai_automatica(gestore):
    """Criterio 10 (parte del trasporto): una segnalazione ANAC non si prepara fuori dal comando manuale."""
    p = _pratica(gestore)
    with pytest.raises(invio.InvioRifiutato, match="segnalazione_non_manuale"):
        invio.prepara(p, "segnalazione_anac", "testo", ora=ORA_TEST)


# ---------------------------------------------------------------- credenziali, idempotenza, guasti

def test_credenziali_sbagliate_sospendono_e_prova_ripristina(gestore):
    g = gestore
    _solleciti(g, 1)
    CasellaPec.objects.filter(id=g.casella.id).update(password="sbagliata")
    stat = invio.invia_casella(g.casella, ora=ORA_TEST)
    g.casella.refresh_from_db()
    assert stat["motivo_stop"] == "credenziali" and (g.casella.stato, g.casella.motivo_sospensione) == ("sospesa", "credenziali")
    assert not g.smtp.ricevuti
    esito = caselle.prova(g.casella)
    assert not esito["ok"] and "credenziali" in esito["smtp"] and "credenziali" in esito["imap"]
    CasellaPec.objects.filter(id=g.casella.id).update(password=g.password)
    g.casella.refresh_from_db()
    esito = caselle.prova(g.casella)
    assert esito["ok"] and esito["cartelle"] == ["INBOX"]
    g.casella.refresh_from_db()
    assert g.casella.stato == "attiva" and g.casella.verificata_il


def test_imap_password_sbagliata(gestore):
    g = gestore
    CasellaPec.objects.filter(id=g.casella.id).update(password="sbagliata")
    assert ricezione.leggi_casella(g.casella)["errore"] == "credenziali"
    g.casella.refresh_from_db()
    assert g.casella.motivo_sospensione == "credenziali"
    assert ricezione.leggi_casella(g.casella)["errore"] == "casella sospesa"  # nessun ciclo di login


def test_invio_interrotto_non_si_ripete(gestore):
    """PEC-R19 e TST-R24: crash fra 250 e commit; nessun reinvio, recupero dalla ricevuta."""
    g = gestore
    p, m = _richiesta(g)
    SlotInvio.objects.create(ente=p.ente, giorno=ORA_TEST.date(), pratica=p, messaggio=m,
                             pec_norm=m.a.lower(), prenotato_il=ORA_TEST)
    MessaggioPec.objects.filter(id=m.id).update(smtp_iniziato_il=ORA_TEST, smtp_tentativi=1)
    assert invio.invia_casella(g.casella, ora=ORA_TEST + timedelta(minutes=15))["inviati"] == 0
    ricezione.elabora(g.casella, _ric(g, m, "accettazione"))
    _ricarica(p, m)
    assert (m.stato_pec, p.stato) == ("accettato", "accettata") and m.inviato_il
    assert SlotInvio.objects.get(messaggio=m).stato == "usato"


def test_invio_interrotto_senza_ricevuta_va_in_revisione(gestore):
    g = gestore
    p, m = _richiesta(g)
    MessaggioPec.objects.filter(id=m.id).update(smtp_iniziato_il=ORA_TEST, smtp_tentativi=1)
    assert anomalie.controlla(ora=ORA_TEST + timedelta(minutes=30))["invio_incerto"] == 0
    assert anomalie.controlla(ora=ORA_TEST + timedelta(minutes=41))["invio_incerto"] == 1
    _ricarica(p, m)
    assert m.richiede_revisione and p.richiede_revisione and m.stato_pec == "in_coda"
    assert not g.smtp.ricevuti


def test_a24h_e_consegna_tardiva(gestore):
    """Criterio 4 (24 h misurate sull'ultima lettura IMAP) e T32."""
    g = gestore
    p, m = _richiesta(g)
    invio.invia_casella(g.casella, ora=ORA_TEST)
    ricezione.leggi_casella(g.casella, ora=ORA_TEST + timedelta(hours=23))
    conta = anomalie.controlla(ora=ORA_TEST + timedelta(hours=30))
    assert conta["a_24h"] == 0 and conta["a_acc_30m"] == 1  # lettura ferma a 23 h
    ricezione.leggi_casella(g.casella, ora=ORA_TEST + timedelta(hours=25))
    conta = anomalie.controlla(ora=ORA_TEST + timedelta(hours=25))
    assert conta["a_24h"] == 1 and conta["a_acc_30m"] == 0  # A-ACC-30M già aperta
    _ricarica(p, m)
    assert (m.stato_pec, p.stato, p.richiede_revisione) == ("senza_ricevuta_24h", "errore_invio", True)
    ricezione.elabora(g.casella, _ric(g, m, "avvenuta-consegna"))
    _ricarica(p, m)
    assert (m.stato_pec, p.stato) == ("consegnato", "in_attesa_risposta")


def test_uidvalidity_cambiato_e_connessione_persa(gestore):
    """TST-R21: UIDVALIDITY cambiato (deduplica), connessione persa a metà senza perdite."""
    g = gestore
    _, m = _richiesta(g)
    invio.invia_casella(g.casella, ora=ORA_TEST)
    g.cas_imap.aggiungi(_ric(g, m, "accettazione"))
    g.cas_imap.aggiungi(_ric(g, m, "avvenuta-consegna"))
    g.cas_imap.fetch_rotto_dopo = 1
    assert ricezione.leggi_casella(g.casella)["errore"] == "illeggibile"
    g.casella.refresh_from_db()
    assert g.casella.ultimo_imap_uid == 1
    g.cas_imap.fetch_rotto_dopo = None
    assert ricezione.leggi_casella(g.casella)["letti"] == 1
    g.cas_imap.uidvalidity += 1
    stat = ricezione.leggi_casella(g.casella)
    assert stat["esiti"] == {"duplicato": 2}
    assert Evento.objects.filter(tipo="pec.uidvalidity_cambiato").count() == 1
    m.refresh_from_db()
    assert m.stato_pec == "consegnato"


def test_password_solo_nella_sua_colonna(gestore, settings):
    """Criterio 8: il segreto di prova non compare in eventi né archivio; nel DB una volta sola."""
    g = gestore
    _, m = _richiesta(g)
    invio.invia_casella(g.casella, ora=ORA_TEST)
    caselle.prova(g.casella)
    CasellaPec.objects.filter(id=g.casella.id).update(password="sbagliata")
    caselle.prova(g.casella)
    CasellaPec.objects.filter(id=g.casella.id).update(password=g.password)
    for ev in Evento.objects.all():
        assert g.password not in str(ev.dati)
    for f in (settings.DATI / "archivio").rglob("*"):
        if f.is_file():
            assert g.password.encode() not in f.read_bytes()
    with connection.cursor() as c:
        tabelle = [r[0] for r in c.execute("SELECT name FROM sqlite_schema WHERE type='table'")]
        trovate = 0
        for t in tabelle:
            colonne = [r[1] for r in c.execute(f'PRAGMA table_info("{t}")')]
            for col in colonne:
                trovate += c.execute(f'SELECT count(*) FROM "{t}" WHERE CAST("{col}" AS TEXT) LIKE ?',
                                     [f"%{g.password}%"]).fetchone()[0]
    assert trovate == 1


def test_cento_messaggi_tutti_gli_stati(gestore):
    """Chiusura di M2 in piccolo (index § 5): 100 messaggi, ogni ricevuta riconosciuta via IMAP."""
    g = gestore
    CasellaPec.objects.filter(id=g.casella.id).update(max_per_minuto=None, max_per_ora=None, max_per_giorno=500)
    msgs = _solleciti(g, 100)
    t = ORA_TEST
    while MessaggioPec.objects.filter(stato_pec="in_coda").exists():
        invio.invia_casella(g.casella, ora=t)
        t += timedelta(minutes=1)
    assert len(g.smtp.ricevuti) == 100
    finali = ["avvenuta-consegna", "errore-consegna", "non-accettazione", "rilevazione-virus", "preavviso-errore-consegna"]
    for i, m in enumerate(msgs):
        m.refresh_from_db()
        g.cas_imap.aggiungi(_ric(g, m, "accettazione"))
        g.cas_imap.aggiungi(_ric(g, m, "presa-in-carico"))
        g.cas_imap.aggiungi(_ric(g, m, finali[i % 5]))
    stat = ricezione.leggi_casella(g.casella, ora=t)
    assert stat["letti"] == 300 and stat["esiti"] == {"registrata": 300}
    conta = {s: MessaggioPec.objects.filter(stato_pec=s).count() for s in
             ("consegnato", "mancata_consegna", "non_accettato", "virus", "preavviso_mancata_consegna")}
    assert conta == dict.fromkeys(conta, 20)
    assert Pratica.objects.count() == 100


def test_cli_pec(gestore, capsys):
    """aco pec caselle | prova-casella | invia | leggi | anomalie | riprendi (02 PEC-R07)."""
    import json

    from aco.cli.principale import main

    g = gestore
    assert main(["pec", "caselle"]) == 0
    assert "ricerca@pec.esempio.it\tinvio_ricezione\tattiva" in capsys.readouterr().out
    assert main(["pec", "prova-casella", str(g.casella.id)]) == 0
    esito = json.loads(capsys.readouterr().out)
    assert esito["ok"] and g.password not in json.dumps(esito)
    assert main(["pec", "leggi", "--casella", g.casella.indirizzo]) == 0
    assert json.loads(capsys.readouterr().out)[g.casella.indirizzo]["letti"] == 0
    assert main(["pec", "invia"]) == 0 and main(["pec", "anomalie"]) == 0
    caselle.cambia_stato(g.casella, "sospesa", "manuale")
    assert main(["pec", "riprendi", "ricerca@pec.esempio.it"]) == 0
    g.casella.refresh_from_db()
    assert g.casella.stato == "attiva"
