# SPDX-License-Identifier: AGPL-3.0-or-later
"""KPI dichiarativi delle campagne (spec 20 § 5, ANR-R30..R35), calcolati dal software, mai dall'LLM.

Un KPI è: una **misura** (conteggio, quota, somma, media, mediana, rapporto) su un **universo** (pratiche,
documenti, valori estratti), con un **filtro**, un eventuale **numeratore** (per la quota), un **valore** e un
**divisore** (per somma, media, mediana, rapporto) e i **gruppi** (``per``: campagna, categoria_ente, motivo…).
Niente formule eseguite: solo questi operatori, così un file di configurazione non può eseguire codice.

Operatori del filtro: uguaglianza (``esito: accolta``), ``{"<=": 30}``, ``<``, ``>=``, ``>``, ``!=``,
``{"in": [...]}``, ``{"non_in": [...]}``, ``{"esiste": true}``, ``{"contiene": x}`` (per gli attributi elenco).
Un attributo elenco in ``per`` (es. ``motivi_diniego``) divide il gruppo per valore: il denominatore resta il gruppo.
"""
import csv
import io
import json
import statistics
from collections import defaultdict
from datetime import datetime, timedelta, timezone

from aco.pratiche.models import ChiamataLlm, Estrazione, Interpretazione, TestoDocumento
from aco.risposte import estrai_testo
from aco.risposte import schema_estrazione as SE

GIORNI_RIESAME = 30  # art. 5 c. 7 d.lgs. 33/2013: il RPCT decide entro 20 giorni; 30 di margine [S]
SODDISFA_OTTENUTO = ("richiesta", "parziale")

# KPI predefiniti, se la campagna non ha uno schema con i suoi (20 ANR-R31)
PREDEFINITI = [
    {"codice": "tasso_risposta_30g", "nome": "Risposte entro 30 giorni", "misura": "quota", "su": "pratiche",
     "filtro": {"inviata": True}, "numeratore": {"giorni_prima_risposta": {"<=": 30}}, "unita": "%"},
    {"codice": "tempo_mediano_risposta", "nome": "Tempo mediano di risposta", "misura": "mediana",
     "su": "pratiche", "valore": "giorni_prima_risposta", "filtro": {"risposto": True}, "unita": "giorni"},
    {"codice": "quota_dinieghi_per_motivo", "nome": "Dinieghi per motivo", "misura": "quota", "su": "pratiche",
     "filtro": {"risposto": True}, "numeratore": {"diniego": True}, "per": ["motivi_diniego"], "unita": "%"},
]


def _ok(r: dict, filtro: dict) -> bool:
    for k, cond in (filtro or {}).items():
        v = r.get(k)
        if isinstance(cond, dict):
            for op, x in cond.items():
                if op == "esiste":
                    if bool(v not in (None, [], "")) != bool(x):
                        return False
                elif op == "in":
                    if v not in x:
                        return False
                elif op == "non_in":
                    if v in x:
                        return False
                elif op == "contiene":
                    if x not in (v or []):
                        return False
                elif op == "!=":
                    if v == x:
                        return False
                else:
                    if v is None or isinstance(v, (list, dict)):
                        return False
                    if not {"<=": v <= x, "<": v < x, ">=": v >= x, ">": v > x}.get(op, False):
                        return False
        elif isinstance(v, list):
            if cond not in v:
                return False
        elif v != cond:
            return False
    return True


def _num(xs):
    return [x for x in xs if isinstance(x, (int, float)) and not isinstance(x, bool)]


def _misura(k: dict, rs: list[dict], sotto: list[dict] | None = None):
    sotto = rs if sotto is None else sotto
    m = k["misura"]
    if m == "conteggio":
        return len(sotto)
    if not rs:
        return None
    if m == "quota":
        return round(100.0 * sum(1 for r in sotto if _ok(r, k.get("numeratore"))) / len(rs), 1)
    vals = _num(r.get(k["valore"]) for r in sotto)
    if m == "somma":
        return round(sum(vals), 6)
    if not vals and m != "rapporto":
        return None
    if m == "media":
        return round(statistics.fmean(vals), 3)
    if m == "mediana":
        return round(float(statistics.median(vals)), 3)
    den = sum(_num(r.get(k["divisore"]) for r in sotto))
    return round(sum(vals) / den, 6) if den else None


