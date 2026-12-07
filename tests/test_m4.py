# SPDX-License-Identifier: AGPL-3.0-or-later
"""M4: campagne (04), API REST (07), MCP (13), interpretazione delle risposte (05). Nessun invio reale."""
from collections import Counter
import ast
import asyncio
import json
import sys
import types
from datetime import date, datetime, timedelta, timezone
from email.message import EmailMessage
from pathlib import Path

import pytest
from django.test import Client

from aco import firme
from aco.api import token as tok
from aco.campagne import servizi as S
from aco.core import archivio
from aco.core.models import Evento, ParametroIstanza, Utente
from aco.enti.models import Ente
from aco.pratiche import transizioni as tr
from aco.pratiche.models import (ApiToken, CasellaPec, Interpretazione, MessaggioPec, Pratica, Revisione,
                                 Richiedente, SlotInvio)
from aco.risposte import interpreta, registro
from test_pratica_singola import _documento

ORA = datetime(2027, 3, 2, 9, 30, tzinfo=timezone.utc)


@pytest.fixture
def base(db):
    u = Utente.objects.create(email="fabio@esempio.it", nome_visibile="F", creato_il=ORA)
    r = Richiedente.objects.create(utente=u, tipo="persona_fisica", denominazione="Mario Rossi",
                                   codice_fiscale="RSSMRA80A01H501U", creato_il=ORA,
                                   dati_personali={"residenza": "Via Esempio 1, Roma", "luogo": "Roma"})
    cas = CasellaPec.objects.create(richiedente=r, indirizzo="ricerca@pec.esempio.it", smtp_host="127.0.0.1",
                                    imap_host="127.0.0.1", utente="ricerca@pec.esempio.it", password="x")
    ris, seme = firme.genera(r.denominazione, seme=3)
    firme.conferma(r, ris, origine="generata", font="mrs-saint-delafield", seme=seme)
    _documento(r)
    enti = [Ente.objects.create(codice_ipa=f"c_{i:03d}", denominazione=f"Comune {i}", regione="Lazio",
                                categoria_ipa="L6", pec_istituzionale=f"protocollo@pec.comune{i}.it")
            for i in range(6)]
    return types.SimpleNamespace(u=u, r=r, cas=cas, enti=enti)


def _campagna(b, codice="cloud-2027", **kw):
    return S.crea(utente=b.u, codice=codice, titolo="Contratti cloud", richiedente=b.r, casella=b.cas, **kw)


CSV = """codice_ipa,cig,oggetto_gara
c_000,9A1B2C3D4E,Servizi cloud IaaS
c_000,7C6B5A4D3E,Backup in cloud
c_001,8F7E6D5C4B,Migrazione al PSN
c_zzz,1111111111,
"""


# ---------------------------------------------------------------- campagne (04)

def test_limiti_solo_piu_restrittivi(base):
    with pytest.raises(S.CampagnaNonAmmessa):
        _campagna(base, limiti={"invii_giorno_campagna": 900})
    with pytest.raises(S.CampagnaNonAmmessa):
        _campagna(base, limiti={"giorni_fra_richieste_per_ente": 3})
    c = _campagna(base, limiti={"giorni_fra_richieste_per_ente": 14, "invii_giorno_campagna": 20})
    # LIM-05 disattivo di default (decisione di Fabio del 2/12/2026): nessun limite per dominio PEC
    assert S.INVII_GIORNO_DOMINIO == 0
    assert c.limiti["giorni_fra_richieste_per_ente"] == 14 and c.limiti["invii_giorno_dominio"] is None


