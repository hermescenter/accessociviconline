# SPDX-License-Identifier: AGPL-3.0-or-later
"""tools/controlla_docs.py: specifica e sito allineati (AGENTS.md § 2). Solo libreria standard, niente Django."""
import importlib.util
from pathlib import Path

import pytest

RADICE = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("controlla_docs", RADICE / "tools" / "controlla_docs.py")
cd = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cd)

URL = cd.URL_SITO


def _scrivi(base: Path, rel: str, testo: str) -> None:
    p = base / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(testo, encoding="utf-8")


SPEC = """---
title: x
---

# 01

**Versione 0.3 (2/12/2026), bozza.**

**ABC-R01.** Primo requisito.
- **ABC-R02** Secondo requisito.
| ABC-R03 | in tabella |

Testo che cita ABC-R01 senza definirlo di nuovo.

## Registro delle revisioni

- **0.3 (2/12/2026).** Terza.
- **0.2 (1/12/2026).** Seconda.
"""

INDICE = """# Specifica tecnica

**Versione 0.1 (2/12/2026).**

| # | sezione |
|---|---|
| 01 | [Uno](01-uno.md) |

Fatto: ABC-R02.

| sezione | prefissi | requisiti |
|---|---|---|
| 01 | ABC | 3 |
| **totale** | | **3** |

## Registro delle revisioni

**Revisione 0.1 (2/12/2026).** Prima.
"""


@pytest.fixture
def sito(tmp_path):
    """Un mini repository allineato: le prove lo rompono un pezzo alla volta."""
    _scrivi(tmp_path, "docs/spec/01-uno.md", SPEC)
    _scrivi(tmp_path, "docs/spec/index.md", INDICE)
    _scrivi(tmp_path, "docs/index.html", "<a href=\"{{ '/pagina.html' | relative_url }}\">p</a>\n"
            "{% assign voci = \"Home|/,Spec|/spec/,Pagina|/pagina.html\" | split: \",\" %}\n")
    _scrivi(tmp_path, "docs/pagina.md", "# Pagina\n\n[spec](spec/01-uno.md) [ancora](#su) [html](spec/01-uno.html#x) "
            "[esterno](https://example.org/x) `[codice](non-esiste.md)`\n")
    _scrivi(tmp_path, "docs/_layouts/default.html", "<a href=\"{{ '/' | relative_url }}\">home</a>")
    _scrivi(tmp_path, "docs/llms.txt", f"# x\n\nSito: {URL}\n- [p]({URL}pagina.html)\n- [s]({URL}spec/)\n- [u]({URL}spec/01-uno.html)\n")
    _scrivi(tmp_path, "README.md", "[pagina](docs/pagina.md)\n")
    return tmp_path


def test_repository_reale_allineato():
    assert cd.controlla(RADICE) == []


def test_mini_sito_allineato(sito):
    assert cd.controlla(sito) == []
    assert cd.main(["--radice", str(sito)]) == 0


def test_link_rotto_markdown_e_liquid(sito):
    _scrivi(sito, "docs/pagina.md", "[rotto](manca.md) [dir](spec/)\n")
    _scrivi(sito, "docs/index.html", "<a href=\"{{ '/sparita.html' | relative_url }}\">x</a>")
    err = cd.controlla_link(sito)
    assert any("manca.md" in e for e in err)
    assert any("sparita.html" in e for e in err)
    assert not any("spec/" in e and "dir" in e for e in err)


def test_voce_di_navigazione_rotta(sito):
    _scrivi(sito, "docs/_layouts/default.html", "{% assign voci = \"Home|/,API|/api.html\" | split: \",\" %}")
    assert any("voce di navigazione rotta" in e and "/api.html" in e for e in cd.controlla_link(sito))


def test_link_rotto_nel_readme_e_in_llms(sito):
    _scrivi(sito, "README.md", "[agenti](AGENTS.md)\n")
    _scrivi(sito, "docs/llms.txt", f"- [n]({URL}nuova.html)\n- [p]({URL}pagina.html)\n- [u]({URL}spec/01-uno.html)\n- [s]({URL}spec/)\n")
    err = cd.controlla_link(sito)
    assert any("README.md: AGENTS.md" in e for e in err)
    assert any("llms.txt" in e and "nuova.html" in e for e in err)


