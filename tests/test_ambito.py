# SPDX-License-Identifier: AGPL-3.0-or-later
"""Spec 18: ambito soggettivo per ente importato dal file aperto dell'osservatorio (AMB-R01..R06) e blocco
«Ambito di applicazione» nel modello di richiesta v4 (AMB-R10..R12). Nessun accesso in rete, nessun invio."""
import json
from datetime import date

import pytest
from django.test import Client

from aco.cli import principale
from aco.enti import ambito as A
from aco.enti.indicepa import ErroreImport
from aco.enti.models import AmbitoSoggettivo, Ente, ImportFonte
from aco.pratiche import pdf as pdf_mod
from test_m4 import _campagna, base  # noqa: F401 (fixture)

RAI = "06382641006"


def _ist():
    return json.loads(A.ISTANTANEA.read_text(encoding="utf-8"))


def test_istantanea_valida_e_import_idempotente(db):
    d = _ist()
    assert d["formato"] == A.FORMATO and len(d["enti"]) >= 20
    imp = A.importa(istantanea=True)
    assert imp.esito == "ok" and imp.righe == len(d["enti"]) == AmbitoSoggettivo.objects.count()
    rai = A.per_ente("6382641006")  # cf senza lo zero iniziale: normalizzato (AMB-R05)
    assert rai.slug == "rai" and rai.esito == "includere" and rai.url_analisi.endswith("#rai")
    assert rai.fonte_sha256 == d["fonte"]["sha256"] and rai.import_fonte_id == imp.id
    assert any(t["isin"] == "XS1237519571" and t["entro_termine"] for t in rai.titoli)
    # stesso file: invariato, nessuna riscrittura (AMB-R04)
    assert A.importa(istantanea=True).esito == "invariato"
    assert AmbitoSoggettivo.objects.get(codice_fiscale=RAI).import_fonte_id == imp.id
    assert A.importa(istantanea=True, forza=True).esito == "ok"


def test_file_non_valido_rifiutato_senza_toccare_i_record(db, tmp_path):
    A.importa(istantanea=True)
    n = AmbitoSoggettivo.objects.count()
    for contenuto, motivo in ((b"{", "JSON non valido"), (json.dumps({"formato": "altro"}).encode(), "formato atteso"),
                              (json.dumps({**_ist(), "enti": [{"cf": RAI}]}).encode(), "senza denominazione")):
        f = tmp_path / "a.json"
        f.write_bytes(contenuto)
        with pytest.raises(ErroreImport, match=motivo):
            A.importa(str(f))
    doppio = _ist()
    doppio["enti"] = doppio["enti"][:1] * 2
    f.write_text(json.dumps(doppio), encoding="utf-8")
    with pytest.raises(ErroreImport, match="ripetuto"):
        A.importa(str(f))
    assert AmbitoSoggettivo.objects.count() == n


def test_import_sostituisce_tutti_i_record(db, tmp_path):
    A.importa(istantanea=True)
    d = _ist()
    d["enti"] = [e for e in d["enti"] if e["cf"] == RAI]
    d["versione"] = "9.9"
    f = tmp_path / "solo-rai.json"
    f.write_text(json.dumps(d), encoding="utf-8")
    imp = A.importa(str(f))
    assert imp.righe == 1 and list(AmbitoSoggettivo.objects.values_list("codice_fiscale", "fonte_versione")) == [(RAI, "9.9")]
    assert ImportFonte.objects.filter(fonte=A.FONTE).count() == 2


def test_cli_aggiorna_e_mostra(db, capsys, tmp_path):
    f = tmp_path / "ambito.json"
    f.write_bytes(A.ISTANTANEA.read_bytes())
    assert principale.main(["ambito", "aggiorna", "--da-file", str(f)]) == 0
    assert ": ok, " in capsys.readouterr().out
    assert principale.main(["ambito", "mostra", RAI]) == 0
    assert json.loads(capsys.readouterr().out)["slug"] == "rai"
    assert principale.main(["ambito", "mostra", "00000000000"]) == 1


