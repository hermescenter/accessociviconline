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
ALLOWED_HOSTS = ["127.0.0.1", "localhost", *[h.strip() for h in CONF.allowed_hosts.split(",") if h.strip()]]
INSTALLED_APPS = [
    "django.contrib.contenttypes",
    "django.contrib.auth",  # login semplice dell'interfaccia web (M5), niente 2FA
    "django.contrib.sessions",
    "django.contrib.messages",
    "huey.contrib.djhuey",
    "aco.core",
    "aco.enti",
    "aco.pratiche",
    "aco.cli",
    "aco.lavori",
    "aco.web",
]
# Interfaccia web (M5, 08 § 8): template Django, sessioni su database, CSRF
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "aco.api.middleware.ApiMiddleware",  # 07: limiti, Idempotency-Key, audit
]
if CONF.demo:  # 16 DEMO-R08: fascia «DEMO» e noindex su ogni pagina dell'istanza dimostrativa
    MIDDLEWARE.insert(1, "aco.web.demo.FasciaDemo")
TEMPLATES = [{
    "BACKEND": "django.template.backends.django.DjangoTemplates",
    "APP_DIRS": True,
    "OPTIONS": {"context_processors": [
        "django.template.context_processors.request",
        "django.contrib.auth.context_processors.auth",
        "django.contrib.messages.context_processors.messages",
        "aco.web.contesto.comune",
    ]},
}]
LOGIN_URL = "web:accesso"
LOGIN_REDIRECT_URL = "web:cruscotto"
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SECURE = CONF.modalita == "server"
CSRF_COOKIE_SECURE = CONF.modalita == "server"
# Dietro un proxy HTTPS (Caddy) in modalità server: il proxy imposta X-Forwarded-Proto e l'origine pubblica è fidata
# per il CSRF (09 OPS-R40). Solo con proxy_fidati: senza proxy l'intestazione potrebbe venire dal client.
if CONF.modalita == "server" and CONF.proxy_fidati.strip():
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
if CONF.url_pubblico.startswith("https://"):
    CSRF_TRUSTED_ORIGINS = [CONF.url_pubblico.rstrip("/")]
DATA_UPLOAD_MAX_MEMORY_SIZE = 12 * 1024 * 1024  # foto della firma e documenti (14 FIR-R06: 10 MB)
FILE_UPLOAD_MAX_MEMORY_SIZE = 12 * 1024 * 1024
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
STATIC_URL = "/static/"  # aco.web.statici: Bootstrap Italia e file dell'interfaccia serviti dalla piattaforma (PUB-R09)
USE_TZ = True
TIME_ZONE = "Europe/Rome"
LANGUAGE_CODE = "it"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
