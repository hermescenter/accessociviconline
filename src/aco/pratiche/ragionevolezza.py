# SPDX-License-Identifier: AGPL-3.0-or-later
"""Le tre causali di rigetto più comuni, controllate prima dell'invio (17 CAT-R25, #33).

Un ente rigetta un accesso generalizzato soprattutto perché la richiesta sarebbe **massiva**, **onerosa** o perché
**richiederebbe elaborazione** (Circolare FOIA n. 2/2017, § 7; Linee guida ANAC n. 1309/2016, § 4.2; Cons. Stato
9470/2024 e 7973/2025). Il modello v7 risponde a ciascuna con i numeri della richiesta; questo modulo dà a chi
compila e a chi approva le stesse tre risposte e gli **avvisi** sulle formulazioni che le indeboliscono.

Regole deterministiche, nessun LLM: espressioni note e numeri. Gli avvisi non bloccano (la scelta resta a chi
firma); l'unico errore è il numero di tipi di documento oltre CAM-R04.
"""
import re

MAX_DOCUMENTI = 5        # CAM-R04: tipi di documento per richiesta
ANNI_AVVISO = 5          # periodo più lungo di così: avviso (la Circolare non fissa soglie, è prudenza)

CAUSALI = (
    ("massiva", "Non è massiva"),
    ("onerosa", "Non è onerosa"),
    ("elaborazione", "Non richiede elaborazione"),
)

# espressioni che rendono l'oggetto indeterminato (richiesta «esplorativa» o «massiva»)
_GENERICHE = re.compile(
    r"\b(tutt[aeio] (?:gli |le |i |la )?(?:att[io]|document[io]|documentazion[ei]|carte|corrispondenz[ae]|"
    r"fascicol[io]|provvediment[io]|informazion[ei]|dati)|ogni (?:altro |altra )?(?:atto|documento|"
    r"documentazione|provvedimento|informazione|dato)|qualsiasi|qualunque|ogni altr[oa]|e simil[ei]|ecc\b\.?|"
    r"eccetera|a titolo (?:esemplificativo|di esempio)|(?:intero|interi|completo) fascicol[oi]|"
    r"documentazione completa|tutto quanto|ogni elemento)", re.I)
# espressioni che chiedono di costruire un dato o un documento nuovo (rielaborazione)
_ELABORAZIONE = re.compile(
    r"\b(elenc[oh]i?|prospett[oi]|tabell[ae]|riepilog[oh]i?|statistic\w*|report\w*|totale|totali|somm[ae]|"
    r"numero (?:di|dei|delle|degli|complessivo)|quant[ie] (?:sono|siano)|aggregat\w*|estrazion\w*|estrarre|"
    r"suddivis\w*|ripartit\w*|calcol\w*|in formato (?:excel|xlsx?|csv|aperto|elaborabile))",
    re.I)
_ANNO = re.compile(r"\b(19[5-9]\d|20\d\d)\b")


def _testi(v) -> list[str]:
    if not v:
        return []
    if isinstance(v, str):
        return [x.strip() for x in v.replace("\n", ";").split(";") if x.strip()]
    return [str(x).strip() for x in v if str(x).strip()]


def _breve(t: str, n: int = 70) -> str:
    return t if len(t) <= n else t[:n].rsplit(" ", 1)[0] + "…"


def anni_del_periodo(periodo: str | None) -> int | None:
    anni = sorted({int(a) for a in _ANNO.findall(periodo or "")})
    return anni[-1] - anni[0] + 1 if anni else None


