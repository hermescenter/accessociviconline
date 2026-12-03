# SPDX-License-Identifier: AGPL-3.0-or-later
"""Decisione di Fabio del 2/12/2026 (D-27): più caselle PEC economiche, pool per campagna, taratura prudente dei
limiti, finestra di 24 ore, pausa per casella con ridistribuzione, ruoli invio/ricezione. Nessun invio reale."""
import types
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from email import message_from_bytes

import pytest

from aco.campagne import servizi as S
from aco.core import archivio
from aco.core.models import Evento, ParametroIstanza
from aco.enti.models import Ente
from aco.pec import caselle, invio, pool, ricezione, taratura
from aco.pec.finestra import ROMA
from aco.pratiche.models import CampagnaCasella, CasellaPec, MessaggioPec, Pratica, RicevutaPec
from test_m4 import base  # noqa: F401  (fixture)

ORA = datetime(2027, 3, 2, 10, 0, tzinfo=timezone.utc)  # martedì


def _casella(b, nome, ruolo="invio", **kw):
    return CasellaPec.objects.create(richiedente=b.r, indirizzo=f"{nome}@pec.esempio.it", smtp_host="127.0.0.1",
                                     imap_host="127.0.0.1", utente=f"{nome}@pec.esempio.it", password="x",
                                     ruolo=ruolo, **kw)


def _enti(n):
    return [Ente.objects.create(codice_ipa=f"p_{i:03d}", denominazione=f"Ente {i}", regione="Lazio",
                                categoria_ipa="L6", pec_istituzionale=f"protocollo@pec.ente{i}.it") for i in range(n)]


def _avviata(b, enti, **kw):
    c = S.crea(utente=b.u, codice=kw.pop("codice", "pool-2027"), titolo="Contratti cloud", richiedente=b.r,
               casella=kw.pop("casella", b.cas), **kw)
    S.carica_righe(c, [{"codice_ipa": e.codice_ipa, "cig": "1234567890"} for e in enti])
    assert S.prova_a_secco(c, oggi=date(2027, 3, 2))["esito"] == "ok"
    S.approva(c, b.u, mezzo="cli")
    return S.avvia(c, attore="utente:1")


# ---------------------------------------------------------------- pool (04 CAM-R03b)

def test_pool_round_robin_pesato_sulla_capacita(base):
    """Tre caselle da 150, 150 e 300 al giorno: 60 richieste si dividono in proporzione al residuo; ogni pratica
    resta legata alla casella da cui parte; il limite per ente non cambia (una pratica per ente)."""
    b = base
    b2 = _casella(b, "invio2")
    b3 = _casella(b, "invio3", max_per_giorno=300, max_per_ora=None, max_per_minuto=None)
    c = _avviata(b, _enti(60), caselle_invio=[b2.indirizzo, str(b3.id)])
    assert [x.indirizzo for x in pool.caselle_invio(c)] == [b.cas.indirizzo, b2.indirizzo, b3.indirizzo]
    assert pool.capacita_pool(c) == 600
    esito = S.giro(ora=ORA, per_giro=60, forza_finestra=True)
    assert esito["accodate"] == 50  # rampa della prima settimana (SCH-R20)
    per_casella = Counter(Pratica.objects.filter(campagna=c, stato="in_coda").values_list("casella__indirizzo", flat=True))
    assert per_casella == {b3.indirizzo: 24, b.cas.indirizzo: 13, b2.indirizzo: 13}  # 1/2, 1/4, 1/4
    for m in MessaggioPec.objects.filter(tipo="richiesta"):  # il messaggio parte dalla casella della pratica
        assert m.casella_id == m.pratica.casella_id and m.da == m.pratica.casella.indirizzo


def test_pool_solo_caselle_che_inviano(base):
    b = base
    r = _casella(b, "risposte", ruolo="ricezione")
    with pytest.raises(S.CampagnaNonAmmessa, match="non invia"):
        S.crea(utente=b.u, codice="x-1", titolo="t", richiedente=b.r, casella=b.cas, caselle_invio=[r.indirizzo])
    with pytest.raises(S.CampagnaNonAmmessa, match="non invia"):
        S.crea(utente=b.u, codice="x-2", titolo="t", richiedente=b.r, casella=r)
    solo_invio = _casella(b, "solo")
    with pytest.raises(S.CampagnaNonAmmessa, match="non riceve"):
        S.crea(utente=b.u, codice="x-3", titolo="t", richiedente=b.r, casella=b.cas, casella_ricezione=solo_invio.id)
    # invia_tutte non tocca le caselle di sola ricezione
    assert r.indirizzo not in invio.invia_tutte(ora=ORA)


