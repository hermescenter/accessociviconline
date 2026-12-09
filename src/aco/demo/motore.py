# SPDX-License-Identifier: AGPL-3.0-or-later
"""Motore della demo: impianto dell'istanza e simulazione di qualche mese con l'orologio simulato.

Tutto passa dal codice reale di ACO: campagne (``campagne.servizi``: crea, carica, prova a secco, approva, avvia,
giro), pratiche (``seguiti``, ``transizioni.transita``), invio SMTP (``pec.invio``) verso il server finto locale,
lettura IMAP (``pec.ricezione``) dal server finto, scadenze (``pratiche.termini``), anomalie, taratura,
interpretazione (``risposte.interpreta`` con il LLM finto), estrazione, ripiego, azioni manuali (``pratiche.manuali``:
T08, T14, T16, T22, T25, T26), segnalazione ANAC preparata (``pratiche.segnalazioni``, T27), smistamento della posta
(``pec.smistamento``), revisioni (``pratiche.revisioni``), pubblicazione con oscuramento (``risposte.pubblica``). Le
sole scritture dirette nel database sono la configurazione dell'istanza (utenti, richiedente, caselle, parametri) come
farebbero la procedura guidata o la CLI: nessuna transizione passa più da ``transita`` senza un servizio (#21).
"""
from __future__ import annotations

import csv
import email
import gzip
import heapq
import io
import itertools
import json
import random
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from email import policy
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml

from aco.demo import documenti as D
from aco.demo import gestore as G
from aco.demo import llm as LLM
from aco.demo import scenari as SC

ROMA = ZoneInfo("Europe/Rome")
DATI = Path(__file__).parent / "dati"
INIZIO = datetime(2026, 7, 6, 7, 0, tzinfo=ROMA)  # lunedì
_Q = ("cmp-ict-a", "cmp-ict-b", "cmp-ict-c", "cmp-ict-d", "cmp-ict-e")
SCALE = {"piccola": {"quote": dict(zip(_Q, (2, 6, 6, 14, 12))), "giorni": 125, "ore": (7, 10, 13, 16, 19, 23)},
         "media": {"quote": dict(zip(_Q, (12, 60, 60, 110, 90))), "giorni": 150, "ore": (7, 9, 11, 13, 15, 17, 19, 23)},
         "grande": {"quote": dict(zip(_Q, (12, 220, 200, 520, 320))), "giorni": 160,
                    "ore": (7, 9, 11, 13, 15, 17, 19, 23)}}
SEME = 20261209
CAMPAGNE = [  # (codice ACO, file dell'osservatorio, categoria di richiesta, pubblica)
    ("ict-a-convenzioni-documenti", "cmp-ict-a-convenzioni-documenti", "ict-a-convenzioni-documenti", True),
    ("ict-b-convenzioni-acquisti", "cmp-ict-b-convenzioni-acquisti", "ict-b-convenzioni-acquisti", False),
    ("ict-c-psn-progetti", "cmp-ict-c-psn-progetti", "ict-c-psn-progetti", False),
    ("ict-d-contratti-incerti", "cmp-ict-d-contratti-incerti", "ict-d-contratti-ict-cloud", False),
    ("ict-e-pnrr-residuo", "cmp-ict-e-pnrr-residuo", "ict-d-contratti-ict-cloud", False),
]
SINGOLE = "ict-0-richieste-singole"
AVVIO = {"ict-d-contratti-incerti": 30, "ict-e-pnrr-residuo": 60}  # giorno di avvio: una campagna nuova al mese
UTENTE = ("demo@demo.invalid", "demo-accesso-civico", "Utente demo")
AMMINISTRATORE = ("admin@demo.invalid", "admin-accesso-civico", "Amministratore demo")
DOMINIO = "pec.hermes.demo.invalid"
CASELLE = [("richieste-1@" + DOMINIO, "invio"), ("richieste-2@" + DOMINIO, "invio"),
           ("richieste-3@" + DOMINIO, "invio"), ("risposte@" + DOMINIO, "ricezione")]
PASSWORD_PEC = "password-pec-finta-demo"
DIFENSORE = "Difensore civico regionale (DEMO)"


def roma(dt: datetime) -> datetime:
    return dt.astimezone(ROMA)


# ---------------------------------------------------------------- dati reali del campione