def test_limite_dominio_solo_piu_stretto(base):
    """Default d'istanza senza limite per dominio (decisione di Fabio del 2/12/2026): una campagna può accenderlo
    (più stretto) o lasciarlo spento, ma non con 0. Con l'istanza a 3 (limite riacceso) una campagna può solo
    stringerlo, non allargarlo né spegnerlo; un None salvato nella campagna non spegne un limite riacceso dopo
    nell'istanza (CAM-R05, LIM-R07). Il valore 0 d'istanza lascia il limite spento."""
    assert _campagna(base, codice="dom-2", limiti={"invii_giorno_dominio": 2}).limiti["invii_giorno_dominio"] == 2
    assert _campagna(base, codice="dom-n", limiti={"invii_giorno_dominio": None}).limiti["invii_giorno_dominio"] is None
    assert _campagna(base, codice="dom-5", limiti={"invii_giorno_dominio": 5}).limiti["invii_giorno_dominio"] == 5
    with pytest.raises(S.CampagnaNonAmmessa):
        _campagna(base, codice="dom-0", limiti={"invii_giorno_dominio": 0})
    p = ParametroIstanza.objects.create(nome="invii_giorno_dominio", valore=0, spiegazione="esplicito: nessun limite")
    assert _campagna(base, codice="dom-z").limiti["invii_giorno_dominio"] is None
    p.valore = 3
    p.save()
    assert _campagna(base, codice="dom-i").limiti["invii_giorno_dominio"] == 3
    assert S.limiti_della(S.Campagna.objects.get(codice="dom-n"))["invii_giorno_dominio"] == 3
    assert S.limiti_della(S.Campagna.objects.get(codice="dom-5"))["invii_giorno_dominio"] == 3
    assert S.limiti_della(S.Campagna.objects.get(codice="dom-2"))["invii_giorno_dominio"] == 2
    for v in (5, None, 0):
        with pytest.raises(S.CampagnaNonAmmessa):
            _campagna(base, codice=f"dom-x{v}", limiti={"invii_giorno_dominio": v})


def test_righe_accorpate_scartate_e_filtri(base):
    c = _campagna(base)
    r = S.carica_righe(c, S.righe_da_csv(CSV))
    assert r["righe_accettate"] == 3 and r["enti"]["c_000"]["righe_accorpate"] == 2
    assert r["scartate"] == [{"riga": 4, "codice_ipa": "c_zzz", "motivo": "ente_sconosciuto"}]
    assert r["enti"]["c_000"]["data_prevista"]  # API-R14: data sempre pianificata
    riga = c.righe.get(ente__codice_ipa="c_000")
    # CAM-R04/R04b: due CIG dello stesso ente sono UN tipo di documento chiesto per ciascun CIG
    assert riga.variabili["documenti"] == ["Contratto e atti relativi ai CIG 9A1B2C3D4E, 7C6B5A4D3E"]
    assert riga.variabili["righe"] == [1, 2] and riga.variabili["cig"] == ["9A1B2C3D4E", "7C6B5A4D3E"]
    assert riga.variabili["contratti"][1] == {"cig": "7C6B5A4D3E", "oggetto": "Backup in cloud"}
    assert r["enti"]["c_000"]["tipi_documento"] == 1 and r["enti"]["c_000"]["cig"] == 2
    # 10 CIG allo stesso ente: una pratica; 11: riga scartata, mai spezzata (CAM-R04b)
    r = S.carica_righe(c, [{"codice_ipa": "c_002", "cig": f"{i:010d}"} for i in range(10)])
    assert r["righe_accettate"] == 10 and r["enti"]["c_002"]["cig"] == 10
    r = S.carica_righe(c, [{"codice_ipa": "c_002", "cig": f"{i:010d}"} for i in range(11)])
    assert r["righe_accettate"] == 0 and r["scartate"][0]["motivo"] == "variabili_non_valide: 11 CIG, massimo 10"
    # più di 5 tipi di documento allo stesso ente: riga scartata (CAM-R04)
    r = S.carica_righe(c, [{"codice_ipa": "c_002", "documenti": [f"Tipo {i}" for i in range(6)]}])
    assert r["righe_accettate"] == 0 and "6 tipi di documento, massimo 5" in r["scartate"][0]["motivo"]
    # filtri IndicePA: ente cessato escluso
    Ente.objects.filter(codice_ipa="c_005").update(cessato_il=ORA)
    righe = S.righe_da_filtri(regione="lazio", categoria="L6")
    assert len(righe) == 5
    r = S.carica_righe(c, righe, variabili_comuni={"documenti": ["Contratti cloud 2025"]})
    assert r["righe_accettate"] == 5