def test_modifica_del_pool_invalida_la_prova(base):
    b = base
    b2 = _casella(b, "invio2")
    c = S.crea(utente=b.u, codice="mod-1", titolo="t", richiedente=b.r, casella=b.cas)
    prima = S.impronta(c)
    S.modifica(c, {"caselle_invio": [b2.indirizzo]}, attore="utente:1")
    assert CampagnaCasella.objects.filter(campagna=c).count() == 1 and S.impronta(c) != prima
    ev = Evento.objects.filter(tipo="campagna.modificata").last()
    assert ev.dati["caselle_invio"] == [b.cas.indirizzo, b2.indirizzo]
    S.modifica(c, {"caselle_invio": []}, attore="utente:1")
    assert not CampagnaCasella.objects.filter(campagna=c).exists()


def test_pausa_e_sospensione_ridistribuiscono(base):
    """Una casella in pausa o sospesa non riceve nuove richieste; la sospensione scrive l'avviso
    ``campagna.casella_esclusa``; senza caselle di invio attive la campagna si sospende (SCH-R43)."""
    b = base
    b2 = _casella(b, "invio2")
    c = _avviata(b, _enti(10), caselle_invio=[b2.indirizzo])
    CasellaPec.objects.filter(id=b.cas.id).update(pausa_fino_a=ORA + timedelta(minutes=15))
    S.giro(ora=ORA, per_giro=4, forza_finestra=True)
    assert set(Pratica.objects.filter(stato="in_coda").values_list("casella_id", flat=True)) == {b2.id}
    caselle.cambia_stato(b2, "sospesa", "limite_fornitore", dettaglio="prova")
    ev = Evento.objects.get(tipo="campagna.casella_esclusa")
    assert ev.dati["casella"] == b2.indirizzo and ev.dati["caselle_rimaste"] == [b.cas.indirizzo]
    c.refresh_from_db()
    assert c.stato == "in_invio"
    S.giro(ora=ORA + timedelta(minutes=20), per_giro=2, forza_finestra=True)  # pausa finita: torna la principale
    assert Pratica.objects.filter(stato="in_coda", casella=b.cas).count() == 2
    caselle.cambia_stato(CasellaPec.objects.get(id=b.cas.id), "sospesa", "credenziali", dettaglio="prova")
    c.refresh_from_db()
    assert c.stato == "sospesa" and "nessuna casella di invio attiva" in c.motivo_sospensione


def test_seguiti_dalla_stessa_casella_o_dal_pool(base):
    """I seguiti partono dalla casella della richiesta se attiva (``seguiti_stessa_casella`` = 1), altrimenti da
    un'altra del pool; il Reply-To è sempre la casella di ricezione."""
    b = base
    b2 = _casella(b, "invio2")
    ric = _casella(b, "risposte", ruolo="ricezione")
    c = _avviata(b, _enti(1), caselle_invio=[b2.indirizzo], casella_ricezione=ric.indirizzo)
    S.giro(ora=ORA, per_giro=1, forza_finestra=True)
    p = Pratica.objects.get(campagna=c)
    m = MessaggioPec.objects.get(pratica=p, tipo="richiesta")
    eml = message_from_bytes(archivio.leggi(m.eml_blob_id))
    assert eml["Reply-To"] == ric.indirizzo and eml["From"] == p.casella.indirizzo
    assert pool.casella_seguito(p, ORA).id == p.casella_id
    altra = b2 if p.casella_id == b.cas.id else b.cas
    CasellaPec.objects.filter(id=p.casella_id).update(stato="sospesa", motivo_sospensione="limite_fornitore")
    p.casella.refresh_from_db()
    assert pool.casella_seguito(p, ORA).id == altra.id
    s = invio.prepara(p, "sollecito", "Sollecito.", ora=ORA)
    assert s.casella_id == altra.id and message_from_bytes(archivio.leggi(s.eml_blob_id))["Reply-To"] == ric.indirizzo
    # parametro a 0: si sceglie sempre dal pool per capacità residua
    CasellaPec.objects.filter(id=p.casella_id).update(stato="attiva", motivo_sospensione=None)
    ParametroIstanza.objects.create(nome="seguiti_stessa_casella", valore=0, spiegazione="prova")
    p.casella.refresh_from_db()
    assert pool.casella_seguito(p, ORA).id in (b.cas.id, b2.id)


