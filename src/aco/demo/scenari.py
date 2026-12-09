# SPDX-License-Identifier: AGPL-3.0-or-later
"""Scenari della demo: il comportamento inventato di ogni ente (risposte, ritardi, errori) e le decisioni della
persona che usa ACO (conferme, riesami, chiusure). Uno scenario è un generatore: ``yield Dopo(...)`` aspetta del
tempo simulato, ``yield Quando({...})`` aspetta uno stato della pratica; le azioni passano dal codice reale (vedi
``motore.Pratica``).

``SPECIALI`` elenca gli scenari che ogni scala deve contenere almeno una volta (DEMO-R05): ogni stato, transizione,
tipo di messaggio, ricevuta, interpretazione ed esito della specifica. Il resto delle pratiche segue ``PESI``.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import timedelta


@dataclass
class Dopo:
    giorni: float = 0
    ore: float = 0
    minuti: float = 0

    @property
    def delta(self) -> timedelta:
        return timedelta(days=self.giorni, hours=self.ore, minutes=self.minuti)


@dataclass
class Quando:
    stati: set
    entro_giorni: float | None = None  # oltre, lo scenario riprende comunque (con lo stato che c'è)
    extra: dict = field(default_factory=dict)


CONSEGNATA = {"in_attesa_risposta", "sollecitata"}
MOTIVI_5BIS = ["5bis_c1_a", "5bis_c1_b", "5bis_c1_c", "5bis_c1_d", "5bis_c1_e", "5bis_c1_f", "5bis_c1_g",
               "5bis_c2_a", "5bis_c2_b", "5bis_c2_c", "5bis_c3"]
TESTI_MOTIVI = {
    "5bis_c1_a": "pregiudizio concreto alla sicurezza pubblica e all'ordine pubblico (art. 5-bis c. 1 lett. a)",
    "5bis_c1_b": "pregiudizio concreto alla sicurezza nazionale (art. 5-bis c. 1 lett. b)",
    "5bis_c1_c": "pregiudizio concreto alla difesa e alle questioni militari (art. 5-bis c. 1 lett. c)",
    "5bis_c1_d": "pregiudizio concreto alle relazioni internazionali (art. 5-bis c. 1 lett. d)",
    "5bis_c1_e": "pregiudizio concreto alla politica e stabilità finanziaria ed economica dello Stato (art. 5-bis "
                 "c. 1 lett. e)",
    "5bis_c1_f": "pregiudizio concreto alla conduzione di indagini sui reati (art. 5-bis c. 1 lett. f)",
    "5bis_c1_g": "pregiudizio concreto al regolare svolgimento di attività ispettive (art. 5-bis c. 1 lett. g)",
    "5bis_c2_a": "protezione dei dati personali (art. 5-bis c. 2 lett. a)",
    "5bis_c2_b": "libertà e segretezza della corrispondenza (art. 5-bis c. 2 lett. b)",
    "5bis_c2_c": "interessi economici e commerciali dell'operatore economico, compresi segreti commerciali e "
                 "proprietà intellettuale (art. 5-bis c. 2 lett. c)",
    "5bis_c3": "segreto di Stato e divieti di divulgazione previsti dalla legge (art. 5-bis c. 3)",
    "richiesta_massiva": "richiesta manifestamente irragionevole per il numero di documenti e il carico di lavoro "
                         "(Linee guida ANAC 1309/2016, § 6.3)",
    "richiesta_generica": "richiesta generica ed esplorativa, priva di riferimenti identificativi (Linee guida ANAC "
                          "1309/2016)",
    "rielaborazione_necessaria": "i dati richiesti non sono disponibili nella forma indicata e richiederebbero una "
                                 "rielaborazione",
    "dato_non_detenuto": "l'amministrazione non detiene i documenti richiesti",
}


# ---------------------------------------------------------------- scenari (generatori)

def documenti(x, *, protocollo=False, sollecito=False, formato=None, tardi=None, proposta_errata=None):
    """L'ente risponde con i documenti (dopo un'eventuale ricevuta di protocollo o il sollecito)."""
    yield Quando(CONSEGNATA)
    if protocollo:
        x.risposta("protocollo", giorni=x.rng.uniform(0.2, 3))
        yield Dopo(giorni=4)
    if sollecito:
        yield Quando({"sollecitata"}, entro_giorni=40)
        yield Dopo(giorni=x.rng.uniform(1, 4))
    else:
        yield Dopo(giorni=tardi or x.rng.uniform(4, 24))
    x.risposta("documenti", formato=formato, proposta_errata=proposta_errata)
    yield from x.conferma_appena("documenti")


def link(x):
    yield Quando(CONSEGNATA)
    yield Dopo(giorni=x.rng.uniform(3, 20))
    x.risposta("link")
    yield from x.conferma_appena("link")


def silenzio(x, *, dopo="blocco", rpct="silenzio", fine="chiudi"):
    """Nessuna risposta: sollecito (T19), S1 (T20), riesame (singolo o in blocco), RPCT, escalation."""
    yield Quando({"riesame_da_decidere"}, entro_giorni=60)
    if dopo == "singolo":
        yield Dopo(giorni=x.rng.uniform(1, 5))
        x.riesame()
    elif dopo == "attesa":
        return  # resta da decidere: la persona non ha ancora scelto
    elif dopo == "chiudi":
        yield Dopo(giorni=x.rng.uniform(2, 8))
        x.chiudi("silenzio")
        return
    # «blocco»: il riesame in blocco lo fa il motore una volta a settimana per tutte le mancate risposte
    yield Quando({"riesame_inviato"}, entro_giorni=30)
    yield from _dopo_riesame(x, rpct, fine)


def _dopo_riesame(x, rpct, fine):
    if rpct == "garante":
        yield Dopo(giorni=x.rng.uniform(5, 12))
        # comunicazione del RPCT che ha chiesto il parere del Garante (05 tipo «parere_garante»): la persona la
        # conferma, la pratica torna «riesame_inviato» (T11) e il termine del riesame si proroga di 10 giorni (T22)
        x.risposta("garante", destinatario="riesame")
        yield from x.conferma_appena("parere_garante")
        yield Quando({"escalation_da_decidere"}, entro_giorni=40)
    elif rpct in ("accolto", "negativo"):
        yield Dopo(giorni=x.rng.uniform(5, 18))
        x.risposta("rpct_" + rpct, destinatario="riesame")
        yield from x.conferma_appena("documenti" if rpct == "accolto" else "diniego",
                                     motivi=[] if rpct == "accolto" else ["5bis_c2_c"])
    else:
        yield Quando({"escalation_da_decidere"}, entro_giorni=40)
    yield Dopo(giorni=x.rng.uniform(1, 6))
    if fine == "chiudi":
        x.chiudi({"accolto": "accolta", "negativo": "diniego_motivato"}.get(rpct, "silenzio"))
    elif fine == "segnalazione":
        x.segnalazione_anac("silenzio_ente_e_rpct" if rpct != "negativo" else "diniego_non_motivato")
        yield Dopo(giorni=3)
        x.chiudi("silenzio" if rpct != "negativo" else "diniego_non_motivato")
    elif fine == "difensore":
        x.difensore_civico()  # T25: S_dc = 30 giorni
        yield Dopo(giorni=x.rng.uniform(12, 20))
        x.esito_difensore("fondato")  # T26: il difensore dà ragione, S_conf = 30 giorni per confermare il diniego
        yield Dopo(giorni=31)  # S_conf superata senza conferma: revisione «scadenza», accesso consentito
        x.risposta("documenti", destinatario="richiesta")
        yield from x.conferma_appena("documenti")
    # «attesa»: escalation da decidere, la pratica resta lì


def diniego(x, *, motivo, dopo="riesame", rpct="negativo", fine="chiudi", esito=None, firmato=False):
    yield Quando(CONSEGNATA)
    yield Dopo(giorni=x.rng.uniform(5, 25))
    tipo = "diniego"
    x.risposta("diniego", motivo=motivo, firmato=firmato)
    yield from x.conferma_appena(tipo, motivi=[motivo])
    yield Dopo(giorni=x.rng.uniform(1, 4))
    if dopo == "riesame":
        x.riesame()
        yield Quando({"riesame_inviato"}, entro_giorni=10)
        yield from _dopo_riesame(x, rpct, fine)
    elif dopo == "chiudi":
        x.chiudi(esito or ("non_detenuto" if motivo == "dato_non_detenuto" else
                           "diniego_irragionevolezza" if motivo in ("richiesta_massiva", "richiesta_generica")
                           else "diniego_motivato"))


def diniego_parziale(x, *, ripiego_ok):
    yield Quando(CONSEGNATA)
    yield Dopo(giorni=x.rng.uniform(6, 25))
    x.risposta("diniego_parziale", ripiego_ok=ripiego_ok)
    yield from x.conferma_appena("diniego_parziale", motivi=["5bis_c2_c"])
    yield Dopo(giorni=x.rng.uniform(1, 3))
    if x.valuta_ripiego(ripiego_ok):
        return  # chiusa «parziale» con il ripiego soddisfatto
    yield Dopo(giorni=1)
    x.riesame()
    yield Quando({"riesame_inviato"}, entro_giorni=10)
    yield from _dopo_riesame(x, "accolto", "chiudi")


def differimento(x):
    yield Quando(CONSEGNATA)
    yield Dopo(giorni=x.rng.uniform(5, 20))
    x.risposta("differimento")
    yield from x.conferma_appena("differimento")
    yield Dopo(giorni=x.rng.uniform(2, 6))
    x.chiudi("differita")


def controinteressati(x):
    yield Quando(CONSEGNATA)
    yield Dopo(giorni=x.rng.uniform(4, 12))
    x.risposta("controinteressati")
    yield from x.conferma_appena("controinteressati", dettagli=True)
    yield Dopo(giorni=x.rng.uniform(8, 12))
    x.riprendi_termine()
    yield Dopo(giorni=x.rng.uniform(3, 10))
    x.risposta("documenti")
    yield from x.conferma_appena("documenti")


def chiarimenti(x, *, identita=False):
    yield Quando(CONSEGNATA)
    yield Dopo(giorni=x.rng.uniform(3, 12))
    x.risposta("identificazione" if identita else "chiarimenti")
    yield from x.conferma_appena("chiarimenti")
    yield Dopo(giorni=x.rng.uniform(1, 4))
    x.riformula()
    yield Quando(CONSEGNATA, entro_giorni=40)
    yield Dopo(giorni=x.rng.uniform(5, 15))
    x.risposta("documenti")
    yield from x.conferma_appena("documenti")


def incompetenza(x):
    yield Quando(CONSEGNATA)
    yield Dopo(giorni=x.rng.uniform(3, 10))
    x.risposta("incompetenza")
    yield from x.conferma_appena("incompetenza")
    yield Dopo(giorni=2)
    x.nuova_pratica_ente_competente()


def pagamento(x):
    yield Quando(CONSEGNATA)
    yield Dopo(giorni=x.rng.uniform(5, 15))
    x.risposta("pagamento")
    yield from x.conferma_appena("richiesta_pagamento")
    yield Dopo(giorni=x.rng.uniform(5, 9))  # la persona paga fuori da ACO; l'ente manda i documenti
    x.risposta("documenti")
    yield from x.conferma_appena("documenti")


def automatica(x, *, poi="silenzio"):
    yield Quando(CONSEGNATA)
    x.risposta("automatica", giorni=x.rng.uniform(0.01, 0.1))
    if poi == "documenti":
        yield Dopo(giorni=x.rng.uniform(10, 20))
        x.risposta("documenti")
        yield from x.conferma_appena("documenti")
    else:
        yield from silenzio(x)


def tardiva_dopo_s1(x):
    """Risposta dopo la scadenza: la pratica è già «riesame da decidere»; la persona chiude come accolta."""
    yield Quando({"riesame_da_decidere"}, entro_giorni=60)
    yield Dopo(giorni=x.rng.uniform(1, 4))
    x.risposta("documenti")
    yield Dopo(giorni=2)
    x.chiudi("accolta")


def riapertura(x):
    """Documenti, chiusura e poi un altro messaggio dell'ente: T31, nuova classificazione."""
    yield from documenti(x)
    yield Dopo(giorni=x.rng.uniform(5, 12))
    x.risposta("documenti", integrazione=True)
    yield from x.conferma_appena("documenti")