def test_calendario_rispetta_n_giorni_e_dominio(base):
    c = _campagna(base, limiti={"invii_giorno_dominio": 1})
    for e in base.enti[:3]:  # stesso dominio PEC per tre enti
        Ente.objects.filter(id=e.id).update(pec_istituzionale=f"{e.codice_ipa}@pec.unione.it")
    pr = Pratica.objects.create(codice="ACO-2027-AAAAAA", ente=base.enti[3], richiedente=base.r, casella=base.cas,
                                template_versione=c.template_versione, tipo_accesso="generalizzato", oggetto="x",
                                variabili={}, pec_destinatario=base.enti[3].pec_istituzionale,
                                motivo_instradamento="x", creata_il=ORA)
    SlotInvio.objects.create(ente=base.enti[3], giorno=date(2027, 3, 1), pratica=pr,
                             pec_norm=base.enti[3].pec_istituzionale, prenotato_il=ORA)
    S.carica_righe(c, [{"codice_ipa": e.codice_ipa, "cig": "1234567890"} for e in base.enti[:4]])
    cal = S.calendario(c, oggi=date(2027, 3, 2))
    giorni = sorted(cal["date"][e.codice_ipa] for e in base.enti[:3])
    assert len(set(giorni)) == 3  # un solo invio al giorno verso pec.unione.it
    assert cal["date"]["c_003"] >= "2027-03-08" and "c_003" in cal["slittati"]  # 1 ogni 7 giorni
    assert cal["collo_dominio"] == {"dominio": "pec.unione.it", "pratiche": 3, "limite": 1, "giorni_minimi": 3}


def _enti_stesso_dominio(n=10, dominio="pec.it"):
    return [Ente.objects.create(codice_ipa=f"d_{i:03d}", denominazione=f"Ente {i}", regione="Lazio",
                                categoria_ipa="L6", pec_istituzionale=f"ente{i}@{dominio}") for i in range(n)]


def test_default_nessun_limite_per_dominio(base):
    """Default (decisione di Fabio del 2/12/2026): 10 enti diversi sullo stesso dominio di gestore partono lo stesso
    giorno se rampa e casella lo consentono; il carico per dominio resta nel rapporto solo come informazione."""
    enti = _enti_stesso_dominio()
    c = _campagna(base)
    S.carica_righe(c, [{"codice_ipa": e.codice_ipa, "cig": "1234567890"} for e in enti])
    cal = S.calendario(c, oggi=date(2027, 3, 2))
    assert set(cal["date"].values()) == {"2027-03-02"}
    assert cal["collo_dominio"] == {"dominio": "pec.it", "pratiche": 10, "limite": None, "giorni_minimi": None}
    assert S.prova_a_secco(c, oggi=date(2027, 3, 2))["esito"] == "ok"
    S.approva(c, base.u, mezzo="cli")
    S.avvia(c, attore="utente:1")
    esito = S.giro(ora=datetime.now(timezone.utc), per_giro=20, forza_finestra=True)
    assert esito["accodate"] == 10 and esito["slittate"] == 0


def test_limite_dominio_acceso_da_istanza(base):
    """Un'istanza che riaccende il limite (invii_giorno_dominio = 3): 10 enti sullo stesso dominio partono 3 al giorno."""
    ParametroIstanza.objects.create(nome="invii_giorno_dominio", valore=3, spiegazione="limite riacceso")
    enti = _enti_stesso_dominio()
    c = _campagna(base)
    S.carica_righe(c, [{"codice_ipa": e.codice_ipa, "cig": "1234567890"} for e in enti])
    cal = S.calendario(c, oggi=date(2027, 3, 2))
    per_giorno = Counter(cal["date"].values())
    assert max(per_giorno.values()) == 3 and len(per_giorno) == 4
    assert cal["collo_dominio"] == {"dominio": "pec.it", "pratiche": 10, "limite": 3, "giorni_minimi": 4}


def test_limite_dominio_esplicito_e_limite_per_ente(base):
    """Acceso dalla campagna, il limite per dominio vale nel calendario e nel giro; il limite per ente resta."""
    enti = _enti_stesso_dominio(4)
    c = _campagna(base, limiti={"invii_giorno_dominio": 2})
    S.carica_righe(c, [{"codice_ipa": e.codice_ipa, "cig": "1234567890"} for e in enti])
    cal = S.calendario(c, oggi=date(2027, 3, 2))
    assert sorted(cal["date"].values()) == ["2027-03-02", "2027-03-02", "2027-03-03", "2027-03-03"]
    assert cal["collo_dominio"]["giorni_minimi"] == 2
    S.prova_a_secco(c, oggi=date(2027, 3, 2))
    S.approva(c, base.u, mezzo="cli")
    S.avvia(c, attore="utente:1")
    esito = S.giro(ora=datetime.now(timezone.utc), per_giro=20, forza_finestra=True)
    assert esito["accodate"] == 2 and esito["slittate"] == 2
    # limite per ente: una seconda campagna senza limite per dominio non riscrive agli stessi enti
    c2 = _campagna(base, codice="seconda")
    S.carica_righe(c2, [{"codice_ipa": e.codice_ipa, "cig": "1234567890"} for e in enti[:2]])
    S.prova_a_secco(c2)
    S.approva(c2, base.u, mezzo="cli")
    S.avvia(c2, attore="utente:1")
    assert S.giro(ora=datetime.now(timezone.utc), per_giro=20, forza_finestra=True)["accodate"] == 0