def test_domicilio_di_ricezione_nel_testo(base):
    """Modello v5: «Domicilio digitale per ogni comunicazione relativa alla presente istanza: {pec_ricezione}»;
    senza casella di ricezione è la casella di invio, come prima."""
    b = base
    ric = _casella(b, "risposte", ruolo="ricezione")
    c = S.crea(utente=b.u, codice="ric-1", titolo="t", richiedente=b.r, casella=b.cas, casella_ricezione=ric.id)
    S.carica_righe(c, [{"codice_ipa": "c_000", "cig": "1234567890"}])
    t = S.prova_a_secco(c, oggi=date(2027, 3, 2))["pratiche"][0]["testo"]
    assert f"Domicilio digitale per ogni comunicazione relativa alla presente istanza: {ric.indirizzo}" in t
    c2 = S.crea(utente=b.u, codice="ric-2", titolo="t", richiedente=b.r, casella=b.cas)
    S.carica_righe(c2, [{"codice_ipa": "c_000", "cig": "1234567890"}])
    t2 = S.prova_a_secco(c2, oggi=date(2027, 3, 2))["pratiche"][0]["testo"]
    assert f"relativa alla presente istanza: {b.cas.indirizzo}" in t2
    # casella di ricezione d'istanza
    ParametroIstanza.objects.create(nome="casella_ricezione", valore=ric.id, spiegazione="prova")
    assert pool.casella_ricezione_istanza(b.r.id).id == ric.id


def test_risposta_alla_casella_di_ricezione_si_collega(base):
    """PEC-R50b: il riferimento (In-Reply-To) a un messaggio partito da un'altra casella del richiedente si collega."""
    b = base
    ric = _casella(b, "risposte", ruolo="ricezione")
    c = _avviata(b, _enti(1), casella_ricezione=ric.indirizzo)
    S.giro(ora=ORA, per_giro=1, forza_finestra=True)
    m = MessaggioPec.objects.get(tipo="richiesta")
    b_ = types.SimpleNamespace(intestazioni={"In-Reply-To": m.message_id, "Subject": "Risposta"}, tipo="posta-certificata")
    k = {"riferimenti": [m.message_id], "codici": [], "oggetto": "Risposta"}
    orig = ricezione.chiavi_risposta
    try:
        ricezione.chiavi_risposta = lambda _b: k
        p, livello, _ = ricezione.correla(ric, b_)
    finally:
        ricezione.chiavi_risposta = orig
    assert p.id == m.pratica_id and livello == "forte" and p.campagna_id == c.id


def test_lettura_anche_delle_caselle_sospese_per_invio(base):
    b = base
    assert ricezione.leggibile(b.cas)
    b.cas.stato, b.cas.motivo_sospensione = "sospesa", "limite_fornitore"
    assert ricezione.leggibile(b.cas)
    b.cas.motivo_sospensione = "credenziali"
    assert not ricezione.leggibile(b.cas)


# ---------------------------------------------------------------- finestra (LIM-07, D-27)

def test_finestra_di_campagna_solo_piu_stretta(base):
    b = base
    c = S.crea(utente=b.u, codice="fin-1", titolo="t", richiedente=b.r, casella=b.cas,
               limiti={"finestra_oraria": [9, 12]})
    assert c.limiti["finestra_oraria"] == [9, 12]
    assert S.limiti_istanza()["finestra_oraria"] == [0, 24]
    for f in ([12, 9], [0, 25], "9-12", [9], [9.5, 12]):
        with pytest.raises(S.CampagnaNonAmmessa):
            S.crea(utente=b.u, codice="fin-x", titolo="t", richiedente=b.r, casella=b.cas, limiti={"finestra_oraria": f})
    # capacità della casella sulla finestra: 5/60/150 → 150 in 24 ore e in 9-12; 10/20/500 → 480 in 24 ore, 60 in 9-12
    x = CasellaPec(max_per_minuto=10, max_per_ora=20, max_per_giorno=500)
    assert pool.capacita(x) == 480 and pool.capacita(x, (9, 12)) == 60
    assert pool.capacita(CasellaPec()) == 150