def test_api_lettura_pubblica(db):
    A.importa(istantanea=True)
    c = Client()
    r = c.get(f"/api/v1/pub/ambito/{RAI}")
    assert r.status_code == 200
    j = r.json()
    assert j["esito"] == "includere" and j["fonte"]["sha256"] == _ist()["fonte"]["sha256"] and j["titoli"]
    assert c.get("/api/v1/pub/ambito/00000000000").status_code == 404
    esclusi = c.get("/api/v1/pub/ambito?esito=escludere&limit=500").json()
    assert {x["slug"] for x in esclusi["items"]} >= {"cassa-depositi-e-prestiti", "sace"}


def test_variabili_solo_con_titoli_e_conclusione(db):
    A.importa(istantanea=True)
    v = A.variabili_richiesta(A.per_ente(RAI))
    assert v["ambito_analisi_url"].endswith("#rai") and v["ambito_conclusione"].startswith("Dalle fonti indicate")
    r0 = v["ambito_titoli"][0]
    assert r0 == {"isin": "XS1237519571", "data_emissione": "28/5/2015",
                  "mercato": "Euronext Dublin, Main Securities Market (regolamentato)", "scadenza": "28/5/2020",
                  "data_rimborso": "28/5/2020", "fonte": r0["fonte"]} and r0["fonte"].startswith("https://")
    # escluse (CDP: titoli ante-2016 in circolazione) e senza titoli (Trenitalia): nessun blocco
    assert A.variabili_richiesta(A.per_ente("80199230584")) is None
    assert A.variabili_richiesta(A.per_ente("05403151003")) is None
    assert A.variabili_richiesta(None) is None


def test_modello_v4_inserisce_il_blocco_solo_per_gli_enti_con_titoli(base):
    assert pdf_mod.VERSIONI["richiesta_generalizzato"] == 6  # v6 (14/12/2026) contiene il blocco della v4
    A.importa(istantanea=True)
    Ente.objects.filter(codice_ipa="c_000").update(codice_fiscale=RAI, denominazione="RAI")
    c = _campagna(base)
    assert c.template_versione.versione == 6
    from aco.campagne import servizi as S

    S.carica_righe(c, [{"codice_ipa": "c_000", "cig": "1234567890"}, {"codice_ipa": "c_001", "cig": "2234567890"}])
    prova = S.prova_a_secco(c, oggi=date(2027, 3, 2))
    assert prova["esito"] == "ok", prova["errori"]
    testi = {p["codice_ipa"]: p["testo"] for p in prova["pratiche"]}
    t = testi["c_000"]
    assert "**Ambito di applicazione**: codesta società è società in controllo pubblico" in t
    assert "- ISIN XS1237519571, emesso il 28/5/2015, mercato: Euronext Dublin" in t
    assert "https://analisi-spesa-ict.mxmap.it/progetto/societa-quotate-obbligazioni/#rai" in t
    assert ("Qualora codesta società ritenga di non rientrare nell'ambito, si chiede di indicarne nel provvedimento la "
            "ragione puntuale, con riferimento agli strumenti finanziari sopra elencati.") in t
    assert t.index("Ambito di applicazione") < t.index("Si ricorda il termine di 30 giorni")
    assert "Ambito di applicazione" not in testi["c_001"]  # nessun record: testo come la v3


def test_v3_resta_immutata(db):
    v3 = (pdf_mod.MODELLI / "richiesta_generalizzato-v3.j2").read_text(encoding="utf-8")
    v4 = (pdf_mod.MODELLI / "richiesta_generalizzato-v4.j2").read_text(encoding="utf-8")
    assert "ambito" not in v3 and "Ambito di applicazione" in v4
    assert pdf_mod.template_versione("richiesta_generalizzato", 3).versione == 3
