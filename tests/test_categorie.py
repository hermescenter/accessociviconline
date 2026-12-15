# SPDX-License-Identifier: AGPL-3.0-or-later
"""Spec 17: categorie di richiesta riusabili, modello di richiesta v2, confronto con il ripiego. Nessun invio."""
import asyncio
import hashlib
import io
import json
import types
from pathlib import Path

import pytest
import yaml
from django.db import IntegrityError, connection
from pypdf import PdfReader

from aco.api import token as tok
from aco.campagne import categorie
from aco.campagne import servizi as S
from aco.cli.principale import main
from aco.core.models import Evento, Utente
from aco.pratiche import pdf as pdf_mod
from aco.pratiche import seguiti
from aco.pratiche import transizioni as tr
from aco.pratiche.models import CategoriaRichiestaVersione, RuoloUtente, ValutazioneRipiego
from aco.pratiche.servizi import crea_pratica
from aco.risposte import interpreta, ripiego
from test_m4 import ORA, _api, _campagna, _risposta, base  # noqa: F401 (fixture)

ESEMPI = Path(__file__).resolve().parent.parent / "esempi" / "categorie"
V1_SHA256 = "627d370f279a27166eff9d5d9ab395d68d8ea4c878e41102e878de63b50a8129"  # TPL-R01: la v1 non cambia mai

MINIMA = {"codice": "contratti-cloud", "nome": "Contratti cloud", "destinatari": "comuni",
          "riferimento": "CIG con anno", "documenti_richiesti": ["Contratto relativo ai CIG {cig}"],
          "documenti_esclusi": ["offerta tecnica"],
          "ripiego": [{"motivo": "sicurezza", "serve": ["fornitore e paese dei dati"], "rinuncia": ["indirizzi IP"]},
                      {"motivo": "interessi_economici", "serve": ["prezzi unitari", "elenco dei prodotti"]}]}


def _importa_esempi(u=None):
    return [e for f in sorted(ESEMPI.glob("*.yaml")) for e in categorie.importa(f.read_bytes(), utente=u)]


# ---------------------------------------------------------------- esempi e formato (CAT-R01..R07, § 7)

def test_esempi_ict_validi_e_senza_dati_di_campagna(db):
    esito = _importa_esempi()
    assert [e["codice"] for e in esito] == ["ict-a-convenzioni-documenti", "ict-b-convenzioni-acquisti",
                                            "ict-c-psn-progetti", "ict-d-contratti-ict-cloud"]
    for f in ESEMPI.glob("*.yaml"):
        d = yaml.safe_load(f.read_text(encoding="utf-8"))
        assert set(d) <= set(categorie.Categoria.model_fields)  # niente enti, CIG, calendario
        assert 1 <= len(d["documenti_richiesti"]) <= 5 and d["documenti_esclusi"]
        motivi = {r["motivo"] for r in d["ripiego"]}
        assert {"dati_personali", "non_detenuto"} <= motivi and len(motivi) >= 3
    c = categorie.trova("ict-c-psn-progetti").dati
    assert c["variabili_obbligatorie"] == ["cig"]  # CAT-R14: i tipi valgono per ciascun CIG (CAM-R04b)
    assert "indirizzi IP e schemi di rete" in c["documenti_esclusi"]
    assert all(e["nuova_versione"] is False for e in _importa_esempi())  # reimportare non crea versioni


