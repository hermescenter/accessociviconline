---
title: "Specifica tecnica 01: dominio e dati"
description: "Modello di dominio e schema SQLite completo di Accesso Civico Online: tabelle, chiavi, indici, vincoli, eventi append-only, archivio content-addressed, migrazioni, esempi di righe e criteri di accettazione."
---

# 01. Modello di dominio e dati

**Versione 0.13 (9/12/2026), bozza; schema attuato in M1-M4 (`src/aco/*/models.py` e migrazioni).** Questa sezione traduce in tabelle la [specifica funzionale](../specifica.md) (§ 3 oggetti, § 4 stati), la [politica di invio](../limiti-di-invio.md) e le decisioni in `DECISIONI.md`. Basta per implementare senza chiedere. Dove una regola dipende da una verifica legale o da una decisione aperta è scritto **[da verificare]** o **[decisione di Fabio]**.

Decisioni fisse che questa sezione rispetta:

- Python; database **solo SQLite**, un file per istanza, nessun server di database.
- Solo PEC per inviare e ricevere.
- **Al massimo 1 richiesta ogni N giorni per ente destinatario** (predefinito 7, LIM-R02), su tutta la piattaforma: il vincolo sta **nel database**, non solo nel codice.
- Segnalazioni ANAC **mai automatiche**: il database rifiuta un invio senza l'approvazione del proprietario della campagna (decisione E; niente 2FA, decisione G).
- Eventi append-only, archivio content-addressed (sha256), nessuna cancellazione.
- Riuso di librerie: ORM e migrazioni di Django (proposta della ricerca tecnica, da confermare nella sezione architettura), FTS5 di SQLite per la ricerca. **Nessuna cifratura** della base dati o dei file (decisione J del 1/12/2026): la protezione sono i permessi del sistema.

## 1. Convenzioni

| tema | regola |
|---|---|
| nomi | tabelle e colonne in italiano, `snake_case`, al singolare (`pratica`, non `pratiche`) |
| chiavi primarie | `id INTEGER PRIMARY KEY` (rowid). In più ogni oggetto pubblico ha un **codice stabile** leggibile (`codice TEXT UNIQUE`), usato negli URL, nelle API e nell'oggetto della PEC |
| date e ore | `TEXT` in ISO 8601 **UTC** con `Z` (`2026-12-01T09:14:03Z`). Le date senza ora (scadenze) sono `TEXT` `AAAA-MM-GG` **nel fuso Europe/Rome**, perché i termini di legge si contano in giorni italiani |
| booleani | `INTEGER NOT NULL CHECK (x IN (0,1))` |
| enum | `TEXT` con `CHECK (x IN (...))`. L'elenco dei valori sta in Python (`enum.StrEnum`) e la migrazione rigenera il `CHECK` |
| JSON | `TEXT CHECK (json_valid(x))`; si interroga con `json_extract` |
| hash | `TEXT` di 64 caratteri esadecimali minuscoli: `CHECK (length(x)=64 AND x NOT GLOB '*[^0-9a-f]*')` |
| denaro | non serve: l'accesso civico via PEC è gratuito. Una richiesta di pagamento dell'ente si registra come evento (E11), con l'importo in centesimi nel `dati` dell'evento |
| cancellazione | nessuna `DELETE` sulle tabelle di dominio. Si usa `stato`/`attivo` (per `ente`: `cessato_il`). Unica eccezione: i dati personali per obbligo GDPR (§ 9) |

**Codici stabili** (esempi):

| oggetto | formato | esempio |
|---|---|---|
| campagna | slug scelto dal proprietario della campagna, `[a-z0-9-]{3,60}` | `contratti-cloud-2026` |
| pratica | `ACO-` + anno + `-` + 6 cifre in base 32 Crockford | `ACO-2026-7K3Q9M` |

Il codice pratica si genera con `secrets.choice` sull'alfabeto Crockford; se l'`INSERT` fallisce con `IntegrityError` sul `UNIQUE(codice)` si rigenera (massimo 5 tentativi, poi errore). 6 caratteri danno 32⁶ ≈ 1,07 miliardi di combinazioni per anno: abbastanza, e il codice resta corto per l'oggetto della PEC.
| messaggio PEC in uscita | Message-ID generato da noi | `<aco.2026-7k3q9m.r1.a8f3@accessocivico.example>` |

Il codice pratica compare nell'oggetto della PEC (`[ACO-2026-7K3Q9M] Richiesta di accesso civico generalizzato`). Serve a collegare le risposte dell'ente, che quasi mai conservano `In-Reply-To`.

## 2. File su disco

Un'istanza è una cartella:

```
istanza/
  dati.db            # dominio (questa sezione), WAL
  coda.db            # coda dei lavori (huey SqliteHuey), separata per non contendere i lock
  archivio/
    blobs/sha256/ab/cd/abcdef…   # contenuto, mai riscritto
  config.toml        # configurazione, mai segreti (12 LOC-R42)
  log/               # log JSON (11 § 2)
  segreti.env        # segreti, permessi 0600, non cifrato (decisione J); mai portachiavi di sistema (12 § 6)
```

La stessa cartella vale in modalità locale e server (12 LOC-R20): non esiste una cartella `privato/` separata; firma autografa e documenti d'identità stanno nell'archivio come blob **privati** (`privato = 1`, file `0600`, mai serviti; 14 FIR-R09). La cartella si sceglie con `--dati` o `ACCESSOCIVICO_DATI`.

**DATI-R01.** All'apertura di ogni connessione a `dati.db`:

```sql
PRAGMA journal_mode = WAL;
PRAGMA synchronous = NORMAL;
PRAGMA foreign_keys = ON;
PRAGMA busy_timeout = 5000;
```

Con Django ≥ 5.1 si passano in `OPTIONS["init_command"]` e si usa `transaction_mode = "IMMEDIATE"` [da verificare sulla documentazione di Django 5.x]. I valori di `busy_timeout` e `synchronous` vanno confermati con un test di carico [da verificare].

**DATI-R02.** Le scritture sono transazioni brevi `BEGIN IMMEDIATE`. Mai dentro una transazione: invio SMTP, chiamata LLM, generazione PDF. Il lavoro lento va in `coda.db` e scrive l'esito con una transazione breve alla fine.

**DATI-R03.** L'applicazione non forza checkpoint del WAL se è attivo Litestream (lo gestisce Litestream).

## 3. Archivio content-addressed