def errore_definitivo(x, *, poi="abbandona"):
    yield Quando({"errore_invio"}, entro_giorni=5)
    yield Dopo(giorni=1)
    if poi == "correggi":
        yield Dopo(giorni=7)  # T08: almeno 7 giorni dal tentativo precedente (WF-R33)
        x.correggi_destinatario()
        yield from documenti(x)
    else:
        x.chiudi("non_consegnabile")


def ritiro(x):
    yield Quando({"accettata", "inviata"}, entro_giorni=3)
    x.ritira()


def potere_sostitutivo(x, *, risponde=False):
    yield Quando({"riesame_da_decidere"}, entro_giorni=60)
    yield Dopo(giorni=x.rng.uniform(1, 3))
    x.potere_sostitutivo()
    yield Quando({"potere_sostitutivo"}, entro_giorni=10)
    if risponde:
        yield Dopo(giorni=x.rng.uniform(4, 10))
        x.risposta("documenti", destinatario="istanza_potere_sostitutivo")
        yield from x.conferma_appena("documenti")
        return
    yield Quando({"escalation_da_decidere"}, entro_giorni=30)
    yield Dopo(giorni=2)
    x.chiudi("silenzio")


def debole(x):
    """Risposta senza riferimenti (nessun In-Reply-To, niente codice nell'oggetto): collegamento debole (PEC-R52)."""
    yield Quando(CONSEGNATA)
    yield Dopo(giorni=x.rng.uniform(5, 15))
    x.risposta("documenti", senza_riferimenti=True)
    # PEC-R52: il messaggio resta fermo in revisione «messaggio_non_collegato» finché la persona non conferma
    for _ in range(10):
        yield Dopo(giorni=1)
        if x.conferma_collegamento():
            break
    yield from x.conferma_appena("documenti")