def calcola(k: dict, righe: list[dict]) -> list[dict]:
    base = [r for r in righe if _ok(r, k.get("filtro"))]
    dims = list(k.get("per") or [])
    elenchi = [d for d in dims if any(isinstance(r.get(d), list) for r in base)]
    scalari = [d for d in dims if d not in elenchi]
    gruppi: dict[tuple, list] = defaultdict(list)
    for r in base:
        gruppi[tuple(r.get(d) for d in scalari)].append(r)
    if not base:
        gruppi[tuple(None for _ in scalari)] = []
    uscita = []
    for chiave, rs in sorted(gruppi.items(), key=lambda x: json.dumps(x[0], default=str)):
        g = dict(zip(scalari, chiave))
        if elenchi:
            d = elenchi[0]
            for v in sorted({x for r in rs for x in (r.get(d) or [])}, key=str):
                sotto = [r for r in rs if v in (r.get(d) or [])]
                uscita.append({"gruppo": {**g, d: v}, "valore": _misura(k, rs, sotto), "n": len(rs)})
        else:
            uscita.append({"gruppo": g, "valore": _misura(k, rs), "n": len(rs)})
    return uscita


# ---------------------------------------------------------------- universi

def _documenti_ottenuti(p, docs: list[dict]) -> int:
    var = p.variabili or {}
    cig = [str(x).upper() for x in (var.get("cig") or []) if x]
    coppie = set()
    for d in docs:
        if d.get("soddisfa") not in SODDISFA_OTTENUTO:
            continue
        voci = d.get("voci_richieste") or [0]
        dc = d.get("cig") or (cig if len(cig) == 1 else ["?"])
        coppie |= {(v, c, d.get("sha256") if c == "?" else "") for v in voci for c in dc}
    return len(coppie)


def riga_pratica(p, ora: datetime) -> dict:
    from aco.campagne import categorie
    from aco.risposte import ripiego

    msgs = list(p.messaggi.all().order_by("id"))
    risposte = [m for m in msgs if m.direzione == "entrata" and m.tipo == "risposta_ente" and m.ricevuto_il]
    prima = min((m.ricevuto_il for m in risposte), default=None)
    giorni = round((prima - p.data_consegna).total_seconds() / 86400, 2) if prima and p.data_consegna else None
    interp = list(Interpretazione.objects.filter(messaggio__pratica=p, applicata=True).order_by("id"))
    ultima = interp[-1] if interp else None
    motivi = sorted({x for i in interp for x in (i.dati.get("motivi_diniego") or [])})
    docs = [x for i in interp for x in (i.dati.get("documenti_ricevuti") or [])]
    riesami = [m for m in msgs if m.direzione == "uscita" and m.tipo == "riesame" and m.inviato_il]
    dopo_riesame = [m for m in risposte if riesami and m.ricevuto_il > riesami[-1].inviato_il]
    var = p.variabili or {}
    n_cig = len(var.get("cig") or []) or 1
    richiesti = len(categorie.lista(var.get("documenti"))) * n_cig
    chiamate = set(Interpretazione.objects.filter(messaggio__pratica=p).exclude(chiamata=None)
                   .values_list("chiamata_id", flat=True))
    chiamate |= set(Estrazione.objects.filter(messaggio__pratica=p).exclude(chiamata=None)
                    .values_list("chiamata_id", flat=True))
    costo = sum(c or 0 for c in ChiamataLlm.objects.filter(id__in=chiamate).values_list("costo_eur", flat=True))
    tipo = ultima.tipo if ultima else None
    return {
        "pratica": p.codice, "campagna": p.campagna.codice if p.campagna_id else None,
        "categoria_ente": p.ente.categoria_ipa, "ente": p.ente.codice_ipa,
        "inviata": p.data_consegna is not None, "risposto": bool(risposte), "n_risposte": len(risposte),
        "giorni_prima_risposta": giorni, "risposta_entro_30g": giorni is not None and giorni <= 30,
        "stato": p.stato, "esito": p.esito, "esito_parziale": p.esito_parziale, "tipo_risposta": tipo,
        "motivi_diniego": motivi, "diniego": tipo in ("diniego", "diniego_parziale") or bool(p.esito_parziale in (
            "diniego_motivato", "diniego_irragionevolezza")),
        "parziale": tipo == "diniego_parziale" or p.esito == "parziale" or p.esito_parziale == "parziale",
        "ripiego_soddisfatto": ripiego.esito_dettaglio(p) == "parziale_utile",
        "documenti_richiesti": richiesti, "documenti_ottenuti": min(_documenti_ottenuti(p, docs), richiesti or 10 ** 6),
        "riesame_inviato": bool(riesami),
        "silente_al_riesame": bool(riesami) and not dopo_riesame
        and ora - riesami[-1].inviato_il > timedelta(days=GIORNI_RIESAME),
        "costo_llm_eur": round(costo, 6),
    }