def test_versione_in_testa_vecchia(sito):
    _scrivi(sito, "docs/spec/01-uno.md", SPEC.replace("**Versione 0.3", "**Versione 0.2"))
    assert any("più vecchia" in e and "0.3" in e for e in cd.controlla_versioni(sito))


def test_versione_senza_voce_nel_registro(sito):
    _scrivi(sito, "docs/spec/01-uno.md", SPEC.replace("**Versione 0.3", "**Versione 0.4"))
    assert any("non ha una voce" in e for e in cd.controlla_versioni(sito))


def test_versione_0_10_dopo_0_9(sito):
    testo = SPEC.replace("**Versione 0.3", "**Versione 0.10").replace("- **0.3 (2/12/2026).** Terza.",
                                                                        "| 0.10 | 2/12/2026 | decima |\n| 0.9 | 2/12/2026 | nona |")
    _scrivi(sito, "docs/spec/01-uno.md", testo)
    assert cd.controlla_versioni(sito) == []


def test_spec_senza_versione_o_registro(sito):
    _scrivi(sito, "docs/spec/01-uno.md", SPEC.replace("**Versione 0.3 (2/12/2026), bozza.**", "Bozza."))
    assert any("manca la riga" in e for e in cd.controlla_versioni(sito))
    _scrivi(sito, "docs/spec/01-uno.md", SPEC.split("## Registro")[0])
    assert any("manca il «Registro" in e for e in cd.controlla_versioni(sito))


def test_pagina_versionata_fuori_da_spec_senza_registro(sito):
    _scrivi(sito, "docs/guida.md", "# Guida\n\n**Versione 0.2 (2/12/2026).** Testo.\n")
    assert any("docs/guida.md" in e and "Registro" in e for e in cd.controlla_versioni(sito))


def test_pagina_mancante_in_llms_ed_esclusione(sito, monkeypatch):
    _scrivi(sito, "docs/nuova.md", "# Nuova\n")
    assert any("docs/nuova.md non compare in llms.txt" in e for e in cd.controlla_llms(sito))
    monkeypatch.setattr(cd, "ESCLUSE", {"nuova.md": "prova"})
    assert cd.controlla_llms(sito) == []
    monkeypatch.setattr(cd, "ESCLUSE", {"fantasma.md": "prova"})
    assert any("fantasma.md" in e for e in cd.controlla_llms(sito))


def test_layout_e_file_esclusi_non_sono_pagine(sito):
    _scrivi(sito, "docs/mockup/README.md", "# solo per GitHub\n")
    _scrivi(sito, "docs/assets/x.html", "<p>")
    assert cd.controlla_llms(sito) == []


def test_indice_requisito_citato_inesistente(sito):
    _scrivi(sito, "docs/spec/index.md", INDICE.replace("Fatto: ABC-R02.", "Fatto: ABC-R02, ABC-R09."))
    err = cd.controlla_indice(sito)
    assert err == ["docs/spec/index.md cita ABC-R09, che non è definito in nessuna sezione"]


def test_indice_sezione_mancante_e_conteggi(sito):
    _scrivi(sito, "docs/spec/02-due.md", SPEC.replace("ABC", "XYZ"))
    err = cd.controlla_indice(sito)
    assert any("02-due.md manca dalla tabella" in e for e in err)
    assert any("manca la riga della sezione 02" in e for e in err)
    assert any("totale 3" in e for e in err)


def test_indice_conteggio_sbagliato(sito):
    _scrivi(sito, "docs/spec/index.md", INDICE.replace("| 01 | ABC | 3 |", "| 01 | ABC | 2 |"))
    assert any("riporta 2 requisiti, il conteggio dà 3" in e for e in cd.controlla_indice(sito))


def test_conta(sito, capsys):
    assert cd.conta_requisiti(sito / "docs" / "spec") == {"01": 3}
    assert cd.main(["--radice", str(sito), "--conta"]) == 0
    assert "totale 3" in capsys.readouterr().out


def test_main_esce_con_1_se_ci_sono_problemi(sito, capsys):
    _scrivi(sito, "docs/pagina.md", "[rotto](manca.md)\n")
    assert cd.main(["--radice", str(sito)]) == 1
    assert "1 problemi" in capsys.readouterr().out
