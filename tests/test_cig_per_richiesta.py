# SPDX-License-Identifier: AGPL-3.0-or-later
"""04 CAM-R04/R04b, 17 CAT-R14 e CAT-R23: fino a 10 CIG dello stesso ente per richiesta, ciascuno con gli stessi
tipi di documento (al massimo 5); modello v3 con l'elenco dei contratti; richiedente persona giuridica con il
legale rappresentante (10 RAP-R01). Decisione di Fabio Pietrosanti del 2/12/2026. Nessun invio."""
import hashlib
import io
from datetime import date

import pytest
from pypdf import PdfReader

from aco.api import token as tok
from aco.campagne import categorie
from aco.campagne import servizi as S
from aco.core import archivio
from aco.pratiche import pdf as pdf_mod
from aco.pratiche.models import CasellaPec, Pratica, Rappresentanza, Richiedente
from test_categorie import MINIMA, _importa_esempi
from test_m4 import ORA, _api, _campagna, base  # noqa: F401 (fixture)
from test_pratica_singola import _documento

V2_SHA256 = "71397d0d387d244fe040d94fe13b4832af912b40e58ca758992f076ec5df0b48"  # TPL-R01: la v2 non cambia mai


def _righe_d(n, codice_ipa="c_000"):
    return [{"codice_ipa": codice_ipa, "cig": f"Z{i:09d}", "oggetto_gara": f"Servizio cloud {i}",
             "anno_gara": str(2020 + i % 6)} for i in range(n)]


def _testo_pdf(dati: bytes) -> str:
    return " ".join(" ".join(p.extract_text() for p in PdfReader(io.BytesIO(dati)).pages).split())


def test_dieci_cig_stesso_ente_una_richiesta_con_tre_tipi(base):
    _importa_esempi()
    c = _campagna(base, categoria="ict-d-contratti-ict-cloud")
    rap = S.carica_righe(c, _righe_d(10) + [{"codice_ipa": "c_001", "cig": "A000000001"}])
    assert rap["scartate"] == [] and rap["enti"]["c_000"] == {
        "pratiche": 1, "righe_accorpate": 10, "tipi_documento": 3, "cig": 10,
        "data_prevista": rap["enti"]["c_000"]["data_prevista"]}
    v = c.righe.get(ente__codice_ipa="c_000").variabili
    assert len(v["documenti"]) == 3 and len(v["cig"]) == 10
    assert v["contratti"][3] == {"cig": "Z000000003", "oggetto": "Servizio cloud 3", "anno": "2023"}
    assert v["riferimento"].startswith("CIG Z000000000, Z000000001")
    prova = S.prova_a_secco(c)
    assert prova["esito"] == "ok", prova["errori"]
    t = next(p["testo"] for p in prova["pratiche"] if p["codice_ipa"] == "c_000")
    assert "per ciascuno dei 10 contratti indicati sotto" in t and "**Contratti (CIG)**:" in t
    assert "1. Contratto con il capitolato o la descrizione del servizio\n" in t and "\n4. " not in t
    assert "- CIG Z000000003 (2023) — Servizio cloud 3\n" in t
    assert "è sufficiente indicarlo per quel contratto" in t
    uno = next(p["testo"] for p in prova["pratiche"] if p["codice_ipa"] == "c_001")
    assert "per il contratto indicato sotto" in uno and "**Contratto (CIG)**:\n- CIG A000000001\n" in uno
    assert "indicarlo per quel contratto" not in uno
    # nel PDF (fac-simile) l'elenco dei contratti c'è tutto
    t_pdf = _testo_pdf(S.anteprima_pdf(c, "c_000", oggi=date(2027, 3, 2)).dati)
    assert all(f"CIG Z{i:09d}" in t_pdf for i in range(10)) and "Contratti (CIG)" in t_pdf


def test_undici_cig_scartati_mai_spezzati(base):
    _importa_esempi()
    c = _campagna(base, categoria="ict-d-contratti-ict-cloud")
    rap = S.carica_righe(c, _righe_d(11))
    assert rap["righe_accettate"] == 0 and rap["enti"] == {}
    assert rap["scartate"] == [{"riga": 1, "codice_ipa": "c_000", "motivo": "variabili_non_valide: 11 CIG, massimo 10"}]
    assert c.righe.get().esito_validazione == "variabili_non_valide"


def test_limiti_per_richiesta_solo_piu_stretti(base):
    lim = S.limiti_istanza()
    assert lim["cig_per_richiesta"] == 10 and lim["tipi_documento_per_richiesta"] == 5
    with pytest.raises(S.CampagnaNonAmmessa, match="CAM-R05"):
        _campagna(base, codice="largo", limiti={"cig_per_richiesta": 11})
    with pytest.raises(S.CampagnaNonAmmessa, match="CAM-R05"):
        _campagna(base, codice="largo2", limiti={"tipi_documento_per_richiesta": 6})
    _importa_esempi()
    c = _campagna(base, categoria="ict-d-contratti-ict-cloud", limiti={"cig_per_richiesta": 5,
                                                                         "tipi_documento_per_richiesta": 3})
    assert S.carica_righe(c, _righe_d(5))["righe_accettate"] == 5
    assert S.carica_righe(c, _righe_d(6))["scartate"][0]["motivo"] == "variabili_non_valide: 6 CIG, massimo 5"
    c2 = _campagna(base, codice="due-tipi", categoria="ict-b-convenzioni-acquisti",
                   limiti={"tipi_documento_per_richiesta": 3})  # la categoria B ha 4 tipi
    assert "4 tipi di documento, massimo 3" in S.carica_righe(c2, _righe_d(1))["scartate"][0]["motivo"]


