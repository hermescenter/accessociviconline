# SPDX-License-Identifier: AGPL-3.0-or-later
"""LLM finto e deterministico della demo (05, 20): nessuna rete, stesso ingresso → stessa uscita.

Sostituisce il modulo ``llm`` (libreria di Simon Willison) solo durante ``aco demo crea``. Ogni risposta inventata di
un ente porta il marcatore ``DEMO-Rnnnnn``: il motore della demo registra in ``REGISTRO`` che cosa la risposta «è»
(tipo, motivi, documenti), e il finto LLM restituisce quella proposta, a volte sbagliata di proposito
(``proposta_errata``) perché la revisione umana abbia correzioni da mostrare. Estrazione dei campi (20) e scheda dei
file: righe «Etichetta: valore» dei documenti generati dalla demo, come il finto dei test. Il modello si chiama
``demo-llm-finto``: le chiamate registrate in ``chiamata_llm`` si riconoscono.
"""
from __future__ import annotations

import json
import re
import sys
import types

MODELLO = "demo-llm-finto"
REGISTRO: dict[str, dict] = {}
CHIAMATE = {"interpreta": 0, "estrai": 0, "descrivi": 0}
MARCATORE = re.compile(r"demo-r(\d{5})", re.I)
CHE = (("listino", "listino"), ("capitolato", "capitolato"), ("contratto", "contratto"), ("offerta", "offerta_economica"),
       ("determina", "determina"), ("diniego", "determina"), ("elenco", "elenco_servizi"),
       ("piano", "piano_fabbisogni"), ("progetto", "progetto_fabbisogni"), ("ordin", "ordine"),
       ("fattur", "fattura"), ("lettera", "lettera_ente"), ("convenzione", "convenzione"))


def che_documento(nome: str, testo: str = "") -> str:
    n = nome.lower()
    return next((v for k, v in CHE if k in n), None) or next((v for k, v in CHE if k in testo[:300].lower()), "altro")


def _documenti(testo: str):
    parti = re.split(r"(=== documento d\d+: [^\n]*? ===)", testo, flags=re.I)
    for intest, corpo in zip(parti[1::2], parti[2::2]):
        n = re.search(r"documento (d\d+): (.+?) \(sha256", intest, re.I)
        if n and corpo.strip():
            yield n.group(1).lower(), n.group(2), corpo.strip()


def interpreta(prompt: str) -> dict:
    testo = prompt.split("<<<MESSAGGIO\n", 1)[1].rsplit("\nMESSAGGIO>>>", 1)[0]
    cig = re.findall(r"\b[0-9A-Z]{10}\b", (prompt.split("Contratti (CIG):", 1)[1].split("\n", 1)[0]
                                           if "Contratti (CIG):" in prompt else ""))
    ripiego = re.findall(r"^- \[[a-z_]+\] (.+)$", prompt, re.M)
    m = MARCATORE.search(testo)
    voce = REGISTRO.get(m.group(1)) if m else None
    if voce is None:  # posta che la demo non ha registrato: «altro», bassa confidenza
        return {"schema": "aco.interpretazione/2", "tipo": "altro", "motivi_diniego": [], "documenti_ricevuti": [],
                "citazioni": [], "sintesi": "Messaggio non riconosciuto (LLM finto della demo).", "confidenza": 0.3}
    tipo = voce.get("proposta_errata") or voce["tipo"]
    docs = []
    for rif, nome, corpo in _documenti(testo):
        che = voce.get("che", {}).get(nome) or che_documento(nome, corpo)
        soddisfa = voce.get("soddisfa", {}).get(nome, "richiesta" if tipo in ("documenti", "diniego_parziale",
                                                                              "link") else "incerto")
        vr = None
        if soddisfa == "ripiego":
            vr = ripiego[0] if ripiego else None
            soddisfa = soddisfa if vr else "parziale"
        prima = next((r.strip() for r in corpo.splitlines() if len(r.strip()) > 8), corpo[:60]).strip()
        docs.append({"documento": rif, "che_documento": che, "descrizione": f"{nome} (documento dimostrativo)",
                     "voci_richieste": voce.get("voci", [1]) if soddisfa in ("richiesta", "parziale") else [],
                     "cig": [c for c in cig if c.lower() in corpo.lower()], "soddisfa": soddisfa,
                     "voce_ripiego": vr, "citazione": prima[:80], "confidenza": 0.9})
    citazioni = [c for c in voce.get("citazioni", []) if c.lower() in testo.lower()]
    out = {"schema": "aco.interpretazione/2", "tipo": tipo, "motivi_diniego": voce.get("motivi", []),
           "documenti_ricevuti": docs, "citazioni": citazioni,
           "sintesi": voce.get("sintesi") or f"Risposta di tipo {tipo} (proposta del LLM finto della demo).",
           "confidenza": voce.get("confidenza", 0.9)}
    for k in ("protocollo", "link", "importo_richiesto_eur", "ufficio_competente_indicato", "date"):
        if voce.get(k) is not None:
            out[k] = voce[k]
    return out


