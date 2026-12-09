# SPDX-License-Identifier: AGPL-3.0-or-later
"""LLM finto e deterministico per i test dell'analisi delle risposte (05, 20): nessuna rete, stesso ingresso → stessa
uscita. Sostituisce il modulo ``llm`` (libreria di Simon Willison) con un oggetto che «legge» il prompt con regole
fisse sui testi sintetici dei test: tipo della risposta dalle parole chiave, documenti dalle intestazioni
``=== DOCUMENTO Dn``, campi dalle righe «Etichetta: valore» dei documenti. Conta le chiamate (per la cache).
"""
import json
import re
import sys
import types

CHE = (("listino", "listino"), ("capitolato", "capitolato"), ("contratto", "contratto"), ("offerta", "offerta_economica"),
       ("determina", "determina"), ("elenco", "elenco_servizi"), ("piano", "piano_fabbisogni"))
VOCE = {"contratto": [1], "capitolato": [1], "offerta_economica": [2], "determina": [1], "listino": [2],
        "elenco_servizi": [3]}


def _frase(testo: str, chiave: str) -> str:
    i = testo.find(chiave)
    fine = testo.find(".", i)
    return testo[i:fine if fine > i else len(testo)].strip()


def interpreta(prompt: str) -> dict:
    testo = prompt.split("<<<MESSAGGIO\n", 1)[1].rsplit("\nMESSAGGIO>>>", 1)[0]
    cig = re.findall(r"\b[0-9A-Z]{10}\b", prompt.split("Contratti (CIG):", 1)[1].split("\n", 1)[0])
    ripiego = re.findall(r"^- \[[a-z_]+\] (.+)$", prompt, re.M)
    if "si chiede di precisare" in testo:
        tipo, cit, conf = "chiarimenti", _frase(testo, "si chiede di precisare"), 0.9
    elif "protocollat" in testo and "allegat" not in testo:
        tipo, cit, conf = "ricevuta_protocollo", _frase(testo, "protocollat"), 0.95
    elif "si nega" in testo:
        tipo = "diniego_parziale" if "si trasmett" in testo else "diniego"
        cit, conf = _frase(testo, "si nega"), 0.85
    elif "si trasmett" in testo:
        tipo, cit, conf = "documenti", _frase(testo, "si trasmett"), 0.9
    else:
        tipo, cit, conf = "altro", "", 0.3
    motivi = ["5bis_c2_c"] if tipo.startswith("diniego") and "lett. c" in testo else []
    docs = []
    parti = re.split(r"(=== documento d\d+: [^=]*===)", testo)
    for intest, corpo in zip(parti[1::2], parti[2::2]):
        n = re.search(r"documento (d\d+): (.+?) \(sha256", intest)
        corpo = corpo.strip()
        if not corpo:
            continue
        nome = n.group(2)
        che = next((v for k, v in CHE if k in nome or k in corpo[:200]), "altro")
        soddisfa = "ripiego" if tipo == "diniego_parziale" and che == "listino" else "richiesta"
        docs.append({"documento": n.group(1), "che_documento": che, "descrizione": nome,
                     "voci_richieste": VOCE.get(che, []), "cig": [c for c in cig if c.lower() in corpo],
                     "soddisfa": soddisfa, "voce_ripiego": ripiego[0] if soddisfa == "ripiego" and ripiego else None,
                     "citazione": corpo[:40].strip(), "confidenza": 0.9})
    return {"schema": "aco.interpretazione/2", "tipo": tipo, "motivi_diniego": motivi, "documenti_ricevuti": docs,
            "citazioni": [cit] if cit else [], "sintesi": f"Risposta di tipo {tipo} (LLM finto).", "confidenza": conf}


