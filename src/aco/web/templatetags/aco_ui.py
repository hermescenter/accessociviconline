# SPDX-License-Identifier: AGPL-3.0-or-later
"""Presentazione dell'interfaccia web (08 § 8, OPS-R30..R36, #29): etichette leggibili, toni e icone di Bootstrap Italia
per stati ed esiti, in un solo punto. Il codice interno (es. ``riesame_da_decidere``) non compare mai da solo: il
badge mostra l'etichetta, l'icona e un colore che non è mai l'unica informazione (WCAG 1.4.1)."""
from django import template
from django.templatetags.static import static
from django.utils.html import format_html

register = template.Library()

VERSIONE_BI = "2.18.3"

# tono: successo, attenzione, pericolo, info (blu), neutro, primario
STATI_PRATICA = {
    "bozza": ("Bozza", "neutro", "it-pencil"),
    "approvata": ("Approvata", "info", "it-check"),
    "in_coda": ("In coda di invio", "info", "it-clock"),
    "inviata": ("Inviata", "info", "it-mail"),
    "accettata": ("Accettata dal gestore", "info", "it-mail"),
    "consegnata": ("Consegnata", "info", "it-mail-open"),
    "errore_invio": ("Errore di invio", "pericolo", "it-error"),
    "in_attesa_risposta": ("In attesa di risposta", "info", "it-clock"),
    "da_classificare": ("Risposta da classificare", "attenzione", "it-inbox"),
    "sospesa_controinteressati": ("Sospesa: controinteressati", "attenzione", "it-hearing"),
    "chiarimento_richiesto": ("Chiarimento richiesto", "attenzione", "it-help-circle"),
    "sollecitata": ("Sollecitata", "attenzione", "it-horn"),
    "riesame_da_decidere": ("Riesame da decidere", "attenzione", "it-flag"),
    "riesame_inviato": ("Riesame inviato all'RPCT", "info", "it-exchange-circle"),
    "potere_sostitutivo": ("Potere sostitutivo", "info", "it-exchange-circle"),
    "difensore_civico": ("Difensore civico", "info", "it-pa"),
    "escalation_da_decidere": ("Escalation da decidere", "pericolo", "it-warning-circle"),
    "chiusa": ("Chiusa", "successo", "it-check-circle"),
    "annullata": ("Annullata", "neutro", "it-close-circle"),
}
ESITI = {
    "accolta": ("Accolta", "successo", "it-check-circle"),
    "accolta_link": ("Accolta con link", "successo", "it-link"),
    "parziale": ("Accolta in parte", "attenzione", "it-less-circle"),
    "non_detenuto": ("Documento non detenuto", "neutro", "it-ban"),
    "diniego_motivato": ("Diniego motivato", "pericolo", "it-close-circle"),
    "diniego_non_motivato": ("Diniego non motivato", "pericolo", "it-close-circle"),
    "diniego_irragionevolezza": ("Diniego: richiesta onerosa", "pericolo", "it-close-circle"),
    "differita": ("Differita", "attenzione", "it-clock"),
    "rinviata_altro_ente": ("Rinviata ad altro ente", "neutro", "it-arrow-right-circle"),
    "silenzio": ("Silenzio", "pericolo", "it-minus-circle"),
    "ritirata": ("Ritirata", "neutro", "it-close"),
    "non_consegnabile": ("Non consegnabile", "pericolo", "it-error"),
    "altri": ("Altri esiti", "neutro", "it-more-items"),
}
STATI_CAMPAGNA = {
    "bozza": ("Bozza", "neutro", "it-pencil"),
    "prova_a_secco": ("Prova a secco", "info", "it-tool"),
    "approvata": ("Approvata", "info", "it-check"),
    "in_invio": ("In invio", "primario", "it-mail"),
    "sospesa": ("Sospesa", "attenzione", "it-warning-circle"),
    "completata": ("Completata", "successo", "it-check-circle"),
    "archiviata": ("Archiviata", "neutro", "it-box"),
}
REVISIONI = {
    "interpretazione": ("Risposta da classificare", "attenzione", "it-inbox"),
    "ricevuta_orfana": ("Ricevuta senza messaggio", "neutro", "it-file"),
    "messaggio_non_collegato": ("Posta da smistare", "attenzione", "it-mail"),
    "pec_anomalia": ("Anomalia PEC", "pericolo", "it-error"),
    "scadenza": ("Scadenza", "attenzione", "it-calendar"),
    "campagna_sospesa": ("Campagna sospesa", "pericolo", "it-warning-circle"),
    "segnalazione_anac": ("Segnalazione ANAC da inviare", "info", "it-flag"),
}
SCADENZE = {
    "risposta_ente": ("Risposta dell'ente", "info", "it-calendar"),
    "sollecito": ("Sollecito", "attenzione", "it-horn"),
    "riesame_rpct": ("Riesame dell'RPCT", "info", "it-exchange-circle"),
    "potere_sostitutivo": ("Potere sostitutivo", "info", "it-exchange-circle"),
    "ricorso_tar": ("Ricorso al TAR", "pericolo", "it-pa"),
    "difensore_civico": ("Difensore civico", "info", "it-pa"),
    "controllo_registro_accessi": ("Controllo del registro degli accessi", "neutro", "it-list"),
}
STATI_SCADENZA = {
    "aperta": ("Aperta", "info", "it-clock"), "rispettata": ("Rispettata", "successo", "it-check-circle"),
    "superata": ("Superata", "pericolo", "it-error"), "annullata": ("Annullata", "neutro", "it-close"),
    "sostituita": ("Sostituita", "neutro", "it-refresh"),
}
CASELLE = {
    "attiva": ("Attiva", "successo", "it-check-circle"), "sospesa": ("Sospesa", "pericolo", "it-warning-circle"),
    "dismessa": ("Dismessa", "neutro", "it-close-circle"),
}
RIGHE = {
    "ok": ("Valida", "successo", "it-check-circle"), "ente_sconosciuto": ("Ente sconosciuto", "pericolo", "it-error"),
    "variabili_non_valide": ("Dati non validi", "pericolo", "it-error"), "duplicata": ("Duplicata", "neutro", "it-copy"),
    "ente_inattivo": ("Ente cessato", "neutro", "it-ban"), "ente_senza_pec": ("Ente senza PEC", "attenzione", "it-mail"),
}
MESSAGGI = {
    "richiesta": "Richiesta", "sollecito": "Sollecito", "riesame": "Richiesta di riesame",
    "istanza_potere_sostitutivo": "Istanza al potere sostitutivo", "riformulazione": "Riformulazione",
    "segnalazione_anac": "Segnalazione ANAC", "risposta_ente": "Risposta dell'ente", "posta_ordinaria": "Posta ordinaria",
    "non_riconosciuto": "Messaggio non riconosciuto",
}
TABELLE = {"pratica": STATI_PRATICA, "esito": ESITI, "campagna": STATI_CAMPAGNA, "revisione": REVISIONI,
           "scadenza": SCADENZE, "stato_scadenza": STATI_SCADENZA, "casella": CASELLE, "riga": RIGHE}