def test_prova_approvazione_avvio_giro(base):
    c = _campagna(base, limiti={"invii_giorno_campagna": 2})
    S.carica_righe(c, S.righe_da_csv(CSV))
    with pytest.raises(S.CampagnaNonAmmessa):
        S.approva(c, base.u, mezzo="web")  # prova a secco obbligatoria
    r = S.prova_a_secco(c)
    assert r["esito"] == "ok", r["errori"]
    assert r["righe_ok"] == 2 and "9A1B2C3D4E" in r["pratiche"][0]["testo"]
    assert not SlotInvio.objects.exists() and not MessaggioPec.objects.exists()  # CAM-R11
    with pytest.raises(PermissionError):
        S.approva(c, base.u, mezzo="token")
    altro = Utente.objects.create(email="b@esempio.it", nome_visibile="B", creato_il=ORA)
    with pytest.raises(PermissionError):
        S.approva(c, altro, mezzo="web")
    # cambiare le righe invalida la prova (CAM-R12)
    S.carica_righe(c, S.righe_da_csv(CSV))
    c.refresh_from_db()
    assert c.stato == "bozza"
    S.prova_a_secco(c)
    S.approva(c, base.u, mezzo="web")
    S.avvia(c, attore="utente:1")
    c.refresh_from_db()
    assert c.stato == "in_invio" and c.pratiche.filter(stato="bozza").count() == 2
    ora = datetime.now(timezone.utc)
    assert S.giro(ora=ora, per_giro=1, forza_finestra=True)["accodate"] == 1
    assert S.giro(ora=ora, per_giro=5, forza_finestra=True)["accodate"] == 1  # budget 2 al giorno
    assert S.giro(ora=ora, per_giro=5, forza_finestra=True)["accodate"] == 0
    assert MessaggioPec.objects.filter(tipo="richiesta", stato_pec="in_coda").count() == 2
    assert S.giro(ora=datetime(2027, 3, 6, 10, tzinfo=timezone.utc))["accodate"] == 0  # sabato: fuori finestra


def test_stesso_ente_in_due_campagne_non_parte_due_volte(base):
    for codice in ("prima-c", "seconda-c"):
        c = _campagna(base, codice=codice)
        S.carica_righe(c, [{"codice_ipa": "c_000", "cig": "1234567890"}])
        S.prova_a_secco(c)
        S.approva(c, base.u, mezzo="cli")
        S.avvia(c, attore="utente:1")
    esito = S.giro(ora=datetime.now(timezone.utc), per_giro=5, forza_finestra=True)
    assert esito["accodate"] == 1 and esito["slittate"] == 1


# ---------------------------------------------------------------- risposte (05)

def _risposta(p, testo, allegato_pdf: bytes | None = None):
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = p.pec_destinatario, "ricerca@pec.esempio.it", f"Re: [{p.codice}]"
    msg.set_content(testo)
    if allegato_pdf:
        msg.add_attachment(allegato_pdf, maintype="application", subtype="pdf", filename="nota.pdf")
    b = archivio.salva(msg.as_bytes(), tipo_mime="message/rfc822", privato=True)
    m = MessaggioPec.objects.create(pratica=p, casella=p.casella, direzione="entrata", tipo="risposta_ente",
                                    da=p.pec_destinatario, a="ricerca@pec.esempio.it", oggetto=msg["Subject"], chiave_entrata=f"sha256:{b.sha256}",
                                    eml_blob=b, postacert_blob=b, stato_pec="ricevuto", ricevuto_il=ORA)
    tr.transita(p, "da_classificare", "messaggio_ente")
    return m


def _in_attesa(b, campagna=None, ente=None):
    from aco.pratiche import pdf as pdf_mod
    from aco.pratiche.servizi import crea_pratica

    e = ente or b.enti[0]
    p = crea_pratica(ente=e, richiedente=b.r, casella=b.cas, campagna=campagna,
                     template_versione=pdf_mod.template_versione("richiesta_generalizzato"),
                     tipo_accesso="generalizzato", oggetto="Richiesta", variabili={"documenti": ["x"]},
                     pec_destinatario=e.pec_istituzionale, motivo_instradamento="x", creata_il=ORA)
    for s in ("approvata", "in_coda", "inviata"):
        tr.transita(p, s, "prova")
    tr.transita(p, "consegnata", "prova", data_consegna=ORA)
    tr.transita(p, "in_attesa_risposta", "prova")
    return p


