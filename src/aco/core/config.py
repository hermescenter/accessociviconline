# SPDX-License-Identifier: AGPL-3.0-or-later
"""Configurazione (spec 12 § 4 e § 6).

Precedenza, dalla più forte: variabili d'ambiente ``ACO_*``, poi ``segreti.env``,
poi ``config.toml`` nella cartella dati, poi i valori predefiniti.
Nessuna cifratura e nessun portachiavi (LOC-R40, LOC-R41b): la protezione sono
i permessi 0600 del file dei segreti, controllati all'avvio su POSIX (LOC-R41).
"""
from __future__ import annotations

import os
import stat
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import SecretStr
from pydantic_settings import (
    BaseSettings,
    PydanticBaseSettingsSource,
    SettingsConfigDict,
    TomlConfigSettingsSource,
)

NOME_SEGRETI = "segreti.env"
NOME_CONFIG = "config.toml"
PREDEFINITA = Path.home() / ".local" / "share" / "accessociviconline"


class ErroreConfigurazione(RuntimeError):
    """Configurazione non utilizzabile: il messaggio spiega cosa fare."""


def percorso_dati(esplicita: str | os.PathLike | None = None) -> Path:
    """Cartella dati: argomento, poi ACO_DATI / ACCESSOCIVICO_DATI (LOC-R22).

    «aco --dati X» imposta ACO_DATI prima di caricare Django.
    """
    valore = esplicita or os.environ.get("ACO_DATI") or os.environ.get("ACCESSOCIVICO_DATI")
    return Path(valore).expanduser() if valore else PREDEFINITA


def prepara_cartella(cartella: Path) -> Path:
    """Crea la cartella dati con permessi 0700 se manca (chmod esplicito: l'umask filtra mkdir)."""
    if not cartella.exists():
        cartella.mkdir(mode=0o700, parents=True)
        if os.name == "posix":
            os.chmod(cartella, 0o700)
    return cartella


def controlla_permessi(file: Path) -> None:
    """Si ferma se il file dei segreti è leggibile da altri (LOC-R41). Solo POSIX."""
    if os.name != "posix" or not file.exists():
        return
    modo = stat.S_IMODE(file.stat().st_mode)
    if modo & 0o077:
        raise ErroreConfigurazione(
            f"{file} ha permessi {oct(modo)}, troppo larghi: esegui `chmod 600 {file}`"
        )