def test_giro_rispetta_la_finestra_della_campagna(base):
    b = base
    _avviata(b, _enti(3), limiti={"finestra_oraria": [9, 12]})
    notte = datetime(2027, 3, 2, 2, 0, tzinfo=ROMA)
    assert S.giro(ora=notte)["accodate"] == 0
    # SCH-R02.6 (D-29): anche all'ultimo giro niente raffica di recupero: al più ceil(1,2 x tetto / 36 giri)
    import math
    from aco.pec.finestra import MARGINE_RITMO
    from aco.pratiche.models import Campagna
    tetto = S.tetto_oggi(Campagna.objects.get(), datetime(2027, 3, 2, 11, 58, tzinfo=ROMA))
    n = S.giro(ora=datetime(2027, 3, 2, 11, 58, tzinfo=ROMA))["accodate"]
    assert 1 <= n <= math.ceil(MARGINE_RITMO * tetto / 36) < 3


# ---------------------------------------------------------------- taratura (02 PEC-R05d)

def _invii(casella, n, giorno):
    """n messaggi partiti nel giorno indicato (Europe/Rome), senza SMTP."""
    from aco.pratiche.models import MessaggioPec as M
    blob = archivio.salva(b"x", tipo_mime="message/rfc822", nome_origine="x.eml", privato=True)
    t = datetime.combine(giorno, datetime.min.time(), tzinfo=ROMA) + timedelta(hours=10)
    M.objects.bulk_create([M(casella=casella, direzione="uscita", tipo="sollecito", da=casella.indirizzo,
                             message_id=f"<t{giorno}.{i}@pec.esempio.it>",
                             a=f"e{i}@pec.it", oggetto="o", eml_blob=blob, stato_pec="inviato", inviato_il=t,
                             smtp_iniziato_il=t, smtp_esito="250") for i in range(n)])


def test_taratura_parte_bassa_e_cresce_dopo_un_giorno_provato(base):
    c = base.cas
    t0 = datetime(2027, 3, 1, 23, 0, tzinfo=timezone.utc)  # 2/3 a mezzanotte, ora italiana
    taratura.avvia(c, ora=t0)
    c.refresh_from_db()
    assert (c.max_per_minuto, c.max_per_ora, c.max_per_giorno) == (2, 20, 50)
    _invii(c, 45, date(2027, 3, 2))  # 90 % di 50: giorno provato
    assert taratura.controlla(c, ora=datetime(2027, 3, 3, 0, 10, tzinfo=ROMA)) == "aumento"
    c.refresh_from_db()
    assert (c.max_per_minuto, c.max_per_ora, c.max_per_giorno) == (3, 25, 63)
    assert c.taratura["sicuro"] == {"max_per_minuto": 2, "max_per_ora": 20, "max_per_giorno": 50}
    assert taratura.controlla(c, ora=datetime(2027, 3, 3, 9, 0, tzinfo=ROMA)) == "già controllata oggi"
    # un giorno con pochi invii non prova nulla: niente aumento
    _invii(c, 10, date(2027, 3, 3))
    assert taratura.controlla(c, ora=datetime(2027, 3, 4, 0, 10, tzinfo=ROMA)) == "giorno non provato"
    assert CasellaPec.objects.get(id=c.id).max_per_giorno == 63


def test_taratura_torna_al_sicuro_al_primo_segnale_e_registra_il_testo(base):
    c = base.cas
    taratura.avvia(c, ora=ORA - timedelta(days=3))
    _invii(c, 50, date(2027, 3, 1))
    taratura.controlla(c, ora=datetime(2027, 3, 2, 0, 10, tzinfo=ROMA))
    testo = "421 4.7.0 Too many messages, try again later"
    assert taratura.segnale(c, tipo="limite_fornitore", risposta=testo, ora=ORA)
    c.refresh_from_db()
    assert c.max_per_giorno == 50 and c.taratura["stato"] == "fermata"
    ev = Evento.objects.filter(tipo="pec.taratura", dati__azione="segnale").get()
    assert ev.dati["segnali"][0]["risposta"] == testo and ev.dati["tornata_a"]["max_per_giorno"] == 50
    assert not taratura.segnale(c, tipo="smtp_temporaneo", risposta="451", ora=ORA)  # già ferma: nulla
    assert taratura.riepilogo(c)["ultimo_segnale"]["risposta"] == testo