def test_versioni_immutabili_e_ritorno_da_yaml_e_json(db):
    cv, nuova = categorie.salva(MINIMA)
    assert nuova and cv.versione == 1 and cv.sha256 == categorie.impronta(cv.dati)
    with pytest.raises(IntegrityError, match="CATEGORIA_VERSIONE_IMMUTABILE"):
        with connection.cursor() as c:
            c.execute("UPDATE categoria_richiesta_versione SET dati = '{}' WHERE id = %s", [cv.id])
    for formato in ("yaml", "json"):
        testo = categorie.esporta(cv, formato)
        assert categorie.importa(testo)[0] == {"codice": "contratti-cloud", "versione": 1, "sha256": cv.sha256,
                                               "nuova_versione": False}
    assert yaml.safe_load(categorie.esporta(cv))["versione"] == 1
    cv2, nuova = categorie.salva({**MINIMA, "periodo": "2024-2025"})
    assert nuova and cv2.versione == 2 and categorie.trova("contratti-cloud").id == cv2.id
    assert categorie.trova("contratti-cloud@1").id == cv.id
    assert Evento.objects.filter(tipo="categoria.versione_creata").count() == 2


@pytest.mark.parametrize("modifica,messaggio", [
    ({"extra": 1}, "extra"),
    ({"documenti_richiesti": [f"doc {i}" for i in range(6)]}, "documenti_richiesti"),
    ({"documenti_richiesti": ["contratto {cig"]}, "segnaposto"),
    ({"documenti_richiesti": ["contratto {0}"]}, "segnaposto"),
    ({"ripiego": [{"motivo": "simpatia", "serve": ["x"]}]}, "motivo"),
    ({"ripiego": [{"motivo": "sicurezza", "serve": []}]}, "serve"),
    ({"ripiego": [{"motivo": "sicurezza", "serve": ["a"]}, {"motivo": "sicurezza", "serve": ["b"]}]}, "più volte"),
    ({"codice": "Con Spazi"}, "codice"),
])
def test_categorie_non_valide(db, modifica, messaggio):
    with pytest.raises(categorie.CategoriaNonValida, match=messaggio):
        categorie.valida({**MINIMA, **modifica})


def test_importazione_tutto_o_niente_e_formati(db):
    doppio = yaml.safe_dump_all([MINIMA, {**MINIMA, "codice": "rotta", "nome": ""}])
    with pytest.raises(categorie.CategoriaNonValida, match="rotta"):
        categorie.importa(doppio)
    assert not CategoriaRichiestaVersione.objects.exists()
    assert len(categorie.importa(json.dumps({"categorie": [MINIMA, {**MINIMA, "codice": "altra"}]}))) == 2
    with pytest.raises(categorie.CategoriaNonValida, match="nessuna"):
        categorie.importa("")
    with pytest.raises(categorie.CategoriaNonValida, match="UTF-8"):
        categorie.importa("nome: è".encode("latin-1"))


def test_nuove_versioni_solo_da_chi_ha_creato_o_amministratore(base):
    altro = Utente.objects.create(email="altro@esempio.it", nome_visibile="Altro", creato_il=ORA)
    categorie.salva(MINIMA, utente=base.u)
    with pytest.raises(PermissionError, match="CAT-R05"):
        categorie.salva({**MINIMA, "periodo": "2025"}, utente=altro)
    assert categorie.salva(MINIMA, utente=altro)[1] is False  # stesso contenuto: nessuna scrittura, nessun errore
    RuoloUtente.objects.create(utente=altro, ruolo="amministratore")
    assert categorie.salva({**MINIMA, "periodo": "2025"}, utente=altro)[0].versione == 2


# ---------------------------------------------------------------- campagne con categoria (CAT-R10..R12)