# colore del segmento nei grafici (classi in aco.css); il testo accanto resta sempre
COLORI = {"successo": "ok", "attenzione": "warn", "pericolo": "ko", "info": "info", "neutro": "muted", "primario": "pri"}
# ordine del ciclo di vita, per i grafici a barre impilate
ORDINE_PRATICA = list(STATI_PRATICA)


def _voce(tabella: str, codice):
    t = TABELLE.get(tabella, {})
    if codice in t:
        return t[codice]
    testo = str(codice or "—").replace("_", " ")
    return (testo[:1].upper() + testo[1:], "neutro", "it-info-circle")


@register.filter
def etichetta(codice, tabella="pratica"):
    """``{{ p.stato|etichetta }}`` → «Riesame da decidere»; ``{{ p.esito|etichetta:"esito" }}``."""
    if tabella in ("decisione", "motivo"):
        testo = str(codice or "—").replace("_", " ")
        return testo[:1].upper() + testo[1:]
    if tabella == "messaggio":
        return MESSAGGI.get(codice, str(codice or "").replace("_", " "))
    return _voce(tabella, codice)[0]


@register.filter
def tono(codice, tabella="pratica"):
    return COLORI[_voce(tabella, codice)[1]]


@register.simple_tag
def icona(nome, classe="", titolo=""):
    """Icona di Bootstrap Italia dallo sprite servito dalla piattaforma; decorativa se senza titolo."""
    href = static(f"bootstrap-italia/svg/sprites.svg") + f"?v={VERSIONE_BI}#{nome}"
    if titolo:
        return format_html('<svg class="icon {}" role="img" aria-label="{}"><use href="{}"></use></svg>',
                           classe, titolo, href)
    return format_html('<svg class="icon {}" aria-hidden="true" focusable="false"><use href="{}"></use></svg>',
                       classe, href)


@register.simple_tag
def badge(codice, tabella="pratica", piccolo=False):
    """Badge di stato: icona + etichetta, colore come rinforzo (mai l'unica informazione)."""
    testo, t, ic = _voce(tabella, codice)
    return format_html('<span class="aco-badge aco-badge-{}{}">{}<span>{}</span></span>', COLORI[t],
                       " aco-badge-sm" if piccolo else "", icona(ic, "icon-xs"), testo)


@register.filter
def percento(n, totale):
    try:
        return round(100 * float(n) / float(totale), 1) if float(totale) else 0
    except (TypeError, ValueError):
        return 0


@register.filter
def iniziali(testo):
    parole = [p for p in str(testo or "").replace("'", " ").split() if p[:1].isalnum()]
    return "".join(p[0] for p in parole[:2]).upper() or "?"


@register.filter
def ordina_stati(righe):
    """Righe ``{stato, n}`` nell'ordine del ciclo di vita della pratica (non alfabetico)."""
    pos = {s: i for i, s in enumerate(ORDINE_PRATICA)}
    return sorted(righe, key=lambda r: pos.get(r["stato"], 99))