def test_campagna_creata_prima_senza_i_nuovi_limiti(base):
    c = _campagna(base)
    S.Campagna.objects.filter(id=c.id).update(limiti={k: v for k, v in c.limiti.items()
                                                       if k not in ("cig_per_richiesta", "tipi_documento_per_richiesta")})
    c.refresh_from_db()
    assert S.limiti_della(c)["cig_per_richiesta"] == 10
    assert S.carica_righe(c, _righe_d(10))["righe_accettate"] == 10


def test_categoria_massimo_cinque_tipi_e_variabili_obbligatorie(base):
    with pytest.raises(categorie.CategoriaNonValida, match="documenti_richiesti"):
        categorie.valida({**MINIMA, "documenti_richiesti": [f"Tipo {i}" for i in range(6)]})
    with pytest.raises(categorie.CategoriaNonValida, match="variabili_obbligatorie"):
        categorie.valida({**MINIMA, "variabili_obbligatorie": ["non valida"]})
    _importa_esempi()
    c = _campagna(base, categoria="ict-d-contratti-ict-cloud")
    rap = S.carica_righe(c, [{"codice_ipa": "c_000"}, {"codice_ipa": "c_001", "cig": "A1"}])
    assert rap["righe_accettate"] == 1
    assert rap["scartate"][0]["motivo"] == ("variabili_non_valide: manca la variabile cig "
                                            "(variabili_obbligatorie della categoria)")


def test_v2_resta_immutata_e_si_rigenera(base):
    v2_file = (pdf_mod.MODELLI / "richiesta_generalizzato-v2.j2").read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(v2_file).hexdigest() == V2_SHA256
    assert pdf_mod.VERSIONI["richiesta_generalizzato"] == 7  # v7: le tre causali di rigetto, voce per voce (#33)
    tv2 = pdf_mod.template_versione("richiesta_generalizzato", 2)
    _importa_esempi()
    c = _campagna(base, categoria="ict-d-contratti-ict-cloud")
    S.Campagna.objects.filter(id=c.id).update(template_versione=tv2)  # campagna nata con la v2
    c.refresh_from_db()
    S.carica_righe(c, _righe_d(3))
    prova = S.prova_a_secco(c)
    assert prova["esito"] == "ok", prova["errori"]
    t = prova["pratiche"][0]["testo"]
    assert "e relativi a CIG Z000000000, Z000000001, Z000000002" in t and "Contratti (CIG)" not in t


def test_v7_tre_causali_di_rigetto(base):
    """Modello v7 (richiesta di Fabio del 15/12/2026, #33, CAT-R25): «Non è massiva», «Non è onerosa», «Non richiede
    elaborazione», ciascuna con i numeri della richiesta; il dialogo entra in «Non è onerosa»; Ad. Plen. con i CIG."""
    _importa_esempi()
    c = _campagna(base, categoria="ict-d-contratti-ict-cloud")
    S.carica_righe(c, _righe_d(3))
    prova = S.prova_a_secco(c)
    assert prova["esito"] == "ok", prova["errori"]
    t = prova["pratiche"][0]["testo"]
    n_tipi = len(categorie.trova("ict-d-contratti-ict-cloud").dati["documenti_richiesti"])
    assert "**Perché la richiesta non è massiva, non è onerosa e non richiede elaborazione**" in t
    assert t.index("1. **Non è massiva.**") < t.index("2. **Non è onerosa.**") < t.index("3. **Non richiede elaborazione.**")
    assert "per i 3 contratti individuati dal CIG" in t and f"**al massimo {3 * n_tipi} documenti** in tutto" in t
    assert "Non si tratta di richieste plurime ravvicinate" in t and "intercorrono almeno 7 giorni" in t
    assert "limiti-di-invio.html" in t
    assert "al fascicolo di ciascun contratto, individuato dal CIG, e al protocollo" in t and "art. 37 del d.lgs. 33/2013" in t
    assert "si chiede di contattare il/la sottoscritto/a prima di ogni decisione" in t and "**Dialogo**" not in t
    assert "non si chiede di estrarre, aggregare, contare".lower() in t.lower()
    assert "si intende il documento già esistente" not in t  # ict-d non nomina elenchi
    assert "Adunanza plenaria, sentenza n. 10 del 2 aprile 2020" in t
    # il rapporto della prova a secco porta le tre verifiche, senza avvisi per ict-d
    v = prova["verifiche"]
    assert [x["codice"] for x in v["causali"]] == ["massiva", "onerosa", "elaborazione"] and v["avvisi"] == 0
    assert v["righe"] == 1  # i 3 CIG dello stesso ente sono una riga