def test_campagna_con_categoria_righe_e_override(base):
    _importa_esempi()
    c = _campagna(base, categoria="ict-b-convenzioni-acquisti")
    assert c.categoria_versione.categoria.codice == "ict-b-convenzioni-acquisti"
    rap = S.carica_righe(c, [
        {"codice_ipa": "c_000", "cig": "9A1B2C3D4E"}, {"codice_ipa": "c_000", "cig": "7C6B5A4D3E"},
        {"codice_ipa": "c_001", "cig": "8F7E6D5C4B", "documenti_esclusi": "fatture; dati degli utenti",
         "ripiego_motivi_ostativi": "elenco aggregato dei prodotti"},
        {"codice_ipa": "c_002", "documenti": ["Determina di adesione 12/2025"], "riferimento": "determina 12/2025"},
        {"codice_ipa": "c_003"},  # niente CIG: i documenti della categoria non si compongono
        {"codice_ipa": "c_004", "cig": "1", "ripiego": [{"motivo": "boh", "serve": ["x"]}]},
    ])
    assert rap["righe_accettate"] == 4 and {s["riga"] for s in rap["scartate"]} == {5, 6}
    assert all(s["motivo"].startswith("variabili_non_valide") for s in rap["scartate"])
    v = {r.ente.codice_ipa: r.variabili for r in c.righe.filter(esito_validazione="ok").select_related("ente")}
    assert v["c_000"]["documenti"][0] == "Ordinativo di fornitura o contratto attuativo, con gli allegati"
    assert v["c_000"]["cig"] == ["9A1B2C3D4E", "7C6B5A4D3E"]  # CAM-R04b: gli stessi tipi per ciascun CIG
    assert len(v["c_000"]["documenti"]) == 4 and v["c_000"]["riferimento"] == "CIG 9A1B2C3D4E, 7C6B5A4D3E"
    assert v["c_000"]["categoria"]["codice"] == "ict-b-convenzioni-acquisti" and v["c_000"]["periodo"] == "2020-2026"
    assert {r["motivo"] for r in v["c_000"]["ripiego"]} >= {"interessi_economici", "dati_personali"}
    assert v["c_001"]["documenti_esclusi"] == ["fatture", "dati degli utenti"]  # override di riga
    assert v["c_001"]["ripiego"] == [{"motivo": "qualsiasi", "serve": ["elenco aggregato dei prodotti"],
                                      "rinuncia": []}]
    assert v["c_002"]["documenti"] == ["Determina di adesione 12/2025"]
    rap = S.prova_a_secco(c)
    assert rap["esito"] == "ok", rap["errori"]
    t = rap["pratiche"][0]["testo"]
    assert "— CIG 9A1B2C3D4E, 7C6B5A4D3E — rif. pratica ACO-PROVA" in t
    assert "**Non si chiedono**: fatture integrali e documenti di pagamento;" in t
    assert "- interessi economici e commerciali, segreti tecnici (art. 5-bis, comma 2, lett. c): l'elenco " in t
    assert "Carico stimato" not in t  # testo v3, non v1
    assert "per ciascuno dei 2 contratti indicati sotto" in t and "- CIG 7C6B5A4D3E\n" in t  # CAT-R23


def test_categoria_e_prova_a_secco(base):
    categorie.salva(MINIMA)
    categorie.salva({**MINIMA, "codice": "semplice", "tipo_accesso": "semplice"})
    with pytest.raises(S.CampagnaNonAmmessa, match="accesso semplice"):
        _campagna(base, codice="x-1", categoria="semplice", tipo="generalizzato")
    with pytest.raises(S.CampagnaNonAmmessa, match="non trovata"):
        _campagna(base, codice="x-2", categoria="inesistente")
    assert S.tipo_accesso(_campagna(base, codice="x-3", categoria="semplice")) == "semplice"
    c = _campagna(base, categoria="contratti-cloud")
    S.carica_righe(c, [{"codice_ipa": "c_000", "cig": "A1"}])
    prima = S.impronta(c)
    assert S.prova_a_secco(c)["esito"] == "ok"
    categorie.salva({**MINIMA, "periodo": "2023"})
    c = S.modifica(c, {"categoria_richiesta": "contratti-cloud@2"}, attore="prova")
    assert c.stato == "bozza" and c.categoria_versione.versione == 2 and S.impronta(c) != prima
    ev = Evento.objects.filter(tipo="campagna.modificata").last()
    assert ev.dati["categoria"] == "contratti-cloud@2"


# ---------------------------------------------------------------- modello v2 e v1 (CAT-R20..R22)