def test_taratura_segnali_dal_registro(base):
    """Il controllo giornaliero raccoglie errori SMTP, non accettazioni e ritardi anomali delle accettazioni."""
    c = base.cas
    taratura.avvia(c, ora=ORA - timedelta(days=2))
    _invii(c, 1, date(2027, 3, 1))
    m = MessaggioPec.objects.filter(casella=c).first()
    blob = archivio.salva(b"r", tipo_mime="message/rfc822", nome_origine="r.eml", privato=True)
    RicevutaPec.objects.create(messaggio=m, casella=c, tipo="accettazione", riferimento_message_id="x",
                               identificativo_pec="id1", data_certificata=m.inviato_il + timedelta(minutes=25),
                               eml_blob=blob, daticert_blob=blob, firma_gestore="valida", ricevuta_il=ORA)
    trovati = taratura.segnali(c, ORA - timedelta(days=2), ORA)
    assert [s["tipo"] for s in trovati] == ["ritardo_accettazione"]
    assert taratura.controlla(c, ora=ORA) == "segnale"
    assert CasellaPec.objects.get(id=c.id).max_per_giorno == 50


def test_taratura_mai_sopra_i_limiti_del_preset_e_del_massimo(base):
    c = base.cas
    c.preset = "postecertifica-base"  # 200 al giorno pubblicati (config/preset-pec.yaml)
    c.save()
    st = taratura.avvia(c, massimi={"max_per_giorno": 1000}, ora=ORA)
    assert st["massimi"]["max_per_giorno"] == 200
    c.refresh_from_db()
    valori = {k: getattr(c, k) for k in taratura.LIMITI}
    for _ in range(20):
        valori = taratura._cresci(valori, 0.25, st["massimi"])
    assert valori["max_per_giorno"] == 200 and valori["max_per_minuto"] <= valori["max_per_ora"] <= 200
    st2 = taratura.avvia(CasellaPec.objects.create(richiedente=base.r, indirizzo="z@pec.it", smtp_host="h",
                                                    imap_host="h", utente="z", password="x"), ora=ORA)
    assert st2["massimi"] == taratura.MASSIMI
    with pytest.raises(ValueError):
        taratura.avvia(c, passo=2)


def test_cli_taratura(base, capsys):
    from aco.cli import comandi

    ns = types.SimpleNamespace(azione="taratura", casella=base.cas.indirizzo, avvia=True, ferma=False,
                               controlla=False, massimo_minuto=None, massimo_ora=None, massimo_giorno=300, passo=0.25)
    assert comandi.pec(ns) == 0
    out = capsys.readouterr().out
    assert '"stato": "in_corso"' in out and '"max_per_giorno": 50' in out and '"max_per_giorno": 300' in out


def test_api_campagna_con_pool_e_ricezione(base):
    """07 § 4.2: POST e PATCH accettano ``caselle_invio`` e ``casella_ricezione``; la lettura privata le mostra."""
    import json

    from aco.api import token as tok
    from test_m4 import _api

    b = base
    b2 = _casella(b, "invio2")
    ric = _casella(b, "risposte", ruolo="ricezione")
    t = tok.crea(b.u, "analisi-spesa-ict")
    r = _api("post", "/campagne", t, data=json.dumps({
        "codice": "api-pool", "titolo": "Contratti cloud", "casella": b.cas.indirizzo,
        "caselle_invio": [b2.indirizzo], "casella_ricezione": ric.indirizzo}), content_type="application/json")
    assert r.status_code == 201, r.content
    d = r.json()
    assert d["caselle_invio"] == [b.cas.indirizzo, b2.indirizzo] and d["casella_ricezione"] == ric.indirizzo
    r = _api("post", "/campagne", t, data=json.dumps({
        "codice": "api-pool-2", "titolo": "t", "casella_ricezione": _casella(b, "solo").indirizzo}),
        content_type="application/json")
    assert r.status_code == 422 and "non riceve" in r.content.decode()