Ogni file che entra o esce (PEC grezza `.eml`, `daticert.xml`, PDF inviato, allegati ricevuti, documento d'identità, input e output dei modelli) si salva **una volta sola** come blob.

**ARC-R01.** Percorso: `archivio/blobs/sha256/<h[0:2]>/<h[2:4]>/<h>`, con `h` = sha256 del contenuto. Nessun file è cifrato (decisione J). I blob privati (`privato = 1`: firma, documenti d'identità, deleghe) hanno permessi `0600` e non si servono mai (07 SEC-R07).

**ARC-R02.** Scrittura atomica: file temporaneo nella stessa cartella `archivio/tmp/`, `fsync`, `os.link` sul percorso finale (se esiste già, si scarta il temporaneo: è lo stesso contenuto), poi riga in `blob` con `INSERT OR IGNORE`. Ordine: **prima il file, poi la riga**. Un file senza riga è innocuo (lo raccoglie la verifica); una riga senza file è un errore grave.

**ARC-R03.** I blob non si sovrascrivono e non si cancellano, salvo i blob con `contiene_dati_personali=1` per cui arriva una richiesta di cancellazione GDPR (§ 9): in quel caso si cancella il file, la riga resta con `cancellato_il` valorizzato e lo sha256 resta come prova.

**ARC-R04.** Verifica: un comando `aco archivio verifica` ricalcola lo sha256 di ogni blob (o di un campione, `--campione 1%`) e controlla che ogni riga abbia il suo file. Esito in `evento` (`archivio.verificato`).

```sql
CREATE TABLE blob (
  sha256        TEXT PRIMARY KEY CHECK (length(sha256)=64 AND sha256 NOT GLOB '*[^0-9a-f]*'),
  byte          INTEGER NOT NULL CHECK (byte >= 0),
  tipo_mime     TEXT NOT NULL,                -- da python-magic o dall'header MIME
  nome_origine  TEXT,                         -- nome file come arrivato, solo informativo
  privato       INTEGER NOT NULL DEFAULT 0 CHECK (privato IN (0,1)),  -- 1 = mai servito né pubblicato (07 SEC-R07)
  contiene_dati_personali INTEGER NOT NULL DEFAULT 0 CHECK (contiene_dati_personali IN (0,1)),
  creato_il     TEXT NOT NULL,
  cancellato_il TEXT                          -- solo GDPR (ARC-R03)
);
```

Esempio:

| sha256 | byte | tipo_mime | nome_origine | privato |
|---|---|---|---|---|
| `9f2c…e1` | 48211 | `message/rfc822` | `ricevuta-consegna.eml` | 0 |
| `41aa…07` | 1830 | `application/xml` | `daticert.xml` | 0 |

## 4. Modello di dominio

```
utente ─┬─< ruolo_utente
        └─< richiedente ─< documento_richiedente
                 │  └─< rappresentanza (persona fisica ↔ persona giuridica)
                 └─< casella_pec
ente ─< ente_recapito (mappatura accesso civico)
template ─< template_versione
campagna ─< campagna_riga ──> pratica
pratica ─< messaggio_pec ─< ricevuta_pec
        ├─< scadenza
        ├─< documento_ricevuto
        ├─< interpretazione ──> chiamata_llm
        ├─< revisione (coda umana)
        └─< segnalazione_anac ─< approvazione
slot_invio (trigger: 1 ogni N giorni per ente)  ← vincolo cardine
evento (append-only, tutto)
api_token, webhook, consegna_webhook, collegamento_telegram, notifica
festivita, impostazione
```

## 5. Schema

Le tabelle di profilo, uso delle caselle, documenti per rapporto, composizione del PDF, invito a pubblicare, correzioni della mappatura, statistiche aggregate e abusi sono nella [10](10-profilo-documenti-estensioni.md) e fanno parte di questo stesso schema (stesse convenzioni, stesso test CA-01).

Lo schema sotto è la **fonte di verità**. I modelli Django lo replicano con `Meta.db_table`, `constraints` e `indexes`; trigger e `CHECK` complessi stanno in migrazioni `RunSQL` (§ 7). Un test confronta lo schema reale (`sqlite_schema`) con questo file (§ 10, CA-01).

### 5.1 Utenti e richiedenti

```sql
CREATE TABLE utente (
  id            INTEGER PRIMARY KEY,
  email         TEXT NOT NULL UNIQUE COLLATE NOCASE,
  nome_visibile TEXT NOT NULL,
  attivo        INTEGER NOT NULL DEFAULT 1 CHECK (attivo IN (0,1)),
  creato_il     TEXT NOT NULL
  -- password e sessioni: tabelle di django.contrib.auth (auth_user collegato 1:1), non duplicate qui
);

CREATE TABLE ruolo_utente (
  utente_id INTEGER NOT NULL REFERENCES utente(id),
  ruolo     TEXT NOT NULL CHECK (ruolo IN ('utente','amministratore')),   -- solo due ruoli (decisione E, 1/12/2026)
  id        INTEGER PRIMARY KEY,
  UNIQUE (utente_id, ruolo)
);
-- Niente ruoli intermedi né ruoli per campagna: su una campagna decide chi l'ha creata (campagna.creata_da).

CREATE TABLE richiedente (
  id            INTEGER PRIMARY KEY,
  utente_id     INTEGER NOT NULL REFERENCES utente(id),
  tipo          TEXT NOT NULL CHECK (tipo IN ('persona_fisica','persona_giuridica')),
  denominazione TEXT NOT NULL,          -- "Mario Rossi" o "Associazione Esempio APS"
  codice_fiscale TEXT NOT NULL,        -- in chiaro, normalizzato (maiuscole, senza spazi); niente cifratura (decisione J)
  dati_personali TEXT CHECK (dati_personali IS NULL OR json_valid(dati_personali)), -- JSON: nascita, residenza/sede, P.IVA
  nome_pubblico TEXT,                   -- mostrato nelle campagne pubbliche; NULL = non pubblico
  creato_il     TEXT NOT NULL,
  UNIQUE (codice_fiscale)
);
```

**UTE-R01.** Nessuna chiave di cifratura né chiave HMAC per i dati del richiedente (decisione J del 1/12/2026): `codice_fiscale` e `dati_personali` stanno in chiaro in `dati.db`, protetto dai permessi (`0600`, 12 LOC-R41) e dalle regole di accesso di 07 SEC-R10.

```sql

-- persona fisica che agisce per una persona giuridica
CREATE TABLE rappresentanza (
  id                  INTEGER PRIMARY KEY,
  persona_fisica_id   INTEGER NOT NULL REFERENCES richiedente(id),
  persona_giuridica_id INTEGER NOT NULL REFERENCES richiedente(id),
  rapporto  TEXT NOT NULL CHECK (rapporto IN ('legale_rappresentante','delegato','socio','dipendente')),
  documento_blob TEXT REFERENCES blob(sha256),   -- delega o visura, blob privato
  valido_dal TEXT NOT NULL, valido_al TEXT,
  CHECK (persona_fisica_id <> persona_giuridica_id)
);

CREATE TABLE documento_richiedente (
  id             INTEGER PRIMARY KEY,
  richiedente_id INTEGER NOT NULL REFERENCES richiedente(id),
  tipo           TEXT NOT NULL CHECK (tipo IN ('carta_identita','passaporto','patente','delega','visura')),
  blob_sha256    TEXT NOT NULL REFERENCES blob(sha256),  -- blob con privato=1
  scade_il       TEXT,                                   -- AAAA-MM-GG
  caricato_il    TEXT NOT NULL
);
```

**RICH-R01.** Il trigger `trg_rappresentanza_tipi` rifiuta una riga se `persona_fisica_id` non è di tipo `persona_fisica` o `persona_giuridica_id` non è di tipo `persona_giuridica`.

**RICH-R02.** Un invio che richiede il documento d'identità (art. 65 CAD, invio da casella che non è il domicilio digitale del richiedente) è bloccato se il documento è scaduto alla data dell'invio. Il controllo sta nello scheduler (§ 6.3, condizione `documento_valido`). Quando serve il documento è materia della sezione legale [da verificare in `docs/legale/analisi.md` § 1, art. 65 CAD].

**RICH-R03.** `codice_fiscale`, `dati_personali` e i blob privati non compaiono mai nelle API pubbliche, nei log e negli eventi.

### 5.2 Caselle PEC

```sql
CREATE TABLE casella_pec (
  id             INTEGER PRIMARY KEY,
  richiedente_id INTEGER NOT NULL REFERENCES richiedente(id),
  indirizzo      TEXT NOT NULL UNIQUE COLLATE NOCASE,   -- es. ricerca@pec.esempio.it
  -- configurazione come un normale programma di posta (decisione H): il gestore è irrilevante
  smtp_host      TEXT NOT NULL,
  smtp_porta     INTEGER NOT NULL DEFAULT 465,
  smtp_tls       TEXT NOT NULL DEFAULT 'ssl' CHECK (smtp_tls IN ('ssl','starttls')),
  imap_host      TEXT NOT NULL,
  imap_porta     INTEGER NOT NULL DEFAULT 993,
  imap_tls       TEXT NOT NULL DEFAULT 'ssl' CHECK (imap_tls IN ('ssl','starttls')),
  utente         TEXT NOT NULL,     -- login, di solito l'indirizzo
  smtp_utente    TEXT,              -- solo se diverso da utente
  imap_utente    TEXT,              -- solo se diverso da utente
  password       TEXT NOT NULL,     -- in chiaro: protezione con i permessi di dati.db (decisione J)
  preset         TEXT,              -- facoltativo, solo promemoria della fonte dei parametri (02 PEC-R05c)
  cartelle       TEXT,              -- JSON facoltativo, es. {"in": "INBOX"} (02 § 4.1)
  e_domicilio_digitale INTEGER NOT NULL DEFAULT 0 CHECK (e_domicilio_digitale IN (0,1)),
  -- limiti di invio della casella (decisione I, 02 PEC-R05); si sommano a giorni_fra_richieste_per_ente
  max_per_minuto INTEGER CHECK (max_per_minuto IS NULL OR max_per_minuto > 0),
  max_per_ora    INTEGER CHECK (max_per_ora IS NULL OR max_per_ora > 0),
  max_per_giorno INTEGER NOT NULL DEFAULT 150 CHECK (max_per_giorno > 0),  -- default 5 / 60 / 150 (02 PEC-R05b), lato applicazione
  pausa_fino_a   TEXT,              -- pausa dopo un errore di limite del fornitore (02 PEC-R18c)
  limite_dimensione_mb  INTEGER NOT NULL DEFAULT 30,
  tipo_ricevuta  TEXT NOT NULL DEFAULT 'completa' CHECK (tipo_ricevuta IN ('completa','breve','sintetica')),
  stato          TEXT NOT NULL DEFAULT 'attiva' CHECK (stato IN ('attiva','sospesa','dismessa')),  -- 02 § 4.2
  motivo_sospensione TEXT CHECK (motivo_sospensione IN ('credenziali','errori_smtp','limite_fornitore','manuale')),
  ultimo_imap_uid INTEGER,          -- per riprendere la lettura (UIDVALIDITY in ultimo_imap_uidvalidity)
  ultimo_imap_uidvalidity INTEGER,
  ultima_lettura_imap_il TEXT,      -- ultima lettura IMAP riuscita: misura le 24 h di PEC-R08
  pause_consecutive INTEGER NOT NULL DEFAULT 0,   -- pause per limite del fornitore senza invii riusciti (02 PEC-R18c-e)
  verificata_il  TEXT,
  ruolo          TEXT NOT NULL DEFAULT 'invio_ricezione' CHECK (ruolo IN ('invio','ricezione','invio_ricezione')),  -- 02 PEC-R03f (D-27)
  taratura       TEXT               -- JSON: stato della taratura prudente dei limiti (02 PEC-R05d), NULL = mai tarata
);
```

**PEC-R01.** `tipo_ricevuta` predefinito `completa`: contiene il testo della richiesta ed è la prova più forte (ricerca PEC § 4).

**PEC-R02.** `limite_invii_giorno` non ha un default: va letto dal contratto del gestore. I valori trovati (Poste circa 200/giorno, Aruba «illimitato») vengono da forum [da verificare]. Lo scheduler non supera mai il limite (§ 6.3).

### 5.3 Enti

Fonte: open data IndicePA. L'import è un comando idempotente (`aco enti importa`) che aggiorna le righe per `codice_ipa` e scrive un evento per ogni cambio di PEC.

```sql
CREATE TABLE ente (
  id              INTEGER PRIMARY KEY,
  codice_ipa      TEXT NOT NULL UNIQUE,     -- es. 'c_h501' (Roma Capitale)
  codice_fiscale  TEXT,
  denominazione   TEXT NOT NULL,
  categoria_ipa   TEXT,                     -- codice categoria IndicePA, es. 'L6' [da verificare tassonomia]
  regione         TEXT,
  provincia       TEXT,
  comune_istat    TEXT,
  pec_istituzionale TEXT COLLATE NOCASE,    -- domicilio digitale da IndicePA
  dominio_pec     TEXT GENERATED ALWAYS AS (lower(substr(pec_istituzionale, instr(pec_istituzionale,'@')+1))) STORED,
  ente_locale_o_regione INTEGER NOT NULL DEFAULT 0 CHECK (ente_locale_o_regione IN (0,1)), -- per il difensore civico
  url_amministrazione_trasparente TEXT,
  cessato_il      TEXT,                     -- data in cui l'ente è sparito da IndicePA; NULL = presente (decisione di Fabio 1/12/2026: niente campo attivo)
  aggiornato_da_ipa_il TEXT NOT NULL
);
CREATE INDEX ix_ente_dominio_pec ON ente(dominio_pec);
CREATE INDEX ix_ente_regione ON ente(regione, categoria_ipa);

-- mappatura accesso civico (specifica § 6): una riga per recapito osservato, storicizzata
CREATE TABLE ente_recapito (
  id        INTEGER PRIMARY KEY,
  ente_id   INTEGER NOT NULL REFERENCES ente(id),
  ruolo     TEXT NOT NULL CHECK (ruolo IN ('ufficio_accesso_civico','ufficio_indicato_at','urp','rpct','protocollo','titolare_potere_sostitutivo','difensore_civico')),
  nome      TEXT,                 -- es. 'Ufficio Relazioni con il Pubblico'
  pec       TEXT COLLATE NOCASE,
  email     TEXT,
  fonte_url TEXT,                 -- pagina AT dove è stato letto
  fonte_blob TEXT REFERENCES blob(sha256),  -- copia della pagina
  modulo_blob TEXT REFERENCES blob(sha256), -- modulo dell'ente, se c'è
  osservato_il TEXT NOT NULL,
  valido    INTEGER NOT NULL DEFAULT 1 CHECK (valido IN (0,1))  -- 0 = superato da un'osservazione più recente
);
CREATE INDEX ix_ente_recapito ON ente_recapito(ente_id, ruolo, valido);
```

**ENTE-R01.** Instradamento (specifica § 6): ufficio dedicato > ufficio indicato in AT > URP > PEC istituzionale IndicePA. Per l'accesso civico **semplice** (dati da pubblicare) il destinatario è l'**RPCT** (art. 5 c. 3 lett. d d.lgs. 33/2013, come riportato in `docs/legale/analisi.md` [da verificare sul testo di legge]). In caso di silenzio il passo successivo è il titolare del potere sostitutivo, non il riesame (PRA-R05). La pratica salva il recapito scelto (`pratica.recapito_id` o `pec_destinatario`) e il motivo (`motivo_instradamento`).

**ENTE-R02.** Il limite per ente (1 ogni N giorni) si conta per **ente** (`ente_id`), non per indirizzo PEC. Due uffici dello stesso ente contano come lo stesso ente.

Esempio di `ente`:

| codice_ipa | denominazione | pec_istituzionale | dominio_pec | ente_locale_o_regione |
|---|---|---|---|---|
| `c_x000` | Comune di Esempio | `protocollo@pec.comune.esempio.it` | `pec.comune.esempio.it` | 1 |

(Dati di esempio, non di un ente reale.)

### 5.4 Template

```sql
CREATE TABLE template (
  id      INTEGER PRIMARY KEY,
  codice  TEXT NOT NULL UNIQUE,    -- es. 'foia-contratto-cig'
  tipo    TEXT NOT NULL CHECK (tipo IN ('richiesta_generalizzato','richiesta_semplice','sollecito','riesame','istanza_potere_sostitutivo','riformulazione','segnalazione_anac'))
);

CREATE TABLE template_versione (
  id           INTEGER PRIMARY KEY,
  template_id  INTEGER NOT NULL REFERENCES template(id),
  versione     INTEGER NOT NULL CHECK (versione > 0),
  corpo_blob   TEXT NOT NULL REFERENCES blob(sha256),   -- sorgente Jinja2
  schema_variabili TEXT NOT NULL CHECK (json_valid(schema_variabili)),  -- JSON Schema delle variabili per riga
  max_documenti INTEGER NOT NULL DEFAULT 5 CHECK (max_documenti BETWEEN 1 AND 5),
  approvato_da INTEGER REFERENCES utente(id),          -- revisore legale
  approvato_il TEXT,
  UNIQUE (template_id, versione)
);
```

**TPL-R01.** Una `template_versione` approvata è immutabile: trigger `trg_template_versione_immutabile` rifiuta `UPDATE` quando `approvato_il IS NOT NULL` (vale anche per `corpo_blob`). Si crea una versione nuova.

**TPL-R02.** `max_documenti ≤ 5` (politica di invio). Lo schema delle variabili limita il numero di documenti richiesti per riga.

### 5.4bis Categorie di richiesta

Il blocco di categoria del [modello di richiesta](../legale/modello-richiesta.md) come oggetto riusabile e versionato; regole in [17](17-categorie-richiesta.md).

```sql
CREATE TABLE categoria_richiesta (
  id         INTEGER PRIMARY KEY,
  codice     TEXT NOT NULL UNIQUE CHECK (codice NOT GLOB '*[^a-z0-9-]*' AND length(codice) BETWEEN 3 AND 60),
  creata_da  INTEGER REFERENCES utente(id),          -- chi può aggiungere versioni (oltre all'amministratore)
  creata_il  TEXT NOT NULL
);

CREATE TABLE categoria_richiesta_versione (
  id           INTEGER PRIMARY KEY,
  categoria_id INTEGER NOT NULL REFERENCES categoria_richiesta(id),
  versione     INTEGER NOT NULL CHECK (versione > 0),
  dati         TEXT NOT NULL CHECK (json_valid(dati)),   -- documento aco.categoria-richiesta/1 (17 § 3)
  sha256       TEXT NOT NULL,                            -- del JSON canonico di dati
  creata_da    INTEGER REFERENCES utente(id),
  creata_il    TEXT NOT NULL,
  UNIQUE (categoria_id, versione)
);

CREATE TRIGGER trg_categoria_versione_immutabile BEFORE UPDATE ON categoria_richiesta_versione
BEGIN SELECT RAISE(ABORT, 'CATEGORIA_VERSIONE_IMMUTABILE'); END;
```

**CAT-R03** (17). Una versione di categoria non si modifica mai: si crea la versione successiva; le campagne e le pratiche già create restano legate alla versione che hanno usato.

### 5.5 Campagne

```sql
CREATE TABLE campagna (
  id            INTEGER PRIMARY KEY,
  codice        TEXT NOT NULL UNIQUE CHECK (codice NOT GLOB '*[^a-z0-9-]*' AND length(codice) BETWEEN 3 AND 60),
  ident_esterno TEXT UNIQUE,            -- identificativo del sistema cliente (es. analisi-spesa-ict)
  titolo        TEXT NOT NULL,
  descrizione   TEXT,
  pubblica      INTEGER NOT NULL CHECK (pubblica IN (0,1)),
  stato         TEXT NOT NULL DEFAULT 'bozza' CHECK (stato IN ('bozza','prova_a_secco','approvata','in_invio','sospesa','completata','archiviata')),
  creata_da     INTEGER NOT NULL REFERENCES utente(id),
  richiedente_id INTEGER NOT NULL REFERENCES richiedente(id),
  casella_id    INTEGER NOT NULL REFERENCES casella_pec(id),   -- casella di invio principale (04 CAM-R03b)
  casella_ricezione_id INTEGER REFERENCES casella_pec(id),      -- domicilio per le risposte (04 CAM-R03c), NULL = casella di invio
  template_versione_id INTEGER NOT NULL REFERENCES template_versione(id),
  categoria_versione_id INTEGER REFERENCES categoria_richiesta_versione(id),  -- facoltativa (17 CAT-R10)
  limiti        TEXT NOT NULL CHECK (json_valid(limiti)),   -- limiti effettivi, vedi CAMP-R01
  telegram_canale TEXT,
  report_url    TEXT,
  creata_il     TEXT NOT NULL,
  approvata_il  TEXT,
  motivo_sospensione TEXT
);

-- pool di caselle di invio della campagna oltre alla principale (04 CAM-R03b, D-27)
CREATE TABLE campagna_casella (
  id          INTEGER PRIMARY KEY,
  campagna_id INTEGER NOT NULL REFERENCES campagna(id),
  casella_id  INTEGER NOT NULL REFERENCES casella_pec(id),
  aggiunta_il TEXT NOT NULL,
  UNIQUE (campagna_id, casella_id)
);

-- una riga del CSV/JSON caricato = un ente con le sue variabili
CREATE TABLE campagna_riga (
  id          INTEGER PRIMARY KEY,
  campagna_id INTEGER NOT NULL REFERENCES campagna(id),
  numero_riga INTEGER NOT NULL,
  ente_id     INTEGER REFERENCES ente(id),          -- NULL se il codice IPA non è stato riconosciuto
  codice_ipa_origine TEXT NOT NULL,
  variabili   TEXT NOT NULL CHECK (json_valid(variabili)),   -- es. {"cig":"Z1A2B3C4D5","anno":2024}
  esito_validazione TEXT NOT NULL CHECK (esito_validazione IN ('ok','ente_sconosciuto','variabili_non_valide','duplicata','ente_inattivo','ente_senza_pec')),
  pratica_id  INTEGER UNIQUE REFERENCES pratica(id),
  UNIQUE (campagna_id, numero_riga)
);
CREATE INDEX ix_campagna_riga_ente ON campagna_riga(campagna_id, ente_id);
```

**CAMP-R01.** `limiti` contiene i limiti effettivi (esempio sotto). Una campagna può solo **restringere** i limiti di istanza (letti da `config.toml` `[limiti]`, 09 CFG-R03): per `giorni_fra_richieste_per_ente` vuol dire un valore **maggiore o uguale** a quello di istanza (`parametro_istanza`). Il controllo avviene in Python al salvataggio e di nuovo all'approvazione (rifiuto se la campagna è più larga). Il campo è facoltativo: se manca vale il valore di istanza. Un limite che l'istanza ha spento (`null`, come `invii_giorno_dominio` con `parametro_istanza` = 0) la campagna lo può accendere con un valore positivo, che è sempre più stretto di «nessun limite» (04 CAM-R05, LIM-R07).

```json
{"giorni_fra_richieste_per_ente": 7, "richieste_aperte_per_ente": 1,
 "tipi_documento_per_richiesta": 5, "cig_per_richiesta": 10, "invii_giorno_dominio": 3,
 "invii_giorno_campagna": [50, 200, 500], "fascia_oraria": ["09:00","12:00"],
 "giorni": [1,2,3,4,5], "pausa_agosto": ["08-05","08-25"],
 "soglia_sospensione_dinieghi_irragionevolezza": 0.02, "soglia_sospensione_anomalie_pec": 0.05,
 "sollecito_giorno": 25}
```

**CAMP-R02.** Una campagna non ha due righe valide per lo stesso ente (`richieste aperte per ente, per campagna = 1`): la seconda riga riceve `esito_validazione='duplicata'`. Indice parziale:

```sql
CREATE UNIQUE INDEX ux_campagna_riga_ente_ok ON campagna_riga(campagna_id, ente_id) WHERE esito_validazione = 'ok';
```

Un ente con `pec_istituzionale` NULL e senza recapito alternativo riceve `esito_validazione='ente_senza_pec'`.

**CAMP-R03.** Questo indice vale **per campagna**: due campagne diverse possono avere ciascuna una pratica aperta verso lo stesso ente (inviate in settimane diverse, § 6). Se il limite `richieste_aperte_per_ente` deve valere su tutta la piattaforma serve in più un indice parziale `UNIQUE` su `pratica(ente_id)` per gli stati aperti, con un criterio di accettazione [decisione di Fabio].

**CAMP-R03.** La campagna passa a `approvata` solo dopo `prova_a_secco` riuscita (evento `campagna.prova_a_secco` con esito ok più recente dell'ultima modifica alle righe) e con un template approvato. Trigger `trg_campagna_approvazione`.

### 5.6 Pratiche

La pratica ha **due assi separati** (lezione di froide): `stato` (dove è il procedimento) ed `esito` (come è finito). Il **ritardo non si salva**: si calcola dalle scadenze (§ 5.8).

```sql
CREATE TABLE pratica (
  id            INTEGER PRIMARY KEY,
  codice        TEXT NOT NULL UNIQUE,            -- ACO-2026-7K3Q9M
  campagna_id   INTEGER REFERENCES campagna(id), -- NULL = pratica singola
  ente_id       INTEGER NOT NULL REFERENCES ente(id),
  richiedente_id INTEGER NOT NULL REFERENCES richiedente(id),
  casella_id    INTEGER NOT NULL REFERENCES casella_pec(id), -- casella da cui è partita la richiesta: risposte, solleciti e riesami (04 CAM-R03b)
  template_versione_id INTEGER NOT NULL REFERENCES template_versione(id),
  tipo_accesso  TEXT NOT NULL CHECK (tipo_accesso IN ('generalizzato','semplice')),
  oggetto       TEXT NOT NULL,                   -- testo breve, pubblico se la campagna è pubblica
  variabili     TEXT NOT NULL CHECK (json_valid(variabili)),
  recapito_id   INTEGER REFERENCES ente_recapito(id),
  pec_destinatario TEXT NOT NULL COLLATE NOCASE,
  motivo_instradamento TEXT NOT NULL,            -- es. 'ufficio_accesso_civico da AT (osservato 2026-11-20)'
  pdf_blob      TEXT REFERENCES blob(sha256),    -- PDF unico della richiesta
  -- elenco unico degli stati: spec 03 § 3.1 (più 'potere_sostitutivo' per l'accesso semplice e 'annullata' prima dell'invio)
  stato TEXT NOT NULL DEFAULT 'bozza' CHECK (stato IN (
    'bozza','approvata','in_coda','inviata','accettata','consegnata','errore_invio',
    'in_attesa_risposta','da_classificare','sospesa_controinteressati','chiarimento_richiesto',
    'sollecitata','riesame_da_decidere','riesame_inviato','potere_sostitutivo','difensore_civico',
    'escalation_da_decidere','chiusa','annullata')),
  -- elenco unico degli esiti: spec 03 § 3.2
  esito TEXT CHECK (esito IN (
    'accolta','accolta_link','parziale','non_detenuto','diniego_motivato','diniego_non_motivato',
    'diniego_irragionevolezza','differita','rinviata_altro_ente','silenzio','ritirata','non_consegnabile')),
  esito_parziale TEXT,                         -- informativo durante la pratica (spec 03 § 3.2)
  stato_precedente TEXT,                       -- per T10/T11 della spec 03
  richiede_revisione INTEGER NOT NULL DEFAULT 0 CHECK (richiede_revisione IN (0,1)),
  data_consegna TEXT,         -- da daticert.xml della ricevuta di consegna (UTC), giorno 0 dei termini
  creata_il     TEXT NOT NULL,
  chiusa_il     TEXT,
  segnalata_anac INTEGER NOT NULL DEFAULT 0 CHECK (segnalata_anac IN (0,1)),  -- T27 (03 WF-R43)
  segnalazione_riferimento TEXT,             -- codice della segnalazione preparata (03 § 8)
  CHECK ((stato = 'chiusa') = (esito IS NOT NULL AND chiusa_il IS NOT NULL)),
  CHECK (stato NOT IN ('consegnata','in_attesa_risposta','sospesa_controinteressati','sollecitata',
                       'riesame_da_decidere','riesame_inviato','potere_sostitutivo','difensore_civico',
                       'escalation_da_decidere') OR data_consegna IS NOT NULL)
);
CREATE INDEX ix_pratica_campagna_stato ON pratica(campagna_id, stato);
CREATE INDEX ix_pratica_ente ON pratica(ente_id, creata_il);
CREATE INDEX ix_pratica_revisione ON pratica(richiede_revisione) WHERE richiede_revisione = 1;
```

**PRA-R01. Transizioni ammesse.** Lo stato cambia solo con la funzione `transita(pratica, nuovo_stato, causa)`, che in una transazione: verifica la transizione, aggiorna `pratica`, scrive un `evento`. Implementazione con **una sola** libreria di macchina a stati invece di codice nostro: `python-statemachine` 3.2 (licenza MIT, compatibile con AGPL-3.0; ultima versione 3.2.2 del 14/10/2026, verificato su PyPI il 1/12/2026). Codice: `aco/pratiche/transizioni.py` (`TRANSIZIONI`, `transita`). Il trigger `trg_pratica_transizione` replica la tabella sotto nel database, così anche un `UPDATE` scritto a mano viene rifiutato.

La tabella completa delle transizioni (eventi, guardie, effetti) è **una sola**: [03 § 5](03-workflow-termini.md#5-tabella-completa-delle-transizioni) (T01-T32). Il trigger `trg_pratica_transizione` si genera da quella tabella (`aco schema genera-trigger`), così codice e database non divergono. In più: `annullata` è ammessa solo da `bozza`, `approvata`, `in_coda`; dopo l'invio si chiude con esito `ritirata` (T30). Un errore PEC porta a `errore_invio` (T06/T07), mai direttamente a `chiusa`: la chiusura con esito `non_consegnabile` è una decisione dell'utente (T09).

**PRA-R01b. Trigger della pratica (implementati, migrazione `aco_pratiche 0002`).** `trg_pratica_transizione` (coppie da→a della tabella; in più `da_classificare → stato_precedente`, T11); `trg_pratica_stato_con_evento` (EVT-R02: l'ultimo evento della pratica dev'essere `pratica.stato_cambiato` con gli stessi `da`/`a`; `transita` scrive l'evento subito prima dell'`UPDATE`, nella stessa transazione, quindi un `UPDATE` scritto a mano è rifiutato con `STATO_SENZA_EVENTO`); `trg_pratica_nasce_bozza` (l'`INSERT` è solo in `bozza`); `trg_pratica_stato_precedente` (entrando in `da_classificare` `stato_precedente` è lo stato di partenza e non cambia finché si resta lì); `trg_pratica_tipo_immutabile` (`tipo_accesso` non cambia, altrimenti PRA-R05 si aggirerebbe); `trg_pratica_potere_sostitutivo_solo_semplice`. Codici di errore in `RAISE(ABORT, …)`. T29 e T30 valgono solo dopo l'invio: prima si usa `annullata`. La riapertura `chiusa → da_classificare` (03 T31) è ammessa: decisione di Fabio del 1/12/2026, PRA-R03. Le transizioni dell'accesso semplice verso e da `potere_sostitutivo` (da `in_attesa_risposta`, `sollecitata`, `riesame_da_decidere`; verso `da_classificare`, `escalation_da_decidere`, `chiusa`) non sono in 03 § 5 e sono una proposta [da verificare con la revisione legale].

**PRA-R05.** Con `tipo_accesso='semplice'` lo stato `riesame` è vietato (trigger `trg_pratica_semplice_no_riesame`): il riesame va al RPCT, che per il semplice è già il destinatario. Dopo il silenzio si passa a `potere_sostitutivo` (art. 2 c. 9-bis L. 241/1990 [da verificare]).

**PRA-R02.** Il sollecito (giorno 25) **non cambia stato**: è un messaggio PEC della pratica con `tipo='sollecito'` e un evento.

**PRA-R03.** Una pratica `annullata` è terminale: nessuna transizione in uscita. Una pratica `chiusa` si può **riaprire** solo con 03 T31 (`chiusa → da_classificare`), quando arriva un messaggio dell'ente dopo la chiusura (risposte tardive); esito e `chiusa_il` si azzerano e l'esito precedente resta nell'evento `pratica.stato_cambiato` (decisione di Fabio del 1/12/2026). Nessun'altra uscita da `chiusa`. Una nuova richiesta allo stesso ente è una **nuova pratica**.

**PRA-R04.** `esito='silenzio'` si assegna solo da decisione umana o a chiusura, mai in automatico a scadenza: la scadenza produce solo l'evento `scadenza.superata` e lo stato `attesa_decisione_umana`.

### 5.7 Messaggi e ricevute PEC

```sql
CREATE TABLE messaggio_pec (
  id           INTEGER PRIMARY KEY,
  pratica_id   INTEGER REFERENCES pratica(id),    -- NULL se non collegato (coda di revisione)
  casella_id   INTEGER NOT NULL REFERENCES casella_pec(id),
  direzione    TEXT NOT NULL CHECK (direzione IN ('uscita','entrata')),
  tipo TEXT NOT NULL CHECK (tipo IN (
    'richiesta','sollecito','riesame','istanza_potere_sostitutivo','riformulazione','segnalazione_anac',  -- uscita
    'risposta_ente','posta_ordinaria','non_riconosciuto')),                                            -- entrata
  message_id   TEXT,                   -- nostro per l'uscita (email.utils.make_msgid); per l'entrata quello dell'originale, se c'è
  chiave_entrata TEXT,                 -- entrata: identificativo_pec della busta, o sha256 dell'.eml se manca
  tentativo    INTEGER NOT NULL DEFAULT 1,
  da           TEXT NOT NULL COLLATE NOCASE,
  a            TEXT NOT NULL COLLATE NOCASE,
  oggetto      TEXT NOT NULL,
  eml_blob     TEXT REFERENCES blob(sha256),  -- uscita: messaggio come inviato; entrata: busta completa
  postacert_blob TEXT REFERENCES blob(sha256),  -- entrata PEC: postacert.eml estratto
  stato_pec TEXT NOT NULL CHECK (stato_pec IN (
    'in_coda','inviato','accettato','non_accettato','consegnato','preavviso_mancata_consegna',
    'mancata_consegna','virus','senza_ricevuta_24h','ricevuto','errore_invio')),
  -- nessuna colonna sulle firme digitali: non si verificano (D-32, 02 § 8; firma_gestore tolta nella 0.12)
  inviato_il   TEXT,
  ricevuto_il  TEXT,
  imap_uid     INTEGER,
  -- uscita, dialogo SMTP (02 § 5): smtp_iniziato_il valorizzato e smtp_esito NULL = invio in corso
  -- o interrotto da un riavvio (PEC-R19: mai reinviato in automatico)
  smtp_iniziato_il TEXT,               -- inizio dell'ultimo tentativo; conta per i limiti della casella (02 PEC-R05)
  smtp_tentativi INTEGER NOT NULL DEFAULT 0,
  smtp_esito   TEXT,                   -- risposta del server all'ultimo tentativo, troncata a 500 caratteri
  prossimo_tentativo_il TEXT,          -- dopo un 4xx (02 PEC-R18)
  richiede_revisione INTEGER NOT NULL DEFAULT 0 CHECK (richiede_revisione IN (0,1)),
  CHECK (direzione = 'uscita' AND message_id IS NOT NULL OR direzione = 'entrata' AND chiave_entrata IS NOT NULL),
  UNIQUE (casella_id, direzione, message_id),
  UNIQUE (casella_id, chiave_entrata)
);
CREATE INDEX ix_messaggio_pratica ON messaggio_pec(pratica_id, direzione, tipo);
CREATE INDEX ix_messaggio_attesa ON messaggio_pec(stato_pec, inviato_il) WHERE direzione = 'uscita';

CREATE TABLE ricevuta_pec (
  id           INTEGER PRIMARY KEY,
  messaggio_id INTEGER REFERENCES messaggio_pec(id),   -- NULL se X-Riferimento-Message-ID non trova nulla
  casella_id   INTEGER NOT NULL REFERENCES casella_pec(id),
  tipo TEXT NOT NULL CHECK (tipo IN ('accettazione','non-accettazione','presa-in-carico','avvenuta-consegna',
                                     'errore-consegna','preavviso-errore-consegna','rilevazione-virus')),  -- X-Ricevuta
  riferimento_message_id TEXT NOT NULL,   -- X-Riferimento-Message-ID
  identificativo_pec TEXT NOT NULL,       -- daticert: dati/identificativo
  gestore_emittente TEXT,
  data_certificata TEXT NOT NULL,         -- daticert: dati/data (giorno+ora+zona) convertita in UTC
  consegna     TEXT COLLATE NOCASE,       -- daticert: dati/consegna
  errore       TEXT,                      -- attributo errore di <postacert>
  errore_esteso TEXT,
  tipo_ricevuta TEXT CHECK (tipo_ricevuta IN ('completa','breve','sintetica')),
  eml_blob     TEXT NOT NULL REFERENCES blob(sha256),
  daticert_blob TEXT NOT NULL REFERENCES blob(sha256),
  ricevuta_il  TEXT NOT NULL,             -- quando l'abbiamo letta via IMAP
  UNIQUE (casella_id, identificativo_pec, tipo)
);
CREATE INDEX ix_ricevuta_rif ON ricevuta_pec(riferimento_message_id);
```

**PEC-R03.** Il Message-ID di uscita è generato prima dell'invio e salvato con `stato_pec='in_coda'`. Se l'invio SMTP fallisce dopo il salvataggio, al nuovo tentativo si riusa la stessa riga (`tentativo` +1 solo se si genera un nuovo Message-ID). `UNIQUE(casella_id, chiave_entrata)` rende idempotente la rilettura IMAP anche per i messaggi senza Message-ID.

**PEC-R04.** Collegamento delle ricevute: `X-Riferimento-Message-ID` = `messaggio_pec.message_id`; in mancanza, `daticert.xml/dati/msgid`. Una ricevuta che non trova il messaggio resta con `messaggio_id NULL` e apre una `revisione` di tipo `ricevuta_orfana`.

**PEC-R05.** Collegamento delle risposte dell'ente (in ordine): `In-Reply-To`/`References` del `postacert.eml`; codice pratica `ACO-AAAA-XXXXXX` nell'oggetto o nel testo; mittente = `pec_destinatario` di **una sola** pratica aperta. Altrimenti `pratica_id NULL` e revisione `messaggio_non_collegato`.

**PEC-R06.** Aggiornamento di `messaggio_pec.stato_pec` dalle ricevute: `accettazione → accettato`; `non-accettazione → non_accettato`; `avvenuta-consegna → consegnato`; `preavviso-errore-consegna → preavviso_mancata_consegna`; `errore-consegna → mancata_consegna`; `rilevazione-virus → virus`. `presa-in-carico` si salva ma non cambia stato. Uno stato finale (`consegnato`, `mancata_consegna`, `non_accettato`, `virus`) non torna indietro.

**PEC-R07.** Alla ricevuta `avvenuta-consegna` del messaggio `tipo='richiesta'`: `pratica.data_consegna = ricevuta.data_certificata`, transizione `inviata → consegnata → in_attesa_risposta`, creazione delle scadenze (§ 5.8). La data è quella **certificata in `daticert.xml`**, non quella di invio né quella di lettura IMAP.

**PEC-R08.** Se dopo 24 h da `inviato_il`, misurate fino all'**ultima lettura IMAP riuscita** della casella (non all'orologio), non c'è ricevuta di consegna né di errore: `stato_pec='senza_ricevuta_24h'`, evento `pec.anomalia` e revisione. Se arriva dopo, la ricevuta vince e la revisione si chiude.

**PEC-R09.** Firme digitali: nessuna verifica e nessuna colonna (decisione D-32 del 9/12/2026, 02 § 8). La ricevuta vale per i suoi metadati (`X-Ricevuta`, `daticert.xml`); le scadenze partono dalla `data_certificata` della consegna come in PEC-R07. Fino alla 0.11 `firma_gestore='non_valida'` apriva una revisione e bloccava le scadenze.

**PEC-R10.** Se la casella IMAP non è leggibile, non si genera nessuna anomalia `senza_ricevuta_24h`: si genera l'evento `casella.illeggibile` e una revisione.

**PEC-R10.** Più destinatari: le nostre PEC hanno **un solo destinatario** (`a`). Il CC all'RPCT per la segnalazione ANAC è un secondo `messaggio_pec`. Così ogni ricevuta di consegna corrisponde a un solo messaggio.

Esempio di `ricevuta_pec`:

| tipo | riferimento_message_id | identificativo_pec | data_certificata | consegna |
|---|---|---|---|---|
| `accettazione` | `<aco.2026-7k3q9m.r1.a8f3@…>` | `opec210.20261202091402.12345.01.1.1@pec.gestore.example` | `2026-12-02T08:14:02Z` | |
| `avvenuta-consegna` | `<aco.2026-7k3q9m.r1.a8f3@…>` | `opec210.20261202091402.12345.01.1.1@pec.gestore.example` | `2026-12-02T08:14:09Z` | `protocollo@pec.comune.esempio.it` |

Caso limite: consegna il 2/12 alle 00:30 ora italiana = 1/12 23:30 UTC. Il giorno 0 dei termini è il **2/12** (si converte in Europe/Rome prima di prendere la data).

### 5.8 Scadenze

```sql
CREATE TABLE scadenza (
  id          INTEGER PRIMARY KEY,
  pratica_id  INTEGER NOT NULL REFERENCES pratica(id),
  tipo TEXT NOT NULL CHECK (tipo IN ('risposta_ente','sollecito','riesame_rpct','potere_sostitutivo',
                                     'ricorso_tar','difensore_civico','controllo_registro_accessi')),
  chi_agisce  TEXT NOT NULL CHECK (chi_agisce IN ('ente','rpct','utente','sistema')),
  data_inizio TEXT NOT NULL,      -- AAAA-MM-GG Europe/Rome (giorno 0, non contato)
  giorni      INTEGER NOT NULL,
  giorni_sospensione INTEGER NOT NULL DEFAULT 0,
  scade_il    TEXT NOT NULL,      -- calcolata, già prorogata se festiva
  regola      TEXT NOT NULL,      -- es. 'ente_v1: calendario, proroga dom+festivi nazionali'
  stima       INTEGER NOT NULL DEFAULT 0 CHECK (stima IN (0,1)),   -- 1 = data stimata (es. controinteressati)
  stato       TEXT NOT NULL DEFAULT 'aperta' CHECK (stato IN ('aperta','rispettata','superata','annullata','sostituita')),
  sostituita_da INTEGER REFERENCES scadenza(id)
);
CREATE INDEX ix_scadenza_aperte ON scadenza(scade_il) WHERE stato = 'aperta';

CREATE TABLE festivita (
  data   TEXT PRIMARY KEY,       -- AAAA-MM-GG
  nome   TEXT NOT NULL,
  ambito TEXT NOT NULL DEFAULT 'nazionale'
);
```

**SCA-R01.** Calcolo (ricerca legale § 2, da validare con la revisione legale [da verificare]): giorni di calendario; il giorno iniziale non si conta; `scade_il = data_inizio + giorni + giorni_sospensione`; se cade di domenica o in `festivita` nazionale si sposta al primo giorno utile. Per le **nostre** scadenze (`chi_agisce='utente'`, es. ricorso TAR) anche il sabato sposta, ma l'avviso all'utente usa la data **non** prorogata (la più prudente). Nessuna sospensione feriale di agosto nel calcolo dei termini dell'ente. Per `ricorso_tar` la sospensione feriale dei termini processuali (L. 742/1969, art. 54 c.p.a.) e lo spostamento del sabato (art. 155 c.p.c.) si applicherebbero [da verificare]: l'avviso all'utente usa comunque la data non prorogata e dice che la data legale reale può essere più tarda. Le festività si caricano con la libreria **`holidays`** (`holidays.Italy`), non a mano; Pasquetta compresa.

**SCA-R02.** Le scadenze non si modificano: un cambio (es. sospensione per controinteressati) crea una nuova riga e segna la vecchia `sostituita`. Così la cronologia resta leggibile.

**SCA-R03.** Il ritardo è una **vista**, non una colonna:

```sql
CREATE VIEW v_pratica_ritardo AS
SELECT p.id AS pratica_id, s.tipo, s.scade_il,
       CAST(julianday(date('now','localtime')) - julianday(s.scade_il) AS INTEGER) AS giorni_ritardo
FROM pratica p JOIN scadenza s ON s.pratica_id = p.id
WHERE s.stato = 'aperta' AND s.scade_il < date('now','localtime');
```

(Il server gira con `TZ=Europe/Rome`; in alternativa la data di oggi si passa come parametro dall'applicazione.)

Esempio: consegna 2/3/2027 → `risposta_ente` scade il 1/4/2027 (30 giorni, 2/3 non contato); `sollecito` il 27/3/2027 (giorno 25, è sabato: per il sollecito vale la politica di invio, che rinvia al primo giorno lavorativo: lunedì 29/3 è Pasquetta, quindi martedì 30/3 negli orari d'ufficio).

### 5.9 Documenti ricevuti

```sql
CREATE TABLE documento_ricevuto (
  id           INTEGER PRIMARY KEY,
  pratica_id   INTEGER NOT NULL REFERENCES pratica(id),
  messaggio_id INTEGER REFERENCES messaggio_pec(id),
  tipo         TEXT NOT NULL CHECK (tipo IN ('allegato','link')),
  blob_sha256  TEXT REFERENCES blob(sha256),   -- allegato, o copia scaricata del link
  url          TEXT,
  nome_file    TEXT,
  oscuramento  TEXT NOT NULL DEFAULT 'da_fare' CHECK (oscuramento IN ('da_fare','proposto','fatto','non_serve',
                                                                     'fallito','non_pubblicabile')),  -- 15 § 5
  blob_oscurato TEXT REFERENCES blob(sha256),
  pubblico     INTEGER NOT NULL DEFAULT 0 CHECK (pubblico IN (0,1)),
  documento_id INTEGER REFERENCES testo_documento(id),  -- il file della risposta (20 ANR-R01)
  oscuramenti  TEXT CHECK (json_valid(oscuramenti)),   -- registro ANO-R19: regole e occorrenze, mai il testo
  revisionato_da INTEGER REFERENCES utente(id),        -- revisione umana obbligatoria (15 § 6)
  revisionato_il TEXT,
  CHECK (tipo = 'allegato' AND blob_sha256 IS NOT NULL OR tipo = 'link' AND url IS NOT NULL),
  CHECK (pubblico = 0 OR oscuramento IN ('non_serve','fatto'))
);
CREATE INDEX ix_documento_pratica ON documento_ricevuto(pratica_id);
```

**DOC-R01.** Un documento diventa pubblico solo se la campagna è pubblica **e** l'oscuramento è `non_serve` o `fatto` (vincolo `CHECK` più trigger che controlla `campagna.pubblica`). Proposta: il trigger `trg_campagna_non_ritorna_privata` (`BEFORE UPDATE OF pubblica ON campagna`) rifiuta il passaggio 1→0, perché documenti ed eventi già pubblicati sono già usciti; l'alternativa è propagare `pubblico=0` ai documenti [decisione di Fabio, anche su cosa fare degli eventi già pubblici]. Se `fatto`, si pubblica `blob_oscurato`, mai l'originale.

### 5.10 LLM, interpretazioni e revisione umana

```sql
CREATE TABLE chiamata_llm (
  id            INTEGER PRIMARY KEY,
  fornitore     TEXT NOT NULL,      -- nome in configurazione, es. 'locale'
  tipo_fornitore TEXT NOT NULL CHECK (tipo_fornitore IN ('openai_compatibile','cli')),
  modello       TEXT NOT NULL,
  versione_istruzioni TEXT NOT NULL,   -- es. 'interpreta-v3'
  input_blob    TEXT NOT NULL REFERENCES blob(sha256),
  output_blob   TEXT REFERENCES blob(sha256),
  esito         TEXT NOT NULL CHECK (esito IN ('ok','schema_non_valido','timeout','errore')),
  token_input   INTEGER, token_output INTEGER,
  durata_ms     INTEGER,
  eseguita_il   TEXT NOT NULL,
  chiave_cache  TEXT,               -- 05 LLM-R37: sha256 di (input, pacchetto, modello, parametri)
  costo_eur     REAL                -- 05 LLM-R60, stimato se il fornitore non dà i token
);
CREATE INDEX ix_chiamata_llm_cache ON chiamata_llm(chiave_cache) WHERE chiave_cache IS NOT NULL;

CREATE TABLE interpretazione (
  id            INTEGER PRIMARY KEY,
  messaggio_id  INTEGER NOT NULL REFERENCES messaggio_pec(id),
  chiamata_id   INTEGER REFERENCES chiamata_llm(id),    -- NULL se fatta da una persona
  autore_id     INTEGER REFERENCES utente(id),
  tipo TEXT NOT NULL CHECK (tipo IN ('documenti','link','chiarimenti','diniego','diniego_parziale','differimento',
                                     'controinteressati','incompetenza','ricevuta_protocollo','richiesta_pagamento',
                                     'risposta_automatica','parere_garante','altro')),  -- 05 § 3
  dati          TEXT NOT NULL CHECK (json_valid(dati)),  -- JSON completo (specifica § 5)
  confidenza    REAL CHECK (confidenza BETWEEN 0 AND 1),
  applicata     INTEGER NOT NULL DEFAULT 0 CHECK (applicata IN (0,1)),
  creata_il     TEXT NOT NULL,
  CHECK (chiamata_id IS NOT NULL OR autore_id IS NOT NULL)
);
CREATE UNIQUE INDEX ux_interpretazione_applicata ON interpretazione(messaggio_id) WHERE applicata = 1;

CREATE TABLE revisione (
  id          INTEGER PRIMARY KEY,
  tipo TEXT NOT NULL CHECK (tipo IN ('interpretazione','ricevuta_orfana','messaggio_non_collegato',
                                     'pec_anomalia','scadenza','campagna_sospesa','segnalazione_anac')),
  pratica_id  INTEGER REFERENCES pratica(id),
  messaggio_id INTEGER REFERENCES messaggio_pec(id),
  campagna_id INTEGER REFERENCES campagna(id),
  ricevuta_id INTEGER REFERENCES ricevuta_pec(id),   -- ricevuta orfana (PEC-R04)
  motivo      TEXT NOT NULL,
  stato       TEXT NOT NULL DEFAULT 'aperta' CHECK (stato IN ('aperta','presa','chiusa')),
  assegnata_a INTEGER REFERENCES utente(id),
  decisione   TEXT,
  aperta_il   TEXT NOT NULL, chiusa_il TEXT
);
CREATE INDEX ix_revisione_aperte ON revisione(tipo, aperta_il) WHERE stato <> 'chiusa';

-- confronto fra ciò che l'ente ha dato e il ripiego della pratica (17 § 6)
CREATE TABLE valutazione_ripiego (
  id           INTEGER PRIMARY KEY,
  pratica_id   INTEGER NOT NULL REFERENCES pratica(id),
  messaggio_id INTEGER REFERENCES messaggio_pec(id),   -- la risposta valutata, se nota
  motivi       TEXT NOT NULL CHECK (json_valid(motivi)),  -- motivi ostativi pertinenti
  voci         TEXT NOT NULL CHECK (json_valid(voci)),    -- [{"motivo","voce","ricevuta"}]
  proposta     TEXT NOT NULL CHECK (proposta IN ('parziale_utile','riesame','nessun_ripiego')),  -- regole
  decisione    TEXT NOT NULL CHECK (decisione IN ('parziale_utile','riesame')),                  -- persona
  argomenti    TEXT,                                    -- proposta di argomenti per il riesame
  nota         TEXT,
  autore_id    INTEGER NOT NULL REFERENCES utente(id),
  creata_il    TEXT NOT NULL
);
```

### 5.10bis Analisi delle risposte: testo dei documenti, schemi di estrazione, estrazioni (spec 20)

```sql
-- ogni documento di una risposta (corpo, allegato, file dentro p7m/zip/eml) con il testo estratto (20 ANR-R01)
CREATE TABLE testo_documento (
  id            INTEGER PRIMARY KEY,
  messaggio_id  INTEGER NOT NULL REFERENCES messaggio_pec(id),
  numero        INTEGER NOT NULL,                       -- D0 corpo, D1, D2, ... nell'ordine di lettura
  percorso      TEXT NOT NULL,                          -- 'allegati.zip/contratto.pdf.p7m/contratto.pdf'
  nome          TEXT NOT NULL,
  livello       INTEGER NOT NULL,                       -- 0 corpo; contenitori annidati al massimo 3 (05 § 9)
  tipo_mime     TEXT NOT NULL,
  blob_sha256   TEXT REFERENCES blob(sha256),           -- il documento
  testo_blob    TEXT REFERENCES blob(sha256),           -- il testo estratto
  metodo        TEXT NOT NULL,                          -- corpo, html, pdf, ocr, p7m, zip, eml, docx, odt, xlsx, testo
  esito         TEXT NOT NULL CHECK (esito IN ('ok','contenitore','vuoto','ocr_non_disponibile','non_supportato',
                                               'cifrato','errore','troppi_file','troppo_grande','profondita',
                                               'percorso_non_ammesso')),
  caratteri     INTEGER NOT NULL DEFAULT 0,
  pagine        INTEGER,
  versione_strumento TEXT NOT NULL,                     -- si ricalcola solo se cambia (LLM-R82)
  creato_il     TEXT NOT NULL,
  CONSTRAINT ux_testo_documento UNIQUE (messaggio_id, versione_strumento, percorso)
);

-- documento aco.schema-estrazione/1 (20 § 3): domande, campi, mappatura al consumatore, KPI; mai modificato
CREATE TABLE schema_estrazione_versione (
  id         INTEGER PRIMARY KEY,
  codice     TEXT NOT NULL CHECK (codice NOT GLOB '*[^a-z0-9-]*' AND length(codice) BETWEEN 3 AND 60),
  versione   INTEGER NOT NULL CHECK (versione > 0),
  dati       TEXT NOT NULL CHECK (json_valid(dati)),
  sha256     TEXT NOT NULL,                             -- del JSON canonico (come 17 CAT-R02)
  creata_da  INTEGER REFERENCES utente(id),
  creata_il  TEXT NOT NULL,
  CONSTRAINT ux_schema_estrazione_versione UNIQUE (codice, versione)
);
CREATE TRIGGER trg_schema_estrazione_versione_immutabile BEFORE UPDATE ON schema_estrazione_versione
BEGIN SELECT RAISE(ABORT, 'SCHEMA_ESTRAZIONE_VERSIONE_IMMUTABILE'); END;

-- campi estratti da un documento: proposta dell'LLM (chiamata) o decisione umana (autore), mai sovrascritta
CREATE TABLE estrazione (
  id            INTEGER PRIMARY KEY,
  messaggio_id  INTEGER NOT NULL REFERENCES messaggio_pec(id),
  documento_id  INTEGER REFERENCES testo_documento(id),
  schema_id     INTEGER NOT NULL REFERENCES schema_estrazione_versione(id),
  chiamata_id   INTEGER REFERENCES chiamata_llm(id),
  autore_id     INTEGER REFERENCES utente(id),
  stato         TEXT NOT NULL DEFAULT 'proposta' CHECK (stato IN ('proposta','confermata','corretta','scartata')),
  dati          TEXT NOT NULL CHECK (json_valid(dati)),  -- aco.estrazione/1: valori validati con citazione e confidenza
  confidenza    REAL,                                    -- minima fra i valori validi
  creata_il     TEXT NOT NULL,
  CHECK (chiamata_id IS NOT NULL OR autore_id IS NOT NULL)
);
CREATE INDEX ix_estrazione_messaggio ON estrazione(messaggio_id);

-- scheda dei metadati di un file ricevuto (20 § 2bis, ANR-R08, D-32): proposta dell'LLM o correzione umana
CREATE TABLE metadati_documento (
  id            INTEGER PRIMARY KEY,
  messaggio_id  INTEGER NOT NULL REFERENCES messaggio_pec(id),
  documento_id  INTEGER NOT NULL REFERENCES testo_documento(id),
  chiamata_id   INTEGER REFERENCES chiamata_llm(id),
  autore_id     INTEGER REFERENCES utente(id),
  stato         TEXT NOT NULL DEFAULT 'proposta' CHECK (stato IN ('proposta','corretta')),
  dati          TEXT NOT NULL CHECK (json_valid(dati)),  -- aco.metadati-documento/1: che_cosa, titolo, autore, data,
                                                         -- protocollo, cig, voci_richieste, soddisfa, sintesi, citazioni
  confidenza    REAL,
  creata_il     TEXT NOT NULL,
  CHECK (chiamata_id IS NOT NULL OR autore_id IS NOT NULL)
);
CREATE INDEX ix_metadati_documento ON metadati_documento(documento_id);
```

Per ogni file vale l'ultima riga: una correzione umana è una riga nuova con l'autore, la proposta resta (come `estrazione`).

**LLM-R01.** Applicazione automatica solo se `confidenza ≥ revisione_umana_sotto_confidenza` (default 0,8) **e** `tipo` in `('ricevuta_protocollo','documenti','link')`. Tutti gli altri tipi (dinieghi, chiarimenti, controinteressati, differimento, incompetenza, altro) aprono una `revisione`. `pratica.richiede_revisione=1` finché c'è una revisione aperta sulla pratica.

**LLM-R02.** Il prompt completo e il messaggio vanno nell'`input_blob` (marcato `contiene_dati_personali=1`); la riproducibilità è data da `modello` + `versione_istruzioni` + `input_blob`.

### 5.11 Segnalazioni ANAC (mai automatiche)

```sql
CREATE TABLE segnalazione_anac (
  id           INTEGER PRIMARY KEY,
  codice       TEXT NOT NULL UNIQUE,
  tipo         TEXT NOT NULL CHECK (tipo IN ('singola','cumulativa')),
  motivo       TEXT NOT NULL CHECK (motivo IN ('silenzio_ente_e_rpct','diniego_non_motivato','inadempienza_sistema')),
  template_versione_id INTEGER NOT NULL REFERENCES template_versione(id),
  pdf_blob     TEXT REFERENCES blob(sha256),
  stato        TEXT NOT NULL DEFAULT 'bozza' CHECK (stato IN ('bozza','approvata','inviata','risposta_ricevuta','chiusa','scartata')),
  messaggio_id INTEGER REFERENCES messaggio_pec(id),
  creata_da    INTEGER NOT NULL REFERENCES utente(id),
  creata_il    TEXT NOT NULL
);
CREATE TABLE segnalazione_pratica (
  segnalazione_id INTEGER NOT NULL REFERENCES segnalazione_anac(id),
  pratica_id      INTEGER NOT NULL REFERENCES pratica(id),
  PRIMARY KEY (segnalazione_id, pratica_id)
);
CREATE TABLE approvazione (
  id              INTEGER PRIMARY KEY,
  segnalazione_id INTEGER NOT NULL REFERENCES segnalazione_anac(id),
  utente_id       INTEGER NOT NULL REFERENCES utente(id),
  ruolo           TEXT NOT NULL CHECK (ruolo IN ('proprietario')),  -- decisione E: decide chi possiede la campagna
  pdf_blob        TEXT NOT NULL REFERENCES blob(sha256),   -- versione approvata
  approvata_il    TEXT NOT NULL,
  sessione_web_id TEXT NOT NULL,          -- sessione web autenticata da cui arriva l'approvazione
  richiesta_http_id TEXT NOT NULL,        -- id della richiesta HTTP (registro di accesso)
  UNIQUE (segnalazione_id)
);
```

**ANAC-R01.** Trigger `trg_segnalazione_invio`: `stato` passa ad `approvata` o `inviata` **solo se** esiste una riga in `approvazione` sul `pdf_blob` attuale, dell'utente `creata_da` della campagna (o titolare della pratica singola), da sessione web (niente 2FA, decisione G). Decisione E: le revisioni le fa chi possiede la campagna, senza un passaggio obbligatorio dell'amministratore; funziona anche in modalità locale con un solo utente (12 LOC-R43). L'amministratore può solo bloccare per abuso (sospensione dell'account o della campagna). [proposta per Fabio: una seconda approvazione facoltativa, mai obbligatoria] Se il PDF cambia, l'approvazione decade.

**ANAC-R02.** Nessun job della coda può creare una `approvazione`: la tabella si scrive solo da una richiesta web autenticata di un utente con il ruolo indicato (controllo in Python; `sessione_web_id` e `richiesta_http_id` sono `NOT NULL` e il worker non ne ha; verifica in CA-08 con una chiamata reale dal worker). Il sistema al più **propone** (revisione di tipo `segnalazione_anac`).

**ANAC-R03.** Il `messaggio_pec` di una segnalazione ha `tipo='segnalazione_anac'`; lo scheduler rifiuta di inviarlo se la segnalazione non è `approvata`. Le segnalazioni non consumano lo slot dell'ente (politica di invio).

### 5.12 API, webhook, Telegram, notifiche

```sql
CREATE TABLE api_token (
  id          INTEGER PRIMARY KEY,
  utente_id   INTEGER NOT NULL REFERENCES utente(id),
  nome        TEXT NOT NULL,                -- es. 'analisi-spesa-ict produzione'
  prefisso    TEXT NOT NULL UNIQUE,         -- primi 8 caratteri, mostrati nell'interfaccia
  hash        TEXT NOT NULL UNIQUE,         -- sha256 del token; il token in chiaro si mostra una volta sola
  ambiti      TEXT NOT NULL CHECK (json_valid(ambiti)),  -- es. ["campagne:scrivi","pratiche:leggi"]
  creato_il   TEXT NOT NULL, scade_il TEXT, revocato_il TEXT, ultimo_uso_il TEXT
);

CREATE TABLE webhook (
  id          INTEGER PRIMARY KEY,
  token_id    INTEGER NOT NULL REFERENCES api_token(id),
  url         TEXT NOT NULL CHECK (url LIKE 'https://%'),
  segreto_rif TEXT NOT NULL,                -- per la firma HMAC del corpo, in segreti/
  filtro_tipi TEXT NOT NULL CHECK (json_valid(filtro_tipi)),   -- tipi di evento
  campagna_id INTEGER REFERENCES campagna(id),
  attivo      INTEGER NOT NULL DEFAULT 1 CHECK (attivo IN (0,1))
);
CREATE TABLE consegna_webhook (
  webhook_id  INTEGER NOT NULL REFERENCES webhook(id),
  evento_id   INTEGER NOT NULL REFERENCES evento(id),
  tentativi   INTEGER NOT NULL DEFAULT 0,
  esito       TEXT NOT NULL DEFAULT 'in_attesa' CHECK (esito IN ('in_attesa','ok','fallita')),
  ultimo_http INTEGER, prossimo_tentativo_il TEXT,
  PRIMARY KEY (webhook_id, evento_id)
);

CREATE TABLE collegamento_telegram (
  utente_id    INTEGER PRIMARY KEY REFERENCES utente(id),
  chat_id      INTEGER UNIQUE,
  codice_monouso_hash TEXT,  codice_scade_il TEXT,
  collegato_il TEXT
);

CREATE TABLE notifica (
  id         INTEGER PRIMARY KEY,
  evento_id  INTEGER NOT NULL REFERENCES evento(id),
  canale     TEXT NOT NULL CHECK (canale IN ('telegram_pubblico','telegram_personale','email')),
  destinatario TEXT NOT NULL,   -- chat_id, nome canale o email
  stato      TEXT NOT NULL DEFAULT 'in_attesa' CHECK (stato IN ('in_attesa','inviata','fallita','soppressa')),
  inviata_il TEXT,
  UNIQUE (evento_id, canale, destinatario)
);

CREATE TABLE impostazione (
  chiave TEXT PRIMARY KEY,
  valore TEXT NOT NULL CHECK (json_valid(valore)),
  aggiornata_il TEXT NOT NULL
);
```

**API-R01.** Il token si genera con `secrets.token_urlsafe(32)`; nel database va solo lo sha256. Confronto in tempo costante (`hmac.compare_digest`).

**API-R02.** `UNIQUE(evento_id, canale, destinatario)` e `PRIMARY KEY(webhook_id, evento_id)` rendono idempotente la consegna: un worker che riparte non manda due volte la stessa notifica.

## 6. Vincolo cardine: al massimo 1 richiesta ogni N giorni per ente

Un solo parametro, `giorni_fra_richieste_per_ente` (predefinito **7**), decide la frequenza massima verso lo stesso ente. **Perché esiste:** serve a non dare noia all'ente; un ufficio che riceve dieci richieste in una settimana risponde peggio e può giudicarle irragionevoli. Decisione di Fabio del 1/12/2026 (D-01 risolta): sostituisce la doppia regola «settimana ISO + 7 giorni».

```sql
CREATE TABLE parametro_istanza (           -- parametri semplici dell'istanza, letti anche dai trigger
  nome   TEXT PRIMARY KEY,
  valore INTEGER NOT NULL,
  spiegazione TEXT NOT NULL
);
INSERT INTO parametro_istanza VALUES ('giorni_fra_richieste_per_ente', 7,
  'Al massimo 1 richiesta ogni N giorni allo stesso ente, su tutta l''istanza: serve a non dare noia all''ente.');

CREATE TABLE slot_invio (
  id            INTEGER PRIMARY KEY,
  ente_id       INTEGER NOT NULL REFERENCES ente(id),
  giorno        TEXT NOT NULL,                     -- AAAA-MM-GG Europe/Rome dell'invio reale (la prenotazione precede subito l'SMTP)
  pratica_id    INTEGER NOT NULL REFERENCES pratica(id),   -- non UNIQUE: un nuovo tentativo prende un nuovo slot
  pec_norm      TEXT NOT NULL,                     -- PEC del destinatario in minuscolo, senza spazi (04 LIM-R05)
  messaggio_id  INTEGER UNIQUE REFERENCES messaggio_pec(id),
  stato         TEXT NOT NULL DEFAULT 'prenotato' CHECK (stato IN ('prenotato','usato','non_partito','fallito_consegna')),
  prenotato_il  TEXT NOT NULL
);
CREATE INDEX ix_slot_ente_giorno ON slot_invio(ente_id, giorno);
CREATE INDEX ix_slot_pec_giorno ON slot_invio(pec_norm, giorno);

-- unica regola: almeno N giorni dall'ultimo slot dello stesso ente. Il confronto su pec_norm è solo una difesa:
-- due righe `ente` diverse con la stessa PEC destinataria (doppioni di IndicePA) sono lo stesso ente (06 ENT-R33)
CREATE TRIGGER trg_slot_n_giorni BEFORE INSERT ON slot_invio
WHEN EXISTS (SELECT 1 FROM slot_invio s
             WHERE (s.ente_id = NEW.ente_id OR s.pec_norm = NEW.pec_norm)
               AND abs(julianday(NEW.giorno) - julianday(s.giorno)) <
                   (SELECT valore FROM parametro_istanza WHERE nome = 'giorni_fra_richieste_per_ente'))
BEGIN SELECT RAISE(ABORT, 'LIMITE_PER_ENTE'); END;

CREATE TRIGGER trg_slot_immutabile BEFORE DELETE ON slot_invio
BEGIN SELECT RAISE(ABORT, 'SLOT_NON_CANCELLABILE'); END;

-- ente, PEC, giorno e pratica non cambiano dopo l'inserimento: un UPDATE non aggira il limite
CREATE TRIGGER trg_slot_chiave_immutabile BEFORE UPDATE OF ente_id, pec_norm, giorno, pratica_id ON slot_invio
WHEN NEW.ente_id IS NOT OLD.ente_id OR NEW.pec_norm IS NOT OLD.pec_norm
  OR NEW.giorno IS NOT OLD.giorno OR NEW.pratica_id IS NOT OLD.pratica_id
BEGIN SELECT RAISE(ABORT, 'SLOT_IMMUTABILE'); END;
```

**LIM-R01.** Prima di inviare una **richiesta** (`messaggio_pec.tipo IN ('richiesta')`) lo scheduler inserisce una riga in `slot_invio` **solo nella transazione che precede subito l'invio SMTP**, dentro la fascia valida (9-12, giorno utile) e dopo i controlli di LIM-R05: così `giorno` è il giorno reale dell'invio e non si prenota mai uno slot per un invio che slitta a un altro giorno. Se l'`INSERT` fallisce (`LIMITE_PER_ENTE`), la pratica resta in coda e viene ripianificata alla prima data utile; evento `invio.rinviato` con il motivo (visibile in dashboard, come chiede la politica di invio).

**LIM-R02.** Una sola regola, con un solo parametro: **al massimo 1 richiesta ogni N giorni per ente** (`giorni_fra_richieste_per_ente`, predefinito 7, in `parametro_istanza`). Esempio con N = 7: dopo un invio di venerdì 4/12 il successivo allo stesso ente parte non prima di venerdì 11/12. Il parametro si cambia in `config.toml` (`[limiti] giorni_fra_richieste_per_ente = 7`) o dall'interfaccia dell'amministratore; accanto al campo si mostra sempre la spiegazione «serve a non dare noia all'ente». Valori ammessi: 1-90; sotto 7 l'interfaccia chiede conferma, perché il predefinito della [politica di invio](../limiti-di-invio.md) è 7. **Dove vive N (una sola fonte):** il valore valido è la riga di `parametro_istanza`, l'unica letta dal trigger. `config.toml` è il modo per impostarlo: all'avvio (e a ogni modifica dall'interfaccia dell'amministratore, che riscrive anche il file) il valore si copia in `parametro_istanza`; non esiste una chiave `limiti_default` in `impostazione`. **N di campagna:** una campagna può solo **aumentare** N, mai ridurlo; il suo valore sta in `campagna.limiti.giorni_fra_richieste_per_ente` (CAMP-R01). Il trigger garantisce il minimo di istanza; il valore più alto della campagna lo controlla lo scheduler in Python, nella stessa transazione `BEGIN IMMEDIATE` che precede l'`INSERT` (query sull'ultimo `slot_invio` dell'ente; se mancano giorni, la pratica slitta come in LIM-R01). Test: campagna con N = 14, ente contattato 10 giorni prima → nessuno slot, evento `invio.rinviato`. Questa è la regola di tutta la specifica (02, 03, 04, 09 la richiamano). Decisione di Fabio D-01 (1/12/2026).

**LIM-R03.** Gli slot non si liberano mai e non si cancellano mai (`trg_slot_immutabile`): un ente che ha ricevuto un tentativo (anche respinto) non ne riceve un altro prima di N giorni (LIM-R02). Coerente con la ricerca PEC § 8 punto 4. Lo `stato` registra cosa è successo: `usato` (PEC partita), `fallito_consegna` (mancata consegna), `non_partito` (errore SMTP definitivo, non accettazione: la PEC non ha lasciato il nostro gestore). Anche `non_partito` **consuma** lo slot (decisione di Fabio D-07, 1/12/2026). **Eccezione: limite del fornitore** (decisione I): un errore riconosciuto come superamento di quota (02 PEC-R18b) **non** rende lo slot `non_partito` né la pratica `errore_invio`: la casella va in pausa (`pausa_fino_a`), lo slot resta `prenotato` e il messaggio riparte alla ripresa (02 PEC-R18c..R18e). **Pausa per limite del fornitore** (02 PEC-R18c): il messaggio che ha ricevuto l'errore tiene il suo slot e il `giorno` dello slot **non cambia** (`trg_slot_chiave_immutabile`), anche se riparte un altro giorno. Per non accorciare l'intervallo verso l'ente, il controllo Python di LIM-R02 conta N giorni dal più recente fra `slot_invio.giorno` e la data (Europe/Rome) di `messaggio_pec.inviato_il` del messaggio di quello slot. Esempio con N = 7: slot di lunedì 7/12, pausa fino a martedì, invio reale martedì 8/12 → la richiesta successiva allo stesso ente parte non prima di martedì 15/12. Se il messaggio non parte più (pratica annullata), lo slot resta `non_partito` e consumato (D-07). Poiché lo slot si prenota solo subito prima dell'SMTP (LIM-R01), i task annullati da una sospensione di campagna non hanno slot: non c'è nulla da liberare (04 SCH-R41).

**LIM-R03b.** Un nuovo tentativo dopo una mancata consegna (`inviata → in_coda`) prende una nuova riga in `slot_invio` per la stessa pratica, soggetta agli stessi vincoli: per questo `pratica_id` non è `UNIQUE` (lo è `messaggio_id`).

**LIM-R04.** Solleciti, riesami, riformulazioni, istanze al potere sostitutivo e segnalazioni **non** prendono slot (seguito della stessa pratica).

**LIM-R05.** Gli altri limiti della politica di invio (rampa 50→200→500, finestra oraria 0-24 tutti i giorni o quella della campagna, con le esclusioni di calendario di 04 LIM-08 solo se l'istanza le accende (default nessuna, D-29 del 3/12/2026), limiti della casella mittente, e il limite per dominio PEC se acceso: `invii_giorno_dominio`, 0 = nessun limite di default, decisione di Fabio del 2/12/2026, 04 LIM-R07) si controllano nello scheduler con query di conteggio sulla tabella `messaggio_pec` dentro la stessa transazione `BEGIN IMMEDIATE`; essendoci un solo scrittore alla volta, il conteggio è affidabile. Query di riferimento per il dominio (solo con il limite acceso):

```sql
SELECT count(*) FROM messaggio_pec m JOIN pratica p ON p.id = m.pratica_id JOIN ente e ON e.id = p.ente_id
WHERE m.direzione='uscita' AND e.dominio_pec = :dominio            -- tutte le PEC in uscita, non solo le richieste
  AND m.inviato_il >= :inizio_giorno_utc AND m.inviato_il < :fine_giorno_utc;
```

Se acceso, il limite per dominio conta **tutte** le PEC in uscita verso quel dominio (richieste, solleciti, riesami…), per prudenza anti-spam. `:inizio_giorno_utc` e `:fine_giorno_utc` si calcolano in Python con `zoneinfo.ZoneInfo('Europe/Rome')`: il codice non dipende mai dal `TZ` del server.

Caso limite: due worker scelgono lo stesso ente nello stesso istante. Il primo `INSERT` vince; per il secondo il trigger `trg_slot_n_giorni` esegue `RAISE(ABORT, 'LIMITE_PER_ENTE')` (in Python arriva come `IntegrityError` con quel messaggio) e la pratica si ripianifica. Nessuna doppia richiesta (CA-03).

## 7. Eventi append-only

Ogni cambiamento significativo scrive un evento. È la base del log pubblico, delle statistiche, dei webhook e delle notifiche.

```sql
CREATE TABLE evento (
  id          INTEGER PRIMARY KEY,            -- crescente: è il cursore delle API (?dopo=ID)
  avvenuto_il TEXT NOT NULL,
  tipo        TEXT NOT NULL,                  -- es. 'pratica.stato_cambiato', 'pec.consegnata'
  pratica_id  INTEGER REFERENCES pratica(id),
  campagna_id INTEGER REFERENCES campagna(id),
  ente_id     INTEGER REFERENCES ente(id),
  attore      TEXT NOT NULL,                  -- 'sistema', 'utente:12', 'api:3', 'llm:45'
  dati        TEXT NOT NULL CHECK (json_valid(dati)),   -- mai dati personali
  blob_sha256 TEXT REFERENCES blob(sha256),   -- prova collegata (ricevuta, PDF)
  pubblico    INTEGER NOT NULL CHECK (pubblico IN (0,1)),
  hash_prec   TEXT NOT NULL,                  -- hash dell'evento precedente (catena)
  hash        TEXT NOT NULL UNIQUE,
  ts_evento   TEXT,                           -- data giuridicamente rilevante (es. daticert), se diversa da avvenuto_il (03 § 10)
  riferimento TEXT,                           -- Message-ID, 'S1@2027-04-01', id utente per un'approvazione (03 § 10)
  utente_id   INTEGER REFERENCES utente(id)   -- chi ha deciso, per approvazioni e revisioni
);
-- idempotenza degli eventi di pratica (rilettura IMAP, doppio giro dello scheduler): 03 § 10
CREATE UNIQUE INDEX ux_evento_idem ON evento(pratica_id, tipo, riferimento) WHERE pratica_id IS NOT NULL AND riferimento IS NOT NULL;
CREATE INDEX ix_evento_pratica ON evento(pratica_id, id);
CREATE INDEX ix_evento_campagna_pub ON evento(campagna_id, id) WHERE pubblico = 1;
CREATE INDEX ix_evento_tipo ON evento(tipo, id);

CREATE TRIGGER trg_evento_no_update BEFORE UPDATE ON evento
BEGIN SELECT RAISE(ABORT, 'EVENTO_APPEND_ONLY'); END;
CREATE TRIGGER trg_evento_no_delete BEFORE DELETE ON evento
BEGIN SELECT RAISE(ABORT, 'EVENTO_APPEND_ONLY'); END;
```

**EVT-R01.** Catena di hash: `hash = sha256(hash_prec || '\n' || json canonico di {id, avvenuto_il, tipo, pratica_id, campagna_id, ente_id, attore, dati, blob_sha256, pubblico})`, con JSON canonico = `json.dumps(…, sort_keys=True, separators=(',',':'), ensure_ascii=False)`. Il primo evento ha `hash_prec` = 64 zeri. `hash_prec` si legge **dentro la stessa transazione `BEGIN IMMEDIATE`** che inserisce l'evento, perché scrivono sia il web sia il worker huey (testato in CA-18). La catena include anche gli eventi privati: oggi chi scarica il solo log pubblico **non** può verificarla. Per renderla verificabile serve una delle due: una seconda catena dei soli eventi pubblici, oppure pubblicare gli hash (senza contenuto) degli eventi privati; proposta: la seconda [decisione di Fabio, punto aperto 4].

**EVT-R02.** L'evento si scrive **nella stessa transazione** della modifica che descrive. Nessuna modifica di stato senza evento (verificato da CA-05).

**EVT-R01b.** `ts_evento` e `riferimento` restano fuori dall'hash. `riferimento` governa l'idempotenza (stesso `(pratica_id, tipo, riferimento)` → si restituisce l'evento esistente, WF-R28): lo proteggono solo i trigger append-only, quindi una modifica diretta fatta dopo aver tolto i trigger **non** è rilevata dalla verifica della catena. `avvenuto_il` deve avere il fuso orario (un valore senza fuso è rifiutato) e `dati` si normalizza con un passaggio JSON prima dell'hash.

**EVT-R03.** `pubblico = 1` solo se la pratica appartiene a una campagna pubblica; il trigger `trg_evento_pubblico` lo controlla. Unica eccezione (2/12/2026, 07 SEC-R15, migrazione `0007`): l'evento `audit.ancora`, senza pratica né campagna, con il solo hash dell'audit e la data. Le colonne `evento.pratica_id` e `campagna_id` restano intere senza `REFERENCES` (create in M1 prima di `pratica`): aggiungere la FK ricreerebbe `evento`; si farà con `sospesi` quando servirà [da verificare se serve].

**EVT-R04.** Ricostruzione: un comando `aco eventi rigioca --pratica ACO-…` ricalcola stato, esito e scadenze della pratica dai soli eventi e li confronta con la riga in `pratica`. Differenze = bug (CA-06).

Tipi di evento minimi (elenco chiuso in `aco/eventi.py`, versionato; i consumatori esterni ignorano i tipi che non conoscono):

| tipo | dati (esempio) |
|---|---|
| `pratica.creata` | `{"codice":"ACO-2026-7K3Q9M","ente":"c_x000"}` |
| `pratica.stato_cambiato` | `{"da":"inviata","a":"consegnata","causa":"ricevuta:812"}` |
| `pec.inviata` / `pec.accettata` / `pec.consegnata` / `pec.errore` / `pec.anomalia` | `{"message_id":"<…>","identificativo_pec":"opec…","data_certificata":"…"}` |
| `risposta.ricevuta` / `risposta.interpretata` | `{"tipo":"documenti","confidenza":0.93,"sintesi":"…"}` |
| `scadenza.creata` / `scadenza.superata` | `{"tipo":"risposta_ente","scade_il":"2027-04-01"}` |
| `invio.rinviato` | `{"motivo":"LIMITE_PER_ENTE","data_prevista":"2026-12-09","messaggio_id":812}`: una volta per pratica, motivo e data prevista (02 § 15) |
| `campagna.*` | `prova_a_secco`, `approvata`, `sospesa`, `ripresa`, `completata` |
| `segnalazione.*` | `proposta`, `approvata`, `inviata` |
| `pratica.segnalazione_collegata` | `{"transizione":"T27","segnalazione":"SEG-2026-0001","motivo":"silenzio_ente_e_rpct"}` (versione dei tipi 13) |
| `pratica.notifica_ricorso_amministrazione` | `{"difensore":"…","notificato_il":"2027-04-01","transizione":"T25"}` |
| `pec.collegamento_confermato` | `{"messaggio_id":812,"a":"ACO-2026-7K3Q9M","livello":"debole_confermato"}` |
| `documento.oscurato` / `documento.pubblicato` / `documento.non_pubblicabile` | `{"documento_id":7,"stato":"proposto","occorrenze":{"nome":2}}` (15 § 12) |
| `archivio.verificato` | `{"blob":1203,"errori":0}` |

Esempio di riga:

| id | avvenuto_il | tipo | pratica_id | attore | dati | pubblico |
|---|---|---|---|---|---|---|
| 5012 | `2026-12-02T08:14:11Z` | `pec.consegnata` | 77 | `sistema` | `{"identificativo_pec":"opec210…","data_certificata":"2026-12-02T08:14:09Z"}` | 1 |

### 7.1 Ricerca full-text

```sql
CREATE VIRTUAL TABLE ricerca USING fts5(
  oggetto, sintesi, ente, campagna,
  content='', tokenize='unicode61 remove_diacritics 2'
);
```

Indicizza solo contenuti pubblicabili (oggetto della pratica, sintesi dell'interpretazione, nome ente e campagna). Si aggiorna dal worker dopo gli eventi `pratica.creata` e `risposta.interpretata`. Si può ricostruire da zero (`aco ricerca ricostruisci`).

## 8. Migrazioni

**MIG-R01.** Si usano le **migrazioni di Django** (`makemigrations`/`migrate`), non uno strumento nostro. Trigger, viste, indici parziali, colonne generate e FTS5 stanno in operazioni `migrations.RunSQL` con il relativo `reverse_sql`.

**MIG-R02.** Prima di ogni `migrate` in produzione: backup con `VACUUM INTO 'backup/dati-<timestamp>.db'` (comando `aco db backup`) e controllo `PRAGMA integrity_check` = `ok`. Se fallisce, la migrazione non parte.

**MIG-R03.** Le modifiche ai `CHECK` (es. nuovo valore di un enum) in SQLite richiedono di ricreare la tabella: si usa la procedura standard di Django (`AlterField` ricrea la tabella) e i trigger della tabella vanno **ricreati** nella stessa migrazione. Non bastano i trigger della tabella: il `RENAME` finale di Django fallisce se un trigger di un'altra tabella la nomina (es. `trg_documento_pubblico` e `trg_evento_pubblico` interrogano `pratica`). Si usa `aco.pratiche.trigger.sospesi(cursor, tabella)` (`RunPython`) intorno all'operazione: toglie trigger e viste che nominano la tabella e li rimette con lo stesso SQL. Un test (CA-07) verifica dopo ogni migrazione che tutti i trigger elencati in questo documento esistano in `sqlite_schema`.

**MIG-R04.** Le migrazioni sono solo in avanti in produzione. Il `reverse_sql` serve per i test e lo sviluppo.

**MIG-R05.** `evento` non si migra mai con riscrittura dei dati: si aggiungono solo colonne nullable. Cambiare il formato di `dati` vuol dire un nuovo `tipo` (o un campo `"v":2` dentro `dati`), mai riscrivere eventi vecchi.

**MIG-R07.** Se Django ≥ 5.0 offre `GeneratedField` [da verificare], `ente.dominio_pec` si dichiara nel modello invece che in `RunSQL`: meno codice nostro e la colonna non sparisce quando Django ricrea la tabella.

**MIG-R06.** Ordine delle migrazioni iniziali: `0001_blob_utente` (senza `ruolo_utente`) → `0002_richiedente_casella` → `0003_ente` → `0004_template` → `0005_campagna_pratica` (con `ruolo_utente`, che fa riferimento a `campagna`; riferimenti circolari risolti aggiungendo `campagna_riga.pratica_id` in un secondo passo) → `0006_pec` → `0007_scadenze_festivita` → `0008_llm_revisione` → `0009_anac` → `0010_evento_trigger` → `0011_slot_invio` → `0012_api_telegram` → `0013_fts`.

## 9. Dati personali e cancellazione

- **GDPR-R01.** Dati personali del richiedente: **in chiaro**, protetti dai permessi dei file (`dati.db` e blob privati `0600`, cartelle `0700`) e dai controlli di accesso (07 SEC-R10); mai nelle API pubbliche, nei log, negli eventi. Nessuna cifratura e nessuna chiave master (decisione J di Fabio del 1/12/2026, che sostituisce D-03). La cancellazione (07 PRIV-R09) cancella i file e azzera i campi.
- **GDPR-R02.** Richiesta di cancellazione: si cancellano i file dei blob personali (ARC-R03), si azzerano `codice_fiscale` (sostituito da un valore segnaposto unico) e `dati_personali`, si sostituisce `denominazione` con `richiedente-<id> (cancellato)`. Il nome resta però nei PDF e nelle ricevute già archiviati: se cancellarli o conservarli come prova va deciso esplicitamente [da verificare, base giuridica della conservazione]. Gli **eventi restano** (non contengono dati personali per EVT-R01/R03). Le ricevute PEC delle pratiche inviate contengono il testo della richiesta con il nome del richiedente: se conservarle per obblighi o difesa in giudizio prevale sulla cancellazione è [da verificare con la revisione legale].
- **GDPR-R03.** Le risposte degli enti possono contenere dati di terzi: `documento_ricevuto.pubblico=0` finché non è oscurato (DOC-R01).

## 10. Criteri di accettazione

Tutti automatizzati in `tests/dati/` con pytest su un database creato dalle migrazioni.

| # | criterio |
|---|---|
| CA-01 | Dopo `migrate` su un database vuoto, tabelle, indici, viste e trigger corrispondono a questo documento (confronto con un elenco atteso in `tests/dati/schema_atteso.json`). |
| CA-02 | Con `PRAGMA foreign_keys` letto da una connessione dell'app il valore è 1; `journal_mode` è `wal`. |
| CA-03 | **Limite per ente.** 2 pratiche di campagne diverse verso lo stesso ente: 20 thread chiamano lo scheduler insieme; esattamente 1 riga in `slot_invio`, l'altra pratica ha l'evento `invio.rinviato`. Uno slot venerdì 4/12 e un tentativo lunedì 7/12 (settimane ISO diverse) è rifiutato con `LIMITE_SETTIMANALE_ENTE`; venerdì 11/12 accettato. Stesso test con **due processi separati** (web e worker huey), non solo thread. Invio rinviato: pratica pronta venerdì 4/12 ma fascia piena, invio reale lunedì 7/12 → `slot_invio.giorno` = 7/12; un nuovo invio mercoledì 9/12 è rifiutato. Un `UPDATE slot_invio SET giorno=…` fallisce con `SLOT_IMMUTABILE`. |
| CA-04 | `UPDATE evento …` e `DELETE FROM evento …` falliscono con `EVENTO_APPEND_ONLY`; idem `DELETE FROM slot_invio`. |
| CA-05 | Per ogni transizione della tabella PRA-R01 esiste un test che verifica la riga in `pratica` **e** un evento `pratica.stato_cambiato`; una transizione non in tabella (es. `bozza → consegnata`) è rifiutata dal trigger anche con `UPDATE` SQL diretto. |
| CA-06 | `aco eventi rigioca` su 1.000 pratiche generate (con `factory_boy`) non trova differenze; la catena di hash degli eventi si verifica dall'inizio alla fine. |
| CA-07 | Una migrazione di prova che ricrea `pratica` (nuovo valore di `esito`) lascia intatti tutti i trigger. |
| CA-08 | Una segnalazione senza l'approvazione del proprietario della campagna (o titolare della pratica), o con l'approvazione su un PDF diverso da quello attuale, non può passare ad `approvata` né `inviata`. L'approvazione di un altro utente non conta. Una chiamata reale dal worker huey che prova a creare un'approvazione fallisce (manca `sessione_web_id`). |
| CA-09 | Rileggere due volte la stessa casella IMAP non crea righe duplicate in `messaggio_pec`, `ricevuta_pec`, `notifica`, `consegna_webhook`. |
| CA-10 | Ricevuta di consegna con `data_certificata` 2/3/2027 → scadenza `risposta_ente` il 1/4/2027; consegna 31/3/2027 alle 23:30 UTC (1/4 in Italia) → giorno 0 = 1/4/2027; scadenza che cade a Pasquetta → spostata al giorno dopo. |
| CA-11 | Un blob scritto due volte con lo stesso contenuto produce un solo file e una sola riga; un blob alterato su disco è segnalato da `aco archivio verifica`. |
| CA-12 | Un `documento_ricevuto` di una campagna privata, o non oscurato, non può avere `pubblico=1`. |
| CA-13 | Le risposte delle API pubbliche e i `dati` degli eventi non contengono mai `codice_fiscale`, `dati_personali` né byte dei blob privati (test con un CF sentinella cercato in tutto l'output). |
| CA-14 | Con l'istanza senza limite (default, 0), una campagna con `invii_giorno_dominio` = 2 o 5 si salva e una con 0 no; con l'istanza a 3, una campagna con `invii_giorno_dominio` = 2 si salva (più stretta), una campagna pubblica con 5 o `null` (più larga) non può essere salvata; una campagna salvata con `null` eredita il 3 riacceso dopo. |
| CA-15 | Un secondo `INSERT` identico in `ruolo_utente` con `campagna_id` NULL fallisce. Un `codice` di campagna `Ab_!` è rifiutato. |
| CA-16 | Pratica con `tipo_accesso='semplice'`: la transizione verso `riesame` è rifiutata dal trigger. |
| CA-17 | Mancata consegna e nuovo tentativo: il secondo slot della stessa pratica è accettato solo a ≥ 7 giorni dal primo. |
| CA-18 | Catena di hash con web e worker che scrivono eventi in parallelo (due processi, 1.000 eventi): nessun `hash_prec` duplicato, catena verificabile. |
| CA-19 | Ricevuta di consegna firmata da una CA sconosciuta, alterata o senza firma: stato `consegnato` e scadenze create come per le altre; nessuna revisione (PEC-R09, D-32). |
| CA-20 | Consegna alle 23:30 UTC del 31/10/2026 (cambio dall'ora legale, ora 00:30 del 1/11 in Italia [da verificare: il cambio è il 25/10/2026]) → giorno 0 calcolato in Europe/Rome; stesso test sul giorno del cambio d'ora. |
| CA-21 | Se la campagna passa da pubblica a privata, il comportamento scelto in DOC-R01 (rifiuto o propagazione) è verificato. Un messaggio in entrata senza Message-ID si salva e la seconda lettura IMAP non lo duplica. |

## 11. Librerie riusate

| bisogno | libreria | nota |
|---|---|---|
| ORM, migrazioni, admin | Django (versione: 11 § 8, punto 1) | scelta confermata in 11 § 2 |
| macchina a stati | `python-statemachine` 3.2 (una sola, vedi PRA-R01) | MIT, mantenuta (3.2.2 del 14/10/2026), verificato su PyPI il 1/12/2026 |
| festività | `holidays` | `holidays.Italy()`; licenza MIT [da verificare] |
| tipo MIME | `mimetypes` (stdlib) + firma dei primi byte per PDF/PNG/JPEG/ZIP | `python-magic` scartato: richiede libmagic di sistema e viola 11 DEP-R50 |
| JSON Schema delle variabili e dell'output LLM | `jsonschema` | |
| coda | huey (SqliteHuey) su `coda.db` | |
| ricerca | SQLite FTS5 (incluso) | nessun Elasticsearch |
| dati di test | `factory_boy`, `pytest-django` | |
| backup continuo | Litestream (opzionale, solo modalità server) | in locale: copia della cartella a programma fermo (12 § 8) |
| immagine della firma | Pillow (via fpdf2) | 14 § 4 |

Riferimento di modello: gli enum `Status`/`Resolution` e il modello `Campaign` di **froide** (licenza MIT, © 2011 Stefan Wehrmeyer), citati in `NOTICE`; nessun codice copiato finché non serve.

## 12. Punti aperti

1. ~~Lettura di «a settimana»~~: risolta, un solo parametro N giorni (LIM-R02, D-01).
1b. ~~Slot `non_partito`~~: risolta, consuma lo slot (LIM-R03, D-07).
2. Sabato e feste patronali nel calcolo delle scadenze dell'ente (SCA-R01) [da verificare, revisione legale].
3. Conservazione delle ricevute PEC dopo una richiesta di cancellazione GDPR (GDPR-R02) [da verificare].
4. Pubblicare gli hash degli eventi privati per rendere verificabile tutta la catena (EVT-R01) [decisione di Fabio].
5. Limiti reali di invio per gestore PEC (PEC-R02) [da verificare sui contratti].
5b. Limite `richieste_aperte_per_ente` per campagna o su tutta la piattaforma (CAMP-R03) [decisione di Fabio].
5c. Campagna da pubblica a privata: rifiuto o propagazione (DOC-R01) [decisione di Fabio].
6. Tassonomia delle categorie IndicePA per riconoscere regioni ed enti locali (`ente_locale_o_regione`) [da verificare sull'open data IndicePA].

## Revisione

Revisione del 2026-12-01: applicate le correzioni su cifratura (Fernet è AES-128-CBC + HMAC, non AES-GCM), chiave HMAC separata, `ruolo_utente` con NULL, GLOB del codice campagna, slot di invio (retry, prenotazione subito prima dell'SMTP, UPDATE bloccato, settimana ISO calcolata da `giorno`), limite per dominio su tutte le PEC e senza `TZ`, messaggi in entrata senza Message-ID, campagna pubblica→privata, ruoli e provenienza web delle approvazioni ANAC, catena di hash, codice pratica, ordine delle migrazioni, ente senza PEC, riesame vietato per il semplice, PEC-R08 legato alla lettura IMAP, GDPR-R02, criteri CA-15…CA-21, licenze delle librerie. [parti su cifratura e chiave HMAC superate dalla decisione J del 1/12/2026: nessuna cifratura]

Scartate o ridimensionate:
- **`strftime('%G-W%V')` come colonna generata**: non adottata, perché la versione di SQLite che la supporta non è verificata; la settimana si calcola in Python e un test controlla la coerenza.
- **DATI-R01 (Django 5.1, `init_command`/`transaction_mode`)**: nessuna modifica, il [da verificare] c'era già.
- **PEC-R02**: nessuna modifica; nel file nessun esempio usa i valori di Poste o Aruba come default.
- **CA-20**: il revisore indica «ultimo giorno di ottobre» come giorno del cambio d'ora; in Italia il cambio è l'ultima domenica di ottobre (25/10/2026, non il 31) [da verificare]: il test copre entrambi i giorni.



### 0.3 (1/12/2026) — allineamento fra sezioni

Allineamento con 03, 04, 07, 08 (lacune e incoerenze B1-B5): stati ed esiti della pratica presi dall'elenco unico della 03 (aggiunto `errore_invio`; un errore PEC non chiude più la pratica); tabella delle transizioni solo in 03 § 5; `evento` unico qui, con `ts_evento`, `riferimento`, `utente_id` e indice di idempotenza della 03 (la 03 non lo ridefinisce); `slot_invio` unico qui, con `pec_norm` e stati `non_partito`/`fallito_consegna` (la 04 non lo ridefinisce); slot mai liberati anche dopo non accettazione (D-07); cifratura unica AES-256-GCM a busta al posto di Fernet (D-03); rimando alla nuova sezione 10. [superato dalla decisione J del 1/12/2026: nessuna cifratura]

## Allineamento alle decisioni del 1/12/2026

Decisioni di Fabio del 1/12/2026 (`DECISIONI.md`): costruzione da zero con design nostro ([perché](../perche-da-zero.md)), riuso massimo di librerie ([11](11-componenti-riusati.md)), uso anche locale e leggero ([12](12-locale-desktop.md)), interfaccia MCP ([13](13-mcp.md)), firma autografa in immagine ([14](14-firma-autografa.md)). In caso di conflitto sulle **librerie** vale la 11; sulla **modalità locale** la 12; su **MCP** la 13; sulla **firma** la 14.

### Tabelle nuove: profilo del richiedente e firma autografa

**RICH-R20.** Il richiedente (persona fisica, o legale rappresentante di una persona giuridica) ha al massimo **una firma attiva**, in immagine, usata nei PDF di richiesta, sollecito, riesame e segnalazione ANAC (14 FIR-R13 e seguenti). Schema completo e requisiti in 14 FIR-R10; qui la forma SQL, unica fonte dello schema:

```sql
CREATE TABLE firma_autografa (
  id               INTEGER PRIMARY KEY,
  richiedente_id   INTEGER NOT NULL REFERENCES richiedente(id),
  blob_sha256      TEXT REFERENCES blob(sha256), -- PNG della firma, blob privato; NULL dopo la revoca (file cancellato)
  sha256_png       TEXT NOT NULL,              -- resta dopo la revoca, per gli eventi passati
  colore           TEXT NOT NULL DEFAULT 'blu' CHECK (colore IN ('nero','blu')),
  soglia           INTEGER NOT NULL,
  origine          TEXT NOT NULL DEFAULT 'foto' CHECK (origine IN ('foto','generata','disegnata')), -- 14 § 3.9
  font             TEXT,                       -- solo per 'generata'
  seme             INTEGER,                    -- solo per 'generata': rigenera la stessa immagine
  creata_il        TEXT NOT NULL,
  confermata_il    TEXT,
  revocata_il      TEXT                        -- NULL = attiva
);
CREATE UNIQUE INDEX firma_attiva_unica ON firma_autografa(richiedente_id) WHERE revocata_il IS NULL;
```

**RICH-R21.** Il file della firma sta in `archivio/blobs/sha256/…` come blob privato (`privato = 1`, `0600`, non cifrato: decisione J) (LOC-R20, 14 FIR-R09). Non esiste una cartella `privato/`.

**RICH-R22.** La firma non compare mai in API, MCP, pagine pubbliche, log, backup in chiaro, prompt LLM (14 FIR-R11). Ogni PDF firmato registra l'evento **privato** `firma_apposta` (§ 7, 14 FIR-R12).

**RICH-R23.** Cancellazione: revocare la firma cancella il file del blob e azzera `blob_sha256` (07 PRIV-R09); i PDF già inviati restano nell'archivio come atti della pratica.

*Accettazione:* CA-RICH-20, un secondo `INSERT` di firma attiva per lo stesso richiedente fallisce; CA-RICH-21, dopo la revoca il file non esiste più nell'archivio; CA-RICH-22, nessun endpoint API o strumento MCP restituisce byte della firma.

### Registro delle revisioni

- **0.13 (9/12/2026, #21).** Lacune emerse dalla demo (migrazione `aco_pratiche 0013`): `pratica.segnalata_anac` e `segnalazione_riferimento` (03 T27, aggiunte con ALTER TABLE per non ricreare `pratica`); `revisione.ricevuta_id` (PEC-R04); `interpretazione.tipo` con `parere_garante` e l'elenco completo di 05 § 3; `documento_ricevuto` con gli stati `proposto` e `fallito` di 15 § 5, `documento_id`, `oscuramenti`, `revisionato_da`, `revisionato_il` (i due trigger di DOC-R01 tolti e rimessi uguali); tipi di evento della versione 13; `invio.rinviato` con `data_prevista`.
- **0.12 (9/12/2026, #20).** Decisione D-32 di Fabio: firme digitali come rumore tecnico. Tolte `messaggio_pec.firma_gestore` e `ricevuta_pec.firma_gestore` e il tipo di revisione `firma_non_valida` (migrazione `aco_pratiche 0012`: le revisioni aperte di quel tipo diventano `pec_anomalia` chiuse con decisione `firma_ignorata_d32`); PEC-R09 e CA-19 riscritti. Nuova tabella `metadati_documento` (§ 5.10bis, 20 § 2bis) e tipo di evento `documento.descritto` (versione dei tipi 12).
- **0.11 (7/12/2026, #19).** Analisi delle risposte (spec 20, decisioni di Fabio del 7/12/2026): § 5.10bis con le tabelle `testo_documento`, `schema_estrazione_versione` (trigger `trg_schema_estrazione_versione_immutabile`) ed `estrazione`; `chiamata_llm.chiave_cache` (cache di 05 LLM-R37, indice `ix_chiamata_llm_cache`) e `chiamata_llm.costo_eur`. Migrazione `aco_pratiche 0011`.
- **0.10 (3/12/2026, D-29).** LIM-R05: invii 7 giorni su 7; prefestivi e 5-25 agosto non sono più esclusi di default (opzioni di 04 LIM-08). Nessun cambio di schema.
- **0.9 (2/12/2026, D-27).** Più caselle economiche (decisione di Fabio del 2/12/2026): `casella_pec.ruolo` (`invio`, `ricezione`, `invio_ricezione`, 02 PEC-R03f) e `casella_pec.taratura` (JSON, 02 PEC-R05d); `campagna.casella_ricezione_id` (04 CAM-R03c); nuova tabella `campagna_casella` per il pool di invio (04 CAM-R03b); LIM-R05 con la finestra 0-24 di default. Migrazione `aco_pratiche 0010` (`ruolo` con ALTER TABLE ADD COLUMN, senza ricreare `casella_pec`).
- **0.8 (2/12/2026, #6).** `casella_pec`: default dei limiti 5 / 60 / **150** (era `max_per_giorno` 100, senza fonte), dai limiti pubblicati dei gestori PEC ([analisi](../analisi/limiti-gestori-pec.md), 02 PEC-R05b); i default sono lato applicazione (migrazione `0009` di solo stato, nessuna ricostruzione della tabella).
- **0.7 (2/12/2026).** `invii_giorno_dominio` = 0 (nessun limite) di default, decisione di Fabio del 2/12/2026; LIM-R05 e CA-14 aggiornati.
- **0.6 (2/12/2026, superata dalla 0.7).** `invii_giorno_dominio` torna a 3 di default (scenario prudente; toglierlo è una proposta in attesa di Fabio, non una decisione); spegnimento d'istanza con 0; CAMP-R01, LIM-R05, CA-14 ed esempio dei limiti aggiornati.
- **0.5 (2/12/2026, corretta dalla 0.6).** Limite per dominio PEC disattivo di default (decisione di Fabio: il limite vale per ente, non per gestore): chiave `invii_giorno_dominio` = `null` nei limiti (prima `invii_giorno_per_dominio_pec` = 3), accendibile da istanza (`parametro_istanza`) o campagna; LIM-R05, CAMP-R01 e CA-14 aggiornati; nell'esempio dei limiti anche `tipi_documento_per_richiesta` e `cig_per_richiesta`.
- **0.4 (2/12/2026, #16).** Categorie di richiesta (§ 5.4bis, spec 17): tabelle `categoria_richiesta` e `categoria_richiesta_versione` con trigger `trg_categoria_versione_immutabile`, colonna facoltativa `campagna.categoria_versione_id`, tabella `valutazione_ripiego` (§ 5.10). Migrazione `0008`.

- **0.2 (1/12/2026).** Cartella dati come 12 LOC-R20; tabella `firma_autografa` (14); `python-magic` sostituito da stdlib; Litestream solo per il server.
- **0.3 (1/12/2026).** Decisioni di Fabio del 1/12: un solo parametro `giorni_fra_richieste_per_ente` (D-01) con tabella `parametro_istanza` e trigger `trg_slot_n_giorni` al posto di `settimana_iso` e dei due `UNIQUE`; slot `non_partito` consumato (D-07); ruoli ridotti a `utente` e `amministratore`, approvazioni ANAC `proprietario` + `amministratore` (D-11, decisione E); RICH-R21 allineato a 14.

**Revisione 1/12/2026 (D, E — ruoli).** Ultimo residuo di `operatore` sostituito; LIM-R02/R03 già allineati a D-01 e D-07.

**Revisione 1/12/2026 (decisioni G e J, «easy life»).** Tolta ogni cifratura: `blob.cifrato` → `blob.privato`; `richiedente` con `codice_fiscale` e `dati_personali` in chiaro (niente chiave master né `hmac.key`); `firma_autografa` senza `chiave_cifrata`, `nonce`, `id_chiave_master`, con `blob_sha256` e `sha256_png`; GDPR-R01 e RICH-R21/R23 riscritti; `cryptography` tolto dalle librerie di questa sezione (resta in 02 solo per la verifica S/MIME). ANAC-R01 senza 2FA (decisione G).

**Revisione 1/12/2026 (decisioni H e I di Fabio, 1/12/2026).** `casella_pec`: tolti `gestore` e `segreto_rif`; aggiunti host, porta, TLS di SMTP e IMAP, `utente`/`password` (più `smtp_utente`/`imap_utente` facoltativi), `preset` facoltativo, limiti `max_per_minuto`/`max_per_ora`/`max_per_giorno` al posto di `limite_invii_giorno`, `pausa_fino_a`. I conteggi per i limiti si fanno su `messaggio_pec.smtp_iniziato_il` (02 PEC-R05), senza tabella di contatori.

**Revisione 1/12/2026 (ente cessato).** Decisione di Fabio: `ente.attivo` tolto, resta solo `cessato_il` (NULL = ente presente in IndicePA), coerente con 06 ENT-R03.

**Revisione 1/12/2026 (M1, schema implementato).** Tabelle di § 5.1-5.9 e § 6 implementate (app `aco.pratiche`), con i trigger di PRA-R01/R01b, PRA-R05, RICH-R01 (più `trg_rappresentanza_tipi_agg` e `trg_richiedente_tipo_immutabile`), TPL-R01, CAMP-R03, DOC-R01 (`trg_documento_pubblico`, `_agg`), EVT-R03 e § 6; `python-statemachine` verificato (MIT, mantenuto); MIG-R03 esteso con `sospesi`; CA-01 confronta il database con i blocchi SQL di questo file (`tests/dati/schema_atteso.json`, con i rinviati: § 5.10-5.12 e FTS). Rinviati alle milestone che li usano: `chiamata_llm`, `interpretazione`, `revisione`, `segnalazione_anac`, `segnalazione_pratica`, `approvazione`, `api_token`, `webhook`, `consegna_webhook`, `collegamento_telegram`, `notifica`, `impostazione`, `ricerca`, tabelle di 10.

**Revisione 1/12/2026 (riapertura).** Decisione di Fabio: una pratica `chiusa` si riapre con 03 T31 (`chiusa → da_classificare`) per le risposte tardive dell'ente; PRA-R03 e PRA-R01b allineate, l'esito precedente resta negli eventi.