DINIEGO = ("Con riferimento alla Sua istanza si comunica che la richiesta non può essere accolta in quanto "
           "manifestamente irragionevole per il numero di documenti richiesti. Si nega pertanto l'accesso.")


def test_ricevuta_di_protocollo_solo_segnale_con_motore_llm(base, settings):
    """Decisione di Fabio del 7/12/2026 (05 LLM-R36b): col motore «llm» (predefinito) le regole non decidono."""
    assert settings.CONF.interpretazione_motore == "llm"
    p = _in_attesa(base)
    m = _risposta(p, "Gentile utente, la sua istanza è stata protocollata con numero 4471/2027 in data odierna. "
                     "Cordiali saluti.")
    i = interpreta.interpreta(m)
    p.refresh_from_db()
    assert i.tipo == "ricevuta_protocollo" and not i.applicata and p.stato == "da_classificare"
    assert "non decide" in i.dati["sintesi"] and Revisione.objects.filter(messaggio=m, stato="aperta").exists()


def test_ricevuta_di_protocollo_automatica(base, monkeypatch, settings):
    monkeypatch.setattr(settings.CONF, "interpretazione_motore", "regole+llm")
    p = _in_attesa(base)
    m = _risposta(p, "Gentile utente, la sua istanza è stata protocollata con numero 4471/2027 in data odierna. "
                     "Cordiali saluti.")
    i = interpreta.interpreta(m)
    p.refresh_from_db()
    assert i.tipo == "ricevuta_protocollo" and i.applicata and p.stato == "in_attesa_risposta"
    assert i.chiamata.fornitore == "regole" and not Revisione.objects.filter(pratica=p).exists()
    assert interpreta.interpreta(m) is None  # idempotente


def test_senza_llm_proposta_e_revisione_umana(base, settings):
    assert settings.CONF.llm_attivo is False  # spenta di default
    p = _in_attesa(base)
    m = _risposta(p, DINIEGO)
    i = interpreta.interpreta(m)
    p.refresh_from_db()
    assert i.tipo == "diniego" and not i.applicata and p.stato == "da_classificare" and p.richiede_revisione
    rev = Revisione.objects.get(messaggio=m)
    assert rev.stato == "aperta"
    interpreta.conferma(m, base.u, dati={"motivi_diniego": ["richiesta_massiva"]})
    p.refresh_from_db()
    assert (p.stato, p.esito_parziale, p.richiede_revisione) == ("riesame_da_decidere", "diniego_irragionevolezza", False)
    rev.refresh_from_db()
    assert rev.stato == "chiusa"
    assert Interpretazione.objects.filter(messaggio=m).count() == 2  # LLM-R42: proposta e decisione umana


def test_llm_con_citazione_inventata_va_in_revisione(base, settings, monkeypatch):
    settings.CONF.llm_attivo = True
    settings.CONF.llm_modello = "finto"
    finto = types.ModuleType("llm")

    class Risposta:
        def text(self):
            return json.dumps({"tipo": "documenti", "citazioni": ["si trasmette il contratto"], "confidenza": 0.97,
                               "motivi_diniego": [], "sintesi": "documenti"})

    class Modello:
        def prompt(self, testo, **kw):
            assert "<<<MESSAGGIO" in testo and kw.get("schema") and kw.get("temperature") == 0
            return Risposta()

    finto.get_model = lambda nome=None: Modello()
    monkeypatch.setitem(sys.modules, "llm", finto)
    p = _in_attesa(base)
    m = _risposta(p, "Buongiorno, in merito alla richiesta si comunica quanto segue: la pratica è in istruttoria "
                     "presso l'ufficio contratti.")
    i = interpreta.interpreta(m)
    assert i.chiamata.fornitore == "llm" and i.confidenza == 0 and i.dati["errori_validazione"]
    assert Revisione.objects.filter(messaggio=m, stato="aperta").exists()
    settings.CONF.llm_attivo = False