def _pratica(b, variabili, tv=None, ente=None):
    tv = tv or pdf_mod.template_versione("richiesta_generalizzato")
    e = ente or b.enti[0]
    return crea_pratica(ente=e, richiedente=b.r, casella=b.cas, template_versione=tv, tipo_accesso="generalizzato",
                        oggetto="Richiesta", variabili=variabili, pec_destinatario=e.pec_istituzionale,
                        motivo_instradamento="x", creata_il=ORA)


def _testo_pdf(dati: bytes) -> str:
    return " ".join(p.extract_text() for p in PdfReader(io.BytesIO(dati)).pages)


def test_v1_resta_per_le_pratiche_esistenti_e_la_corrente_per_le_nuove(base):
    v1_file = (pdf_mod.MODELLI / "richiesta_generalizzato-v1.j2").read_bytes().replace(b"\r\n", b"\n")  # checkout Windows
    assert hashlib.sha256(v1_file).hexdigest() == V1_SHA256
    v1 = pdf_mod.template_versione("richiesta_generalizzato", 1)
    vecchia = _pratica(base, {"documenti": ["Contratto"]}, tv=v1)
    nuova = _pratica(base, {"documenti": ["Contratto"], "documenti_esclusi": ["offerta tecnica"],
                            "riferimento": "CIG Z1", "ripiego": MINIMA["ripiego"],
                            "finalita": "ricerca sulla spesa ICT"}, ente=base.enti[1])
    assert nuova.template_versione.versione == 7 and nuova.template_versione.schema_variabili["ripiego"]
    t1 = _testo_pdf(pdf_mod.archivio.leggi(seguiti.anteprima(vecchia).blob.sha256))
    t2 = _testo_pdf(pdf_mod.archivio.leggi(seguiti.anteprima(nuova).blob.sha256))
    t1, t2 = " ".join(t1.split()), " ".join(t2.split())
    assert "Carico stimato" in t1 and "Accesso parziale" not in t1
    for frase in ("Accesso parziale", "offerta tecnica", "ridefinirne l'oggetto", "fornitore e paese dei dati",
                  "si rinuncia a chiedere: indirizzi IP", "ricerca sulla spesa ICT", "CIG Z1"):
        assert frase in t2, frase
    ev = Evento.objects.filter(tipo="pdf.generato", pratica_id=vecchia.id).last()
    assert ev.dati["template"] == "base-richiesta_generalizzato v1"


def test_v2_senza_categoria_resta_valida(base):
    p = _pratica(base, {"documenti": ["Contratto"]})
    t = pdf_mod.rendi("richiesta_generalizzato", {**pdf_mod.contesto(p, pdf_mod.via(p)), "allegati_testo": "x"}, 2)
    assert "oscuramento delle sole parti escluse." in t and "in subordine" not in t
    assert "**Non si chiedono**: Non si chiedono dati personali" in t and "Finalità" not in t


# ---------------------------------------------------------------- confronto con il ripiego (CAT-R30..R36)

PARZIALE = ("Con riferimento alla Sua istanza si trasmette in allegato l'elenco dei prodotti acquistati. "
            "Per il resto si nega l'accesso ai sensi dell'art. 5-bis per la tutela degli interessi economici e "
            "commerciali del fornitore.")


def _parziale(b, motivi, variabili=None):
    p = _pratica(b, variabili or {"documenti": ["Contratto"], "ripiego": MINIMA["ripiego"]})
    for s in ("approvata", "in_coda", "inviata"):
        tr.transita(p, s, "prova")
    tr.transita(p, "consegnata", "prova", data_consegna=ORA)
    tr.transita(p, "in_attesa_risposta", "prova")
    m = _risposta(p, PARZIALE)
    interpreta.interpreta(m)
    interpreta.conferma(m, b.u, dati={"tipo": "diniego_parziale", "motivi_diniego": motivi, "sintesi": "parziale"})
    p.refresh_from_db()
    assert p.stato == "riesame_da_decidere" and p.esito_parziale == "parziale"
    return p


