# SPDX-License-Identifier: AGPL-3.0-or-later
"""Copertura della specifica nell'istanza demo (DEMO-R05): ogni stato, transizione, tipo di messaggio e di ricevuta,
interpretazione ed esito della specifica deve comparire almeno una volta. Si legge dal database (eventi e tabelle),
non dal motore della demo: lo stesso controllo vale su qualunque istanza.

Le voci che la specifica prevede ma che il codice non produce ancora stanno in ``NON_PRODOTTI`` con il motivo:
il rapporto le mostra, il test non le pretende. Dal 9/12/2026 (#21) restano solo scelte di progetto e proposte senza
decisione: ogni altra voce la producono i servizi veri.
"""
from __future__ import annotations

from collections import Counter

# 03 § 5: transizione -> come riconoscerla negli eventi «pratica.stato_cambiato» (codice e, se serve, causa)
TRANSIZIONI = {
    "T01": ("T01", None), "T02": ("T02", None), "T03": ("T03", None), "T04": ("T04", None),
    "T05": ("T05A", None), "T05b": ("T05B", None),
    "T06": ("T06", {"pec_non_accettato", "pec_mancata_consegna", "pec_virus"}),
    "T06-non-accettazione": ("T06", {"pec_non_accettato"}), "T06-mancata-consegna": ("T06", {"pec_mancata_consegna"}),
    "T06-virus": ("T06", {"pec_virus"}), "T07": ("T06", {"timeout_ricevute_24h"}),
    "T08": ("T08", None), "T09": ("T09", None), "T10": ("T10", None), "T11": ("T11", None),
    "T12-documenti": ("T12", {"risposta_documenti"}), "T12-link": ("T12", {"risposta_link"}),
    "T13": ("T13", None), "T14": ("T14", None), "T15": ("T15", None), "T16": ("T16", None),
    "T17-diniego": ("T17", {"diniego"}), "T17-parziale": ("T17", {"diniego_parziale"}),
    "T17-differimento": ("T17", {"differimento"}), "T18": ("T12", {"risposta_incompetenza"}),
    "T19": ("T19", None), "T20": ("T20", None), "T21": ("T21", None), "T23": ("T23", None), "T24": ("T24", None),
    "T25": ("T25", None), "T26": ("T26", None), "T29": ("T29", None), "T30": ("T30", None), "T31": ("T31", None),
    "T32": ("T32", None), "T33": ("T33", None), "PS1": ("PS1", None), "PS2": ("PS2", None), "ANN": ("ANN", None),
}
TIPI_MESSAGGIO_ATTESI = ("richiesta", "sollecito", "riesame", "istanza_potere_sostitutivo", "riformulazione",
                         "risposta_ente", "posta_ordinaria", "non_riconosciuto")
# Voci che la demo non produce **per scelta** o perché la specifica non le ha ancora decise (non sono scorciatoie):
NON_PRODOTTI = {
    "messaggio:segnalazione_anac": "la segnalazione ad ANAC si prepara (T27) ma non si invia mai in automatico "
                                   "(03 § 8, PEC-R15b): l'invio è un'azione umana fuori dalla demo",
    "campagna:archiviata": "nessuna regola della specifica decide quando una campagna completata si archivia",
    "campagna:permanente": "spec 19 è una proposta senza codice",
}


def _transizioni() -> Counter:
    from aco.core.models import Evento

    c = Counter()
    for d in Evento.objects.filter(tipo="pratica.stato_cambiato").values_list("dati", flat=True).iterator():
        cod = str(d.get("transizione", "")).split("_")[0]
        c[(cod, d.get("causa"))] += 1
        c[(cod, None)] += 1
    return c