def test_sospensione_per_irragionevolezza(base):
    c = _campagna(base)
    S.carica_righe(c, [{"codice_ipa": e.codice_ipa, "cig": "1234567890"} for e in base.enti[:3]])
    S.prova_a_secco(c)
    S.approva(c, base.u, mezzo="web")
    S.avvia(c, attore="utente:1")
    for e in base.enti[:2]:
        p = c.pratiche.get(ente=e)
        for s in ("approvata", "in_coda", "inviata"):
            tr.transita(p, s, "prova")
        tr.transita(p, "consegnata", "prova", data_consegna=ORA)
        tr.transita(p, "in_attesa_risposta", "prova")
        m = _risposta(p, DINIEGO)
        interpreta.interpreta(m)
        assert S.controlla_irragionevolezza(c) is None  # le proposte non contano
        interpreta.conferma(m, base.u, dati={"motivi_diniego": ["richiesta_massiva"]})
    cifre = S.controlla_irragionevolezza(c)
    c.refresh_from_db()
    assert c.stato == "sospesa" and cifre["dinieghi_irragionevolezza"] == 2
    assert Revisione.objects.filter(campagna=c, tipo="campagna_sospesa").exists()
    assert S.giro(ora=datetime.now(timezone.utc), forza_finestra=True)["accodate"] == 0
    with pytest.raises(S.CampagnaNonAmmessa):
        S.avvia(c, attore="utente:1")  # ripresa solo con nota (SCH-R42)
    assert S.avvia(c, attore="utente:1", nota="verificato con l'ente").stato == "in_invio"


# ---------------------------------------------------------------- API REST (07)

def _api(metodo, url, token=None, **kw):
    h = {"HTTP_AUTHORIZATION": f"Bearer {token}"} if token else {}
    return getattr(Client(), metodo)(f"/api/v1{url}", **h, **kw)


def test_api_campagna_da_json_e_csv_fino_agli_esiti(base):
    """Criterio di M4 in piccolo: un cliente crea una campagna via API, la prova, legge gli esiti per CIG."""
    t = tok.crea(base.u, "analisi-spesa-ict")
    assert t.startswith("aco_loc_") and not ApiToken.objects.filter(hash=t).exists()
    assert _api("get", "/campagne").status_code == 401
    r = _api("post", "/campagne", t, data={"codice": "spesaict-cloud", "titolo": "Contratti cloud",
                                           "pubblica": True, "casella": "ricerca@pec.esempio.it"},
             content_type="application/json")
    assert r.status_code == 201, r.content
    r = _api("post", "/campagne/spesaict-cloud/enti", t, data=CSV, content_type="text/csv")
    assert r.json()["righe_accettate"] == 3 and len(r.json()["scartate"]) == 1
    r = _api("post", "/campagne/spesaict-cloud/prova", t)
    assert r.json()["esito"] == "ok" and r.json()["calendario"][0]["data_prevista"]
    assert _api("post", "/campagne/spesaict-cloud/approvazione", t).status_code == 403  # solo sessione web
    assert _api("post", "/campagne/spesaict-cloud/attivazione", t).status_code == 409  # non approvata
    S.approva(S.Campagna.objects.get(codice="spesaict-cloud"), base.u, mezzo="web")
    assert _api("post", "/campagne/spesaict-cloud/attivazione", t).json()["stato"] == "in_invio"
    r = _api("get", "/pratiche?campagna=spesaict-cloud&limit=1", t).json()
    assert r["count"] == 2 and len(r["items"]) == 1
    p = r["items"][0]
    assert "9A1B2C3D4E" in " ".join(p["variabili"]["documenti"]) and p["righe_campagna"] == [1, 2]
    assert "codice_fiscale" not in json.dumps(p)
    dopo = _api("get", f"/pratiche?campagna=spesaict-cloud&aggiornate_dopo={(datetime.now(timezone.utc) + timedelta(hours=1)).isoformat().replace('+00:00', 'Z')}", t)
    assert dopo.json()["count"] == 0
    # pubblica: campagna pubblica visibile, pratica oscurata
    assert _api("get", "/pub/campagne").json()["count"] == 1
    pub = _api("get", f"/pub/pratiche/{p['codice']}").json()
    assert pub["ente"]["codice_ipa"] == "c_000" and "variabili" not in pub and "richiedente" not in pub
    assert _api("get", "/pub/campagne/spesaict-cloud/statistiche").json()["pratiche"] == 2
    assert "/api/v1/pub/campagne" in _api("get", "/openapi.json").json()["paths"]


