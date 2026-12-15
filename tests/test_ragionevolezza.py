# SPDX-License-Identifier: AGPL-3.0-or-later
"""Le tre causali di rigetto: massiva, onerosa, elaborazione (17 CAT-R25, #33)."""
from aco.pratiche.models import Pratica
from aco.pratiche.ragionevolezza import anni_del_periodo, riassumi, valuta
from test_m4 import base  # noqa: F401 (fixture)
from test_web import _entra


def _avvisi(v, codice):
    return next(c for c in v["causali"] if c["codice"] == codice)["avvisi"]


def test_richiesta_ben_scritta_senza_avvisi():
    v = valuta({"documenti": ["Contratto con il capitolato", "Determina di affidamento"],
                "contratti": [{"cig": "A1"}, {"cig": "B2"}]}, giorni_fra_richieste=30)
    assert v["avvisi"] == 0 and not v["errori"] and v["numeri"]["massimo"] == 4
    assert [c["titolo"] for c in v["causali"]] == ["Non è massiva", "Non è onerosa", "Non richiede elaborazione"]
    massiva = v["causali"][0]["motivi"]
    assert "al massimo 4 documenti" in massiva[0] and "almeno 30 giorni" in massiva[1]


def test_formulazioni_che_un_ente_puo_usare_per_rigettare():
    v = valuta({"documenti": ["Tutti gli atti relativi al servizio mensa", "Numero di dipendenti per ufficio",
                              "Delibere, determine ecc.", "Prospetto riepilogativo delle spese"]})
    assert any("«Tutti gli atti»" in a for a in _avvisi(v, "massiva"))
    assert any("ecc" in a for a in _avvisi(v, "massiva"))
    assert len(_avvisi(v, "elaborazione")) == 2  # «Numero di», «Prospetto»
    assert any("né periodo né contratto" in a for a in _avvisi(v, "onerosa"))
    assert v["causali"][2]["motivi"][-1].startswith("dove si nomina un elenco")


def test_periodo_lungo_e_troppi_documenti():
    assert anni_del_periodo("dal 2015 al 2025") == 11 and anni_del_periodo("ultimo triennio") is None
    v = valuta({"documenti": [f"Documento {i}" for i in range(6)], "periodo": "2010-2025"})
    assert v["errori"] and "CAM-R04" in v["errori"][0]
    assert any("16 anni" in a for a in _avvisi(v, "massiva"))
    assert not _avvisi(valuta({"documenti": ["Contratto"], "periodo": "2024-2025"}), "massiva")
    assert not _avvisi(valuta({"documenti": ["Contratto"], "periodo": "2010-2025", "cig": ["A"]}), "massiva")


def test_riassunto_delle_righe_di_campagna():
    r = riassumi([valuta({"documenti": ["Elenco dei fornitori"], "cig": ["A"]}),
                  valuta({"documenti": ["Elenco dei fornitori"], "cig": ["B"]})])
    assert r["righe"] == 2 and r["avvisi"] == 1 and "(2 righe)" in _avvisi(r, "elaborazione")[0]


def test_bozza_web_mostra_le_tre_verifiche_e_limita_i_documenti(base):
    c = _entra(base.u)
    r = c.post("/io/pratiche/nuova/", {"ente": "c_000", "tipo": "generalizzato",
                                       "documenti": "\n".join(f"Documento {i}" for i in range(6))})
    assert r.status_code == 200 and "al massimo 5 per richiesta" in r.content.decode()
    pagina = c.get("/io/pratiche/nuova/").content.decode()
    assert "Non massiva" in pagina and "Senza elaborazione" in pagina
    r = c.post("/io/pratiche/nuova/", {"ente": "c_000", "tipo": "generalizzato",
                                       "documenti": "Tutti gli atti sul servizio mensa\nElenco dei fornitori"})
    html = c.get(r["Location"]).content.decode()
    assert "Non è massiva" in html and "Non è onerosa" in html and "Non richiede elaborazione" in html
    assert "«Tutti gli atti»" in html and "«Elenco»" in html


def test_bozza_via_api_con_le_verifiche(base):
    from aco.api import azioni

    r = azioni.crea_bozza(base.u, codice_ipa="c_000", documenti=["Tutta la documentazione del 2024"],
                          origine="api", attore="test")
    assert Pratica.objects.get(codice=r["codice"]).stato == "bozza"
    assert r["verifiche"]["avvisi"] >= 1 and r["verifiche"]["causali"][0]["codice"] == "massiva"