def test_v7_elenco_si_intende_il_documento_esistente(base):
    """Un documento che nomina un elenco: la richiesta dice che si intende il documento già esistente, la prova avvisa."""
    _importa_esempi()
    c = _campagna(base, categoria="ict-b-convenzioni-acquisti")
    S.carica_righe(c, _righe_d(2) + _righe_d(1, codice_ipa="c_001"))
    prova = S.prova_a_secco(c)
    assert prova["esito"] == "ok", prova["errori"]
    assert "si intende il documento già esistente che lo contiene" in prova["pratiche"][0]["testo"]
    elab = next(x for x in prova["verifiche"]["causali"] if x["codice"] == "elaborazione")
    assert elab["avvisi"] and "(2 righe)" in elab["avvisi"][0]


def test_bozza_singola_con_cig_via_api(base):
    t = tok.crea(base.u, "analisi-spesa-ict")
    r = _api("post", "/pratiche", t, data={"codice_ipa": "c_003", "documenti": ["Contratto", "Offerta economica"],
                                           "cig": ["B1", "B2", "B1"]}, content_type="application/json")
    assert r.status_code == 201, r.content
    v = Pratica.objects.get(codice=r.json()["codice"]).variabili
    assert v["cig"] == ["B1", "B2"] and v["riferimento"] == "CIG B1, B2" and len(v["documenti"]) == 2
    r = _api("post", "/pratiche", t, data={"codice_ipa": "c_003", "documenti": ["Contratto"],
                                           "cig": [f"C{i}" for i in range(11)]}, content_type="application/json")
    assert r.status_code == 422 and "CAM-R04b" in r.content.decode()


@pytest.mark.parametrize("rapporto,frase", [("legale_rappresentante", "in qualità di legale rappresentante di"),
                                            ("delegato", "in qualità di delegato di")])
def test_persona_giuridica_con_legale_rappresentante(base, rapporto, frase):
    """10 RAP-R01: la frase del PDF viene dal rapporto registrato, anche se c'è la visura allegata."""
    pg = Richiedente.objects.create(utente=base.u, tipo="persona_giuridica", denominazione="Associazione Esempio",
                                    codice_fiscale="97000000000", creato_il=ORA,
                                    dati_personali={"sede": "Via Esempio 2, Milano"})
    visura = archivio.salva(b"%PDF-1.4 visura", tipo_mime="application/pdf", privato=True,
                            contiene_dati_personali=True)
    Rappresentanza.objects.create(persona_fisica=base.r, persona_giuridica=pg, rapporto=rapporto,
                                  documento_blob=visura, valido_dal=date(2026, 1, 1))
    cas = CasellaPec.objects.create(richiedente=pg, indirizzo="associazione@pec.esempio.it", smtp_host="127.0.0.1",
                                    imap_host="127.0.0.1", utente="associazione@pec.esempio.it", password="x")
    _documento(base.r)
    c = S.crea(utente=base.u, codice="hermes", titolo="ICT", richiedente=pg, casella=cas)
    S.carica_righe(c, _righe_d(2))
    prova = S.prova_a_secco(c)
    assert prova["esito"] == "ok", prova["errori"]
    t = prova["pratiche"][0]["testo"]
    assert "**Mario Rossi**" in t and f"{frase} **Associazione Esempio**, C.F./P.IVA 97000000000" in t


def test_organizzazione_da_cli(base, monkeypatch, capsys, tmp_path):
    """«aco richiedente organizzazione»: stesso passo della procedura guidata web, poi la casella dell'ente."""
    from aco.cli.principale import main

    visura = tmp_path / "visura.pdf"
    visura.write_bytes(b"%PDF-1.4 visura")
    assert main(["richiedente", "organizzazione", "--denominazione", "Associazione Esempio",
                 "--codice-fiscale", "97000000000", "--sede", "Via Esempio 2, Milano",
                 "--documento", str(visura)]) == 0
    pg = Richiedente.objects.get(codice_fiscale="97000000000")
    rap = Rappresentanza.objects.get(persona_giuridica=pg)
    assert pg.tipo == "persona_giuridica" and rap.persona_fisica_id == base.r.id
    assert rap.rapporto == "legale_rappresentante" and rap.documento_blob.privato
    assert main(["richiedente", "organizzazione", "--denominazione", "Associazione Esempio",
                 "--codice-fiscale", "97000000000", "--sede", "Via Esempio 2, Milano"]) == 0  # ripetibile
    assert Rappresentanza.objects.filter(persona_giuridica=pg).count() == 1
    monkeypatch.setenv("ACO_PEC_PASSWORD", "segreta")
    assert main(["casella", "aggiungi", "associazione@pec.esempio.it", "--richiedente", "97000000000",
                 "--smtp-host", "smtps.esempio.it", "--imap-host", "imaps.esempio.it"]) == 0
    assert CasellaPec.objects.get(indirizzo="associazione@pec.esempio.it").richiedente_id == pg.id
    assert main(["richiedente", "organizzazione", "--denominazione", "X", "--codice-fiscale", "nonvalido",
                 "--sede", "Y"]) == 1
