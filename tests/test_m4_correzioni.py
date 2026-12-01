# SPDX-License-Identifier: AGPL-3.0-or-later
"""Correzioni dopo le revisioni di M4: coda di classificazione, oscuramento, sospensione, rampa, input non validi."""
from datetime import datetime, timedelta, timezone

import pytest

from aco.api import letture as L
from aco.api import token as tok
from aco.campagne import servizi as S
from aco.core import eventi
from aco.pec import invio
from aco.pratiche.models import MessaggioPec
from aco.risposte import interpreta, registro
from aco.risposte.oscura import oscura
from test_m4 import CSV, DINIEGO, _api, _campagna, _in_attesa, _risposta, base  # noqa: F401


def _in_invio(b, codice="corr-c", **kw):
    c = _campagna(b, codice=codice, **kw)
    S.carica_righe(c, [{"codice_ipa": e.codice_ipa, "cig": "1234567890"} for e in b.enti[:3]])
    S.prova_a_secco(c)
    S.approva(c, b.u, mezzo="web")
    return S.avvia(c, attore="utente:1")


def test_coda_contiene_le_proposte_a_parole_chiave(base):
    p = _in_attesa(base)
    m = _risposta(p, DINIEGO)
    interpreta.interpreta_tutti()  # il job periodico registra la proposta del ripiego
    coda = registro.coda(base.u, "mcp:locale")
    assert [x["messaggio_id"] for x in coda] == [m.id]
    assert registro.coda(base.u, "altro-client") == []  # prenotato: niente doppia prenotazione
    esito = registro.classifica_esterna(base.u, "mcp:locale", m.id, coda[0]["sha256_input"],
                                        {"tipo": "diniego", "motivi_diniego": ["richiesta_massiva"],
                                         "citazioni": ["manifestamente irragionevole"], "confidenza": 0.9})
    assert esito["esito"] == "proposta" and esito["errori"] == []
    assert registro.coda(base.u, "mcp:locale") == []  # proposta esterna data: aspetta la persona


def test_testo_oscurato_verso_llm_e_coda(base):
    p = _in_attesa(base)
    _risposta(p, "Gentile Mario Rossi (RSSMRA80A01H501U), scriva a mario.rossi@pec.it o al 333 1234567. "
                 "La richiesta è in istruttoria presso l'ufficio contratti.")
    t = registro.coda(base.u, "c")[0]["contenuto_ente"]["testo"]
    for dato in ("mario rossi", "rssmra80a01h501u", "mario.rossi@pec.it", "1234567"):
        assert dato not in t
    assert "<richiedente>" in t and "<codice_fiscale>" in t and "ufficio contratti" in t
    assert oscura("nessun dato") == "nessun dato"


def test_sospensione_trattiene_gli_invii_in_coda(base):
    c = _in_invio(base)
    assert S.giro(ora=datetime.now(timezone.utc), per_giro=5, forza_finestra=True)["accodate"] == 3
    assert invio.da_inviare(base.cas, datetime.now(timezone.utc)).count() == 3
    S.sospendi(c, "prova", attore="utente:1")
    assert invio.da_inviare(base.cas, datetime.now(timezone.utc)).count() == 0
    S.avvia(c, attore="utente:1", nota="ok")
    assert invio.da_inviare(base.cas, datetime.now(timezone.utc)).count() == 3


def test_rampa_dopo_ripresa_riparte_dal_passo_precedente(base):
    c = _in_invio(base)
    p = c.pratiche.first()
    ora = datetime.now(timezone.utc)
    eventi.scrivi("pratica.stato_cambiato", dati={"da": "approvata", "a": "in_coda"}, pratica_id=p.id,
                  campagna_id=c.id, avvenuto_il=ora - timedelta(days=21))
    assert S.passo_rampa(c, ora) == 2  # 500 al giorno
    S.sospendi(c, "prova", attore="utente:1")
    S.avvia(c, attore="utente:1", nota="ok")
    assert S.RAMPA[S.passo_rampa(c, ora)] == 200
    assert S.RAMPA[S.passo_rampa(c, ora + timedelta(days=7))] == 500


def test_ripresa_e_avvio_doppio(base):
    c = _in_invio(base)
    with pytest.raises(S.CampagnaNonAmmessa):
        S.avvia(c, attore="utente:1")  # già in invio: niente secondo evento
    S.sospendi(c, "prova", attore="utente:1")
    t = tok.crea(base.u, "script")
    r = _api("post", f"/campagne/{c.codice}/attivazione", t, data={"nota": "ok"}, content_type="application/json")
    assert r.status_code == 403  # ripresa solo da persona


def test_registro_pubblico_senza_bozze(base):
    c = _campagna(base, codice="pubblica-bozza", pubblica=True)
    S.carica_righe(c, S.righe_da_csv(CSV))
    S.prova_a_secco(c)
    assert _api("get", "/pub/registro").json()["count"] == 0
    eventi.scrivi("campagna.sospesa", dati={}, campagna_id=c.id, pubblico=True)
    assert _api("get", "/pub/registro").json()["count"] == 0
    S.approva(c, base.u, mezzo="web")
    assert _api("get", "/pub/registro").json()["count"] > 0


def test_input_non_validi_non_danno_500(base):
    t = tok.crea(base.u, "x")
    _api("post", "/campagne", t, data={"codice": "inv", "titolo": "x"}, content_type="application/json")
    r = _api("post", "/campagne/inv/enti", t, data="codice_ipa,parametri_json\nc_000,{rotto\n", content_type="text/csv")
    assert r.status_code == 422
    r = _api("post", "/campagne/inv/enti", t, data="codice_ipa\nc_\xe0\n".encode("latin-1"), content_type="text/csv")
    assert r.status_code == 422
    with pytest.raises(S.CampagnaNonAmmessa):
        S.valida_limiti({"invii_giorno_campagna": "10"})
    for cattivo in ({"tipo": "diniego", "motivi_diniego": None}, {"tipo": "link", "link": ["x"]},
                    {"tipo": "altro", "citazioni": "testo"}, None):
        d, errori = registro.valida(cattivo, "testo")
        assert d["tipo"] in ("diniego", "link", "altro")
    assert registro.valida({"tipo": "altro", "citazioni": "testo"}, "testo")[1]
    r = _api("post", "/classificazioni", t, data={"messaggio_id": 999, "sha256_input": "x", "classificazione": {}},
             content_type="application/json")
    assert r.status_code == 404


def test_token_in_query_revocato_anche_sul_pubblico(base):
    t = tok.crea(base.u, "esposto")
    assert _api("get", f"/pub/campagne?token={t}").status_code == 400
    assert _api("get", "/campagne", t).status_code == 401


def test_mcp_senza_dati_del_richiedente(base, settings):
    assert settings.CONF.mcp_abilitato is False  # spento di default
    p = _in_attesa(base)
    p.variabili = {"documenti": ["x"], "codice_fiscale": "RSSMRA80A01H501U"}
    p.save()
    m = _risposta(p, DINIEGO)
    d = L.pratica_assistente(p)
    assert "Mario Rossi" not in str(d) and "RSSMRA80A01H501U" not in str(d)
    assert "da" not in L.messaggio_assistente(MessaggioPec.objects.get(id=m.id))