def risposta_a_invio(x):
    """L'ente risponde alla casella mittente (di invio) invece che al Reply-To (casella di ricezione)."""
    yield Quando(CONSEGNATA)
    yield Dopo(giorni=x.rng.uniform(4, 15))
    x.risposta("documenti", alla_casella_di_invio=True)
    yield from x.conferma_appena("documenti")


def in_revisione(x, *, tipo="documenti", proposta_errata=None):
    """Risposta arrivata e mai confermata: resta nella coda di revisione."""
    yield Quando(CONSEGNATA)
    yield Dopo(giorni=x.rng.uniform(3, 15))
    x.risposta(tipo, proposta_errata=proposta_errata)


def nessuna(x):
    """Nessun seguito scriptato (pratiche ancora in attesa a fine simulazione)."""
    return
    yield


# ---------------------------------------------------------------- elenco

# (nome, funzione, parametri, ricevute/SMTP della richiesta, vincoli sulla pratica)
SPECIALI = [
    ("silenzio-riesame-singolo-rpct-silente-segnalazione", silenzio, {"dopo": "singolo", "fine": "segnalazione"}, {}, {}),
    ("silenzio-riesame-singolo-garante", silenzio, {"dopo": "singolo", "rpct": "garante", "fine": "chiudi"}, {}, {}),
    ("silenzio-riesame-blocco", silenzio, {"dopo": "blocco"}, {}, {}),
    ("silenzio-riesame-blocco-rpct-accoglie", silenzio, {"dopo": "blocco", "rpct": "accolto"}, {}, {}),
    ("silenzio-difensore-civico", silenzio, {"dopo": "singolo", "fine": "difensore"}, {}, {"ente_locale": True}),
    ("silenzio-da-decidere", silenzio, {"dopo": "attesa"}, {}, {}),  # WF-R53: ferma 60 giorni, revisione «scadenza»
    ("diniego-rpct-negativo", diniego, {"motivo": "5bis_c1_a"}, {}, {}),
    ("diniego-parziale-ripiego-soddisfatto", diniego_parziale, {"ripiego_ok": True}, {}, {"ripiego": True}),
    ("diniego-parziale-ripiego-non-soddisfatto", diniego_parziale, {"ripiego_ok": False}, {}, {"ripiego": True}),
    ("diniego-irragionevole-massiva", diniego, {"motivo": "richiesta_massiva", "dopo": "chiudi"}, {}, {"campagna": "ict-d"}),
    ("diniego-irragionevole-generica", diniego, {"motivo": "richiesta_generica", "dopo": "chiudi"}, {}, {"campagna": "ict-d"}),
    ("controinteressati", controinteressati, {}, {}, {}),
    ("chiarimenti-riformulazione", chiarimenti, {}, {}, {}),
    ("richiesta-identificazione", chiarimenti, {"identita": True}, {}, {}),
    ("incompetenza", incompetenza, {}, {}, {}),
    ("pagamento", pagamento, {}, {}, {}),
    ("differimento", differimento, {}, {}, {}),
    ("riapertura", riapertura, {}, {}, {}),
    ("protocollo-poi-documenti", documenti, {"protocollo": True}, {"presa_in_carico": True}, {}),
    ("automatica-poi-documenti", automatica, {"poi": "documenti"}, {}, {}),
    ("link", link, {}, {}, {}),
    ("documenti-scansionati", documenti, {"formato": "scansione"}, {}, {}),
    ("documenti-p7m-zip-annidati", documenti, {"formato": "p7m_zip"}, {}, {}),
    ("documenti-office", documenti, {"formato": "office"}, {}, {}),
    ("documenti-email-allegata", documenti, {"formato": "eml"}, {}, {}),
    ("documenti-proposta-sbagliata", documenti, {"proposta_errata": "diniego_parziale"}, {}, {}),
    ("documenti-dopo-sollecito", documenti, {"sollecito": True}, {}, {}),
    ("documenti-tardivi-dopo-s1", tardiva_dopo_s1, {}, {}, {}),
    ("collegamento-debole", debole, {}, {}, {}),
    ("risposta-alla-casella-di-invio", risposta_a_invio, {}, {}, {}),
    ("revisione-aperta", in_revisione, {"proposta_errata": "altro"}, {}, {}),
    ("diniego-confermato-non-motivato-segnalazione", diniego, {"motivo": "5bis_c2_a", "fine": "segnalazione"}, {}, {}),
    ("smtp-temporaneo-poi-ok", documenti, {}, {"smtp": ["451 4.3.0 Errore temporaneo del server, riprovare"]}, {}),
    ("smtp-definitivo-abbandono", errore_definitivo, {}, {"smtp": ["550 5.1.1 <destinatario>: casella inesistente"]}, {}),
    ("smtp-tentativi-esauriti-correzione", errore_definitivo, {"poi": "correggi"},
     {"smtp": ["451 4.4.1 Timeout del server di destinazione"] * 3}, {}),
    ("non-accettazione", errore_definitivo, {}, {"ricevute": "non-accettazione"}, {}),
    ("mancata-consegna", errore_definitivo, {}, {"ricevute": "errore-consegna"}, {}),
    ("virus", errore_definitivo, {}, {"ricevute": "rilevazione-virus"}, {}),
    ("preavviso-poi-consegna", documenti, {}, {"ricevute": "preavviso"}, {}),
    ("senza-ricevute-24h-poi-tardiva", documenti, {}, {"ricevute": "tardiva"}, {}),
    ("consegna-ad-alias", documenti, {}, {"ricevute": "alias"}, {}),
    ("ricevuta-duplicata", documenti, {}, {"ricevute": "duplicata"}, {}),
    ("ritiro", ritiro, {}, {"ricevute": "lenta"}, {}),
    ("potere-sostitutivo-silenzio", potere_sostitutivo, {}, {}, {"semplice": True}),
    ("potere-sostitutivo-risposta", potere_sostitutivo, {"risponde": True}, {}, {"semplice": True}),
] + [(f"diniego-{m.replace('_', '-')}", diniego, {"motivo": m, "dopo": "chiudi" if i % 2 else "riesame",
                                                  "rpct": "negativo"}, {}, {})
     for i, m in enumerate(MOTIVI_5BIS[1:] + ["rielaborazione_necessaria", "dato_non_detenuto"])]

