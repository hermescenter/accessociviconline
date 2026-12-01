# SPDX-License-Identifier: AGPL-3.0-or-later
"""Modelli di core (spec 01 §§ 3, 5.1, 6, 7): blob, utente, parametro_istanza, evento.

Lo schema SQL di 01 è la fonte di verità: qui si replica con db_table e constraints;
i trigger stanno nelle migrazioni (RunSQL).
"""
from django.db import models
from django.db.models import Q

_HASH_OK = "length({c})=64 AND {c} NOT GLOB '*[^0-9a-f]*'"


def _check_hash(campo: str, nome: str) -> models.CheckConstraint:
    # Il GLOB non si esprime con Q: si usa un lookup equivalente con regex
    return models.CheckConstraint(
        condition=Q(**{f"{campo}__regex": r"^[0-9a-f]{64}$"}), name=nome
    )


class Blob(models.Model):
    """Riga dell'archivio content-addressed (ARC-R01..R03)."""

    sha256 = models.CharField(primary_key=True, max_length=64)
    byte = models.BigIntegerField()
    tipo_mime = models.TextField()
    nome_origine = models.TextField(null=True, blank=True)
    privato = models.BooleanField(default=False)
    contiene_dati_personali = models.BooleanField(default=False)
    creato_il = models.DateTimeField()
    cancellato_il = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "blob"
        constraints = [
            _check_hash("sha256", "blob_sha256_valido"),
            models.CheckConstraint(condition=Q(byte__gte=0), name="blob_byte_non_negativo"),
        ]


class Utente(models.Model):
    """Utente (01 § 5.1). Password e sessioni: django.contrib.auth, collegato in seguito."""

    email = models.EmailField(unique=True, db_collation="NOCASE")
    nome_visibile = models.TextField()
    attivo = models.BooleanField(default=True)
    creato_il = models.DateTimeField()

    class Meta:
        db_table = "utente"


class ParametroIstanza(models.Model):
    """Parametri semplici dell'istanza, letti anche dai trigger (01 § 6, LIM-R02)."""

    nome = models.TextField(primary_key=True)
    valore = models.IntegerField()
    spiegazione = models.TextField()

    class Meta:
        db_table = "parametro_istanza"


class Evento(models.Model):
    """Evento append-only con catena di hash (01 § 7, EVT-R01..R05).

    pratica_id e campagna_id sono interi senza FK finché le tabelle pratica/campagna
    non esistono (M2); ente_id è già una FK verso ente. Anche trg_evento_pubblico
    (EVT-R03) arriva con pratica e campagna, perché le interroga.
    ts_evento e riferimento restano fuori dall'hash (EVT-R01): li proteggono solo i
    trigger append-only, non la verifica della catena (annotato in 01).
    """

    avvenuto_il = models.DateTimeField()
    tipo = models.TextField()
    pratica_id = models.BigIntegerField(null=True, blank=True)
    campagna_id = models.BigIntegerField(null=True, blank=True)
    ente = models.ForeignKey("aco_enti.Ente", null=True, blank=True, on_delete=models.PROTECT,
                             related_name="eventi")
    attore = models.TextField()
    dati = models.JSONField()
    blob = models.ForeignKey(
        Blob, null=True, blank=True, on_delete=models.PROTECT, db_column="blob_sha256",
        related_name="eventi",
    )
    pubblico = models.BooleanField()
    hash_prec = models.CharField(max_length=64)
    hash = models.CharField(max_length=64, unique=True)
    ts_evento = models.DateTimeField(null=True, blank=True)
    riferimento = models.TextField(null=True, blank=True)
    utente = models.ForeignKey(
        Utente, null=True, blank=True, on_delete=models.PROTECT, related_name="eventi"
    )

    class Meta:
        db_table = "evento"
        constraints = [
            _check_hash("hash", "evento_hash_valido"),
            _check_hash("hash_prec", "evento_hash_prec_valido"),
            models.UniqueConstraint(
                fields=["pratica_id", "tipo", "riferimento"], name="ux_evento_idem",
                condition=Q(pratica_id__isnull=False, riferimento__isnull=False),
            ),
        ]
        indexes = [
            models.Index(fields=["pratica_id", "id"], name="ix_evento_pratica"),
            models.Index(fields=["campagna_id", "id"], name="ix_evento_campagna_pub",
                         condition=Q(pubblico=True)),
            models.Index(fields=["tipo", "id"], name="ix_evento_tipo"),
        ]