def leggi_righe() -> list[dict]:
    with gzip.open(DATI / "richieste.csv.gz", "rt", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def enti_della_scala(righe: list[dict], quote: dict) -> list[str]:
    """Enti del campione per la scala: i primi ``quote[c]`` enti di ogni campagna nell'ordine fisso del campione
    (DEMO-R03, R04), così ogni scala ha enti di tutte e cinque le campagne in proporzioni leggibili."""
    ordinate = sorted(righe, key=lambda r: (r["ordine"], r["campagna"]))
    scelti: list[str] = []
    for camp, n in quote.items():
        presi = 0
        for r in ordinate:
            if presi >= n:
                break
            if r["campagna"].startswith(camp):
                if r["codice_ipa"] not in scelti:
                    scelti.append(r["codice_ipa"])
                presi += 1
    return scelti


def oggetto_da(doc: str) -> str | None:
    m = re.search(r"«([^»]+)»", doc or "")
    return m.group(1)[:120] if m else None


# ---------------------------------------------------------------- stato di una pratica nella simulazione

@dataclass
class Attesa:
    quando: datetime | None = None
    stati: set | None = None
    scade: datetime | None = None


@dataclass
class Scenario:
    nome: str
    gen: object
    attesa: Attesa = field(default_factory=Attesa)
    finito: bool = False


class Pratica:
    """L'API degli scenari per una pratica: azioni della persona e dell'ente, tutte con il codice reale."""

    def __init__(self, motore: "Motore", pratica, nome: str, rng: random.Random):
        self.m, self.id, self.codice, self.nome, self.rng = motore, pratica.id, pratica.codice, nome, rng

    # -------- accesso
    @property
    def p(self):
        from aco.pratiche.models import Pratica as P

        return P.objects.select_related("ente", "campagna").get(id=self.id)

    @property
    def ora(self) -> datetime:
        return self.m.orologio.ora

    def _utente(self):
        return self.m.utente

    # -------- l'ente risponde
    def risposta(self, tipo: str, *, giorni: float = 0, destinatario: str = "richiesta", **opz):
        quando = self.ora + timedelta(days=giorni) + timedelta(minutes=self.rng.randint(1, 180))
        self.m.programma(quando, lambda: self.m.consegna_risposta(self, tipo, destinatario, opz))

    # -------- la persona decide
    def conferma_appena(self, tipo, *, motivi=None, dettagli=False):
        """Aspetta la proposta dell'LLM sul messaggio arrivato e la conferma (o la corregge) come la persona."""
        for _ in range(60):
            if self.m.conferma(self, tipo, motivi or [], dettagli):
                return
            yield SC.Dopo(ore=4)

    def riesame(self):
        from aco.pratiche import seguiti

        self.m.prova(lambda: seguiti.riesame(self.p, attore=self.m.attore), "riesame")

    def potere_sostitutivo(self):
        from aco.pratiche import seguiti

        self.m.prova(lambda: seguiti.potere_sostitutivo(self.p, attore=self.m.attore), "potere_sostitutivo")

    def chiudi(self, esito: str):
        from aco.pratiche import transizioni as tr

        p = self.p
        if p.stato in ("chiusa", "annullata"):
            return
        self.m.prova(lambda: tr.transita(p, "chiusa", "chiusura_manuale", attore=self.m.attore, esito=esito),
                     f"chiusura {esito}")

    def ritira(self):
        from aco.pratiche import transizioni as tr

        self.m.prova(lambda: tr.transita(self.p, "chiusa", "ritiro", attore=self.m.attore, esito="ritirata"), "ritiro")

    def riprendi_termine(self):
        from aco.pratiche import manuali

        fine = roma(self.ora).date()
        self.m.prova(lambda: manuali.riprendi_termine(self.p, fine, attore=self.m.attore), "T14")

    def conferma_collegamento(self) -> bool:
        """PEC-R52: la persona conferma il collegamento debole del messaggio arrivato senza riferimenti."""
        from aco.pec import smistamento
        from aco.pratiche.models import Revisione

        from django.db.models import Q

        r = (Revisione.objects.filter(Q(pratica_id=self.id) | Q(pratica__isnull=True, motivo__contains=self.codice),
                                      tipo="messaggio_non_collegato").exclude(stato="chiusa").order_by("-id").first())
        if r is None:
            return False
        return self.m.prova(lambda: smistamento.collega(r.messaggio, attore=self.m.attore, codice=self.codice,
                                                        nota="DEMO: mittente e contenuto verificati"),
                            "collegamento debole") is not None

    def valuta_ripiego(self, ok: bool) -> bool:
        from aco.risposte import ripiego

        p = self.p
        try:
            voci = [v["voce"] for v in ripiego.proposta(p)["voci"]]
            ripiego.valuta(p, self.m.utente, voci if ok else [], nota=None)
        except Exception as e:  # noqa: BLE001
            self.m.nota(f"{self.codice}: ripiego non valutato ({e})")
            return False
        return self.p.stato == "chiusa"

    def segnalazione_anac(self, motivo: str = "silenzio_ente_e_rpct"):
        """Segnalazione ad ANAC **preparata e mai inviata** (03 § 8, PEC-R15b): T27 con il servizio vero."""
        from aco.pratiche import segnalazioni

        if self.m.prova(lambda: segnalazioni.prepara([self.p], motivo, attore=self.m.attore,
                                                     nota="DEMO: preparata, mai inviata (03 § 8)", ora=self.ora),
                        "T27") is not None:
            self.m.segnalazioni += 1

    def difensore_civico(self):
        from aco.pratiche import manuali

        self.m.prova(lambda: manuali.difensore_civico(self.p, attore=self.m.attore, difensore=DIFENSORE,
                                                      il=roma(self.ora).date(), notificato=True), "T25")

    def esito_difensore(self, esito: str = "fondato"):
        from aco.pratiche import manuali

        self.m.prova(lambda: manuali.esito_difensore(self.p, esito, attore=self.m.attore, il=roma(self.ora).date(),
                                                     nota="DEMO: pronuncia inventata"), "T26")

    def correggi_destinatario(self):
        """T08: nuova PEC (dall'ufficio indicato nella sezione Amministrazione trasparente) e nuovo invio."""
        from aco.pratiche import manuali

        p = self.p
        nuova = f"accesso.civico@{p.ente.dominio_pec or 'ente.demo.invalid'}"
        if self.m.prova(lambda: manuali.correggi_destinatario(
                p, nuova, attore=self.m.attore, fonte="sezione Amministrazione trasparente (DEMO)", ora=self.ora),
                "T08") is not None:
            self.m.piani_smtp.pop(p.codice, None)
            self.m.ricevute_prossime.pop(p.codice, None)

    def riformula(self):
        """T16: la persona approva la riformulazione; parte un messaggio «riformulazione» (alla consegna nuova G0)."""
        from aco.pratiche import manuali

        self.m.prova(lambda: manuali.riformula(
            self.p, "Come chiesto dall'ente, si precisa la richiesta: i contratti (CIG) indicati e il periodo 2024-2025. "
                    "Si allega di nuovo la richiesta sottoscritta con il documento d'identità (DEMO).",
            attore=self.m.attore, ora=self.ora), "T16")

    def nuova_pratica_ente_competente(self):
        self.m.pratica_manuale(self.m.ente_libero(), documenti=self.p.variabili.get("documenti", [])[:2],
                               scenario="documenti", nota=f"ente indicato come competente da {self.codice}")


# ---------------------------------------------------------------- motore

class Motore:
    def __init__(self, cartella: Path, *, scala: str = "media", seme: int = SEME, ocr: bool = False, stampa=print,
                 giorni: int | None = None):
        if scala not in SCALE:
            raise ValueError(f"scala sconosciuta: {scala}")
        self.cartella, self.scala, self.seme, self.ocr, self.stampa = Path(cartella), scala, seme, ocr, stampa
        self.cfg = {**SCALE[scala], **({"giorni": giorni} if giorni else {})}
        self.rng = random.Random(seme)
        self.coda: list = []
        self.seq = itertools.count()
        self.scenari: dict[str, Scenario] = {}
        self.piani_smtp: dict[str, list] = {}
        self.ricevute_prossime: dict[str, dict] = {}
        self.piano_casella: dict[str, dict] = {}
        self.conteggio_casella: dict[str, int] = {}
        self.inviati: list = []
        self.speciali = list(SC.SPECIALI)
        self.marcatori = itertools.count(1)
        self.note: list[str] = []
        self.segnalazioni = 0
        self.ripresa_campagne: dict[int, datetime] = {}
        self.enti_usati: set[str] = set()
        self.ora_inviata: dict[str, datetime] = {}
        self.da_avviare: dict[int, list] = {}

    # ------------------------------------------------------------ utilità
    def nota(self, testo: str):
        self.note.append(f"{roma(self.orologio.ora):%Y-%m-%d %H:%M} {testo}")

    def prova(self, f, cosa: str):
        try:
            return f()
        except Exception as e:  # noqa: BLE001 — una pratica non blocca la demo; resta nelle note
            self.nota(f"{cosa}: {type(e).__name__}: {e}")
            return None

    def programma(self, quando: datetime, azione):
        heapq.heappush(self.coda, (quando, next(self.seq), azione))

    @property
    def attore(self) -> str:
        return f"utente:{self.utente.id}"

    # ------------------------------------------------------------ esecuzione
    def esegui(self) -> dict:
        import django.db

        from aco.demo import ambiente

        self._importa_moduli()
        self.orologio = ambiente.Orologio(INIZIO.astimezone(timezone.utc))
        with ambiente.rete_solo_locale() as rete, ambiente.casuale_fisso(self.seme), LLM.installato(), \
                self.orologio.attivo(), self._ocr():
            self.rete = rete
            self._servizi()
            try:
                self._impianto()
                self._simula()
                self._fine()
            finally:
                self.smtp.ferma()
                self.imap.ferma()
        django.db.connections.close_all()
        return self.rapporto

    @staticmethod
    def _importa_moduli():
        # tutti i moduli prima dell'orologio, perché ``Orologio.attivo`` sostituisce datetime/date in quelli caricati
        import importlib

        for nome in ("aco.campagne.servizi", "aco.campagne.categorie", "aco.pec.invio", "aco.pec.ricezione",
                     "aco.pec.anomalie", "aco.pec.taratura", "aco.pec.pool", "aco.pec.caselle", "aco.pratiche.seguiti",
                     "aco.pratiche.termini", "aco.pratiche.manuali", "aco.pratiche.transizioni", "aco.pratiche.pdf",
                     "aco.pratiche.servizi", "aco.risposte.interpreta", "aco.risposte.estrai", "aco.risposte.ripiego",
                     "aco.risposte.kpi", "aco.risposte.registro", "aco.risposte.documenti", "aco.risposte.motore",
                     "aco.risposte.schema_estrazione", "aco.enti.indicepa", "aco.enti.ambito", "aco.api.token",
                     "aco.api.webhook", "aco.firme", "aco.web.utenti", "aco.core.eventi", "aco.core.archivio",
                     "aco.risposte.descrivi"):
            try:
                importlib.import_module(nome)
            except ImportError:
                pass

    def _ocr(self):
        import contextlib

        from aco.risposte import estrai_testo as et

        if self.ocr:
            return contextlib.nullcontext()

        @contextlib.contextmanager
        def senza():  # DEMO-R03: risultati uguali su ogni macchina (con o senza tesseract)
            prima = et.ocr_pdf, et.ocr_immagine
            et.ocr_pdf = et.ocr_immagine = lambda dati: None
            try:
                yield
            finally:
                et.ocr_pdf, et.ocr_immagine = prima
        return senza()

    # ------------------------------------------------------------ server finti
    def _servizi(self):
        from aco.pec import trasporto

        self.ca = G.Ca()
        srv, cli = self.ca.contesti_tls(self.cartella / "lavoro" / "demo-tls")
        self._contesto_prima = trasporto.contesto_ssl
        trasporto.contesto_ssl = lambda: cli
        self.smtp = G.ServerSmtp(srv, self._decidi).avvia()
        self.imap = G.ServerImap(srv).avvia()
        self.firma_gestore = self.ca.emetti("Gestore PEC dimostrativo - firma ricevute")
        self.firma_ente = self.ca.emetti("Ente dimostrativo - firma digitale (DEMO)")
        self.seq_pec = itertools.count(1)

    def _decidi(self, utente, mittente, destinatari, dati) -> str:
        """Nel thread del server SMTP: risposta a DATA secondo il piano della casella o della pratica."""
        n = self.conteggio_casella.get(utente, 0) + 1
        self.conteggio_casella[utente] = n
        forzata = self.piano_casella.get(utente, {}).pop(n, None)
        if forzata:
            return forzata
        m = re.search(rb"^X-ACO-Pratica: (\S+)", dati, re.M)
        codice = m.group(1).decode() if m else None
        piano = self.piani_smtp.get(codice)
        if piano:
            return piano.pop(0)
        self.inviati.append((utente, mittente, destinatari[0], dati, codice))
        return f"250 2.0.0 OK accettato dal gestore finto (DEMO) id={n}"

    # ------------------------------------------------------------ impianto
    def _impianto(self):
        from aco.campagne import categorie as cat_mod
        from aco.core import archivio
        from aco.core.models import ParametroIstanza
        from aco.enti import ambito, indicepa
        from aco.pec import taratura
        from aco.pratiche.models import CasellaPec, DocumentoRichiedente, Rappresentanza, Richiedente
        from aco.risposte import schema_estrazione as SE
        from aco import firme
        from aco.web import utenti

        ora = self.orologio.ora
        self.stampa(f"Impianto dell'istanza demo ({self.scala}) in {self.cartella}")
        self.utente = utenti.crea_account(*UTENTE)
        self.admin = utenti.crea_account(*AMMINISTRATORE, amministratore=True)
        imp = indicepa.importa(str(DATI / "enti.tsv"))
        self.stampa(f"  IndicePA (campione reale): {imp.righe} enti, esito {imp.esito}")
        ambito.importa(istantanea=True)
        # persona fisica fittizia, legale rappresentante dell'Associazione Hermes (dati inventati, DEMO-R06)
        pf = Richiedente.objects.create(
            utente=self.utente, tipo="persona_fisica", denominazione="Giulia Demo Esempio",
            codice_fiscale="SMPGLD80A41H501X", creato_il=ora, nome_pubblico="Legale rappresentante (fittizia)",
            dati_personali={"luogo_nascita": "Roma", "data_nascita": "01/01/1980", "luogo": "Milano",
                            "residenza": "Via dell'Esempio 1, 20100 Milano (indirizzo fittizio)"})
        self.richiedente = pg = Richiedente.objects.create(
            utente=self.utente, tipo="persona_giuridica",
            denominazione="Associazione Hermes per la trasparenza e i diritti umani digitali (DEMO)",
            codice_fiscale="97000000001", creato_il=ora, nome_pubblico="Associazione Hermes (DEMO)",
            dati_personali={"sede": "Via della Demo 1, 20100 Milano (sede fittizia)"})
        visura = archivio.salva(D.visura_pdf(pg.denominazione, pg.codice_fiscale, pf.denominazione),
                                tipo_mime="application/pdf", nome_origine="visura-demo.pdf", privato=True,
                                contiene_dati_personali=True)
        Rappresentanza.objects.create(persona_fisica=pf, persona_giuridica=pg, rapporto="legale_rappresentante",
                                      documento_blob=visura, valido_dal=date(2026, 1, 1))
        doc = archivio.salva(D.documento_identita(), tipo_mime="image/jpeg", nome_origine="carta_identita_facsimile",
                             privato=True, contiene_dati_personali=True)
        DocumentoRichiedente.objects.create(richiedente=pf, tipo="carta_identita", blob=doc,
                                            scade_il=date(2035, 12, 31), caricato_il=ora)
        ris, seme = firme.genera(pf.denominazione, "mrs-saint-delafield", 7, "blu")
        firme.conferma(pf, ris, origine="generata", colore="blu", font="mrs-saint-delafield", seme=seme)
        self.caselle = {}
        for indirizzo, ruolo in CASELLE:
            c = CasellaPec.objects.create(
                richiedente=pg, indirizzo=indirizzo, smtp_host="127.0.0.1", smtp_porta=self.smtp.porta,
                imap_host="127.0.0.1", imap_porta=self.imap.porta, utente=indirizzo, password=PASSWORD_PEC,
                ruolo=ruolo, preset=None, tipo_ricevuta="completa" if indirizzo.startswith("richieste-1") else "breve",
                verificata_il=ora)
            self.smtp.credenziali[indirizzo] = PASSWORD_PEC
            self.imap.casella(indirizzo, PASSWORD_PEC)
            self.caselle[indirizzo] = c
            if ruolo == "invio":
                taratura.avvia(c, ora=ora, attore=self.attore if hasattr(self, "utente") else "sistema")
        self.ricezione = self.caselle["risposte@" + DOMINIO]
        invio = [c for c in self.caselle.values() if c.ruolo == "invio"]
        ParametroIstanza.objects.update_or_create(nome="casella_ricezione", defaults={
            "valore": self.ricezione.id, "spiegazione": "casella di ricezione dell'istanza demo (CAM-R03c)"})
        for f in sorted((DATI / "categorie").glob("*.yaml")):
            cat_mod.importa(f.read_bytes(), utente=self.utente)
        for f in sorted((DATI / "estrazione").glob("*.yaml")):
            SE.importa(f.read_bytes(), utente=self.utente)
        self.schemi = {f.stem.rsplit("-", 1)[-1]: yaml.safe_load(f.read_text(encoding="utf-8"))
                       for f in (DATI / "estrazione").glob("*.yaml")}
        self._campagne(invio)
        self._mini_campagna(invio)
        self._pratiche_singole_iniziali()

    def _campagne(self, invio):
        from aco.campagne import servizi as S

        righe = leggi_righe()
        self.enti_scala = enti_della_scala(righe, self.cfg["quote"])
        scala = set(self.enti_scala)
        self.enti_usati |= scala
        per_ente = {}
        for r in sorted(righe, key=lambda r: r["ordine"]):
            if r["codice_ipa"] in scala:
                per_ente.setdefault(r["codice_ipa"], []).append(r)
        self.campagne = {}
        comuni = dict(utente=self.utente, richiedente=self.richiedente, casella=invio[0],
                      caselle_invio=invio[1:], casella_ricezione=self.ricezione)
        # 0: richieste singole (CAM-R04c): il documento più utile per ogni ente, un CIG
        singole = []
        for cod, rr in per_ente.items():
            r = rr[0]
            cig = r["cig"].split()
            docs = json.loads(r["documenti"] or "[]")
            if cig:
                singole.append({"codice_ipa": cod, "cig": cig[0], "oggetto_gara": oggetto_da(docs[0] if docs else "")
                                or "contratto ICT", "anno_gara": (r["anni"].split() or [""])[0]})
            elif docs:
                singole.append({"codice_ipa": cod, "documenti": [docs[0]]})
        c0 = S.crea(codice=SINGOLE, titolo="Richieste singole: il documento più utile per ogni ente (prima richiesta)",
                    descrizione="Programmazione dell'osservatorio (decisione di Fabio del 2/12/2026): la prima richiesta "
                                "a ogni ente chiede un solo documento, il più utile; le campagne A-E partono un mese "
                                "dopo e chiedono il resto, una richiesta al mese per ente. DEMO: nessuna PEC reale.",
                    limiti={"richiesta_singola": True, "giorni_fra_richieste_per_ente": 30}, **comuni)
        self._prepara_campagna(c0, singole)
        for codice, file, categoria, pubblica in CAMPAGNE:
            d = yaml.safe_load((DATI / "campagne" / f"{file}.yaml").read_text(encoding="utf-8"))
            righe_c = []
            for cod, rr in per_ente.items():
                for r in rr:
                    if r["campagna"] != file:
                        continue
                    cig = r["cig"].split()
                    if cig:
                        anni = r["anni"].split()
                        righe_c += [{"codice_ipa": cod, "cig": x, "anno_gara": anni[0] if anni else ""} for x in cig]
                    else:
                        righe_c.append({"codice_ipa": cod, "documenti": json.loads(r["documenti"] or "[]")[:5]})
            if not righe_c:
                continue
            c = S.crea(codice=codice, titolo=d["titolo"], descrizione=" ".join(str(d.get("scopo", "")).split()),
                       ident_esterno=f"{d['id']}@{d.get('versione', '')}", pubblica=pubblica, categoria=categoria,
                       limiti={"prima_richiesta_singola": True, "giorni_fra_richieste_per_ente": 30}, **comuni)
            self._prepara_campagna(c, righe_c, giorno_avvio=AVVIO.get(codice, 0))

    def _prepara_campagna(self, c, righe, *, giorno_avvio: int = 0):
        """Righe, prova a secco e approvazione subito; l'avvio il giorno indicato (programmazione mensile)."""
        from aco.campagne import servizi as S

        esito = S.carica_righe(c, righe, attore=self.attore)
        prova = S.prova_a_secco(c, attore=self.attore)
        if prova["esito"] != "ok":
            raise RuntimeError(f"prova a secco di {c.codice}: {prova['errori'][:3]}")
        S.approva(c, self.utente, mezzo="cli")
        if giorno_avvio:
            self.da_avviare.setdefault(giorno_avvio, []).append(c)
        else:
            S.avvia(c, attore=self.attore)
        self.campagne[c.codice] = c
        self.stampa(f"  campagna {c.codice}: {len(esito['enti'])} pratiche, {len(esito['scartate'])} righe scartate")

    def _mini_campagna(self, invio):
        """Una campagna di due enti che si chiude con i documenti: mostra lo stato «completata» (SCH-R02)."""
        from aco.campagne import servizi as S

        enti = [self.ente_libero() for _ in range(2)]
        c = S.crea(utente=self.utente, richiedente=self.richiedente, casella=invio[0], codice="demo-verifica-recapiti",
                   titolo="Verifica dei recapiti per l'accesso civico (campagna breve, DEMO)",
                   descrizione="Due enti, una richiesta ciascuno: la campagna si completa quando entrambe si chiudono.",
                   casella_ricezione=self.ricezione)
        self._prepara_campagna(c, [{"codice_ipa": e.codice_ipa, "documenti": [
            "Indicazione dell'ufficio competente per l'accesso civico e del registro degli accessi"]} for e in enti])
        self.forzati = {c.codice: "documenti"}

    # ------------------------------------------------------------ pratiche fuori campagna
    def ente_libero(self):
        from aco.enti.models import Ente

        for e in Ente.objects.filter(cessato_il__isnull=True).exclude(pec_istituzionale="").order_by("codice_ipa"):
            if e.codice_ipa not in self.enti_usati and e.pec_istituzionale:
                self.enti_usati.add(e.codice_ipa)
                return e
        raise RuntimeError("nessun ente libero nel campione")

    def pratica_manuale(self, ente, *, documenti=None, semplice=False, scenario=None, nota=None, fino_a="in_coda"):
        """Come «aco pratica crea / anteprima / approva --accoda» (10 § 4) o il modulo web della pratica singola."""
        from aco.pratiche import pdf as pdf_mod
        from aco.pratiche import seguiti
        from aco.pratiche import transizioni as tr
        from aco.pratiche.servizi import crea_pratica

        tipo = "semplice" if semplice else "generalizzato"
        documenti = documenti or (["Elenco dei contratti ICT e cloud stipulati nel 2024 e nel 2025, non pubblicato "
                                   "nella sezione Amministrazione trasparente (art. 37 d.lgs. 33/2013)"] if semplice
                                  else ["Contratti dei servizi cloud attivi nel 2025 con l'indicazione del fornitore "
                                        "e della localizzazione dei dati"])
        p = crea_pratica(ente=ente, richiedente=self.richiedente, casella=self.caselle["richieste-1@" + DOMINIO],
                         template_versione=pdf_mod.template_versione(seguiti.TIPO_TEMPLATE[tipo]), tipo_accesso=tipo,
                         oggetto=f"Richiesta di accesso civico {tipo}",
                         variabili={"documenti": documenti, "periodo": "2024-2025",
                                    "finalita": "ricerca sulla spesa ICT della pubblica amministrazione (DEMO)"},
                         pec_destinatario=ente.pec_istituzionale, attore=self.attore, motivo_instradamento="pec IndicePA")
        if nota:
            self.nota(f"{p.codice}: {nota}")
        if fino_a == "bozza":
            return p
        g = seguiti.anteprima(p, roma(self.orologio.ora).date())
        seguiti.approva(p, g.blob.sha256, attore=self.attore)
        if fino_a == "approvata":
            return p
        seguiti.accoda(p, ora=self.orologio.ora)
        if scenario:
            self._assegna(p, forzato=scenario)
        return p

    def _pratiche_singole_iniziali(self):
        from aco.pratiche import transizioni as tr

        semplici = [self.pratica_manuale(self.ente_libero(), semplice=True) for _ in range(2)]
        for p in semplici:
            self._assegna(p)
        # annullamenti (PRA-R01, transizione ANN) da bozza, approvata e in coda
        for fino in ("bozza", "approvata", "in_coda"):
            p = self.pratica_manuale(self.ente_libero(), fino_a=fino)
            tr.transita(p, "annullata", "annullamento", attore=self.attore, dettagli={"da": fino})
        # una bozza lasciata lì, da completare
        self.pratica_manuale(self.ente_libero(), fino_a="bozza")

    # ------------------------------------------------------------ assegnazione degli scenari
    def _vincoli_ok(self, p, vincoli: dict) -> bool:
        if vincoli.get("semplice") != (p.tipo_accesso == "semplice") and (vincoli.get("semplice") or
                                                                          p.tipo_accesso == "semplice"):
            return False
        if vincoli.get("ente_locale") and not p.ente.ente_locale_o_regione:
            return False
        if vincoli.get("ripiego"):
            cv = p.campagna.categoria_versione if p.campagna_id else None
            if not (cv and cv.dati.get("ripiego")):
                return False
        if vincoli.get("campagna") and not (p.campagna_id and p.campagna.codice.startswith(vincoli["campagna"])):
            return False
        return True

    def _assegna(self, p, forzato: str | None = None):
        if p.codice in self.scenari:
            return
        rng = random.Random(f"{self.seme}:{p.codice}")
        scelto = None
        forzato = forzato or (getattr(self, "forzati", {}).get(p.campagna.codice) if p.campagna_id else None)
        if forzato:
            scelto = next((s for s in SC.PESI if s[0] == forzato), None)
            scelto = (scelto[0], scelto[1], scelto[2], {}, {}) if scelto else None
        if scelto is None:
            for i, s in enumerate(self.speciali):
                if self._vincoli_ok(p, s[4]):
                    scelto = self.speciali.pop(i)
                    break
        if scelto is None:
            if p.tipo_accesso == "semplice":
                scelto = ("documenti", SC.documenti, {}, {}, {})
            else:
                nome, f, par, _ = rng.choices(SC.PESI, weights=[w for *_, w in SC.PESI])[0]
                if f is SC.diniego_parziale and not self._vincoli_ok(p, {"ripiego": True}):
                    nome, f, par = "documenti", SC.documenti, {}  # senza categoria non c'è ripiego da valutare
                scelto = (nome, f, par, {}, {})
        nome, f, par, piano, _ = scelto
        if piano.get("smtp"):
            self.piani_smtp[p.codice] = list(piano["smtp"])
        if piano.get("ricevute") or piano.get("presa_in_carico"):
            self.ricevute_prossime[p.codice] = dict(piano)
        x = Pratica(self, p, nome, rng)
        gen = f(x, **par)
        self.scenari[p.codice] = Scenario(nome, gen)
        self._avanza(self.scenari[p.codice])

    def _assegna_nuove(self):
        from aco.pratiche.models import MessaggioPec

        for m in (MessaggioPec.objects.filter(direzione="uscita", tipo="richiesta", stato_pec="in_coda",
                                              pratica__stato="in_coda")
                  .select_related("pratica__ente", "pratica__campagna__categoria_versione").order_by("id")):
            if m.pratica.codice not in self.scenari:
                self._assegna(m.pratica)

    def _avanza(self, s: Scenario, stato: str | None = None):
        try:
            att = s.gen.send(None)
        except StopIteration:
            s.finito = True
            return
        ora = self.orologio.ora
        if isinstance(att, SC.Dopo):
            s.attesa = Attesa(quando=ora + att.delta)
        else:
            s.attesa = Attesa(stati=set(att.stati), scade=ora + timedelta(days=att.entro_giorni)
                              if att.entro_giorni else None)

    def _risveglia(self):
        from aco.pratiche.models import Pratica as P

        stati = dict(P.objects.values_list("codice", "stato"))
        ora = self.orologio.ora
        for codice, s in list(self.scenari.items()):
            if s.finito:
                continue
            a = s.attesa
            pronto = (a.quando is not None and ora >= a.quando) or (
                a.stati is not None and (stati.get(codice) in a.stati or (a.scade and ora >= a.scade)))
            if pronto:
                try:
                    self._avanza(s)
                except Exception as e:  # noqa: BLE001 — uno scenario rotto non ferma la demo
                    s.finito = True
                    self.nota(f"{codice}: scenario {s.nome} interrotto ({type(e).__name__}: {e})")

    # ------------------------------------------------------------ PEC: ricevute dopo l'invio
    def _dopo_invio(self, ora: datetime):
        from aco.pratiche.models import MessaggioPec

        while self.inviati:
            utente, mittente, dest, dati, codice = self.inviati.pop(0)
            msg = email.message_from_bytes(dati, policy=policy.default)
            mid, oggetto = msg["Message-ID"], str(msg["Subject"])
            m = MessaggioPec.objects.filter(message_id=mid).only("tipo").first()
            tipo_msg = m.tipo if m else "richiesta"
            piano = self.ricevute_prossime.pop(codice, {}) if tipo_msg == "richiesta" else {}
            modo = piano.get("ricevute", "normali")
            self.ora_inviata[mid] = ora
            kw = dict(msgid=mid, mittente=mittente, destinatario=dest, oggetto=oggetto, firmatario=self.firma_gestore)
            completa = utente.startswith("richieste-1")  # tipo_ricevuta delle caselle (02 § 7.1)

            def ric(tipo, dopo_s, **extra):
                quando = ora + timedelta(seconds=dopo_s)
                ident = f"opec-demo.{roma(quando):%Y%m%d%H%M%S}.{next(self.seq_pec):06d}@{G.DOMINIO_GESTORE}"
                dati_r = G.ricevuta(tipo, data=quando, identificativo=ident,
                                    originale=dati if tipo == "avvenuta-consegna" and completa else None,
                                    tipo_ricevuta="completa" if completa else "breve", **{**kw, **extra})
                self.programma(quando, lambda u=utente, d=dati_r: self.imap.caselle[u].aggiungi(d))
                return dati_r

            if modo == "non-accettazione":
                ric("non-accettazione", 3, errore="altro", errore_esteso="Allegati oltre il limite del gestore (DEMO)")
                continue
            ric("accettazione", 3)
            if piano.get("presa_in_carico"):
                ric("presa-in-carico", 20)
            if modo == "errore-consegna":
                ric("errore-consegna", 50, consegna=dest, errore="no-dest",
                    errore_esteso="5.1.1 - casella del destinatario inesistente (DEMO)")
            elif modo == "rilevazione-virus":
                ric("rilevazione-virus", 40, errore="virus", errore_esteso="virus rilevato nell'allegato (DEMO)")
            elif modo == "preavviso":
                ric("preavviso-errore-consegna", 12 * 3600, consegna=dest, errore="altro",
                    errore_esteso="consegna non ancora avvenuta dopo 12 ore (DEMO)")
                ric("avvenuta-consegna", 20 * 3600, consegna=dest)
            elif modo == "tardiva":  # oltre la lettura del giorno dopo: prima A-24H e T07, poi T32
                ric("avvenuta-consegna", 50 * 3600, consegna=dest)
            elif modo == "lenta":
                ric("avvenuta-consegna", 6 * 3600, consegna=dest)
            elif modo == "alias":
                ric("avvenuta-consegna", 35, consegna="protocollo.generale@" + dest.rpartition("@")[2])
            elif modo == "duplicata":
                d = ric("avvenuta-consegna", 35, consegna=dest)
                self.programma(ora + timedelta(seconds=90), lambda d=d, u=utente: self.imap.caselle[u].aggiungi(d))
            else:
                ric("avvenuta-consegna", 35 + self.rng.randint(0, 600), consegna=dest)

    # ------------------------------------------------------------ l'ente risponde
    def _ultimo(self, x: Pratica, tipo: str):
        from aco.pratiche.models import MessaggioPec

        return (MessaggioPec.objects.filter(pratica_id=x.id, direzione="uscita", tipo=tipo)
                .order_by("-id").first())

    def consegna_risposta(self, x: Pratica, tipo: str, destinatario: str, opz: dict):
        p = x.p
        orig = self._ultimo(x, destinatario) or self._ultimo(x, "richiesta")
        if orig is None:
            self.nota(f"{p.codice}: nessun messaggio a cui rispondere ({tipo})")
            return
        n = next(self.marcatori)
        marca = f"DEMO-R{n:05d}"
        testo, allegati, voce = self.componi(p, tipo, opz, marca, x.rng)
        if opz.get("senza_riferimenti"):  # nessun codice della pratica: resta solo il mittente (PEC-R52)
            testo = testo.replace(p.codice, "inviata il mese scorso")
        LLM.REGISTRO[f"{n:05d}"] = voce
        da = (orig.a or p.pec_destinatario).lower()
        if opz.get("alla_casella_di_invio"):
            a = orig.da
        else:
            a = self.ricezione.indirizzo
        senza = opz.get("senza_riferimenti")
        oggetto = "Riscontro alla Vostra istanza di accesso" if senza else f"Re: {orig.oggetto}"
        ora = self.orologio.ora
        dominio = da.rpartition("@")[2] or "ente.demo.invalid"
        busta = G.busta_trasporto(
            da=da, a=a, oggetto=oggetto, testo=testo, data=ora,
            identificativo=f"opec-ente.{roma(ora):%Y%m%d%H%M%S}.{next(self.seq_pec):06d}@{G.DOMINIO_ENTI}",
            message_id=f"<{marca.lower()}.{n}@{dominio}>", firmatario=self.firma_gestore,
            in_reply_to=None if senza else orig.message_id, allegati=allegati)
        self.imap.caselle[a].aggiungi(busta)
        self.risposte_inviate += 1

    def componi(self, p, tipo: str, opz: dict, marca: str, rng) -> tuple[str, list, dict]:
        """Testo, allegati e «verità» (per il LLM finto) di una risposta inventata dell'ente."""
        ente = p.ente.denominazione
        var = p.variabili or {}
        cig = [str(c) for c in (var.get("cig") or [])][:10]
        lettera = (p.campagna.codice.split("-")[1] if p.campagna_id and p.campagna.codice.startswith("ict-") else "")
        schema = self.schemi.get(lettera) if lettera in ("a", "b", "c", "d", "e") else None
        giorno = roma(self.orologio.ora).date()
        prot = f"{rng.randint(1000, 99999)}/{giorno.year}"
        firma = ("Il Responsabile del procedimento\n(firmato digitalmente — firma dimostrativa)\n\n"
                 f"[{marca} — RISPOSTA DIMOSTRATIVA: testo inventato dalla demo di Accesso Civico Online, "
                 f"non è una comunicazione di {ente}]")
        # nelle campagne pubbliche l'ente scrive anche i dati del richiedente: l'oscuramento (15) li deve togliere
        cortese = (f"alla c.a. di Giulia Demo Esempio, legale rappresentante (codice fiscale SMPGLD80A41H501X, PEC "
                   f"{self.ricezione.indirizzo})\n" if p.campagna_id and p.campagna.pubblica else "")
        apertura = (f"Spett.le Associazione,\n{cortese}in riscontro alla Vostra istanza di accesso civico {p.codice} "
                    f"(nostro prot. n. {prot} del {giorno:%d/%m/%Y}), ")
        voce = {"tipo": tipo, "citazioni": [], "motivi": [], "confidenza": 0.9}
        allegati = []
        contesto = {"prodotto": rng.choice(D.PRODOTTI), "aggiudicatario": rng.choice(
            ["Telecom Italia S.p.A. (dimostrativo)", "Almaviva S.p.A. (dimostrativo)", "Fastweb S.p.A. (dimostrativo)",
             "Engineering Ingegneria Informatica S.p.A. (dimostrativo)", "R.T.I. dimostrativo"]),
            "amministrazione": ente, "cf": p.ente.codice_fiscale, "cig": cig[0] if cig else None,
            "piano": f"PSN-{rng.randint(100, 999)}-PPdF-P1R1", "giur": rng.choice(["IT", "UE", "EXTRA-UE"])}
        if lettera == "c":
            contesto["psn_lista"] = rng.sample(D.PSN, 3)

        def doc(modello, nome, *, formato="pdf", motivo=None, righe=3):
            r = D.righe_campi(schema, rng, contesto, righe=righe) if modello != "diniego" else []
            titolo, par = D.testo_documento(modello, ente=ente, cig=cig, righe=r, rng=rng, giorno=giorno, motivo=motivo)
            if cortese and isinstance(par, list):
                par = [f"Richiedente: Associazione Hermes, legale rappresentante Giulia Demo Esempio "
                       f"({self.ricezione.indirizzo})", *par]
            if formato == "scansione":
                return nome, "application/pdf", D.pdf_scansione(titolo, par, seme=rng.randint(0, 10**6))
            if formato == "docx":
                return nome.replace(".pdf", ".docx"), \
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document", D.docx(titolo, par)
            if formato == "odt":
                return nome.replace(".pdf", ".odt"), "application/vnd.oasis.opendocument.text", D.odt(titolo, par)
            return nome, "application/pdf", D.pdf_testo(titolo, par)

        if tipo == "protocollo":
            voce.update(tipo="ricevuta_protocollo", confidenza=0.95, protocollo={"numero": prot, "data": None},
                        citazioni=[f"protocollata al n. {prot}"])
            return (f"Si comunica che la Vostra istanza {p.codice} è stata protocollata al n. {prot} in data "
                    f"{giorno:%d/%m/%Y} e assegnata all'ufficio competente.\n\n{firma}"), [], voce
        if tipo == "automatica":
            voce.update(tipo="risposta_automatica", confidenza=0.97,
                        citazioni=["messaggio generato automaticamente"])
            return ("Questo è un messaggio generato automaticamente: la casella riceve solo posta certificata e non è "
                    f"presidiata nei giorni festivi. La Sua comunicazione sarà protocollata.\n\n[{marca} — RISPOSTA "
                    "AUTOMATICA DIMOSTRATIVA, inventata dalla demo]"), [], voce
        if tipo == "garante":
            voce.update(tipo="parere_garante", confidenza=0.92, citazioni=["richiesto il parere del garante"],
                        sintesi="Comunicazione interlocutoria del RPCT: richiesto il parere del Garante (art. 5 c. 7).")
            return (f"In merito alla richiesta di riesame {p.codice} si comunica che è stato richiesto il parere del "
                    "Garante per la protezione dei dati personali ai sensi dell'art. 5, comma 7, del d.lgs. 33/2013: "
                    f"il termine per la decisione è sospeso fino al parere, per non oltre dieci giorni.\n\n{firma}"), [], voce
        if tipo in ("documenti", "rpct_accolto"):
            formato = opz.get("formato") or rng.choice(["pdf", "pdf", "pdf", "office", "p7m_zip", "eml", "scansione"]
                                                         if self.scala != "piccola" else ["pdf"])
            modelli = {"a": [("listino", "listino-prezzi.pdf"), ("capitolato", "capitolato-tecnico.pdf")],
                       "b": [("ordine", "ordinativo-fornitura.pdf"), ("contratto", "contratto-attuativo.pdf")],
                       "c": [("piano", "piano-dei-fabbisogni.pdf"), ("contratto", "contratto-di-utenza.pdf")],
                       "d": [("contratto", "contratto.pdf"), ("determina", "determina-affidamento.pdf")],
                       "e": [("determina", "determina-pnrr.pdf"), ("contratto", "contratto.pdf")]}.get(
                lettera, [("contratto", "contratto.pdf")])
            if formato == "scansione":
                allegati.append(doc(modelli[0][0], modelli[0][1], formato="scansione"))
                allegati.append(doc(modelli[-1][0], modelli[-1][1]))
            elif formato == "office":
                allegati.append(doc(modelli[0][0], modelli[0][1], formato="docx"))
                allegati.append(doc(modelli[-1][0], modelli[-1][1], formato="odt"))
                righe = [["Prodotto", "Quantità", "Prezzo unitario", "Paese dati"]] + [
                    [c["prodotto"][0], str(rng.randint(10, 900)), f"{rng.randint(5, 300)},00 €", c["prodotto"][3]]
                    for c in ({"prodotto": rng.choice(D.PRODOTTI)} for _ in range(4))]
                allegati.append(("elenco-prodotti.xlsx",
                                 "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", D.xlsx(righe)))
            elif formato == "p7m_zip":
                n1, m1, d1 = doc(*modelli[0])
                n2, m2, d2 = doc(*modelli[-1])
                interno = D.zip_file({n2 + ".p7m": D.p7m(d2, self.firma_ente), "LEGGIMI-DEMO.txt": D.MARCA.encode()})
                allegati.append(("documenti.zip", "application/zip",
                                 D.zip_file({n1 + ".p7m": D.p7m(d1, self.firma_ente), "allegati/altri.zip": interno})))
            elif formato == "eml":
                n1, m1, d1 = doc(*modelli[0])
                inoltro = G.posta_ordinaria(da=f"ufficio.contratti@{G.DOMINIO_ENTI}", a=f"protocollo@{G.DOMINIO_ENTI}",
                                            oggetto=f"Documenti per l'istanza {p.codice} (inoltro interno DEMO)",
                                            testo="Si inoltrano i documenti richiesti, per la risposta all'istanza.",
                                            data=self.orologio.ora, message_id=f"<inoltro.{marca.lower()}@demo.invalid>")
                em = email.message_from_bytes(inoltro, policy=policy.SMTP)
                em.add_attachment(d1, maintype="application", subtype="pdf", filename=n1)
                allegati.append(("inoltro-ufficio-contratti.eml", "message/rfc822", em.as_bytes(policy=policy.SMTP)))
            else:
                allegati += [doc(*mm) for mm in modelli]
            frase = "si trasmettono in allegato i documenti richiesti"
            voce.update(tipo="documenti", citazioni=[frase], proposta_errata=opz.get("proposta_errata"),
                        voci=[1, 2])
            pre = ("a seguito della Vostra richiesta di riesame, il Responsabile della prevenzione della corruzione e "
                   "della trasparenza accoglie l'istanza e " if tipo == "rpct_accolto" else
                   "ad integrazione della precedente comunicazione " if opz.get("integrazione") else "")
            return f"{apertura}{pre}{frase}, con l'oscuramento dei dati personali.\n\n{firma}", allegati, voce
        if tipo == "link":
            url = f"https://{(p.ente.sito_url or 'www.ente.demo.invalid').strip('/').replace('http://', '').replace('https://', '')}/amministrazione-trasparente/bandi-di-gara-e-contratti"
            voce.update(tipo="link", citazioni=["sono già pubblicati"], link=[{"url": url, "descrizione": "pagina"}])
            return (f"{apertura}si comunica che i documenti richiesti sono già pubblicati nella sezione Amministrazione "
                    f"trasparente al seguente indirizzo: {url}\n\n{firma}"), [], voce
        if tipo in ("diniego", "rpct_negativo"):
            motivo = opz.get("motivo") or "5bis_c2_c"
            testo_m = SC.TESTI_MOTIVI[motivo]
            n, m, d = doc("diniego", "provvedimento-diniego.pdf", motivo=f"si nega l'accesso per {testo_m}")
            if opz.get("firmato") or rng.random() < 0.3:
                n, m, d = n + ".p7m", "application/pkcs7-mime", D.p7m(d, self.firma_ente)
            allegati.append((n, m, d))
            frase = "si nega l'accesso"
            voce.update(tipo="diniego", motivi=[motivo], citazioni=[frase])
            pre = ("esaminata la richiesta di riesame, il Responsabile della prevenzione della corruzione e della "
                   "trasparenza conferma il diniego: " if tipo == "rpct_negativo" else "")
            return f"{apertura}{pre}{frase} per {testo_m}, come motivato nel provvedimento allegato.\n\n{firma}", \
                allegati, voce
        if tipo == "diniego_parziale":
            allegati.append(doc("listino" if lettera in ("a", "b") else "piano" if lettera == "c" else "contratto",
                                "elenco-servizi.pdf", righe=2))
            allegati.append(doc("diniego", "diniego-parziale.pdf", motivo="si nega l'accesso alle offerte tecniche"))
            frase = "si trasmette l'elenco dei servizi e si nega l'accesso"
            voce.update(tipo="diniego_parziale", motivi=["5bis_c2_c"], citazioni=[frase],
                        soddisfa={"elenco-servizi.pdf": "ripiego" if opz.get("ripiego_ok") else "parziale"})
            return (f"{apertura}{frase} alle offerte tecniche e ai relativi allegati per la tutela degli interessi "
                    f"economici e commerciali dell'operatore (art. 5-bis c. 2 lett. c).\n\n{firma}"), allegati, voce
        if tipo == "differimento":
            frase = "l'accesso è differito"
            voce.update(tipo="differimento", citazioni=[frase])
            return (f"{apertura}si comunica che l'accesso è differito al termine della procedura di verifica dei "
                    f"requisiti in corso, presumibilmente entro il {giorno + timedelta(days=90):%d/%m/%Y} (art. 5-bis "
                    f"c. 5).\n\n{firma}"), [], voce
        if tipo == "controinteressati":
            frase = "è stata data comunicazione ai controinteressati"
            voce.update(tipo="controinteressati", citazioni=[frase])
            return (f"{apertura}si informa che è stata data comunicazione ai controinteressati ai sensi dell'art. 5, "
                    "comma 5, del d.lgs. 33/2013 (operatori economici aggiudicatari); il termine è sospeso per dieci "
                    f"giorni dalla ricezione della comunicazione.\n\n{firma}"), [], voce
        if tipo in ("chiarimenti", "identificazione"):
            frase = ("si chiede di inviare copia del documento di identità" if tipo == "identificazione"
                     else "si chiede di precisare i contratti")
            voce.update(tipo="chiarimenti", citazioni=[frase])
            return (f"{apertura}{frase} " + ("del legale rappresentante in corso di validità e l'atto che ne attesta "
                                              "i poteri." if tipo == "identificazione" else
                                              "di interesse indicando i CIG e il periodo, perché la richiesta così "
                                              "formulata riguarda un numero indeterminato di atti.") + f"\n\n{firma}"), [], voce
        if tipo == "incompetenza":
            frase = "questa amministrazione non è competente"
            voce.update(tipo="incompetenza", citazioni=[frase], ufficio_competente_indicato="ente aggregatore regionale")
            return (f"{apertura}si comunica che questa amministrazione non è competente: i contratti sono stati "
                    f"stipulati dall'ente aggregatore regionale, al quale si consiglia di rivolgersi.\n\n{firma}"), [], voce
        if tipo == "pagamento":
            frase = "costi di riproduzione"
            voce.update(tipo="richiesta_pagamento", citazioni=[frase], importo_richiesto_eur=18.5)
            return (f"{apertura}si comunica che il rilascio delle copie è subordinato al rimborso dei costi di "
                    "riproduzione su supporto, pari a 18,50 euro, da versare con pagoPA (avviso dimostrativo, non "
                    f"pagare).\n\n{firma}"), [], voce
        raise ValueError(f"tipo di risposta sconosciuto: {tipo}")

    # ------------------------------------------------------------ la persona conferma
    def conferma(self, x: Pratica, tipo: str, motivi: list, dettagli: bool) -> bool:
        from aco.pratiche.models import MessaggioPec, Revisione
        from aco.risposte import interpreta

        rev = (Revisione.objects.filter(pratica_id=x.id, tipo="interpretazione", messaggio__isnull=False)
               .exclude(stato="chiusa").order_by("-id").first())
        m = MessaggioPec.objects.get(id=rev.messaggio_id) if rev else None
        if m is None or not m.interpretazioni.exists():
            return False
        dati = {"tipo": tipo, "motivi_diniego": motivi}
        det = None
        if dettagli:
            det = {"sospensione_inizio": roma(self.orologio.ora).date().isoformat()}
        try:
            interpreta.conferma(m, self.utente, dati=dati, dettagli=det)
        except Exception as e:  # noqa: BLE001
            self.nota(f"{x.codice}: conferma {tipo} non riuscita ({type(e).__name__}: {e})")
            return True
        return True

    # ------------------------------------------------------------ simulazione
    def _consegna_dovute(self, fino: datetime):
        while self.coda and self.coda[0][0] <= fino:
            quando, _, azione = heapq.heappop(self.coda)
            if quando > self.orologio.ora:
                self.orologio.imposta(quando)
            azione()

    def _invii(self, t: datetime) -> datetime:
        from django.db.models import Q

        from aco.pec import invio
        from aco.pratiche.models import MessaggioPec

        ora = t
        limite = t + timedelta(minutes=80)
        for _ in range(150):
            self.orologio.imposta(max(ora, self.orologio.ora))
            ora = self.orologio.ora
            self._assegna_nuove()
            stat = invio.invia_tutte(ora=ora)
            self._dopo_invio(ora)
            inviati = sum(s["inviati"] + s["errori"] for s in stat.values())
            coda = (MessaggioPec.objects.filter(direzione="uscita", stato_pec="in_coda", richiede_revisione=False)
                    .exclude(pratica__stato="annullata"))
            nuovi = coda.filter(Q(smtp_iniziato_il__isnull=True) | Q(prossimo_tentativo_il__lte=ora)).exists()
            al_minuto = any((s.get("motivo_stop") or "").startswith("limite per minuto") for s in stat.values())
            if nuovi and (inviati or al_minuto):
                ora += timedelta(minutes=1)
                continue
            # ritentativi dopo un 4xx (PEC-R18: 5 e 15 minuti) dentro il giro: si aspetta il primo
            prossimo = (coda.filter(prossimo_tentativo_il__gt=ora, prossimo_tentativo_il__lte=limite)
                        .order_by("prossimo_tentativo_il").values_list("prossimo_tentativo_il", flat=True).first())
            if prossimo is None:
                break
            ora = prossimo
        return ora

    def _eventi_del_giorno(self, giorno: int):
        """Eventi di calendario delle caselle (pausa del gestore, credenziali, UIDVALIDITY) e ripresa delle campagne."""
        from aco.campagne import servizi as S
        from aco.pec import caselle
        from aco.pratiche.models import Campagna, CasellaPec

        ora = self.orologio.ora
        for c in self.da_avviare.pop(giorno, []):  # approvata → in_invio (04 § 7): la campagna del mese
            S.avvia(c, attore=self.attore)
        if giorno == 9:  # 421 del gestore: pausa per limite (PEC-R18c), ripresa graduale
            u = "richieste-2@" + DOMINIO
            self.piano_casella[u] = {self.conteggio_casella.get(u, 0) + 2:
                                     "421 4.7.0 Too many messages: rate limit exceeded, try again later (DEMO)"}
        if giorno == 23:  # credenziali cambiate: casella sospesa, ridistribuzione sul pool (02 § 4.2, SCH-R43)
            self.smtp.credenziali["richieste-3@" + DOMINIO] = "password-cambiata"
        if giorno == 26:
            self.smtp.credenziali["richieste-3@" + DOMINIO] = PASSWORD_PEC
            c = CasellaPec.objects.get(indirizzo="richieste-3@" + DOMINIO)
            if c.stato == "sospesa":
                caselle.cambia_stato(c, "attiva", None, attore=self.attore, dettaglio="password aggiornata (DEMO)")
        if giorno == 40:  # il gestore cambia UIDVALIDITY della casella di ricezione (PEC-R24c)
            self.imap.caselle[self.ricezione.indirizzo].uidvalidity += 1
        for c in CasellaPec.objects.filter(stato="sospesa", motivo_sospensione="errori_smtp"):
            caselle.cambia_stato(c, "attiva", None, attore=self.attore, dettaglio="ripresa dopo gli errori (DEMO)")
        for c in Campagna.objects.filter(stato="sospesa"):
            prima = self.ripresa_campagne.setdefault(c.id, ora)
            if ora - prima >= timedelta(days=3):
                S.avvia(c, attore=self.attore, nota="DEMO: verificati i dinieghi per irragionevolezza, la richiesta "
                                                     "resta mirata; si riprende con la rampa precedente")
                self.ripresa_campagne.pop(c.id, None)
        if giorno % 7 == 6:  # riesame in blocco delle mancate risposte (D-05, WF-R09), una volta a settimana
            from aco.pratiche import seguiti
            from aco.pratiche.models import Pratica as P

            silenzi = [p for p in seguiti.silenzi_da_riesaminare(P.objects.all())
                       if (s := self.scenari.get(p.codice)) and "blocco" in s.nome]
            if silenzi:
                seguiti.riesame_in_blocco(silenzi, attore=self.attore, ora=ora)
        if giorno % 7 == 3:  # decisioni sulle estrazioni proposte (20): la persona ne conferma o scarta alcune
            from aco.pratiche.models import Estrazione
            from aco.risposte import estrai

            for i, x in enumerate(Estrazione.objects.filter(stato="proposta").order_by("id")[:40]):
                if i % 5 == 4:
                    continue  # alcune restano da decidere
                self.prova(lambda x=x, i=i: estrai.decidi(x, self.utente, "scarta" if i % 7 == 0 else "conferma",
                                                          nota="DEMO: verificata sul documento"), "estrazione")
        if giorno == 3:  # LIM-R01: seconda richiesta allo stesso ente entro 7 giorni, lo slot la rinvia (invio.rinviato)
            from aco.pratiche.models import SlotInvio

            s = SlotInvio.objects.select_related("ente").order_by("id").first()
            if s is not None:
                self.pratica_manuale(s.ente, scenario="documenti", nota="seconda richiesta allo stesso ente: rinviata "
                                                                       "dallo slot per ente (LIM-R01)")
        if giorno in (12, 15, 18, 31):
            self._posta_estranea(giorno)
        if giorno in (13, 16, 19):
            self._smista_posta()
        if giorno % 7 == 5:
            self._decidi_anomalie()
        if giorno % 7 == 4:
            self._decidi_pubblicazioni()

    def _smista_posta(self):
        """La persona decide la posta estranea arrivata (01 PEC-R04, PEC-R05): ricevuta orfana estranea, newsletter e
        PEC di terzi estranee. La busta di anomalia del giorno 31 resta in coda, da vedere."""
        from aco.pec import smistamento
        from aco.pratiche.models import Revisione

        for r in Revisione.objects.filter(tipo__in=("ricevuta_orfana", "messaggio_non_collegato"),
                                          pratica__isnull=True).exclude(stato="chiusa").order_by("id"):
            if r.tipo == "ricevuta_orfana":
                self.prova(lambda r=r: smistamento.ricevuta(r, "estranea", attore=self.attore,
                                                            nota="DEMO: messaggio non inviato da ACO"), "orfana")
            else:
                self.prova(lambda r=r: smistamento.estraneo(r.messaggio, attore=self.attore,
                                                            nota="DEMO: posta estranea alle pratiche"), "estraneo")

    def _decidi_anomalie(self):
        """Anomalie PEC (02 § 10): la persona valuta la consegna ad alias (A-DEST) e prende visione delle altre;
        una su tre resta aperta per la visita guidata."""
        from aco.pratiche import revisioni
        from aco.pratiche.models import Revisione

        for i, r in enumerate(Revisione.objects.filter(tipo="pec_anomalia").exclude(stato="chiusa").order_by("id")):
            if i % 3 == 2:
                continue
            self.prova(lambda r=r: revisioni.chiudi(r, "consegna_valida" if r.motivo.startswith("A-DEST")
                                                    else "presa_visione", attore=self.attore,
                                                    nota="DEMO: verificata dalla persona"), "anomalia")

    def _decidi_pubblicazioni(self):
        """Pubblicazione con oscuramento (15 § 6): la persona pubblica le copie oscurate riuscite, ripete una volta
        con una parola in più e lascia private quelle non pubblicabili; qualcuna resta da decidere."""
        from aco.risposte import pubblica

        for i, d in enumerate(pubblica.da_rivedere(self.utente)):
            if i % 5 == 4:
                continue  # resta nella coda «Pubblicazione»
            if d.oscuramento == "proposto" and i % 5 == 1 and not (d.oscuramenti or {}).get("aggiunte"):
                self.prova(lambda d=d: pubblica.ripeti(d, self.utente, ["Responsabile del procedimento"]), "ripeti")
            elif d.oscuramento == "proposto" and i % 5 == 3:
                self.prova(lambda d=d: pubblica.scarta(d, self.utente, nota="DEMO: contiene nomi di terzi da "
                                                                            "oscurare a mano"), "scarta")
            elif d.oscuramento == "proposto":
                self.prova(lambda d=d: pubblica.approva(d, self.utente), "pubblica")
            else:
                self.prova(lambda d=d: pubblica.scarta(d, self.utente, nota="DEMO: non pubblicabile senza "
                                                                            "oscuramento a mano"), "scarta")

    def _posta_estranea(self, giorno: int):
        """Posta che non riguarda nessuna pratica (02 § 9): newsletter, PEC di terzi, ricevuta orfana, busta di
        anomalia (messaggio non PEC arrivato su una casella PEC)."""
        ora = self.orologio.ora
        n = next(self.seq_pec)
        dest = self.ricezione.indirizzo
        if giorno == 12:
            dati = G.posta_ordinaria(da="notizie@newsletter.demo.invalid", a=dest, data=ora,
                                     oggetto="Newsletter: novità sul cloud per la PA (DEMO)",
                                     testo="Messaggio pubblicitario inventato per la demo: posta estranea alle pratiche.",
                                     message_id=f"<newsletter.{n}@newsletter.demo.invalid>")
        elif giorno == 18:
            dati = G.busta_trasporto(da="commerciale@pec.fornitore.demo.invalid", a=dest, data=ora,
                                     oggetto="Proposta di servizi di conservazione digitale (DEMO)",
                                     testo="PEC di un fornitore che non risponde a nessuna richiesta (inventata).",
                                     identificativo=f"opec-terzi.{n:06d}@{G.DOMINIO_GESTORE}",
                                     message_id=f"<terzi.{n}@pec.fornitore.demo.invalid>", firmatario=self.firma_gestore)
        elif giorno == 15:
            dest = "richieste-1@" + DOMINIO
            dati = G.ricevuta("accettazione", msgid=f"<sconosciuto.{n}@{DOMINIO}>", mittente=dest,
                              destinatario="protocollo@pec.ente.demo.invalid", oggetto="Messaggio non inviato da ACO",
                              data=ora, identificativo=f"opec-orfana.{n:06d}@{G.DOMINIO_GESTORE}",
                              firmatario=self.firma_gestore)
        else:
            dati = G.busta_trasporto(da="utente.esterno@posta.demo.invalid", a=dest, data=ora, trasporto="errore",
                                     oggetto="Informazioni (messaggio non certificato, DEMO)",
                                     testo="Messaggio di posta ordinaria recapitato a una casella PEC (busta di anomalia).",
                                     identificativo=f"opec-anomalia.{n:06d}@{G.DOMINIO_GESTORE}",
                                     message_id=f"<anomalia.{n}@posta.demo.invalid>", firmatario=self.firma_gestore)
        self.imap.caselle[dest].aggiungi(dati)

    def _simula(self):
        from aco.campagne import servizi as S
        from aco.pec import anomalie, ricezione, taratura
        from aco.pratiche import termini
        from aco.risposte import interpreta

        self.risposte_inviate = 0
        descrivi = None
        try:
            from aco.risposte import descrivi
        except ImportError:
            pass
        giorni = self.cfg["giorni"]
        self.stampa(f"Simulazione di {giorni} giorni dal {INIZIO:%d/%m/%Y} …")
        for g in range(giorni):
            giorno = (INIZIO + timedelta(days=g)).date()
            for i, h in enumerate(self.cfg["ore"]):
                t = datetime(giorno.year, giorno.month, giorno.day, h, self.rng.randint(0, 20), tzinfo=ROMA)
                t = t.astimezone(timezone.utc)
                self._consegna_dovute(t)
                self.orologio.imposta(max(t, self.orologio.ora))
                if i == 0:
                    taratura.controlla_tutte(ora=self.orologio.ora)
                    self._eventi_del_giorno(g)
                if i in (1, len(self.cfg["ore"]) // 2 + 1):  # due giri dello scheduler al giorno bastano
                    S.giro(ora=self.orologio.ora, per_giro=120, rng=self.rng)
                fine = self._invii(self.orologio.ora) + timedelta(minutes=3)
                self._consegna_dovute(fine)
                self.orologio.imposta(max(fine, self.orologio.ora))
                self._leggi(tutte=(i == 0))
                interpreta.interpreta_tutti(limite=500)
                if descrivi is not None and hasattr(descrivi, "descrivi_tutti"):
                    self.prova(descrivi.descrivi_tutti, "descrivi")
                self._risveglia()
                termini.controlla(ora=self.orologio.ora)
                anomalie.controlla(ora=self.orologio.ora)
                S.controlla_tutte(ora=self.orologio.ora)
            if g % 15 == 14:
                self.stampa(f"  giorno {g + 1}/{giorni}: {self._conteggio()}")

    def _leggi(self, *, tutte: bool):
        """Lettura IMAP delle caselle con posta nuova (tutte una volta al giorno: A-24H usa l'ultima lettura)."""
        from aco.pec import ricezione
        from aco.pratiche.models import CasellaPec

        visti = getattr(self, "_visti", {})
        for c in CasellaPec.objects.exclude(stato="dismessa").order_by("id"):
            n = len(self.imap.caselle[c.indirizzo].messaggi)
            if (tutte or visti.get(c.id) != n) and ricezione.leggibile(c):
                ricezione.leggi_casella(c, ora=self.orologio.ora)
                visti[c.id] = n
        self._visti = visti

    def _conteggio(self) -> str:
        from aco.pratiche.models import MessaggioPec, Pratica as P, RicevutaPec

        return (f"{P.objects.count()} pratiche, {MessaggioPec.objects.filter(direzione='uscita').count()} PEC inviate, "
                f"{MessaggioPec.objects.filter(direzione='entrata').count()} ricevute dagli enti, "
                f"{RicevutaPec.objects.count()} ricevute dei gestori")

    # ------------------------------------------------------------ fine
    def _vetrina(self) -> dict:
        """Per ogni scenario fino a tre pratiche con il loro stato finale: la visita guidata parte da qui."""
        from aco.pratiche.models import Pratica as P

        stati = dict(P.objects.values_list("codice", "stato"))
        v: dict[str, list] = {}
        for codice, s in self.scenari.items():
            if len(v.setdefault(s.nome, [])) < 3:
                v[s.nome].append(f"{codice} ({stati.get(codice)})")
        return dict(sorted(v.items()))

    def _fine(self):
        from aco.api import token, webhook
        from aco.pec import trasporto
        from aco.pratiche.models import CasellaPec

        ora = self.orologio.ora
        self.tokens = {"api": token.crea(self.utente, "demo-api (DEMO)", giorni=365, ambiti=("api",)),
                       "mcp": token.crea(self.utente, "demo-mcp (DEMO)", giorni=365, ambiti=("mcp",))}
        c = self.campagne.get("ict-c-psn-progetti") or next(iter(self.campagne.values()))
        w, segreto = webhook.crea(c, self.utente, "https://webhook.consumatore.demo.invalid/aco/eventi")
        webhook.accoda()  # consegne in attesa: mai spedite (dominio .invalid, DEMO-R09)
        # caselle mai collegate a server veri: dopo la demo gli host sono non instradabili (RFC 2606)
        for cas in CasellaPec.objects.all():
            CasellaPec.objects.filter(id=cas.id).update(smtp_host="smtp." + DOMINIO, imap_host="imap." + DOMINIO,
                                                        smtp_porta=465, imap_porta=993)
        trasporto.contesto_ssl = self._contesto_prima
        from aco.demo import copertura

        self.rapporto = {
            "formato": "aco.demo/1", "scala": self.scala, "seme": self.seme, "inizio": INIZIO.isoformat(),
            "fine": roma(ora).isoformat(), "enti_campagne": len(self.enti_scala),
            "credenziali": {"utente": UTENTE[:2], "amministratore": AMMINISTRATORE[:2], "token_api": self.tokens["api"],
                            "token_mcp": self.tokens["mcp"], "webhook_segreto": segreto},
            "conteggi": copertura.conteggi(), "copertura": copertura.copertura(),
            "vetrina": self._vetrina(), "segnalazioni_anac_preparate": self.segnalazioni,
            "risposte_inventate": self.risposte_inviate, "chiamate_llm_finto": dict(LLM.CHIAMATE),
            "connessioni_bloccate": list(self.rete.tentativi), "note": self.note[-200:],
            "fonti": json.loads((DATI / "FONTI.json").read_text(encoding="utf-8")),
        }