def conteggi() -> dict:
    from django.db.models import Count

    from aco.core.models import Blob, Evento
    from aco.pratiche.models import (ChiamataLlm, Estrazione, Interpretazione, MessaggioPec, Pratica, Revisione,
                                     RicevutaPec, Scadenza, TestoDocumento)

    def per(q, campo):
        return dict(q.values_list(campo).annotate(n=Count("id")).order_by(campo))

    return {
        "pratiche": Pratica.objects.count(),
        "pratiche_per_stato": per(Pratica.objects, "stato"),
        "pratiche_per_esito": per(Pratica.objects.filter(stato="chiusa"), "esito"),
        "messaggi_uscita_per_tipo": per(MessaggioPec.objects.filter(direzione="uscita"), "tipo"),
        "messaggi_uscita_per_stato_pec": per(MessaggioPec.objects.filter(direzione="uscita"), "stato_pec"),
        "messaggi_entrata_per_tipo": per(MessaggioPec.objects.filter(direzione="entrata"), "tipo"),
        "ricevute_per_tipo": per(RicevutaPec.objects, "tipo"),
        "pec_totali": MessaggioPec.objects.count() + RicevutaPec.objects.count(),
        "interpretazioni_per_tipo": per(Interpretazione.objects, "tipo"),
        "interpretazioni_umane": Interpretazione.objects.filter(autore__isnull=False).count(),
        "revisioni_per_tipo_e_stato": {f"{t}/{s}": n for (t, s), n in Counter(
            Revisione.objects.values_list("tipo", "stato")).items()},
        "estrazioni_per_stato": per(Estrazione.objects, "stato"),
        "documenti_per_metodo": per(TestoDocumento.objects, "metodo"),
        "scadenze_per_tipo": per(Scadenza.objects, "tipo"),
        "chiamate_llm": ChiamataLlm.objects.count(),
        "eventi": Evento.objects.count(),
        "eventi_per_tipo": per(Evento.objects, "tipo"),
        "blob": Blob.objects.count(),
    }