def test_proposta_sceglie_le_voci_per_motivo(base):
    p = _parziale(base, ["5bis_c2_c"])
    prop = ripiego.proposta(p)
    assert prop["motivi"] == ["interessi_economici"]
    assert [v["voce"] for v in prop["voci"]] == ["prezzi unitari", "elenco dei prodotti"]
    assert [v["indizio"] for v in prop["voci"]] == [False, True]  # «elenco dei prodotti» è nel testo
    assert len(ripiego.proposta(p, motivi_diniego=["nessuno_indicato"])["voci"]) == 3  # motivo ignoto: tutte


def test_ripiego_soddisfatto_chiude_parziale_utile(base):
    p = _parziale(base, ["5bis_c2_c"])
    with pytest.raises(ripiego.NonValutabile, match="non presenti"):
        ripiego.valuta(p, base.u, ["voce inventata"])
    v = ripiego.valuta(p, base.u, ["prezzi unitari", "elenco dei prodotti"])
    p.refresh_from_db()
    assert (v.proposta, v.decisione, p.stato, p.esito) == ("parziale_utile", "parziale_utile", "chiusa", "parziale")
    assert ripiego.esito_dettaglio(p) == "parziale_utile"
    ev = Evento.objects.filter(tipo="pratica.stato_cambiato", pratica_id=p.id).last()
    assert ev.dati["a"] == "chiusa" and ev.dati.get("dettagli", ev.dati).get("utile") is True
    assert Evento.objects.filter(tipo="ripiego.valutato", pratica_id=p.id).exists()
    from aco.api import letture

    assert letture.pratica_privata(p)["ripiego"]["esito_dettaglio"] == "parziale_utile"
    with pytest.raises(ripiego.NonValutabile, match="stato chiusa"):
        ripiego.valuta(p, base.u, [])


def test_ripiego_mancante_propone_il_riesame_con_argomenti(base, monkeypatch):
    p = _parziale(base, ["5bis_c2_c"])
    with pytest.raises(ripiego.NonValutabile, match="nota"):
        ripiego.valuta(p, base.u, ["elenco dei prodotti"], decisione="parziale_utile")
    v = ripiego.valuta(p, base.u, ["elenco dei prodotti"])
    p.refresh_from_db()
    assert (v.proposta, v.decisione, p.stato) == ("riesame", "riesame", "riesame_da_decidere")
    assert "- prezzi unitari (interessi economici" in v.argomenti and "elenco dei prodotti" not in v.argomenti
    visto = {}
    monkeypatch.setattr(seguiti, "prepara", lambda p_, tipo, **kw: visto.update(kw) or types.SimpleNamespace(id=0))
    seguiti.riesame(p, attore="utente:1")
    assert visto["argomenti"] == v.argomenti and visto["motivo"] == "diniego"
    ctx = pdf_mod.contesto(p, pdf_mod.via(p), argomenti=v.argomenti, g0="1/3/2027", s1=None)
    assert ctx["v"]["argomenti"] == v.argomenti and "argomenti" not in ctx


def test_ripiego_non_valutabile_senza_diniego_o_senza_voci(base):
    p = _parziale(base, ["5bis_c2_c"], variabili={"documenti": ["Contratto"]})
    assert ripiego.proposta(p)["regola"] == "nessun_ripiego"
    with pytest.raises(ripiego.NonValutabile, match="nessun ripiego"):
        ripiego.valuta(p, base.u, [])
    v = ripiego.valuta(p, base.u, [], decisione="riesame")
    assert v.proposta == "nessun_ripiego" and v.argomenti is None
    silenzio = _pratica(base, {"documenti": ["x"], "ripiego": MINIMA["ripiego"]}, ente=base.enti[2])
    with pytest.raises(ripiego.NonValutabile, match="bozza"):
        ripiego.valuta(silenzio, base.u, [])