def valuta(variabili: dict, *, giorni_fra_richieste: int | None = None) -> dict:
    """Le tre causali per le variabili di una richiesta (o di una riga di campagna, o di una categoria).

    Ritorna ``{"causali": [{codice, titolo, motivi, avvisi}], "errori": [...], "avvisi": n, "numeri": {...}}``:
    ``motivi`` sono le ragioni che la richiesta stessa scrive all'ente, ``avvisi`` le formulazioni da rivedere."""
    documenti = _testi(variabili.get("documenti"))
    contratti = variabili.get("contratti") or [{"cig": c} for c in (variabili.get("cig") or [])]
    periodo = (variabili.get("periodo") or "").strip() or None
    n_tipi, n_contratti = len(documenti), len(contratti)
    n_massimo = n_tipi * (n_contratti or 1)
    anni = anni_del_periodo(periodo)
    errori = []
    if n_tipi == 0:
        errori.append("nessun documento indicato")
    if n_tipi > MAX_DOCUMENTI:
        errori.append(f"{n_tipi} tipi di documento: al massimo {MAX_DOCUMENTI} per richiesta (CAM-R04); "
                      "dividi in più richieste a distanza di tempo o tieni i più importanti")

    # 1. massiva
    m_mot = [f"{n_tipi} {'tipo' if n_tipi == 1 else 'tipi'} di documento elencati uno per uno"
             + (f", per {n_contratti} {'contratto' if n_contratti == 1 else 'contratti'} individuati dal CIG"
                if n_contratti else "")
             + (f", periodo {periodo}" if periodo else "")
             + f": al massimo {n_massimo} {'documento' if n_massimo == 1 else 'documenti'} in tutto"]
    if giorni_fra_richieste:
        m_mot.append(f"almeno {giorni_fra_richieste} giorni fra due richieste allo stesso ente dalla piattaforma: "
                     "nessuna richiesta plurima ravvicinata")
    m_avv = []
    for d in documenti:
        g = _GENERICHE.search(d)
        if g:
            m_avv.append(f"«{_breve(d)}»: «{g.group(0)}» rende l'oggetto indeterminato; nomina il documento preciso")
    if anni and anni > ANNI_AVVISO and not n_contratti:  # con i CIG il numero di documenti non dipende dal periodo
        m_avv.append(f"il periodo copre {anni} anni: un periodo lungo moltiplica i documenti; "
                     f"restringilo (es. gli ultimi {ANNI_AVVISO - 2} anni)")

    # 2. onerosa
    o_mot = []
    if n_contratti:
        o_mot.append("documenti nel fascicolo di ciascun contratto, individuato dal CIG, e nel protocollo dell'ente")
    elif periodo:
        o_mot.append(f"documenti nel protocollo dell'ente, delimitati dal periodo {periodo}")
    o_mot.append("se un documento è già pubblicato basta il link; disponibilità a ridefinire l'oggetto e a "
                 "ricevere i documenti in più invii")
    o_avv = []
    if not n_contratti and not periodo and not (variabili.get("riferimento") or "").strip():
        o_avv.append("né periodo né contratto (CIG) né riferimento: l'ufficio dovrebbe cercare in tutto "
                     "l'archivio; indica almeno il periodo")
    if n_massimo > 25:
        o_avv.append(f"fino a {n_massimo} documenti in una richiesta: è nei limiti (CAM-R04, CAM-R04b), ma per un "
                     "ente piccolo valuta meno contratti o meno tipi di documento")

    # 3. elaborazione
    e_mot = ["documenti già formati e detenuti, nel formato in cui sono conservati; l'unica operazione eventuale "
             "è l'oscuramento dei dati personali"]
    e_avv = []
    for d in documenti:
        e = _ELABORAZIONE.search(d)
        if e:
            e_avv.append(f"«{_breve(d)}»: «{e.group(0)}» può far pensare a un dato da costruire; chiedi il documento "
                         "che già lo contiene (es. l'allegato del contratto) o scrivi «se già esistente»")
    if _elenchi(documenti):
        e_mot.append("dove si nomina un elenco o un prospetto si intende il documento già esistente che lo contiene")

    causali = [
        {"codice": "massiva", "titolo": "Non è massiva", "motivi": m_mot, "avvisi": m_avv},
        {"codice": "onerosa", "titolo": "Non è onerosa", "motivi": o_mot, "avvisi": o_avv},
        {"codice": "elaborazione", "titolo": "Non richiede elaborazione", "motivi": e_mot, "avvisi": e_avv},
    ]
    return {"causali": causali, "errori": errori, "avvisi": sum(len(c["avvisi"]) for c in causali),
            "numeri": {"tipi": n_tipi, "contratti": n_contratti, "massimo": n_massimo, "anni": anni}}


def _elenchi(documenti: list[str]) -> bool:
    """Il modello v7 aggiunge la frase «si intende il documento già esistente» se un documento nomina un elenco."""
    return any(_ELABORAZIONE.search(d) for d in documenti)


def nomina_elenchi(variabili: dict) -> bool:
    return _elenchi(_testi(variabili.get("documenti")))


def riassumi(valutazioni: list[dict]) -> dict:
    """Più righe di campagna: avvisi uguali una volta sola, con il numero di righe."""
    per = {c: {} for c, _ in CAUSALI}
    errori: dict[str, int] = {}
    for v in valutazioni:
        for c in v["causali"]:
            for a in c["avvisi"]:
                per[c["codice"]][a] = per[c["codice"]].get(a, 0) + 1
        for e in v["errori"]:
            errori[e] = errori.get(e, 0) + 1
    primo = valutazioni[0]["causali"] if valutazioni else []
    causali = [{"codice": c, "titolo": t, "motivi": next((x["motivi"] for x in primo if x["codice"] == c), []),
                "avvisi": [f"{a} ({n} {'riga' if n == 1 else 'righe'})" if len(valutazioni) > 1 else a
                           for a, n in per[c].items()]} for c, t in CAUSALI]
    return {"causali": causali, "errori": list(errori), "avvisi": sum(len(c["avvisi"]) for c in causali),
            "righe": len(valutazioni)}


def dell_istanza(variabili: dict) -> dict:
    """``valuta`` con l'intervallo minimo fra richieste allo stesso ente dell'istanza (04 LIM-01), come nel modello."""
    from aco.campagne.servizi import limiti_istanza

    return valuta(variabili or {}, giorni_fra_richieste=limiti_istanza()["giorni_fra_richieste_per_ente"])
