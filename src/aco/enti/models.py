# SPDX-License-Identifier: AGPL-3.0-or-later
"""Modello dati degli enti (spec 01 § 5.3, fonte di verità; spec 06 § 2).

Nomi e vincoli seguono lo schema SQL di 01. Due campi in più rispetto a 01, richiesti da 06:
``fonte`` (indicepa/inipec/manuale) e ``cessato_il``.
Ente cessato: solo la data di cessazione (decisione di Fabio, 1/12/2026). ``cessato_il IS NULL``
vuol dire ente in IndicePA; non c'è un campo ``attivo``.
"""
from django.db import models
from django.db.models import F, Func, Q, Value
from django.db.models.functions import Lower, Substr
from django.utils import timezone


class _Instr(Func):
    function = "instr"
    output_field = models.IntegerField()


class ImportFonte(models.Model):
    ESITI = [("in_corso", "in corso"), ("ok", "ok"), ("invariato", "invariato"),
             ("annullato", "annullato"), ("errore", "errore")]
    fonte = models.CharField(max_length=32)
    url = models.TextField()
    sha256 = models.CharField(max_length=64, blank=True, default="")
    scaricato_il = models.DateTimeField(auto_now_add=True)
    righe = models.IntegerField(default=0)
    esito = models.CharField(max_length=16, choices=ESITI, default="in_corso")
    nota = models.TextField(blank=True, default="")

    class Meta:
        db_table = "import_fonte"


class Ente(models.Model):
    FONTI = [("indicepa", "IndicePA"), ("inipec", "INI-PEC"), ("manuale", "manuale")]
    codice_ipa = models.TextField(unique=True)
    codice_fiscale = models.TextField(null=True, blank=True)
    denominazione = models.TextField()
    categoria_ipa = models.TextField(null=True, blank=True)
    regione = models.TextField(null=True, blank=True)
    provincia = models.TextField(null=True, blank=True)
    comune_istat = models.TextField(null=True, blank=True)
    pec_istituzionale = models.TextField(null=True, blank=True, db_collation="NOCASE")
    dominio_pec = models.GeneratedField(
        expression=Lower(Substr(F("pec_istituzionale"),
                                _Instr(F("pec_istituzionale"), Value("@")) + 1)),
        output_field=models.TextField(null=True), db_persist=True,
    )
    ente_locale_o_regione = models.BooleanField(default=False)
    url_amministrazione_trasparente = models.TextField(null=True, blank=True)
    aggiornato_da_ipa_il = models.DateTimeField(default=timezone.now)
    # Campi in più (06 § 2)
    sito_url = models.TextField(blank=True, default="")
    pec_tipo = models.CharField(max_length=32, blank=True, default="")
    fonte = models.CharField(max_length=16, choices=FONTI, default="indicepa")
    cessato_il = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "ente"
        indexes = [
            models.Index(fields=["dominio_pec"], name="ix_ente_dominio_pec"),
            models.Index(fields=["regione", "categoria_ipa"], name="ix_ente_regione"),
        ]
        constraints = [
            models.CheckConstraint(condition=Q(ente_locale_o_regione__in=[0, 1]), name="ente_locale_bool"),
        ]

    @property
    def instradabile(self) -> bool:
        """G5 (ENT-R05b): solo il domicilio digitale principale di tipo PEC."""
        return bool(self.pec_istituzionale) and self.pec_tipo.lower() == "pec" and self.cessato_il is None

    def __str__(self):
        return f"{self.codice_ipa} {self.denominazione}"


class EnteStorico(models.Model):
    ente = models.ForeignKey(Ente, on_delete=models.PROTECT, related_name="storico")
    campo = models.CharField(max_length=32)
    valore_prima = models.TextField(null=True)
    valore_dopo = models.TextField(null=True)
    import_fonte = models.ForeignKey(ImportFonte, on_delete=models.PROTECT, db_column="import_id")
    ts = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "ente_storico"


class AmbitoSoggettivo(models.Model):
    """Ambito soggettivo dell'accesso civico per ente (spec 18 AMB-R01): categoria dell'art. 2-bis d.lgs. 33/2013,
    catena di controllo, strumenti finanziari quotati con ISIN, date e fonte, esito e URL dell'analisi. Si importa da
    un file aperto (formato ``spesaict.ambito-soggettivo-dati/1`` dell'osservatorio analisi-spesa-ict) con
    ``aco ambito aggiorna``; ogni import sostituisce tutti i record e registra versione e sha256 della fonte."""
    codice_fiscale = models.CharField(max_length=16, unique=True)
    slug = models.CharField(max_length=80, blank=True, default="")
    denominazione = models.TextField()
    tipo = models.CharField(max_length=64)
    categoria_art2bis = models.TextField()
    esito = models.CharField(max_length=40)
    livello = models.CharField(max_length=1)
    motivazione = models.TextField(blank=True, default="")
    controllo = models.TextField(blank=True, default="")
    catena = models.JSONField(default=list)
    termine = models.CharField(max_length=10, blank=True, default="")
    titoli = models.JSONField(default=list)
    prove = models.JSONField(default=list)
    categoria_richiesta = models.TextField(blank=True, default="")
    conclusione_richiesta = models.TextField(blank=True, default="")
    url_analisi = models.TextField()
    fonte_versione = models.CharField(max_length=16)
    fonte_sha256 = models.CharField(max_length=64)
    import_fonte = models.ForeignKey(ImportFonte, on_delete=models.PROTECT, related_name="ambiti")

    class Meta:
        db_table = "ambito_soggettivo"

    def __str__(self):
        return f"{self.codice_fiscale} {self.denominazione} ({self.esito})"