# ---------------------------------------------------------------- API, CLI, web, MCP

def test_api_categorie_campagna_e_ripiego(base):
    t = tok.crea(base.u, "prova")
    r = _api("post", "/categorie", t, data=yaml.safe_dump(MINIMA, allow_unicode=True),
             content_type="application/yaml")
    assert r.status_code == 201 and r.json()[0]["versione"] == 1, r.content
    assert _api("post", "/categorie", t, data=json.dumps({**MINIMA, "nome": ""}),
                content_type="application/json").status_code == 422
    assert _api("get", "/categorie", t).json()[0]["codice"] == "contratti-cloud"
    assert _api("get", "/categorie/contratti-cloud", t).json()["ripiego"][0]["motivo"] == "sicurezza"
    y = _api("get", "/categorie/contratti-cloud?formato=yaml", t)
    assert y["Content-Type"].startswith("application/yaml") and b"versione: 1" in y.content
    assert _api("get", "/categorie/nessuna", t).status_code == 404
    assert _api("get", "/pub/categorie/contratti-cloud").json()["codice"] == "contratti-cloud"
    altro = Utente.objects.create(email="b@esempio.it", nome_visibile="B", creato_il=ORA)
    assert _api("post", "/categorie", tok.crea(altro, "b"), data=json.dumps({**MINIMA, "periodo": "2027"}),
                content_type="application/json").status_code == 403
    r = _api("post", "/campagne", t, data={"codice": "cloud-cat", "titolo": "Cloud", "casella": "ricerca@pec.esempio.it",
                                           "categoria_richiesta": "contratti-cloud@1"}, content_type="application/json")
    assert r.status_code == 201 and r.json()["categoria_richiesta"] == "contratti-cloud@1"
    p = _parziale(base, ["5bis_c1_a"])
    assert [v["voce"] for v in _api("get", f"/pratiche/{p.codice}/ripiego", t).json()["voci"]] == [
        "fornitore e paese dei dati"]
    r = _api("post", f"/pratiche/{p.codice}/ripiego", t, data={"ricevute": ["fornitore e paese dei dati"]},
             content_type="application/json")
    assert r.json()["esito"] == "parziale" and r.json()["ripiego"]["esito_dettaglio"] == "parziale_utile"
    assert _api("post", f"/pratiche/{p.codice}/ripiego", t, data={}, content_type="application/json").status_code == 409


def test_cli_categorie_e_ripiego(base, tmp_path, capsys):
    assert main(["categoria", "importa", *map(str, sorted(ESEMPI.glob("*.yaml")))]) == 0
    assert "ict-d-contratti-ict-cloud" in capsys.readouterr().out
    assert main(["categoria", "elenco"]) == 0 and '"versione": 1' in capsys.readouterr().out
    out = tmp_path / "c.json"
    assert main(["categoria", "esporta", "ict-c-psn-progetti", "--formato", "json", "--out", str(out)]) == 0
    assert json.loads(out.read_text(encoding="utf-8"))["codice"] == "ict-c-psn-progetti"
    assert main(["categoria", "esporta", "ict-c-psn-progetti", "--out", str(out)]) == 1  # non sovrascrive
    assert main(["campagna", "crea", "psn-2027", "PSN", "--casella", base.cas.indirizzo,
                 "--categoria-richiesta", "ict-c-psn-progetti"]) == 0
    assert S.Campagna.objects.get(codice="psn-2027").categoria_versione.versione == 1
    categorie.salva(MINIMA)
    p = _parziale(base, ["5bis_c2_c"])
    capsys.readouterr()
    assert main(["risposte", "ripiego", p.codice]) == 0 and "prezzi unitari" in capsys.readouterr().out
    assert main(["risposte", "ripiego", p.codice, "--ricevuta", "elenco dei prodotti", "--conferma"]) == 0
    assert "decisione riesame" in capsys.readouterr().out
    assert ValutazioneRipiego.objects.get(pratica=p).decisione == "riesame"