def righe_valori(c, soglia: float) -> list[dict]:
    from aco.risposte import estrai

    uscita = []
    for x in estrai.correnti(Estrazione.objects.filter(messaggio__pratica__campagna=c)):
        if x.stato == "scartata":
            continue
        p = x.messaggio.pratica
        for v in x.dati.get("valori", []):
            uscita.append({"campagna": c.codice, "categoria_ente": p.ente.categoria_ipa, "pratica": p.codice,
                           "schema": x.schema.codice, "stato": x.stato, "campo": v.get("campo"),
                           "valido": bool(v.get("valido")), "confidenza": v.get("confidenza"),
                           "sopra_soglia": bool(v.get("valido")) and (v.get("confidenza") or 0) >= soglia,
                           "valore": v.get("valore"), "cig": v.get("cig")})
    return uscita


def righe_documenti(c) -> list[dict]:
    q = TestoDocumento.objects.filter(messaggio__pratica__campagna=c, messaggio__direzione="entrata",
                                     versione_strumento=estrai_testo.VERSIONE)  # i nostri allegati non contano
    return [{"campagna": c.codice, "categoria_ente": t.messaggio.pratica.ente.categoria_ipa, "metodo": t.metodo,
             "esito": t.esito, "livello": t.livello, "leggibile": t.esito in ("ok", "contenitore"),
             "caratteri": t.caratteri} for t in q.select_related("messaggio__pratica__ente")]


def kpi_campagna(c, *, solo_pubblici: bool = False, ora: datetime | None = None) -> dict:
    ora = ora or datetime.now(timezone.utc)
    sv = SE.per_campagna(c)
    definiti = (sv.dati.get("kpi") if sv else None) or PREDEFINITI
    soglia = sv.dati.get("soglia_confidenza", 0.8) if sv else 0.8
    universi = {}

    def universo(nome):
        if nome not in universi:
            universi[nome] = {"pratiche": lambda: [riga_pratica(p, ora) for p in
                                                   c.pratiche.select_related("ente", "campagna").order_by("id")],
                              "valori": lambda: righe_valori(c, soglia),
                              "documenti": lambda: righe_documenti(c)}[nome]()
        return universi[nome]

    uscita = []
    for k in definiti:
        k = {"su": "pratiche", "per": [], "calcolato_da": "piattaforma", "pubblico": True, **k}
        if solo_pubblici and not k["pubblico"]:
            continue
        voce = {x: k.get(x) for x in ("codice", "nome", "descrizione", "misura", "su", "unita", "frequenza",
                                      "calcolato_da", "per")}
        voce["valori"] = calcola(k, universo(k["su"])) if k["calcolato_da"] == "piattaforma" else []
        uscita.append(voce)
    return {"campagna": c.codice, "schema": sv.codice if sv else None, "schema_versione": sv.versione if sv else None,
            "schema_sha256": sv.sha256 if sv else None, "calcolato_il": ora.isoformat(), "kpi": uscita}


def csv_kpi(d: dict) -> str:
    f = io.StringIO()
    w = csv.writer(f, lineterminator="\n")
    w.writerow(["campagna", "schema", "schema_versione", "kpi", "nome", "gruppo", "valore", "n", "unita",
                "calcolato_da"])
    for k in d["kpi"]:
        for v in k["valori"] or [{"gruppo": {}, "valore": None, "n": None}]:
            w.writerow([d["campagna"], d["schema"], d["schema_versione"], k["codice"], k["nome"],
                        ";".join(f"{a}={b}" for a, b in v["gruppo"].items()), v["valore"], v["n"], k["unita"],
                        k["calcolato_da"]])
    return f.getvalue()