@register.inclusion_tag("web/_barra.html")
def barra_stati(righe, chiave="stato", tabella="pratica", link="", compatta=False):
    """Barra impilata con legenda: righe ``[{chiave: codice, n: numero}]``. Ogni segmento ha un titolo testuale e la
    legenda ripete numeri e percentuali, così il grafico si legge anche senza colori."""
    righe = [r for r in righe if r.get("n")]
    totale = sum(r["n"] for r in righe) or 0
    voci = []
    for r in righe:
        testo, t, ic = _voce(tabella, r[chiave])
        voci.append({"codice": r[chiave], "testo": testo, "n": r["n"], "icona": ic, "colore": COLORI[t],
                     "pct": round(100 * r["n"] / totale, 1) if totale else 0})
    legenda = sorted(voci, key=lambda v: -v["n"])[:4] if compatta else voci
    return {"voci": voci, "legenda": legenda, "altre": len(voci) - len(legenda), "totale": totale, "link": link,
            "chiave": chiave, "compatta": compatta}


@register.filter
def widget_bi(campo):
    """Rende un campo di modulo con le classi di Bootstrap Italia (form-control, form-select, form-check-input) e
    aria-describedby verso aiuto ed errori, senza toccare le classi dei moduli."""
    w = campo.field.widget
    tipo = getattr(w, "input_type", "")
    if tipo in ("checkbox", "radio"):
        classe = "form-check-input"
    elif w.__class__.__name__ in ("Select", "SelectMultiple", "NullBooleanSelect"):
        classe = "form-select"
    elif tipo == "file":
        classe = "form-control form-control-file"
    else:
        classe = "form-control"
    attrs = {"class": (w.attrs.get("class", "") + " " + classe).strip()}
    descritto = []
    if campo.help_text:
        descritto.append(f"{campo.auto_id}-aiuto")
    if campo.errors:
        descritto.append(f"{campo.auto_id}-errore")
        attrs["aria-invalid"] = "true"
    if descritto:
        attrs["aria-describedby"] = " ".join(descritto)
    return campo.as_widget(attrs=attrs)


EVENTI = {
    "pratica.creata": ("Pratica creata", "info", "it-plus-circle"),
    "pratica.stato_cambiato": ("Cambio di stato", "info", "it-arrow-right-circle"),
    "pratica.approvazione": ("Invio approvato", "info", "it-check"),
    "pdf.generato": ("PDF della richiesta generato", "neutro", "it-file-pdf"),
    "firma.apposta": ("Firma apposta", "neutro", "it-pencil"),
    "pec.inviata": ("PEC inviata", "info", "it-mail"),
    "pec.accettata": ("Ricevuta di accettazione", "info", "it-mail"),
    "pec.consegnata": ("Ricevuta di consegna", "successo", "it-mail-open"),
    "pec.anomalia": ("Anomalia PEC", "pericolo", "it-error"),
    "pec.errore": ("Errore PEC", "pericolo", "it-error"),
    "risposta.ricevuta": ("Risposta ricevuta", "successo", "it-inbox"),
    "risposta.interpretata": ("Risposta interpretata", "info", "it-search"),
    "risposta.classificata": ("Risposta classificata", "successo", "it-check-circle"),
    "estrazione.completata": ("Dati estratti dalla risposta", "info", "it-file-sheet"),
    "documento.descritto": ("Documento descritto", "neutro", "it-file"),
    "documento.oscurato": ("Documento oscurato", "neutro", "it-password-invisible"),
    "documento.pubblicato": ("Documento pubblicato", "successo", "it-share"),
    "scadenza.creata": ("Scadenza calcolata", "neutro", "it-calendar"),
    "scadenza.superata": ("Scadenza superata", "attenzione", "it-warning-circle"),
    "revisione.aperta": ("Da rivedere", "attenzione", "it-inbox"),
    "revisione.chiusa": ("Revisione chiusa", "successo", "it-check"),
    "ripiego.valutato": ("Confronto con il ripiego", "info", "it-exchange-circle"),
    "campagna.creata": ("Campagna creata", "info", "it-plus-circle"),
    "campagna.avviata": ("Campagna avviata", "primario", "it-mail"),
    "campagna.sospesa": ("Campagna sospesa", "attenzione", "it-warning-circle"),
    "campagna.ripresa": ("Campagna ripresa", "info", "it-refresh"),
    "campagna.completata": ("Campagna completata", "successo", "it-check-circle"),
    "campagna.approvata": ("Campagna approvata", "info", "it-check"),
}
TABELLE["evento"] = EVENTI


@register.filter
def nome_evento(e):
    """Descrizione leggibile di un evento: tipo, più il nuovo stato se è un cambio di stato."""
    testo = _voce("evento", e.tipo)[0]
    a = (e.dati or {}).get("a") if isinstance(e.dati, dict) else None
    if e.tipo == "pratica.stato_cambiato" and a:
        return f"Ora: {etichetta(a)}"
    return testo
