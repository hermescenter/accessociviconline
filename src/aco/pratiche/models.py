# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tabelle di dominio di 01 § 5.1-5.9 e § 6 (richiedenti, caselle PEC, recapiti, template,
campagne, pratiche, messaggi e ricevute PEC, scadenze, documenti ricevuti, slot di invio).

Lo schema SQL di 01 è la fonte di verità: nomi di tabelle e colonne uguali (db_table,
db_column), enum come CHECK, indici con i nomi di 01. Le FK non hanno l'indice automatico
di Django (db_index=False): gli indici sono solo quelli di 01. I trigger stanno nella
migrazione 0002 (RunSQL), generati in parte da ``transizioni.py``.
Fuori da qui, per ora: 01 § 5.10-5.12 (LLM, ANAC, API/Telegram) e le tabelle di 10,
che arrivano con le milestone che le usano (index § 5).
"""
from django.db import models
from django.db.models import ExpressionWrapper, Q
from django.db.models.expressions import RawSQL

from aco.pratiche.transizioni import ESITI, STATI

P = models.PROTECT


def _fk(modello, *, null=False, related_name="+", **kw):
    return models.ForeignKey(modello, on_delete=P, null=null, blank=null, db_index=False,
                             related_name=related_name, **kw)


def _blob(colonna: str, *, null=True):
    return _fk("aco_core.Blob", null=null, db_column=colonna)


def _in(campo: str, valori, nome: str, *, null=False) -> models.CheckConstraint:
    q = Q(**{f"{campo}__in": list(valori)})
    if null:
        q |= Q(**{f"{campo}__isnull": True})
    return models.CheckConstraint(condition=q, name=nome)


# ---------------------------------------------------------------- 5.1 utenti e richiedenti

class RuoloUtente(models.Model):
    utente = _fk("aco_core.Utente", related_name="ruoli")
    ruolo = models.TextField()

    class Meta:
        db_table = "ruolo_utente"
        constraints = [
            _in("ruolo", ["utente", "amministratore"], "ruolo_utente_ruolo"),
            models.UniqueConstraint(fields=["utente", "ruolo"], name="ux_ruolo_utente"),
        ]


_RICHIEDENTE_TIPI = ["persona_fisica", "persona_giuridica"]

class Richiedente(models.Model):
    TIPI = _RICHIEDENTE_TIPI
    utente = _fk("aco_core.Utente", related_name="richiedenti")
    tipo = models.TextField()
    denominazione = models.TextField()
    codice_fiscale = models.TextField(unique=True)  # in chiaro (decisione J, UTE-R01)
    dati_personali = models.JSONField(null=True, blank=True)
    nome_pubblico = models.TextField(null=True, blank=True)
    creato_il = models.DateTimeField()

    class Meta:
        db_table = "richiedente"
        constraints = [_in("tipo", _RICHIEDENTE_TIPI, "richiedente_tipo")]


class Rappresentanza(models.Model):
    persona_fisica = _fk(Richiedente, related_name="rappresenta")
    persona_giuridica = _fk(Richiedente, related_name="rappresentanti")
    rapporto = models.TextField()
    documento_blob = _blob("documento_blob")
    valido_dal = models.DateField()
    valido_al = models.DateField(null=True, blank=True)

    class Meta:
        db_table = "rappresentanza"
        constraints = [
            _in("rapporto", ["legale_rappresentante", "delegato", "socio", "dipendente"],
                "rappresentanza_rapporto"),
            models.CheckConstraint(condition=~Q(persona_fisica=models.F("persona_giuridica")),
                                   name="rappresentanza_distinti"),
        ]


class DocumentoRichiedente(models.Model):
    richiedente = _fk(Richiedente, related_name="documenti")
    tipo = models.TextField()
    blob = _blob("blob_sha256", null=False)
    scade_il = models.DateField(null=True, blank=True)
    caricato_il = models.DateTimeField()

    class Meta:
        db_table = "documento_richiedente"
        constraints = [_in("tipo", ["carta_identita", "passaporto", "patente", "delega", "visura"],
                           "documento_richiedente_tipo")]


class FirmaAutografa(models.Model):
    """RICH-R20..R23 (14 FIR-R10)."""
    richiedente = _fk(Richiedente, related_name="firme")
    blob = _blob("blob_sha256")
    sha256_png = models.TextField()
    colore = models.TextField(default="blu")
    soglia = models.IntegerField()
    origine = models.TextField(default="foto")  # 14 FIR-R10, § 3.9
    font = models.TextField(null=True, blank=True)
    seme = models.IntegerField(null=True, blank=True)
    creata_il = models.DateTimeField()
    confermata_il = models.DateTimeField(null=True, blank=True)
    revocata_il = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "firma_autografa"
        constraints = [
            _in("colore", ["nero", "blu"], "firma_colore"),
            _in("origine", ["foto", "generata", "disegnata"], "firma_origine"),
            models.UniqueConstraint(fields=["richiedente"], condition=Q(revocata_il__isnull=True),
                                    name="firma_attiva_unica"),
        ]


# ---------------------------------------------------------------- 5.2 caselle PEC

_CASELLAPEC_TLS = ["ssl", "starttls"]

class CasellaPec(models.Model):
    """Casella configurata come un normale programma di posta (decisioni H e I)."""
    TLS = _CASELLAPEC_TLS
    richiedente = _fk(Richiedente, related_name="caselle")
    indirizzo = models.TextField(unique=True, db_collation="NOCASE")
    smtp_host = models.TextField()
    smtp_porta = models.IntegerField(default=465)
    smtp_tls = models.TextField(default="ssl")
    imap_host = models.TextField()
    imap_porta = models.IntegerField(default=993)
    imap_tls = models.TextField(default="ssl")
    utente = models.TextField()
    smtp_utente = models.TextField(null=True, blank=True)
    imap_utente = models.TextField(null=True, blank=True)
    password = models.TextField()  # in chiaro, protetta dai permessi di dati.db (decisione J)
    preset = models.TextField(null=True, blank=True)
    cartelle = models.JSONField(null=True, blank=True)
    e_domicilio_digitale = models.BooleanField(default=False)
    # default dell'istanza per un gestore sconosciuto (02 PEC-R05b; docs/analisi/limiti-gestori-pec.md): sotto i limiti
    # pubblicati più stretti delle caselle ordinarie (6 al minuto Legalmail, 200 al giorno Postecertifica Base)
    max_per_minuto = models.IntegerField(null=True, blank=True, default=5)
    max_per_ora = models.IntegerField(null=True, blank=True, default=60)
    max_per_giorno = models.IntegerField(default=150)
    pausa_fino_a = models.DateTimeField(null=True, blank=True)
    limite_dimensione_mb = models.IntegerField(default=30)
    tipo_ricevuta = models.TextField(default="completa")
    stato = models.TextField(default="attiva")
    motivo_sospensione = models.TextField(null=True, blank=True)
    ultimo_imap_uid = models.IntegerField(null=True, blank=True)
    ultimo_imap_uidvalidity = models.IntegerField(null=True, blank=True)
    ultima_lettura_imap_il = models.DateTimeField(null=True, blank=True)
    pause_consecutive = models.IntegerField(default=0)
    verificata_il = models.DateTimeField(null=True, blank=True)
    # 02 PEC-R03f (decisione di Fabio del 2/12/2026): invio, ricezione o entrambi (default, come prima)
    ruolo = models.TextField(default="invio_ricezione")
    # 02 PEC-R05d: taratura prudente dei limiti (JSON, NULL = mai tarata), aco.pec.taratura
    taratura = models.JSONField(null=True, blank=True)

    RUOLI = ("invio", "ricezione", "invio_ricezione")

    @property
    def invia(self) -> bool:
        return self.ruolo in ("invio", "invio_ricezione")

    @property
    def riceve(self) -> bool:
        return self.ruolo in ("ricezione", "invio_ricezione")

    class Meta:
        db_table = "casella_pec"
        constraints = [
            _in("smtp_tls", _CASELLAPEC_TLS, "casella_smtp_tls"),
            _in("imap_tls", _CASELLAPEC_TLS, "casella_imap_tls"),
            models.CheckConstraint(condition=Q(max_per_minuto__isnull=True) | Q(max_per_minuto__gt=0),
                                   name="casella_max_minuto"),
            models.CheckConstraint(condition=Q(max_per_ora__isnull=True) | Q(max_per_ora__gt=0),
                                   name="casella_max_ora"),
            models.CheckConstraint(condition=Q(max_per_giorno__gt=0), name="casella_max_giorno"),
            _in("tipo_ricevuta", ["completa", "breve", "sintetica"], "casella_tipo_ricevuta"),
            _in("stato", ["attiva", "sospesa", "dismessa"], "casella_stato"),
            _in("motivo_sospensione", ["credenziali", "errori_smtp", "limite_fornitore", "manuale"],
                "casella_motivo_sospensione", null=True),
            _in("ruolo", ["invio", "ricezione", "invio_ricezione"], "casella_ruolo"),
        ]


# ---------------------------------------------------------------- 5.3 recapiti degli enti

_ENTERECAPITO_RUOLI = ["ufficio_accesso_civico", "ufficio_indicato_at", "urp", "rpct", "protocollo",
    "titolare_potere_sostitutivo", "difensore_civico"]

class EnteRecapito(models.Model):
    RUOLI = _ENTERECAPITO_RUOLI
    ente = _fk("aco_enti.Ente", related_name="recapiti")
    ruolo = models.TextField()
    nome = models.TextField(null=True, blank=True)
    pec = models.TextField(null=True, blank=True, db_collation="NOCASE")
    email = models.TextField(null=True, blank=True)
    fonte_url = models.TextField(null=True, blank=True)
    fonte_blob = _blob("fonte_blob")
    modulo_blob = _blob("modulo_blob")
    osservato_il = models.DateTimeField()
    valido = models.BooleanField(default=True)

    class Meta:
        db_table = "ente_recapito"
        constraints = [_in("ruolo", _ENTERECAPITO_RUOLI, "ente_recapito_ruolo")]
        indexes = [models.Index(fields=["ente", "ruolo", "valido"], name="ix_ente_recapito")]


# ---------------------------------------------------------------- 5.4 template

_TEMPLATE_TIPI = ["richiesta_generalizzato", "richiesta_semplice", "sollecito", "riesame",
    "istanza_potere_sostitutivo", "riformulazione", "segnalazione_anac"]

class Template(models.Model):
    TIPI = _TEMPLATE_TIPI
    codice = models.TextField(unique=True)
    tipo = models.TextField()

    class Meta:
        db_table = "template"
        constraints = [_in("tipo", _TEMPLATE_TIPI, "template_tipo")]


class TemplateVersione(models.Model):
    template = _fk(Template, related_name="versioni")
    versione = models.IntegerField()
    corpo_blob = _blob("corpo_blob", null=False)
    schema_variabili = models.JSONField()
    max_documenti = models.IntegerField(default=5)
    approvato_da = _fk("aco_core.Utente", null=True, db_column="approvato_da")
    approvato_il = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "template_versione"
        constraints = [
            models.CheckConstraint(condition=Q(versione__gt=0), name="template_versione_positiva"),
            models.CheckConstraint(condition=Q(max_documenti__gte=1, max_documenti__lte=5),
                                   name="template_max_documenti"),
            models.UniqueConstraint(fields=["template", "versione"], name="ux_template_versione"),
        ]


# ---------------------------------------------------------------- 5.4bis categorie di richiesta (17)

class CategoriaRichiesta(models.Model):
    """Blocco di categoria riusabile del modello di richiesta (17 CAT-R01): codice stabile, versioni immutabili."""
    codice = models.TextField(unique=True)
    creata_da = _fk("aco_core.Utente", null=True, db_column="creata_da")
    creata_il = models.DateTimeField()

    class Meta:
        db_table = "categoria_richiesta"
        constraints = [models.CheckConstraint(condition=ExpressionWrapper(
            RawSQL("codice NOT GLOB '*[^a-z0-9-]*' AND length(codice) BETWEEN 3 AND 60", []),
            output_field=models.BooleanField()), name="categoria_richiesta_codice")]

    def __str__(self):
        return self.codice


class CategoriaRichiestaVersione(models.Model):
    """Documento ``aco.categoria-richiesta/1`` (17 § 3) con il suo sha256; mai modificato (CAT-R03)."""
    categoria = _fk(CategoriaRichiesta, related_name="versioni")
    versione = models.IntegerField()
    dati = models.JSONField()
    sha256 = models.TextField()
    creata_da = _fk("aco_core.Utente", null=True, db_column="creata_da")
    creata_il = models.DateTimeField()

    class Meta:
        db_table = "categoria_richiesta_versione"
        constraints = [
            models.CheckConstraint(condition=Q(versione__gt=0), name="categoria_versione_positiva"),
            models.UniqueConstraint(fields=["categoria", "versione"], name="ux_categoria_versione"),
        ]

    def __str__(self):
        return f"{self.categoria.codice} v{self.versione}"


# ---------------------------------------------------------------- 5.5 campagne

_CAMPAGNA_STATI = ["bozza", "prova_a_secco", "approvata", "in_invio", "sospesa", "completata", "archiviata"]

class Campagna(models.Model):
    STATI = _CAMPAGNA_STATI
    codice = models.TextField(unique=True)
    ident_esterno = models.TextField(unique=True, null=True, blank=True)
    titolo = models.TextField()
    descrizione = models.TextField(null=True, blank=True)
    pubblica = models.BooleanField()
    stato = models.TextField(default="bozza")
    creata_da = _fk("aco_core.Utente", db_column="creata_da", related_name="campagne")
    richiedente = _fk(Richiedente)
    casella = _fk(CasellaPec)  # casella di invio principale (la prima del pool, 04 CAM-R03b)
    # 04 CAM-R03c: domicilio digitale per le risposte (NULL = la casella di invio della pratica, come prima)
    casella_ricezione = _fk(CasellaPec, null=True)
    template_versione = _fk(TemplateVersione)
    categoria_versione = _fk(CategoriaRichiestaVersione, null=True)  # 17 CAT-R10, facoltativa
    limiti = models.JSONField()
    telegram_canale = models.TextField(null=True, blank=True)
    report_url = models.TextField(null=True, blank=True)
    creata_il = models.DateTimeField()
    approvata_il = models.DateTimeField(null=True, blank=True)
    motivo_sospensione = models.TextField(null=True, blank=True)

    class Meta:
        db_table = "campagna"
        constraints = [
            # GLOB come in 01 (REGEXP in SQLite esiste solo dentro Django)
            models.CheckConstraint(condition=ExpressionWrapper(
                RawSQL("codice NOT GLOB '*[^a-z0-9-]*' AND length(codice) BETWEEN 3 AND 60", []),
                output_field=models.BooleanField()), name="campagna_codice"),
            _in("stato", _CAMPAGNA_STATI, "campagna_stato"),
        ]


class CampagnaCasella(models.Model):
    """04 CAM-R03b: caselle di invio in più della campagna (pool); la principale è ``campagna.casella``."""
    campagna = _fk(Campagna, related_name="pool")
    casella = _fk(CasellaPec)
    aggiunta_il = models.DateTimeField()

    class Meta:
        db_table = "campagna_casella"
        constraints = [models.UniqueConstraint(fields=["campagna", "casella"], name="ux_campagna_casella")]


_CAMPAGNARIGA_ESITI = ["ok", "ente_sconosciuto", "variabili_non_valide", "duplicata", "ente_inattivo", "ente_senza_pec"]

class CampagnaRiga(models.Model):
    ESITI = _CAMPAGNARIGA_ESITI
    campagna = _fk(Campagna, related_name="righe")
    numero_riga = models.IntegerField()
    ente = _fk("aco_enti.Ente", null=True)
    codice_ipa_origine = models.TextField()
    variabili = models.JSONField()
    esito_validazione = models.TextField()
    pratica = models.OneToOneField("Pratica", on_delete=P, null=True, blank=True, related_name="riga")

    class Meta:
        db_table = "campagna_riga"
        constraints = [
            _in("esito_validazione", _CAMPAGNARIGA_ESITI, "campagna_riga_esito"),
            models.UniqueConstraint(fields=["campagna", "numero_riga"], name="ux_campagna_riga_numero"),
            models.UniqueConstraint(fields=["campagna", "ente"], condition=Q(esito_validazione="ok"),
                                    name="ux_campagna_riga_ente_ok"),
        ]
        indexes = [models.Index(fields=["campagna", "ente"], name="ix_campagna_riga_ente")]


# ---------------------------------------------------------------- 5.6 pratiche

_STATI_CON_CONSEGNA = ["consegnata", "in_attesa_risposta", "sospesa_controinteressati", "sollecitata",
                       "riesame_da_decidere", "riesame_inviato", "potere_sostitutivo", "difensore_civico",
                       "escalation_da_decidere"]



class Pratica(models.Model):
    """Due assi: stato ed esito (03 § 3). Lo stato cambia solo con transizioni.transita (PRA-R01)."""
    codice = models.TextField(unique=True)
    campagna = _fk(Campagna, null=True, related_name="pratiche")
    ente = _fk("aco_enti.Ente", related_name="pratiche")
    richiedente = _fk(Richiedente, related_name="pratiche")
    casella = _fk(CasellaPec)
    template_versione = _fk(TemplateVersione)
    tipo_accesso = models.TextField()
    oggetto = models.TextField()
    variabili = models.JSONField()
    recapito = _fk(EnteRecapito, null=True)
    pec_destinatario = models.TextField(db_collation="NOCASE")
    motivo_instradamento = models.TextField()
    pdf_blob = _blob("pdf_blob")
    stato = models.TextField(default="bozza")
    esito = models.TextField(null=True, blank=True)
    esito_parziale = models.TextField(null=True, blank=True)
    stato_precedente = models.TextField(null=True, blank=True)
    richiede_revisione = models.BooleanField(default=False)
    data_consegna = models.DateTimeField(null=True, blank=True)
    creata_il = models.DateTimeField()
    chiusa_il = models.DateTimeField(null=True, blank=True)
    # T27 (03 WF-R43): la pratica è entrata in una segnalazione ANAC (preparata, mai inviata in automatico)
    segnalata_anac = models.BooleanField(default=False)
    segnalazione_riferimento = models.TextField(null=True, blank=True)

    class Meta:
        db_table = "pratica"
        constraints = [
            _in("tipo_accesso", ["generalizzato", "semplice"], "pratica_tipo_accesso"),
            _in("stato", STATI, "pratica_stato"),
            _in("esito", ESITI, "pratica_esito", null=True),
            models.CheckConstraint(
                condition=(Q(stato="chiusa", esito__isnull=False, chiusa_il__isnull=False)
                           | (~Q(stato="chiusa") & (Q(esito__isnull=True) | Q(chiusa_il__isnull=True)))),
                name="pratica_chiusa_con_esito"),
            models.CheckConstraint(condition=~Q(stato__in=_STATI_CON_CONSEGNA) | Q(data_consegna__isnull=False),
                                   name="pratica_consegna_nota"),
        ]
        indexes = [
            models.Index(fields=["campagna", "stato"], name="ix_pratica_campagna_stato"),
            models.Index(fields=["ente", "creata_il"], name="ix_pratica_ente"),
            models.Index(fields=["richiede_revisione"], condition=Q(richiede_revisione=True),
                         name="ix_pratica_revisione"),
        ]

    def __str__(self):
        return self.codice


# ---------------------------------------------------------------- 5.7 messaggi e ricevute PEC

_MESSAGGIOPEC_TIPI = ["richiesta", "sollecito", "riesame", "istanza_potere_sostitutivo", "riformulazione",
                      "segnalazione_anac", "risposta_ente", "posta_ordinaria", "non_riconosciuto"]
_MESSAGGIOPEC_STATI_PEC = ["in_coda", "inviato", "accettato", "non_accettato", "consegnato",
                           "preavviso_mancata_consegna", "mancata_consegna", "virus", "senza_ricevuta_24h",
                           "ricevuto", "errore_invio"]


class MessaggioPec(models.Model):
    TIPI = _MESSAGGIOPEC_TIPI
    STATI_PEC = _MESSAGGIOPEC_STATI_PEC
    pratica = _fk(Pratica, null=True, related_name="messaggi")
    casella = _fk(CasellaPec, related_name="messaggi")
    direzione = models.TextField()
    tipo = models.TextField()
    message_id = models.TextField(null=True, blank=True)
    chiave_entrata = models.TextField(null=True, blank=True)
    tentativo = models.IntegerField(default=1)
    da = models.TextField(db_collation="NOCASE")
    a = models.TextField(db_collation="NOCASE")
    oggetto = models.TextField()
    eml_blob = _blob("eml_blob")
    postacert_blob = _blob("postacert_blob")
    stato_pec = models.TextField()  # le firme digitali non si verificano né si registrano (D-32)
    inviato_il = models.DateTimeField(null=True, blank=True)
    ricevuto_il = models.DateTimeField(null=True, blank=True)
    imap_uid = models.IntegerField(null=True, blank=True)
    # dialogo SMTP (02 § 5); smtp_iniziato_il senza smtp_esito = invio in corso o interrotto
    smtp_iniziato_il = models.DateTimeField(null=True, blank=True)
    smtp_tentativi = models.IntegerField(default=0)
    smtp_esito = models.TextField(null=True, blank=True)
    prossimo_tentativo_il = models.DateTimeField(null=True, blank=True)
    richiede_revisione = models.BooleanField(default=False)
    # 05 LLM-R24b: prenotazione nella coda di classificazione (MCP), 15 minuti
    prenotato_da = models.TextField(null=True, blank=True)
    prenotato_fino_a = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "messaggio_pec"
        constraints = [
            _in("direzione", ["uscita", "entrata"], "messaggio_direzione"),
            _in("tipo", _MESSAGGIOPEC_TIPI, "messaggio_tipo"),
            _in("stato_pec", _MESSAGGIOPEC_STATI_PEC, "messaggio_stato_pec"),
            models.CheckConstraint(condition=Q(direzione="uscita", message_id__isnull=False)
                                   | Q(direzione="entrata", chiave_entrata__isnull=False),
                                   name="messaggio_chiave"),
            models.UniqueConstraint(fields=["casella", "direzione", "message_id"], name="ux_messaggio_message_id"),
            models.UniqueConstraint(fields=["casella", "chiave_entrata"], name="ux_messaggio_chiave_entrata"),
        ]
        indexes = [
            models.Index(fields=["pratica", "direzione", "tipo"], name="ix_messaggio_pratica"),
            models.Index(fields=["stato_pec", "inviato_il"], condition=Q(direzione="uscita"),
                         name="ix_messaggio_attesa"),
        ]


_RICEVUTAPEC_TIPI = ["accettazione", "non-accettazione", "presa-in-carico", "avvenuta-consegna",
    "errore-consegna", "preavviso-errore-consegna", "rilevazione-virus"]

class RicevutaPec(models.Model):
    TIPI = _RICEVUTAPEC_TIPI
    messaggio = _fk(MessaggioPec, null=True, related_name="ricevute")
    casella = _fk(CasellaPec)
    tipo = models.TextField()
    riferimento_message_id = models.TextField()
    identificativo_pec = models.TextField()
    gestore_emittente = models.TextField(null=True, blank=True)
    data_certificata = models.DateTimeField()
    consegna = models.TextField(null=True, blank=True, db_collation="NOCASE")
    errore = models.TextField(null=True, blank=True)
    errore_esteso = models.TextField(null=True, blank=True)
    tipo_ricevuta = models.TextField(null=True, blank=True)
    eml_blob = _blob("eml_blob", null=False)
    daticert_blob = _blob("daticert_blob", null=False)
    ricevuta_il = models.DateTimeField()

    class Meta:
        db_table = "ricevuta_pec"
        constraints = [
            _in("tipo", _RICEVUTAPEC_TIPI, "ricevuta_tipo"),
            _in("tipo_ricevuta", ["completa", "breve", "sintetica"], "ricevuta_tipo_ricevuta", null=True),
            models.UniqueConstraint(fields=["casella", "identificativo_pec", "tipo"], name="ux_ricevuta_pec"),
        ]
        indexes = [models.Index(fields=["riferimento_message_id"], name="ix_ricevuta_rif")]


# ---------------------------------------------------------------- 5.8 scadenze

_SCADENZA_TIPI = ["risposta_ente", "sollecito", "riesame_rpct", "potere_sostitutivo", "ricorso_tar",
    "difensore_civico", "controllo_registro_accessi"]

class Scadenza(models.Model):
    TIPI = _SCADENZA_TIPI
    pratica = _fk(Pratica, related_name="scadenze")
    tipo = models.TextField()
    chi_agisce = models.TextField()
    data_inizio = models.DateField()
    giorni = models.IntegerField()
    giorni_sospensione = models.IntegerField(default=0)
    scade_il = models.DateField()
    regola = models.TextField()
    stima = models.BooleanField(default=False)
    stato = models.TextField(default="aperta")
    sostituita_da = _fk("self", null=True, db_column="sostituita_da")

    class Meta:
        db_table = "scadenza"
        constraints = [
            _in("tipo", _SCADENZA_TIPI, "scadenza_tipo"),
            _in("chi_agisce", ["ente", "rpct", "utente", "sistema"], "scadenza_chi"),
            _in("stato", ["aperta", "rispettata", "superata", "annullata", "sostituita"], "scadenza_stato"),
        ]
        indexes = [models.Index(fields=["scade_il"], condition=Q(stato="aperta"), name="ix_scadenza_aperte")]


class Festivita(models.Model):
    data = models.DateField(primary_key=True)
    nome = models.TextField()
    ambito = models.TextField(default="nazionale")

    class Meta:
        db_table = "festivita"


# ---------------------------------------------------------------- 5.9 documenti ricevuti

_OSCURAMENTO_STATI = ["da_fare", "proposto", "fatto", "non_serve", "fallito", "non_pubblicabile"]  # 15 § 5


class DocumentoRicevuto(models.Model):
    """Allegati e link delle risposte (DOC-R01) con la copia oscurata per la pubblicazione (15 § 5)."""
    OSCURAMENTO = _OSCURAMENTO_STATI
    pratica = _fk(Pratica, related_name="documenti")
    messaggio = _fk(MessaggioPec, null=True, related_name="allegati")
    tipo = models.TextField()
    blob = _blob("blob_sha256")
    url = models.TextField(null=True, blank=True)
    nome_file = models.TextField(null=True, blank=True)
    oscuramento = models.TextField(default="da_fare")
    blob_oscurato = _blob("blob_oscurato")
    pubblico = models.BooleanField(default=False)
    documento = _fk("TestoDocumento", null=True)  # il file della risposta da cui nasce (20 ANR-R01)
    oscuramenti = models.JSONField(null=True, blank=True)  # registro ANO-R19: regole e occorrenze, mai il testo
    revisionato_da = _fk("aco_core.Utente", null=True, db_column="revisionato_da")
    revisionato_il = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "documento_ricevuto"
        constraints = [
            _in("tipo", ["allegato", "link"], "documento_tipo"),
            _in("oscuramento", _OSCURAMENTO_STATI, "documento_oscuramento"),
            models.CheckConstraint(condition=Q(tipo="allegato", blob__isnull=False)
                                   | Q(tipo="link", url__isnull=False), name="documento_contenuto"),
            models.CheckConstraint(condition=Q(pubblico=False) | Q(oscuramento__in=["non_serve", "fatto"]),
                                   name="documento_pubblico_oscurato"),
        ]
        indexes = [models.Index(fields=["pratica"], name="ix_documento_pratica")]


# ---------------------------------------------------------------- 6 slot di invio

class SlotInvio(models.Model):
    """Vincolo cardine: 1 richiesta ogni N giorni per ente (LIM-R01..R05), nei trigger."""
    ente = _fk("aco_enti.Ente", related_name="slot")
    giorno = models.DateField()
    pratica = _fk(Pratica, related_name="slot")
    pec_norm = models.TextField()
    messaggio = models.OneToOneField(MessaggioPec, on_delete=P, null=True, blank=True, related_name="slot")
    stato = models.TextField(default="prenotato")
    prenotato_il = models.DateTimeField()

    class Meta:
        db_table = "slot_invio"
        constraints = [_in("stato", ["prenotato", "usato", "non_partito", "fallito_consegna"], "slot_stato")]
        indexes = [
            models.Index(fields=["ente", "giorno"], name="ix_slot_ente_giorno"),
            models.Index(fields=["pec_norm", "giorno"], name="ix_slot_pec_giorno"),
        ]


# ---------------------------------------------------------------- 5.10 LLM, interpretazioni e revisione (M4)

TIPI_INTERPRETAZIONE = ["documenti", "link", "chiarimenti", "diniego", "diniego_parziale", "differimento",
                        "controinteressati", "incompetenza", "ricevuta_protocollo", "richiesta_pagamento",
                        "risposta_automatica", "parere_garante", "altro"]  # 05 § 3 (più ampio dell'elenco di 01, che segue 05)


class ChiamataLlm(models.Model):
    """Una chiamata (o l'esito delle regole deterministiche, 05 LLM-R36) con input e output nell'archivio."""
    fornitore = models.TextField()
    tipo_fornitore = models.TextField()
    modello = models.TextField()
    versione_istruzioni = models.TextField()
    input_blob = _blob("input_blob", null=False)
    output_blob = _blob("output_blob")
    esito = models.TextField()
    token_input = models.IntegerField(null=True, blank=True)
    token_output = models.IntegerField(null=True, blank=True)
    durata_ms = models.IntegerField(null=True, blank=True)
    eseguita_il = models.DateTimeField()
    # 05 LLM-R37: sha256 di (input, pacchetto, modello, parametri); stessa chiave = risultato riusato
    chiave_cache = models.TextField(null=True, blank=True)
    costo_eur = models.FloatField(null=True, blank=True)  # 05 LLM-R60 (stimato se mancano i token)

    class Meta:
        db_table = "chiamata_llm"
        indexes = [models.Index(fields=["chiave_cache"], condition=Q(chiave_cache__isnull=False),
                                name="ix_chiamata_llm_cache")]
        constraints = [
            _in("tipo_fornitore", ["openai_compatibile", "cli", "llm", "regole", "mcp"], "chiamata_llm_tipo"),
            _in("esito", ["ok", "schema_non_valido", "timeout", "errore"], "chiamata_llm_esito"),
        ]


class Interpretazione(models.Model):
    messaggio = _fk(MessaggioPec, related_name="interpretazioni")
    chiamata = _fk(ChiamataLlm, null=True)
    autore = _fk("aco_core.Utente", null=True)
    tipo = models.TextField()
    dati = models.JSONField()
    confidenza = models.FloatField(null=True, blank=True)
    applicata = models.BooleanField(default=False)
    creata_il = models.DateTimeField()

    class Meta:
        db_table = "interpretazione"
        constraints = [
            _in("tipo", TIPI_INTERPRETAZIONE, "interpretazione_tipo"),
            models.CheckConstraint(condition=Q(chiamata__isnull=False) | Q(autore__isnull=False),
                                   name="interpretazione_autore"),
            models.UniqueConstraint(fields=["messaggio"], condition=Q(applicata=True),
                                    name="ux_interpretazione_applicata"),
        ]


_REVISIONE_TIPI = ["interpretazione", "ricevuta_orfana", "messaggio_non_collegato", "pec_anomalia", "scadenza", "campagna_sospesa", "segnalazione_anac"]


class Revisione(models.Model):
    TIPI = _REVISIONE_TIPI
    tipo = models.TextField()
    pratica = _fk(Pratica, null=True, related_name="revisioni")
    messaggio = _fk(MessaggioPec, null=True)
    campagna = _fk(Campagna, null=True)
    ricevuta = _fk(RicevutaPec, null=True)  # ricevuta orfana (01 PEC-R04)
    motivo = models.TextField()
    stato = models.TextField(default="aperta")
    assegnata_a = _fk("aco_core.Utente", null=True, db_column="assegnata_a")
    decisione = models.TextField(null=True, blank=True)
    aperta_il = models.DateTimeField()
    chiusa_il = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "revisione"
        constraints = [_in("tipo", _REVISIONE_TIPI, "revisione_tipo"), _in("stato", ["aperta", "presa", "chiusa"], "revisione_stato")]
        indexes = [models.Index(fields=["tipo", "aperta_il"], condition=~Q(stato="chiusa"), name="ix_revisione_aperte")]


class ValutazioneRipiego(models.Model):
    """Confronto fra ciò che l'ente ha dato e il ripiego della pratica (17 § 6, CAT-R30..R36).

    ``voci``: [{"motivo", "voce", "ricevuta"}]; ``proposta`` è l'esito delle regole, ``decisione`` quello umano."""
    pratica = _fk(Pratica, related_name="valutazioni_ripiego")
    messaggio = _fk(MessaggioPec, null=True)
    motivi = models.JSONField()
    voci = models.JSONField()
    proposta = models.TextField()
    decisione = models.TextField()
    argomenti = models.TextField(null=True, blank=True)
    nota = models.TextField(null=True, blank=True)
    autore = _fk("aco_core.Utente")
    creata_il = models.DateTimeField()

    class Meta:
        db_table = "valutazione_ripiego"
        constraints = [
            _in("proposta", ["parziale_utile", "riesame", "nessun_ripiego"], "valutazione_ripiego_proposta"),
            _in("decisione", ["parziale_utile", "riesame"], "valutazione_ripiego_decisione"),
        ]


# ---------------------------------------------------------------- 5.10bis analisi delle risposte (20)

_TESTO_ESITI = ["ok", "contenitore", "vuoto", "ocr_non_disponibile", "non_supportato", "cifrato", "errore",
                "troppi_file", "troppo_grande", "profondita", "percorso_non_ammesso"]


class TestoDocumento(models.Model):
    """Un documento di una risposta (corpo, allegato, file dentro p7m/zip/eml) con il testo estratto (20 ANR-R01)."""
    __test__ = False  # il nome inizia per «Test»: pytest non deve raccoglierla
    ESITI = _TESTO_ESITI
    messaggio = _fk(MessaggioPec, related_name="testi")
    numero = models.IntegerField()
    percorso = models.TextField()
    nome = models.TextField()
    livello = models.IntegerField()
    tipo_mime = models.TextField()
    blob = _blob("blob_sha256")
    testo_blob = _blob("testo_blob")
    metodo = models.TextField()
    esito = models.TextField()
    caratteri = models.IntegerField(default=0)
    pagine = models.IntegerField(null=True, blank=True)
    versione_strumento = models.TextField()
    creato_il = models.DateTimeField()

    class Meta:
        db_table = "testo_documento"
        constraints = [
            _in("esito", _TESTO_ESITI, "testo_documento_esito"),
            models.UniqueConstraint(fields=["messaggio", "versione_strumento", "percorso"], name="ux_testo_documento"),
        ]


class SchemaEstrazioneVersione(models.Model):
    """Documento ``aco.schema-estrazione/1`` (20 § 3) con il suo sha256; mai modificato (ANR-R11)."""
    codice = models.TextField()
    versione = models.IntegerField()
    dati = models.JSONField()
    sha256 = models.TextField()
    creata_da = _fk("aco_core.Utente", null=True, db_column="creata_da")
    creata_il = models.DateTimeField()

    class Meta:
        db_table = "schema_estrazione_versione"
        constraints = [
            models.CheckConstraint(condition=ExpressionWrapper(
                RawSQL("codice NOT GLOB '*[^a-z0-9-]*' AND length(codice) BETWEEN 3 AND 60", []),
                output_field=models.BooleanField()), name="schema_estrazione_codice"),
            models.CheckConstraint(condition=Q(versione__gt=0), name="schema_estrazione_versione_positiva"),
            models.UniqueConstraint(fields=["codice", "versione"], name="ux_schema_estrazione_versione"),
        ]

    def __str__(self):
        return f"{self.codice} v{self.versione}"


_ESTRAZIONE_STATI = ["proposta", "confermata", "corretta", "scartata"]


class Estrazione(models.Model):
    """Campi estratti da un documento secondo uno schema (20 ANR-R20..R27): proposta dell'LLM o decisione umana."""
    STATI = _ESTRAZIONE_STATI
    messaggio = _fk(MessaggioPec, related_name="estrazioni")
    documento = _fk(TestoDocumento, null=True)
    schema = _fk(SchemaEstrazioneVersione)
    chiamata = _fk(ChiamataLlm, null=True)
    autore = _fk("aco_core.Utente", null=True)
    stato = models.TextField(default="proposta")
    dati = models.JSONField()
    confidenza = models.FloatField(null=True, blank=True)
    creata_il = models.DateTimeField()

    class Meta:
        db_table = "estrazione"
        constraints = [
            _in("stato", _ESTRAZIONE_STATI, "estrazione_stato"),
            models.CheckConstraint(condition=Q(chiamata__isnull=False) | Q(autore__isnull=False),
                                   name="estrazione_autore"),
        ]
        indexes = [models.Index(fields=["messaggio"], name="ix_estrazione_messaggio")]


_METADATI_STATI = ["proposta", "corretta"]


class MetadatiDocumento(models.Model):
    """Scheda di un file ricevuto (20 § 2bis, ANR-R08): che cos'è, titolo, autore, data, protocollo, CIG, voci,
    se soddisfa la richiesta o il ripiego, sintesi, citazioni, confidenza. Proposta dell'LLM o correzione umana
    (riga nuova con l'autore: la proposta resta, come 05 LLM-R42)."""
    STATI = _METADATI_STATI
    messaggio = _fk(MessaggioPec, related_name="metadati")
    documento = _fk(TestoDocumento, related_name="metadati")
    chiamata = _fk(ChiamataLlm, null=True)
    autore = _fk("aco_core.Utente", null=True)
    stato = models.TextField(default="proposta")
    dati = models.JSONField()
    confidenza = models.FloatField(null=True, blank=True)
    creata_il = models.DateTimeField()

    class Meta:
        db_table = "metadati_documento"
        constraints = [
            _in("stato", _METADATI_STATI, "metadati_documento_stato"),
            models.CheckConstraint(condition=Q(chiamata__isnull=False) | Q(autore__isnull=False),
                                   name="metadati_documento_autore"),
        ]
        indexes = [models.Index(fields=["documento"], name="ix_metadati_documento")]


# ---------------------------------------------------------------- 5.12 API (M4)

class ApiToken(models.Model):
    """Solo lo sha256 del token (07 API-R17); niente ruolo amministratore ai token (API-R22)."""
    utente = _fk("aco_core.Utente", related_name="token")
    nome = models.TextField()
    prefisso = models.TextField(unique=True)
    hash = models.TextField(unique=True)
    ambiti = models.JSONField()
    creato_il = models.DateTimeField()
    scade_il = models.DateTimeField(null=True, blank=True)
    revocato_il = models.DateTimeField(null=True, blank=True)
    ultimo_uso_il = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "api_token"


# ---------------------------------------------------------------- 07: audit, idempotenza, frequenza, webhook

class Audit(models.Model):
    """Registro append-only con catena di hash (07 SEC-R12..R16); trigger nella migrazione 0006."""
    quando = models.DateTimeField()
    attore = models.TextField()
    canale = models.TextField()  # api, mcp, web, cli, sistema (API-R63)
    ip_troncato = models.TextField(null=True, blank=True)
    azione = models.TextField()
    oggetto = models.TextField(null=True, blank=True)
    motivo = models.TextField(null=True, blank=True)
    esito = models.TextField()
    hash_precedente = models.TextField()
    hash = models.TextField(unique=True)

    class Meta:
        db_table = "audit"


class AuditIp(models.Model):
    """IP completo fuori dalla catena, cancellato dopo 90 giorni (SEC-R12, PRIV-R11)."""
    audit = models.OneToOneField(Audit, primary_key=True, on_delete=models.DO_NOTHING, db_constraint=False)
    ip = models.TextField()
    scade_il = models.DateTimeField()

    class Meta:
        db_table = "audit_ip"


class Idempotenza(models.Model):
    """Risposte salvate per Idempotency-Key (07 API-R07, 04 SCH-R53: 7 giorni)."""
    chiave = models.TextField()
    token_hash = models.TextField()
    metodo_percorso = models.TextField()
    hash_corpo = models.TextField()
    stato_http = models.IntegerField()
    tipo_contenuto = models.TextField()
    risposta = models.BinaryField()
    scade_il = models.DateTimeField()

    class Meta:
        db_table = "idempotenza"
        constraints = [models.UniqueConstraint(fields=["token_hash", "chiave"], name="idempotenza_unica")]


class ContatoreFrequenza(models.Model):
    """Contatori dei limiti di frequenza (07 § 1, API-R11, R21): una riga per chiave e finestra."""
    chiave = models.TextField()
    finestra = models.BigIntegerField()  # inizio del minuto in secondi epoch; per i blocchi: fine del blocco
    conteggio = models.IntegerField(default=0)

    class Meta:
        db_table = "contatore_frequenza"
        constraints = [models.UniqueConstraint(fields=["chiave", "finestra"], name="contatore_unico")]


class Webhook(models.Model):
    """Webhook di una campagna (07 § 6). Il segreto si mostra solo alla creazione."""
    campagna = _fk(Campagna, related_name="webhook")
    creato_da = _fk("aco_core.Utente", related_name="webhook")
    url = models.TextField()
    eventi = models.JSONField()
    segreto = models.TextField()
    stato = models.TextField(default="attivo")
    ultimo_evento_id = models.BigIntegerField(default=0)
    creato_il = models.DateTimeField()

    class Meta:
        db_table = "webhook"
        constraints = [_in("stato", ["attivo", "disattivato"], "webhook_stato")]


class ConsegnaWebhook(models.Model):
    """Una consegna «almeno una volta» (API-R27); stesso id evento a ogni tentativo."""
    webhook = _fk(Webhook, related_name="consegne")
    evento_id = models.BigIntegerField()
    corpo = models.TextField()
    stato = models.TextField(default="in_attesa")
    tentativi = models.IntegerField(default=0)
    prossimo_il = models.DateTimeField()
    ultimo_errore = models.TextField(null=True, blank=True)
    consegnata_il = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "consegna_webhook"
        constraints = [models.UniqueConstraint(fields=["webhook", "evento_id"], name="consegna_unica"),
                       _in("stato", ["in_attesa", "consegnata", "fallita"], "consegna_stato")]