def crea_segreti(cartella: Path) -> Path:
    """Crea segreti.env vuoto con permessi 0600, se manca (LOC-R41)."""
    file = prepara_cartella(cartella) / NOME_SEGRETI
    if not file.exists():
        fd = os.open(file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        os.close(fd)
    return file


class Configurazione(BaseSettings):
    """Valori di configurazione. I segreti sono SecretStr: non finiscono nei log."""

    model_config = SettingsConfigDict(
        env_prefix="ACO_", extra="ignore", env_file_encoding="utf-8"
    )

    file_toml: ClassVar[Path | None] = None

    modalita: str = "locale"  # locale | server (LOC-R31/R32)
    # 16 § 9 (DEMO-R08): istanza dimostrativa creata da «aco demo crea». Fascia «DEMO» su ogni pagina, noindex, PDF
    # marcati, invio e lettura PEC solo verso 127.0.0.1 (le caselle demo puntano a domini .invalid), pagine pubbliche
    # servite anche in modalità locale. Lo scrive solo «aco demo crea» nel config.toml della cartella demo.
    demo: bool = False
    host: str = "127.0.0.1"
    porta: int = 8765
    debug: bool = False
    busy_timeout_ms: int = 5000
    secret_key: SecretStr | None = None
    api_token: SecretStr | None = None
    telegram_token: SecretStr | None = None
    # 02 PEC-R23b, decisione di Fabio del 1/12/2026: impostazione DISATTIVATA di default.
    # Se attiva, il contenuto della posta estranea alle pratiche si cancella dopo 24 h
    # (restano mittente, data e sha256). ACO_CANCELLA_POSTA_ESTRANEA=true per attivarla.
    cancella_posta_estranea: bool = False
    # 03 WF-R22: il sabato non sposta i termini dell'ente [da verificare con la revisione legale]
    termini_sabato_festivo: bool = False
    # 04 LIM-08, decisione di Fabio del 3/12/2026 (D-29): si invia 7 giorni su 7, 24 ore. Le esclusioni di calendario
    # restano OPZIONI dell'istanza, spente di default (ACO_INVIO_ESCLUDI_WEEKEND=true ecc. per accenderle).
    invio_escludi_weekend: bool = False      # sabato e domenica
    invio_escludi_festivi: bool = False      # festivi nazionali (holidays.Italy)
    invio_escludi_prefestivi: bool = False   # giorno prima di un festivo nazionale
    invio_escludi_agosto: bool = False       # 5-25 agosto
    # 05: interpretazione delle risposte con la libreria «llm» (extra [llm]). DISATTIVATA di default
    # (come cancella_posta_estranea): senza, valgono solo le regole deterministiche e la revisione umana.
    llm_attivo: bool = False
    llm_modello: str = ""  # nome di modello della libreria llm, es. «gpt-4o-mini» o un modello locale
    llm_soglia: float = 0.8  # 05 LLM-R40/R43, in [0,5; 1,0]
    # 05 LLM-R36b, decisione di Fabio del 7/12/2026: all'inizio l'interpretazione si fa SOLO con l'LLM.
    # «llm»: le regole fisse non decidono, restano un segnale registrato; «regole+llm»: le regole decidono i casi
    # certi e l'LLM il resto; «regole»: niente LLM. Senza LLM disponibile tutto va in revisione umana.
    interpretazione_motore: Literal["llm", "regole+llm", "regole"] = "llm"
    # 05 LLM-R60: prezzi per il costo delle chiamate (euro per milione di token); 0 = gratuito o locale
    llm_prezzo_in_eur_mtok: float = 0.0
    llm_prezzo_out_eur_mtok: float = 0.0
    mcp_abilitato: bool = False  # 13 MCP-R05: spento di default, come llm_attivo (decisione di Fabio)
    # Nomi a dominio accettati (Django ALLOWED_HOSTS), separati da virgola, es. «aco.esempio.it»
    allowed_hosts: str = ""
    # Indirizzo pubblico dell'istanza, es. «https://aco.esempio.it»: link nelle risposte (url_approvazione di
    # MCP-R18) e identità del server MCP HTTP (MCP-R12); vuoto = http://<host>:<porta>
    url_pubblico: str = ""
    # 08 PUB-R70: meta tag di verifica dei motori di ricerca, es. {"google-site-verification" = "…",
    # "msvalidate.01" = "…"} nella tabella [verifiche_motori] del config.toml; solo i nomi noti, solo in modalità server
    verifiche_motori: dict[str, str] = {}
    css_url: str = ""  # foglio di stile di Bootstrap Italia; vuoto = la copia servita dalla piattaforma (PUB-R09, #29)
    luogo_firma: str = ""  # luogo predefinito del riquadro firma (14 FIR-R13)
    # 07 API-R29: IP dei proxy fidati (separati da virgola); solo da questi si legge X-Forwarded-For
    proxy_fidati: str = ""
    # 07 API-R11, R21: limiti di frequenza (0 = spento)
    limite_pubblico_minuto: int = 60
    limite_token_minuto: int = 600

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        toml = TomlConfigSettingsSource(
            settings_cls, toml_file=cls.file_toml
        )
        return (init_settings, env_settings, dotenv_settings, toml)


def segreto(nome: str, cartella: Path | None = None) -> str | None:
    """Legge un segreto qualsiasi per nome di variabile (es. il valore di api_key_env)."""
    if nome in os.environ:
        return os.environ[nome]
    file = (cartella or percorso_dati()) / NOME_SEGRETI
    controlla_permessi(file)
    if file.exists():
        from dotenv import dotenv_values  # python-dotenv, dichiarata in pyproject

        return dotenv_values(file).get(nome)
    return None


def carica(cartella: str | os.PathLike | None = None) -> Configurazione:
    """Carica la configurazione dalla cartella dati, controllando i permessi."""
    base = prepara_cartella(percorso_dati(cartella))
    segreti = base / NOME_SEGRETI
    controlla_permessi(segreti)
    toml = base / NOME_CONFIG
    classe = type("ConfigurazioneCaricata", (Configurazione,), {"file_toml": toml if toml.exists() else None})
    conf = classe(_env_file=segreti if segreti.exists() else None)
    conf.__dict__["cartella"] = base
    return conf


def opzioni_sqlite(busy_timeout_ms: int = 5000) -> dict:
    """OPTIONS per il backend sqlite3 di Django: WAL, attesa sui lock, chiavi esterne."""
    return {
        "init_command": (
            "PRAGMA journal_mode=WAL;"
            f"PRAGMA busy_timeout={int(busy_timeout_ms)};"
            "PRAGMA foreign_keys=ON;"
            "PRAGMA synchronous=NORMAL;"
        ),
        "timeout": busy_timeout_ms / 1000,
        "transaction_mode": "IMMEDIATE",
    }