def _etichetta(t: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", t.strip().lower()).strip("_")


def estrai(prompt: str) -> dict:
    testo = prompt.split("<<<DOCUMENTO\n", 1)[1].rsplit("\nDOCUMENTO>>>", 1)[0]
    campi = re.findall(r"^- `([a-z0-9_]+)` \(", prompt, re.M)
    cig = re.findall(r"\b[0-9A-Z]{10}\b", (prompt.split("Contratti (CIG) della richiesta:", 1)[1].split("\n", 1)[0]
                                           if "Contratti (CIG) della richiesta:" in prompt else ""))
    doc = re.search(r"Documento: (D\d+)", prompt)
    valori, riga = [], 0
    for linea in testo.splitlines():
        coppie = [(m.group(1), m.group(2).strip()) for m in
                  re.finditer(r"([A-Za-zÀ-ú][A-Za-zÀ-ú ]*?):\s*([^|;\n]+)", linea)]
        coppie = [(_etichetta(a), b) for a, b in coppie if _etichetta(a) in campi]
        if not coppie:
            continue
        riga += 1
        c_riga = next((c for c in cig if c in linea), None)
        for campo, valore in coppie:
            valori.append({"campo": campo, "valore": valore, "riga": riga, "cig": c_riga,
                           "citazione": linea.strip(), "confidenza": 0.9 if "(stima)" not in linea else 0.6})
    return {"schema": "aco.estrazione/1", "documento": doc.group(1) if doc else "D1", "pertinente": bool(valori),
            "valori": valori, "note": "LLM finto della demo"}


def descrivi(prompt: str) -> dict:
    testo = prompt.split("<<<FILE\n", 1)[1].rsplit("\nFILE>>>", 1)[0] if "<<<FILE\n" in prompt else prompt
    doc = re.search(r"Documento: (D\d+) «(.*?)»", prompt)
    rif, nome = (doc.group(1), doc.group(2)) if doc else ("D1", "documento")
    cig_rich = re.findall(r"\b[0-9A-Z]{10}\b", (prompt.split("Contratti (CIG):", 1)[1].split("\n", 1)[0]
                                                if "Contratti (CIG):" in prompt else ""))
    che = che_documento(nome, testo)
    prima = next((r.strip() for r in testo.splitlines() if r.strip()), "")
    prot = re.search(r"prot\.? n\.? ?([0-9][0-9/.\-]*)", testo, re.I)
    data = re.search(r"\b(\d{2}/\d{2}/\d{4})\b", testo)
    return {"schema": "aco.metadati-documento/1", "documento": rif,
            "che_cosa": f"{che.replace('_', ' ').capitalize()} ({nome}, dimostrativo)", "categoria": che,
            "titolo": prima[:120] or None, "autore": None, "data": data.group(1) if data else None,
            "protocollo": {"numero": prot.group(1), "data": data.group(1) if data else None} if prot else None,
            "cig": [c for c in cig_rich if c in testo], "voci_richieste": [1] if che != "altro" else [],
            "soddisfa": "richiesta" if che != "altro" else "incerto", "voce_ripiego": None,
            "sintesi": f"File {nome} (LLM finto della demo).", "citazioni": [prima[:80]] if prima else [],
            "confidenza": 0.8}


class _Uso:
    def __init__(self, i, o):
        self.input, self.output = i, o


class _Risposta:
    def __init__(self, testo, uscita):
        self._t = json.dumps(uscita, ensure_ascii=False)
        self._u = _Uso(len(testo) // 4, len(self._t) // 4)

    def text(self):
        return self._t

    def usage(self):
        return self._u


class _Modello:
    model_id = MODELLO

    def prompt(self, testo, **kw):
        for compito, f in (("interpreta", interpreta), ("estrai", estrai), ("descrivi", descrivi)):
            if testo.startswith(f"COMPITO: {compito}-"):
                CHIAMATE[compito] += 1
                return _Risposta(testo, f(testo))
        raise ValueError("compito sconosciuto per il LLM finto della demo")


def modulo() -> types.ModuleType:
    finto = types.ModuleType("llm")
    finto.get_model = lambda nome=None: _Modello()
    finto.__doc__ = "LLM finto della demo di Accesso Civico Online"
    return finto


class installato:
    """Contesto: ``llm`` finto in ``sys.modules`` e LLM attivo nella configurazione caricata, poi tutto com'era."""

    def __enter__(self):
        from django.conf import settings

        self._prima = sys.modules.get("llm")
        sys.modules["llm"] = modulo()
        c = settings.CONF
        self._conf = {k: getattr(c, k) for k in ("llm_attivo", "llm_modello", "interpretazione_motore")}
        object.__setattr__(c, "llm_attivo", True)
        object.__setattr__(c, "llm_modello", MODELLO)
        object.__setattr__(c, "interpretazione_motore", "llm")
        return self

    def __exit__(self, *exc):
        from django.conf import settings

        if self._prima is None:
            sys.modules.pop("llm", None)
        else:
            sys.modules["llm"] = self._prima
        for k, v in self._conf.items():
            object.__setattr__(settings.CONF, k, v)
        return False