def test_api_privacy_e_token(base):
    c = _campagna(base, codice="privata-c")
    S.carica_righe(c, [{"codice_ipa": "c_000", "cig": "1234567890"}])
    S.prova_a_secco(c)
    S.approva(c, base.u, mezzo="web")
    S.avvia(c, attore="utente:1")
    p = c.pratiche.first()
    assert _api("get", f"/pub/pratiche/{p.codice}").status_code == 404  # API-R12: 404, non 403
    assert _api("get", "/pub/campagne/privata-c").status_code == 404
    altro = Utente.objects.create(email="b@esempio.it", nome_visibile="B", creato_il=ORA)
    t2 = tok.crea(altro, "altro")
    assert _api("get", f"/pratiche/{p.codice}", t2).status_code == 404
    t = tok.crea(base.u, "esposto")
    r = Client().get(f"/api/v1/campagne?token={t}")
    assert r.status_code == 400
    assert _api("get", "/campagne", t).status_code == 401  # revocato (API-R19)
    assert Evento.objects.filter(tipo="api.token_revocato").exists()


# ---------------------------------------------------------------- MCP (13)

VIETATI = ("invia", "approva", "attiva", "avvia", "anac", "token", "sospendi", "firma", "segnala")


def test_mcp_non_importa_invio_ne_approvazioni():
    """MCP-R17: analisi degli import di aco/mcp.py."""
    sorgente = Path(__file__).parents[1] / "src" / "aco" / "mcp.py"
    importati = set()
    for n in ast.walk(ast.parse(sorgente.read_text(encoding="utf-8"))):
        if isinstance(n, ast.ImportFrom):
            importati.add(n.module or "")
            importati |= {f"{n.module}.{a.name}" for a in n.names}
        elif isinstance(n, ast.Import):
            importati |= {a.name for a in n.names}
    for proibito in ("aco.pec", "aco.campagne", "aco.pratiche.transizioni", "aco.pratiche.seguiti",
                     "aco.risposte.interpreta", "aco.api.token", "aco.core.config"):
        assert not any(i == proibito or i.startswith(proibito + ".") for i in importati), proibito


@pytest.mark.django_db(transaction=True, serialized_rollback=True)
def test_mcp_strumenti_in_lettura_e_coda_di_classificazione(base):
    """Attraverso l'SDK, con i thread veri di sync_to_async (dati committati)."""
    from test_pratiche import _svuota_append_only

    try:
        _mcp(base)
    finally:
        _svuota_append_only()


def _mcp(base):
    from aco.mcp import crea_server

    p = _in_attesa(base)
    m = _risposta(p, DINIEGO)
    s = crea_server(base.u)
    nomi = {t.name for t in asyncio.run(s.list_tools())}
    assert {"elenca_pratiche", "pratica", "coda_da_classificare", "classifica_risposta"} <= nomi
    assert not [n for n in nomi if any(v in n for v in VIETATI)]

    def chiama(nome, **a):
        r = asyncio.run(s.call_tool(nome, a))
        assert not r.is_error, r
        if r.structured_content is not None:
            return r.structured_content.get("result", r.structured_content)
        testi = [json.loads(c.text) for c in r.content]
        return testi[0] if len(testi) == 1 and isinstance(testi[0], dict) else testi

    assert chiama("pratica", codice=p.codice)["stato"] == "da_classificare"
    S.crea(utente=base.u, codice="privata-mcp", titolo="Privata", richiedente=base.r, casella=base.cas)
    assert [c["codice"] for c in chiama("campagne_proprie")] == ["privata-mcp"]
    assert chiama("elenca_campagne") == []  # privata: non nel profilo pubblico
    assert chiama("campagna_propria", codice="privata-mcp")["statistiche"]["pratiche"] == 0
    assert chiama("pratica", codice="ACO-2027-NONC1")  == {"errore": "non trovato"}
    coda = chiama("coda_da_classificare")
    assert coda[0]["messaggio_id"] == m.id and coda[0]["contenuto_ente"]["natura"].startswith("testo proveniente")
    esito = chiama("classifica_risposta", messaggio_id=m.id, sha256_input=coda[0]["sha256_input"],
                   classificazione={"tipo": "diniego", "motivi_diniego": ["richiesta_massiva"],
                                    "citazioni": ["manifestamente irragionevole"], "confidenza": 0.9,
                                    "sintesi": "diniego"}, modello_dichiarato="claude-desktop")
    assert esito["tipo"] == "diniego" and esito["errori"] == [] and esito["revisione_id"]
    p.refresh_from_db()
    assert p.stato == "da_classificare"  # MCP non cambia stati
    again = chiama("classifica_risposta", messaggio_id=m.id, sha256_input=coda[0]["sha256_input"],
                   classificazione={"tipo": "altro"})
    assert again["errori"] == ["già classificato"]
    assert registro.da_classificare(base.u).count() == 0