# Distribuzione delle altre pratiche (proporzioni inventate ma verosimili)
PESI = [
    ("documenti", documenti, {}, 16), ("protocollo-poi-documenti", documenti, {"protocollo": True}, 18),
    ("documenti-dopo-sollecito", documenti, {"sollecito": True}, 7), ("link", link, {}, 5),
    ("silenzio-riesame-blocco", silenzio, {"dopo": "blocco"}, 12),
    ("silenzio-riesame-blocco-rpct-accoglie", silenzio, {"dopo": "blocco", "rpct": "accolto"}, 3),
    ("silenzio-da-decidere", silenzio, {"dopo": "attesa"}, 3), ("silenzio-chiuso", silenzio, {"dopo": "chiudi"}, 3),
    ("automatica-poi-silenzio", automatica, {}, 3),
    ("diniego-dati-commerciali", diniego, {"motivo": "5bis_c2_c"}, 5),
    ("diniego-sicurezza", diniego, {"motivo": "5bis_c1_a", "dopo": "chiudi"}, 2),
    ("diniego-parziale-ripiego-soddisfatto", diniego_parziale, {"ripiego_ok": True}, 3),
    ("diniego-parziale-ripiego-non-soddisfatto", diniego_parziale, {"ripiego_ok": False}, 2),
    ("differimento", differimento, {}, 2), ("controinteressati", controinteressati, {}, 1),
    ("chiarimenti-riformulazione", chiarimenti, {}, 2), ("incompetenza", incompetenza, {}, 1),
    ("documenti-tardivi-dopo-s1", tardiva_dopo_s1, {}, 3), ("revisione-aperta", in_revisione, {}, 2),
    ("documenti-scansionati", documenti, {"formato": "scansione"}, 1),
    ("documenti-office", documenti, {"formato": "office"}, 3),
]