def copertura() -> dict:
    """{voce: True/False} per stati, transizioni, tipi di messaggio e ricevuta, interpretazioni, esiti, anomalie."""
    from aco.core.models import Evento
    from aco.pratiche import transizioni as tr
    from aco.pratiche.models import (_CAMPAGNA_STATI, _RICEVUTAPEC_TIPI, TIPI_INTERPRETAZIONE, Campagna,
                                     CasellaPec, Interpretazione, MessaggioPec, RicevutaPec)

    ev = _transizioni()
    raggiunti = {d.get("a") for d in Evento.objects.filter(tipo="pratica.stato_cambiato")
                 .values_list("dati", flat=True)} | ({"bozza"} if Evento.objects.filter(tipo="pratica.creata").exists()
                                                    else set())
    from aco.pratiche.models import Pratica

    esiti = set(Pratica.objects.exclude(esito__isnull=True).values_list("esito", flat=True))
    v = {}
    for s in tr.STATI:
        v[f"stato:{s}"] = s in raggiunti
    for nome, (cod, cause) in TRANSIZIONI.items():
        v[f"transizione:{nome}"] = any(ev[(cod, c)] for c in cause) if cause else bool(ev[(cod, None)])
    v["transizione:T17b"] = Interpretazione.objects.filter(autore__isnull=False, tipo="chiarimenti",
                                                           dati__citazioni__icontains="identit").exists()
    v["transizione:T17c"] = Interpretazione.objects.filter(autore__isnull=False, applicata=True).filter(
        dati__motivi_diniego__icontains="richiesta_").exists()
    v["transizione:T22"] = Evento.objects.filter(tipo="pratica.garante_sentito").exists()
    for codice, *_ in tr.TRANSIZIONI:  # ogni riga della tabella del codice
        v.setdefault(f"transizione:{codice}", bool(ev[(codice.upper(), None)]))
    for t in TIPI_MESSAGGIO_ATTESI:
        v[f"messaggio:{t}"] = MessaggioPec.objects.filter(tipo=t).exists()
    for t in _RICEVUTAPEC_TIPI:
        v[f"ricevuta:{t}"] = RicevutaPec.objects.filter(tipo=t).exists()
    for t in TIPI_INTERPRETAZIONE:
        v[f"interpretazione:{t}"] = Interpretazione.objects.filter(tipo=t).exists()
    motivi = set()
    for d in Interpretazione.objects.filter(autore__isnull=False).values_list("dati__motivi_diniego", flat=True):
        motivi |= set(d or [])
    from aco.risposte.registro import MOTIVI

    for mtv in sorted(MOTIVI - {"altro", "nessuno_indicato"}):
        v[f"motivo_diniego:{mtv}"] = mtv in motivi
    for e in tr.ESITI:
        v[f"esito:{e}"] = e in esiti
    for s in _CAMPAGNA_STATI:
        v[f"campagna:{s}"] = s in set(Evento.objects.filter(tipo__startswith="campagna.").values_list(
            "tipo", flat=True)) or Campagna.objects.filter(stato=s).exists() or _passata(s)
    from aco.pratiche.models import DocumentoRicevuto, Revisione

    for t in Revisione.TIPI:  # ogni tipo di revisione aperto dal codice (01 § 5.10), e qualcuna decisa
        v[f"revisione:{t}"] = Revisione.objects.filter(tipo=t).exists()
    v["revisione:decise"] = Revisione.objects.filter(stato="chiusa").exclude(tipo="interpretazione").exists()
    v["transizione:T27"] = Evento.objects.filter(tipo="pratica.segnalazione_collegata").exists()
    v["transizione:T26-scadenza-S_conf"] = Evento.objects.filter(tipo="scadenza.superata",
                                                                 dati__tipo="difensore_civico").exists()
    for stato in ("proposto", "fatto", "non_pubblicabile"):  # 15 § 5: proposta, pubblicata dopo la revisione, privata
        v[f"documento:{stato}"] = DocumentoRicevuto.objects.filter(oscuramento=stato).exists() or (
            stato == "proposto" and Evento.objects.filter(tipo="documento.oscurato", dati__stato="proposto").exists())
    v["documento:pubblico"] = DocumentoRicevuto.objects.filter(pubblico=True).exists()
    for a in ("A-DEST", "A-INDICEPA", "A-24H", "RICEVUTA-TARDIVA", "RPCT-NON-MAPPATO"):
        v[f"anomalia:{a}"] = Evento.objects.filter(tipo="pec.anomalia", dati__codice=a).exists()
    for t in ("pec.limite_fornitore", "pec.casella_stato", "pec.uidvalidity_cambiato", "pec.non_collegato",
              "pec.taratura", "campagna.casella_esclusa", "campagna.sospesa", "campagna.ripresa", "ripiego.valutato",
              "estrazione.completata", "segnalazione.proposta", "invio.rinviato", "pec.collegamento_confermato",
              "pratica.notifica_ricorso_amministrazione", "pratica.garante_sentito", "documento.oscurato",
              "documento.pubblicato", "revisione.chiusa"):
        v[f"evento:{t}"] = Evento.objects.filter(tipo=t).exists()
    v["casella:sospesa_credenziali"] = Evento.objects.filter(tipo="pec.casella_stato", dati__motivo="credenziali").exists()
    v["casella:sospesa_errori_smtp"] = Evento.objects.filter(tipo="pec.casella_stato", dati__motivo="errori_smtp").exists()
    v["casella:ruoli_invio_e_ricezione"] = set(CasellaPec.objects.values_list("ruolo", flat=True)) >= {"invio", "ricezione"}
    return v


def _passata(stato: str) -> bool:
    from aco.core.models import Evento

    tipo = {"prova_a_secco": "campagna.prova_a_secco", "approvata": "campagna.approvata",
            "in_invio": "campagna.avviata", "sospesa": "campagna.sospesa", "completata": "campagna.completata",
            "bozza": "campagna.creata"}.get(stato)
    return bool(tipo) and Evento.objects.filter(tipo=tipo).exists()


def mancanti(v: dict | None = None) -> list[str]:
    v = copertura() if v is None else v
    return sorted(k for k, ok in v.items() if not ok and k not in NON_PRODOTTI)