def test_web_categorie_campagna_e_ripiego(base):
    from test_web import _entra

    c = _entra(base.u)
    r = c.post("/io/categorie/", {"testo": yaml.safe_dump(MINIMA, allow_unicode=True)})
    assert r.status_code == 302 and categorie.trova("contratti-cloud").versione == 1
    assert "Contratti cloud" in c.get("/io/categorie/").content.decode()
    pagina = c.get("/io/categorie/contratti-cloud/").content.decode()
    assert "fornitore e paese dei dati" in pagina and "Rinunciamo a" in pagina
    assert b"codice: contratti-cloud" in c.get("/io/categorie/contratti-cloud/esporta.yaml").content
    assert c.get("/io/categorie/contratti-cloud/esporta.xml").status_code == 404
    r = c.post("/io/categorie/", {"testo": "codice: x"})
    assert r.status_code == 200 and "alert-danger" in r.content.decode()
    r = c.post("/io/campagne/nuova/", {"codice": "web-cat", "titolo": "Web", "tipo": "generalizzato",
                                       "casella": base.cas.id, "categoria_richiesta": "contratti-cloud"})
    assert r.status_code == 302 and S.Campagna.objects.get(codice="web-cat").categoria_versione is not None
    assert "Categoria di richiesta" in c.get("/io/campagne/web-cat/").content.decode()
    p = _parziale(base, ["5bis_c2_c"])
    pagina = c.get(f"/io/pratiche/{p.codice}/").content.decode()
    assert "Confronto con il ripiego" in pagina and "prezzi unitari" in pagina
    r = c.post(f"/io/pratiche/{p.codice}/azione/ripiego/", {"ricevute": ["prezzi unitari", "elenco dei prodotti"]})
    assert r.status_code == 302
    p.refresh_from_db()
    assert p.esito == "parziale" and "utile (ripiego soddisfatto)" in c.get(f"/io/pratiche/{p.codice}/").content.decode()


def test_web_revisione_porta_al_confronto(base):
    from test_web import _entra

    c = _entra(base.u)
    p = _pratica(base, {"documenti": ["Contratto"], "ripiego": MINIMA["ripiego"]})
    for s in ("approvata", "in_coda", "inviata"):
        tr.transita(p, s, "prova")
    tr.transita(p, "consegnata", "prova", data_consegna=ORA)
    tr.transita(p, "in_attesa_risposta", "prova")
    m = _risposta(p, PARZIALE)
    interpreta.interpreta(m)
    assert "Ripiego della pratica" in c.get(f"/io/revisioni/{m.id}/").content.decode()
    r = c.post(f"/io/revisioni/{m.id}/", {"tipo": "diniego_parziale", "sintesi": "parziale",
                                          "motivi_diniego": ["5bis_c2_c"]})
    assert r.status_code == 302 and r["Location"] == f"/io/pratiche/{p.codice}/"


@pytest.mark.django_db(transaction=True, serialized_rollback=True)
def test_mcp_categorie_in_lettura():
    """Attraverso l'SDK, con i thread veri di sync_to_async (dati committati)."""
    from aco.mcp import crea_server
    from test_pratiche import _svuota_append_only

    try:
        categorie.salva(MINIMA)
        s = crea_server(None)

        def chiama(nome, **a):
            r = asyncio.run(s.call_tool(nome, a))
            assert not r.is_error, r
            dati = r.structured_content if r.structured_content is not None else json.loads(r.content[0].text)
            return dati.get("result", dati) if isinstance(dati, dict) else dati

        assert chiama("categoria_richiesta", codice="contratti-cloud")["ripiego"][1]["motivo"] == "interessi_economici"
        assert [c["codice"] for c in chiama("elenca_categorie")] == ["contratti-cloud"]
        assert chiama("categoria_richiesta", codice="nessuna")["errore"] == "non trovato"
    finally:
        _svuota_append_only()
