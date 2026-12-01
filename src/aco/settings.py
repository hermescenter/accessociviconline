# SPDX-License-Identifier: AGPL-3.0-or-later
"""Impostazioni Django minime: tutto nella cartella dati."""
from aco.core.config import ErroreConfigurazione, carica, opzioni_sqlite

CONF = carica()
DATI = CONF.cartella
# Chiave da ACO_SECRET_KEY o segreti.env (spec 12 § 6, LOC-R40); «aco init» la genera.
DEBUG = CONF.debug
if CONF.secret_key:
    SECRET_KEY = CONF.secret_key.get_secret_value()
elif CONF.modalita == "server":
    raise ErroreConfigurazione(
        f"ACO_SECRET_KEY mancante: aggiungila a {CONF.cartella / 'segreti.env'} o all'ambiente")
else:
    # Modalità locale prima di «aco init» (che la genera in segreti.env)
    SECRET_KEY = "solo-sviluppo-da-sostituire"
ALLOWED_HOSTS = ["127.0.0.1", "localhost"]
INSTALLED_APPS = [
    "django.contrib.contenttypes",
    "huey.contrib.djhuey",
    "aco.core",
    "aco.enti",
    "aco.pratiche",
    "aco.cli",
    "aco.lavori",
]
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": DATI / "dati.db",
        # WAL, busy_timeout, foreign keys
        "OPTIONS": opzioni_sqlite(CONF.busy_timeout_ms),
        # Database dei test su file: in memoria condivisa i lock non rispettano busy_timeout
        "TEST": {"NAME": str(DATI / "test-dati.db")},
    }
}
HUEY = {
    "huey_class": "huey.SqliteHuey",
    "name": "aco",
    "filename": str(DATI / "coda.db"),
    "immediate": False,
    "utc": False,  # le crontab dei job sono in ora locale (TIME_ZONE)
}
ROOT_URLCONF = "aco.urls"
USE_TZ = True
TIME_ZONE = "Europe/Rome"
LANGUAGE_CODE = "it"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