def test_cento_enti_via_api_con_rampa(base):
    """Criterio di M4: ≥ 100 enti via API; la prova a secco pianifica con la rampa (50 al giorno la prima settimana)."""
    Ente.objects.bulk_create([Ente(codice_ipa=f"x_{i:03d}", denominazione=f"Ente {i}", regione="Umbria",
                                   pec_istituzionale=f"protocollo@pec.ente{i}.it") for i in range(120)])
    t = tok.crea(base.u, "analisi-spesa-ict")
    _api("post", "/campagne", t, data={"codice": "cento", "titolo": "Cento enti"}, content_type="application/json")
    r = _api("post", "/campagne/cento/enti", t, content_type="application/json",
             data={"regione": "Umbria", "variabili_comuni": {"documenti": ["Contratti cloud 2025"]}}).json()
    assert r["righe_accettate"] == 120 and not r["scartate"]
    prova = _api("post", "/campagne/cento/prova", t).json()
    giorni = {x["data_prevista"] for x in prova["calendario"]}
    assert prova["esito"] == "ok" and len(giorni) == 3  # 50 + 50 + 20


# ---------------------------------------------------------------- M6: client e anteprima PDF della prova

def test_client_campagna_fino_ai_pdf_della_prova(base):
    """M6: il client crea campagna, righe, prova a secco e scarica il PDF per ente; nulla di inviato."""
    import io

    import httpx
    from pypdf import PdfReader

    from aco.client import Client as AcoClient, ErroreApi

    t = tok.crea(base.u, "osservatorio")

    def gira(req: httpx.Request) -> httpx.Response:  # httpx -> client di test di Django (stessa transazione)
        h = {f"HTTP_{k.upper().replace('-', '_')}": v for k, v in req.headers.items()
             if k.lower() not in ("content-type", "content-length", "host")}
        r = Client().generic(req.method, req.url.raw_path.decode(), data=req.content,
                             content_type=req.headers.get("content-type", ""), **h)
        return httpx.Response(r.status_code, content=r.content, headers={"content-type": r["Content-Type"]})

    tr_ = httpx.MockTransport(gira)
    with AcoClient("http://127.0.0.1", t, transport=tr_) as aco:
        aco.crea_campagna("oss-1", "Prova osservatorio", casella="ricerca@pec.esempio.it")
        r = aco.carica_enti("oss-1", csv="codice_ipa,documenti\nc_000,Registro degli accessi 2025\n"
                                         "c_001,Registro degli accessi 2025\nc_zzz,x\n")
        assert r["righe_accettate"] == 2 and r["scartate"][0]["motivo"] == "ente_sconosciuto"
        rap = aco.prova("oss-1")
        assert rap["esito"] == "ok" and rap["righe_ok"] == 2
        pdf = aco.prova_pdf("oss-1", "c_001")
        testo = "".join(p.extract_text() for p in PdfReader(io.BytesIO(pdf)).pages)
        assert "Comune 1" in testo and "Registro degli accessi 2025" in testo and "ACO-PROVA" in testo
        assert "FAC-SIMILE" in testo and "documento d'identità del richiedente" not in testo
        with pytest.raises(ErroreApi) as e:
            aco.prova_pdf("oss-1", "c_zzz")
        assert e.value.status == 404
        assert aco.campagna("oss-1")["stato"] == "prova_a_secco"
        assert list(aco.pratiche(campagna="oss-1")) == []
    assert not SlotInvio.objects.exists() and not Evento.objects.filter(tipo="pdf.generato").exists()
    assert not Evento.objects.filter(tipo="firma.apposta").exists()
    # in bozza (prova mai fatta o annullata) l'anteprima non esce: 409
    from aco.pratiche.models import Campagna

    Campagna.objects.filter(codice="oss-1").update(stato="bozza")
    with AcoClient("http://127.0.0.1", t, transport=tr_) as aco, pytest.raises(ErroreApi) as e:
        aco.prova_pdf("oss-1", "c_001")
    assert e.value.status == 409