def _etichetta(t: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", t.strip().lower()).strip("_")


def estrai(prompt: str) -> dict:
    testo = prompt.split("<<<DOCUMENTO\n", 1)[1].rsplit("\nDOCUMENTO>>>", 1)[0]
    campi = re.findall(r"^- `([a-z0-9_]+)` \(", prompt, re.M)
    cig = re.findall(r"\b[0-9A-Z]{10}\b", prompt.split("Contratti (CIG) della richiesta:", 1)[1].split("\n", 1)[0])
    doc = re.search(r"Documento: (D\d+)", prompt).group(1)
    valori, riga = [], 0
    for linea in testo.splitlines():
        coppie = [(m.group(1), m.group(2).strip()) for m in re.finditer(r"([A-Za-zÀ-ú][A-Za-zÀ-ú ]*?):\s*([^|;\n]+)", linea)]
        coppie = [(_etichetta(a), b) for a, b in coppie if _etichetta(a) in campi]
        if not coppie:
            continue
        riga += 1
        c_riga = next((c for c in cig if c in linea), None)
        for campo, valore in coppie:
            valori.append({"campo": campo, "valore": valore, "riga": riga, "cig": c_riga,
                           "citazione": linea.strip(), "confidenza": 0.9})
    if "INVENTA" in testo and campi:
        valori.append({"campo": campi[0], "valore": "valore inventato", "riga": 0,
                       "citazione": "frase che nel documento non esiste", "confidenza": 0.99})
    return {"schema": "aco.estrazione/1", "documento": doc, "pertinente": bool(valori), "valori": valori, "note": ""}


def descrivi(prompt: str) -> dict:
    """Scheda di un file (pacchetto ``descrivi``): categoria dal nome o dal testo, prima riga come titolo,
    protocollo e data con espressioni fisse; «INVENTA» aggiunge una citazione e un CIG che non esistono."""
    testo = prompt.split("<<<FILE\n", 1)[1].rsplit("\nFILE>>>", 1)[0]
    doc = re.search(r"Documento: (D\d+) «(.*?)»", prompt)
    cig_rich = re.findall(r"\b[0-9A-Z]{10}\b", prompt.split("Contratti (CIG):", 1)[1].split("\n", 1)[0])
    nome = doc.group(2).lower()
    che = next((v for k, v in CHE if k in nome or k in testo[:200].lower()), "altro")
    prima = next((r.strip() for r in testo.splitlines() if r.strip()), "")
    prot = re.search(r"prot\.? n\.? ?([0-9][0-9/.\-]*)", testo, re.I)
    data = re.search(r"\b(\d{2}/\d{2}/\d{4})\b", testo)
    cig = [c for c in cig_rich if c in testo]
    citazioni = [prima[:80]] if prima else []
    if "INVENTA" in testo:
        citazioni.append("frase che nel documento non esiste")
        cig.append("ZZZZZZZZZZ")
    return {"schema": "aco.metadati-documento/1", "documento": doc.group(1),
            "che_cosa": f"{che.replace('_', ' ').capitalize()} ({doc.group(2)})", "categoria": che,
            "titolo": prima[:120] or None, "autore": "Comune di prova" if "comune" in testo.lower() else None,
            "data": data.group(1) if data else None,
            "protocollo": {"numero": prot.group(1), "data": data.group(1) if data else None} if prot else None,
            "cig": cig, "voci_richieste": VOCE.get(che, []), "soddisfa": "richiesta" if che != "altro" else "incerto",
            "voce_ripiego": None, "sintesi": f"File {doc.group(2)} (LLM finto).", "citazioni": citazioni,
            "confidenza": 0.8}


class _Uso:
    def __init__(self, i, o):
        self.input, self.output = i, o


class _Risposta:
    def __init__(self, testo, uscita):
        self._t, self._u = json.dumps(uscita, ensure_ascii=False), _Uso(len(testo) // 4, 0)
        self._u.output = len(self._t) // 4

    def text(self):
        return self._t

    def usage(self):
        return self._u


class _Modello:
    def __init__(self, contatore):
        self.contatore = contatore

    def prompt(self, testo, **kw):
        assert kw.get("schema") and kw.get("temperature") == 0
        self.contatore["chiamate"] += 1
        if testo.startswith("COMPITO: interpreta-"):
            return _Risposta(testo, interpreta(testo))
        if testo.startswith("COMPITO: estrai-"):
            return _Risposta(testo, estrai(testo))
        if testo.startswith("COMPITO: descrivi-"):
            return _Risposta(testo, descrivi(testo))
        raise AssertionError("compito sconosciuto")


def installa(monkeypatch, settings) -> dict:
    contatore = {"chiamate": 0}
    finto = types.ModuleType("llm")
    finto.get_model = lambda nome=None: _Modello(contatore)
    monkeypatch.setitem(sys.modules, "llm", finto)
    monkeypatch.setattr(settings.CONF, "llm_attivo", True)
    monkeypatch.setattr(settings.CONF, "llm_modello", "finto")
    monkeypatch.setattr(settings.CONF, "llm_prezzo_in_eur_mtok", 0.5)
    monkeypatch.setattr(settings.CONF, "llm_prezzo_out_eur_mtok", 1.5)
    return contatore
