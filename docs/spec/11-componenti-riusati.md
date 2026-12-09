---
title: "Specifica tecnica 11 — Componenti riusati"
description: "Per ogni componente la libreria scelta, la licenza, il numero di dipendenze e le alternative scartate; lo stack minimo; dipendenze obbligatorie e opzionali (extras pip); la regola per aggiungere una dipendenza; dove è ammesso codice nostro. Requisiti DEP-R50 e seguenti."
---

# 11 — Componenti riusati

**Versione 0.6 (9/12/2026), bozza per revisione** (0.6: PyMuPDF nella base per l'oscuramento; 0.5: jsonschema dichiarata nella base; 0.4: niente verifica di firme, via `pyhanko-certvalidator`, D-32; 0.3: PyYAML nella base; 0.2: correzioni dalla revisione, vedi nota finale). Applica le decisioni di Fabio del 1/12/2026: si costruisce da zero con un design nostro (niente fork di froide o Alaveteli), con **riuso massimo di librerie esistenti** («non reinventiamo l'acqua calda»); il programma gira anche **in locale** sul computer di una persona, con poche dipendenze, nessun servizio esterno obbligatorio, installazione con un comando e tutto in una cartella dati.

Decisioni fisse: Python, SQLite, AGPL-3.0, solo PEC, al massimo 1 richiesta ogni N giorni per ente (predefinito 7).

**Numerazione.** I requisiti di questa sezione usano il prefisso **DEP-R** a partire da **DEP-R50**, perché DEP-R01…DEP-R08 sono già usati in [09](09-architettura-operativita.md) per il deploy. Ciò che non è verificato è marcato [da verificare]; [S] indica una stima.

Dati delle librerie: API JSON di PyPI (`https://pypi.org/pypi/<nome>/json`), consultata il 1/12/2026. Conteggi transitivi da `pip install --dry-run --report` con Python 3.12 su Linux; su Windows e macOS possono variare di ±3 pacchetti.

## 1. Perché non un fork (sintesi)

Il documento pubblico completo è la pagina [Perché da zero](../perche-da-zero.md); qui i motivi verificati sul codice il 1/12/2026.

| | froide (FragDenStaat) | Alaveteli (WhatDoTheyKnow) |
|---|---|---|
| Licenza | MIT ([LICENSE.txt](https://github.com/okfde/froide/blob/main/LICENSE.txt)) | GitHub la classifica `NOASSERTION`; `LICENSE.txt` è un testo di mySociety, non il testo AGPL standard: versione esatta e «or later» [da verificare] ([LICENSE.txt](https://github.com/mysociety/alaveteli/blob/develop/LICENSE.txt)) |
| Linguaggio | Python, Django 5.2 | Ruby on Rails 8.1 |
| Servizi obbligatori | PostgreSQL + PostGIS, Elasticsearch 8, broker per Celery, ImageMagick, libmagic ([settings.py](https://github.com/okfde/froide/blob/main/froide/settings.py), [pyproject.toml](https://github.com/okfde/froide/blob/main/pyproject.toml)) | PostgreSQL, Redis (Sidekiq), Xapian compilato, MTA Exim/Postfix ([Gemfile](https://github.com/mysociety/alaveteli/blob/develop/Gemfile)) |
| Email | indirizzo segreto per richiesta su dominio proprio ([utils.py](https://github.com/okfde/froide/blob/main/froide/foirequest/utils.py)) | indirizzo «magico» `foi+request-<id>-<hash>` ([magic_email.rb](https://github.com/mysociety/alaveteli/blob/develop/app/models/info_request/magic_email.rb)) |
| PEC e ricevute | assenti | assenti |
| Procedura e termini | diritto tedesco ([date_utils.py](https://github.com/okfde/froide/blob/main/froide/helper/date_utils.py)) | FOI britannico, 20/40 giorni lavorativi |
| Limite per ente | no (solo per utente) | no |
| Firma e documento d'identità | firma richiesta per legge modellata (`FoiLaw.requires_signature`, [foilaw.py](https://github.com/okfde/froide/blob/main/froide/publicbody/models/foilaw.py)); lettere PDF nell'app `letter`; firma autografa in immagine [da verificare] | assenti |
| MCP | no | no |

Conclusione: con PEC dalla casella del richiedente, SQLite e installazione da desktop, le parti da riscrivere sono la maggioranza. Riprendiamo il **modello concettuale** (stato ed esito separati, registro eventi append-only, coda della posta non abbinata, oscuramento con approvazione, richieste multi-ente), non il codice.

## 2. Componenti e librerie scelte

Allineamento con [09](09-architettura-operativita.md): il framework web resta **Django + django-ninja**, la coda **huey** su SQLite ([04](04-campagne-scheduler.md), SCH-R01). Questa sezione **cambia** la scelta del PDF: fpdf2 al posto di WeasyPrint, perché WeasyPrint richiede Pango di sistema e viola l'installazione da desktop (vedi DEP-R54). DEP-R01 in 09 va aggiornato (proposta per Fabio).

| Componente | Libreria scelta | Versione (1/12/2026) | Licenza | Dip. dirette | Alternative scartate e perché |
|---|---|---|---|---|---|
| Web, admin, auth, ORM, migrazioni | **Django** | 6.1.3 (richiede Python ≥ 3.12; 09 dice 5.x) | BSD-3 | 3 | **Starlette + SQLAlchemy + Alembic**: meno peso ma admin, auth, form e CSRF da scrivere (300–500 righe [S]). **FastAPI**: 11 transitive, pydantic. **Litestar**: 17 dirette. |
| API REST + OpenAPI | **django-ninja** | 1.8.0 | MIT (solo classifier) | 2 | **djangorestframework + drf-spectacular** (usati da froide): più verbosi, due pacchetti. |
| Server ASGI | **uvicorn** | 0.55.0 | BSD-3 | 2 | gunicorn: solo Unix, non serve su desktop (in modalità server vedi DEP-R04 di 09, da riallineare: § 8). |
| Coda + scheduler | **huey** (`SqliteHuey`, `contrib.djhuey`) | 3.5.4 | MIT (LICENSE su GitHub; campo PyPI vuoto, eccezione in DEP-R53) | 0 | **Celery** (broker obbligatorio, serializzatore pickle in froide). **APScheduler** 3.11: niente coda persistente. **procrastinate**: richiede PostgreSQL. **django-q2**: più dipendenze [da verificare]. |
| Macchina a stati | **python-statemachine** | 3.2.2 | MIT | 0 | **transitions** 0.9.3: API a callback per nome, tipizzazione debole [da verificare] (non per `six`, già presente via python-dateutil). **django-fsm** 5.0.2: licenza «AGPL-3.0-or-later WITH viewflow exception» e cambio di manutentore [da verificare django-fsm-2]; il repo `viewflow/django-fsm` non è archiviato. |
| IMAP | **imap-tools** | 1.16.0 | Apache-2.0 | 0 | **aioimaplib**: GPL-3.0-only e asincrona. `imaplib` nudo: più colla. |
| SMTP | **smtplib** (stdlib, SMTPS 465) | — | PSF | 0 | Una libreria esterna non aggiunge nulla. |
| MIME | **email** (stdlib, `policy.default`) | — | PSF | 0 | **mail-parser**: utile per debug, superfluo. Parsing MIME scritto a mano (froide, circa 450 righe): da evitare. |
| Ricevute PEC (`daticert.xml`) | **xml.etree** (stdlib) + codice nostro (dominio italiano) | — | PSF | 0 | Nessuna libreria PEC su PyPI (`pec-parser`, `python-pec`, `pecmail`: 404). Altre su GitHub [da verificare]. |
| Firme digitali (S/MIME delle buste PEC, `.p7m`) | **nessuna verifica** (decisione D-32 del 9/12/2026: rumore tecnico). **asn1crypto** solo per sbustare i `.p7m` (20 ANR-R02); **cryptography** resta per i PDF cifrati AES con password vuota (pypdf) e per i test (CA finta, TLS) | 1.5.1 / 50.0.2 | MIT; Apache/BSD | 0 / 2 | Fino al 9/12/2026: verifica S/MIME con `cryptography` + `asn1crypto` + **pyhanko-certvalidator** (6 dirette: oscrypto, aiohttp, uritools…). Tolta con la D-32: −11 pacchetti nella base. |
| Template | **Jinja2** (testi PEC) + template Django (pagine) | 3.1.6 | BSD-3 (solo classifier) | 1 | — |
| YAML (categorie di richiesta, 17) | **PyYAML** (`safe_load`/`safe_dump`) | 6.0.4 | MIT | 0 | **ruamel.yaml**: conserva i commenti ma è più pesante e con licenza MIT su più pacchetti; JSON solo: meno leggibile per chi scrive le categorie a mano. Validazione con **pydantic**, già nella base. |
| PDF (richiesta, sollecito, riesame, segnalazione) | **fpdf2** | 2.9.0 | LGPL-3.0 | 2 (Pillow, fontTools) | **WeasyPrint** 70: Pango/HarfBuzz di sistema ([doc](https://doc.courtbouillon.org/weasyprint/stable/first_steps.html)). **reportlab**: più verboso. **xhtml2pdf**: porta reportlab, svglib, html5lib. Livello PDF/A di fpdf2 [da verificare]. |
| Immagine della firma autografa | **Pillow** (`ImageOps.exif_transpose`, soglia, alfa, `getbbox`) | 13.0.0 | MIT-CMU | 0 | **rembg**: modello u2net e onnxruntime, circa 170 MB [da verificare]. **opencv**: solo come extra futuro. |
| Firma digitale PAdES (extra) | **pyHanko** (extra `pkcs11` per CNS/smart card) | 0.38.2 | MIT | 6 → 21 transitive | Nessuna alternativa Python matura. `aiohttp` e `lxml` sono obbligatorie (`requires_dist`). |
| Testo dai PDF delle risposte | **pypdf** | 7.2.0 | BSD-3 | 1 | **pdfminer.six**: più preciso, fallback. |
| OCR (extra) | **ocrmypdf** | 17.14.2 | MPL-2.0 | 12 | Richiede Tesseract e Ghostscript di sistema: per questo è opzionale. |
| Oscuramento dei dati noti (base) | **PyMuPDF** + **RapidFuzz** | `>=1.24,<2` (in base dal 9/12/2026, 1.28.2 provata) / [da fissare, non ancora usato] | AGPL-3.0 / MIT | 0 / 0 | Redazione vera, `scrub`, rasterizzazione; corrispondenza approssimata delle varianti del profilo ([15](15-anonimizzazione.md) § 1bis). Scartati come dipendenza: Presidio, pdf-redactor, Stirling-PDF, Dangerzone. |
| OCR e foto per l'oscuramento (extra `[ocr]`) | **pytesseract**, **RapidOCR** + onnxruntime, **opencv-python-headless**, **pillow-heif** | [da fissare] | Apache-2.0, Apache-2.0/MIT, Apache-2.0, BSD-3 | onnxruntime porta qualche transitiva [da misurare] | Due motori OCR uniti ([15](15-anonimizzazione.md) § 4bis). Scartati: EasyOCR, doctr (PyTorch), PaddleOCR diretto, Surya (licenza dei pesi). |
| Seconda rete facoltativa (extra `[visione]`, `[ner]`, `[vlm]`) | YuNet e rilevatore firme in ONNX; GLiNER; Florence-2 / moondream | — | Apache-2.0; AGPL-3.0 [da verificare]; Apache-2.0; MIT/Apache-2.0 | `[ner]` e `[vlm]` portano PyTorch | Solo seconda rete ([15](15-anonimizzazione.md) § 4quater). |
| Festività | **holidays** (`holidays.IT`) | 0.109 | MIT | 1 (dateutil) | Lista statica (froide), tabella importata (Alaveteli). Patroni locali per provincia [da verificare la copertura]. |
| Log ed errori | **logging** (stdlib), JSON su file nella cartella dati; **sentry-sdk** come extra | — / 3.0.2 | PSF / MIT | 0 / 2 | **structlog**: utile ma una dipendenza in più [da decidere]. |
| Segreti (password PEC, token, chiavi LLM) | **nessuna libreria nuova**: variabili d'ambiente + file `segreti.env` (0600) letto con `pydantic-settings` (aggiunge 2 pacchetti: pydantic-settings e python-dotenv; pydantic è già nella base via mcp); **nessuna cifratura** del file né della base dati (decisione J del 1/12/2026): protezione con i permessi | — | — | 2 | `keyring` tolto il 1/12/2026 (decisione di Fabio): mai portachiavi del sistema, stesso meccanismo su server e computer personale (12 § 6). |
| Hash delle password e dei token | hasher di Django predefinito (PBKDF2) per le password; SHA-256 per i token API | — | — | 0 | **argon2-cffi**: estensione C, non necessaria. |
| Client HTTP | **httpx** | 0.29.0 | BSD-3 | 4 | **requests**: equivalente. `mcp` 2.3.0 dipende da `httpx2`, non da `httpx`: la base oggi installa due client (httpx+httpcore e httpx2+httpcore2). Proposta: `httpx2` come unico client [da verificare l'API]. |
| Telegram (extra) | **httpx** diretto sulla [Bot API](https://core.telegram.org/bots/api) | — | — | 0 nuove | **python-telegram-bot** (LGPL, asyncio) e **aiogram** (aiohttp, pydantic): sovradimensionati. |
| LLM (extra) | **openai** SDK con `base_url` (Ollama, llama.cpp, vLLM, Mistral, OpenRouter) | 3.61.0 | Apache-2.0 | 6 → 14 | Copre API compatibili OpenAI e modelli locali (Ollama, llama.cpp, LM Studio, vLLM). CLI in abbonamento: `subprocess` (0 nuove). App desktop: via MCP (riga sotto, 13 MCP-R18b). Extra `[llm-tutti]`: **llm** (Apache-2.0) per gli altri fornitori (05 LLM-R11b). Scartati come base: **litellm** 1.111.1 (26 dirette obbligatorie, 60 pacchetti installati in tutto, misura del 1/12/2026), **any-llm** (alternativa [da valutare]). |
| MCP | **mcp** (SDK ufficiale), stdio in locale e Streamable HTTP montato nell'app ASGI | 2.3.0 | MIT | 16 → 28 | **fastmcp** 4.2.6 (Apache-2.0, 1 dipendenza diretta): alternativa più leggera da valutare; `mcp` porta pydantic, starlette, opentelemetry, jsonschema [da verificare le transitive di fastmcp]. Montaggio dentro Django ASGI [da verificare]. |
| Installazione | **uv tool install** / **pipx** (wheel puro Python) | — | — | — | **Docker**: non obbligatorio. **PyInstaller** (eseguibile Windows): forse più avanti. **briefcase**: 17 dirette. |

## 3. Stack minimo

In **modalità locale** un solo processo (`accessocivico serve`) esegue web, API, MCP, coda e scheduler (consumer huey in un thread). Alla chiusura (SIGINT/SIGTERM o uscita dall'app) il thread del consumer non prende task nuovi, attende quello in corso fino a 30 s [S] e poi esce; un task interrotto resta in coda e riparte al riavvio (task idempotenti). *Accettazione:* test che invia SIGINT durante un task lungo e verifica che al riavvio il task sia completato una sola volta. In **modalità server** valgono i processi separati di 09 (da riallineare, § 8); dettagli in [12](12-locale-desktop.md). Lo stato sta nella cartella dati: `dati.db`, `coda.db`, archivio sha256, log, file cifrati. Vedi [09](09-architettura-operativita.md) per processi e cartelle.

Base: django, django-ninja, uvicorn, huey, python-statemachine, imap-tools, jinja2, fpdf2 (con pillow e fonttools), cryptography, asn1crypto, holidays, pypdf, httpx, mcp, pydantic-settings.

Conteggio misurato (`pip install --dry-run --ignore-installed --report`, Python 3.12.3, Linux, 1/12/2026): **58 pacchetti** senza keyring e senza pydantic-settings; **60** con pydantic-settings (più python-dotenv), cioè la base attuale. Prima, con keyring, erano 65. Su Windows si aggiunge pywin32 (da mcp). Il margine sul tetto di DEP-R52 (70) è di 10 pacchetti. Le voci più pesanti sono mcp (28, circa 12 condivisi), pyhanko-certvalidator (circa 13, con aiohttp); keyring (7) è stato tolto. Spostare pyHanko negli extra non toglie aiohttp, che resta via certvalidator. Proposta: togliere certvalidator dalla base (extra `[verifica-pec]` o `cryptography`), e valutare `httpx2` unico client e fastmcp.

**Misura del 9/12/2026 (D-32)** con lo stesso comando sulla base di `pyproject.toml` (Python 3.12, Linux, senza extra): **37 pacchetti** senza `pyhanko-certvalidator`, 48 con (escono pyhanko-certvalidator, oscrypto, uritools, aiohttp, aiohappyeyeballs, aiosignal, attrs, frozenlist, multidict, propcache, yarl). Il conteggio di 60-61 sopra includeva `mcp`, oggi extra.

## 4. Dipendenze obbligatorie e opzionali

| Gruppo | Contenuto | Quando serve |
|---|---|---|
| **base** | sezione 3 | sempre: uso personale da desktop, con caselle PEC, anagrafica, documenti, firma in immagine |
| `[server]` | integrazioni da istanza pubblica: `sentry-sdk`, eventuale `structlog` [da decidere] | installazione su server multi-utente |
| `[llm]` | `openai` | classificazione e bozze con un LLM ([05](05-llm.md)); senza, tutto si classifica a mano |
| `[telegram]` | nessun pacchetto nuovo (usa httpx); l'extra attiva il modulo | notifiche e comandi Telegram ([08](08-trasparenza-notifiche-ui.md)) |
| `[ocr]` | `ocrmypdf`, `pytesseract`, `rapidocr` + `onnxruntime`, `opencv-python-headless`, `pillow-heif` (+ Tesseract `ita` e Ghostscript di sistema) | PDF scansionati e foto: OCR, raddrizzamento, oscuramento ([15](15-anonimizzazione.md) § 4bis) |
| `[visione]` | modelli ONNX (YuNet, rilevatore di firme) su `onnxruntime` e opencv | volti e firme a penna come seconda rete |
| `[ner]` | `gliner` (PyTorch) | segnalazione di dati di terzi |
| `[vlm]` | Florence-2 o moondream (transformers o Ollama) | secondo controllo sulle pagine-immagine |
| `[firma-digitale]` | `pyhanko`, `pyhanko[pkcs11]` | firma PAdES con CNS, CIE o firma remota al posto dell'immagine |

Nessun extra è necessario per inviare una richiesta, ricevere le ricevute e seguire la pratica fino alla segnalazione ANAC.

## 5. Regola per aggiungere una dipendenza

Una dipendenza nuova (nella base o in un extra) si aggiunge solo se tutte queste condizioni sono vere, scritte nella richiesta di modifica:

1. **Serve**: copre una funzione che altrimenti scriveremmo noi (più di circa 50 righe [S]) o che è delicata (crittografia, parsing, protocolli).
2. **Licenza** compatibile con AGPL-3.0 (MIT, BSD, Apache-2.0, ISC, PSF, LGPL, MPL-2.0). GPL-3.0-only solo se non c'è alternativa permissiva.
3. **Mantenuta**: un rilascio negli ultimi 18 mesi oppure è stabile e senza vulnerabilità aperte (es. asn1crypto).
4. **Installabile ovunque**: wheel per Linux, Windows e macOS, senza compilatori né librerie di sistema; altrimenti va in un extra.
5. **Peso**: si annota il numero di pacchetti transitivi nuovi; più di 5 nuovi nella base richiedono l'ok di Fabio.
6. **Versione fissata**: niente dipendenze da git `@main` (froide lo fa con filingcabinet e dogtail).
7. **Isolata**: l'uso sta in un solo modulo adattatore, così un cambio di API tocca un solo file.

## 6. Dove è ammesso codice nostro

Solo due categorie:

- **Logica di dominio italiana**: stati, transizioni e termini del d.lgs. 33/2013 ([03](03-workflow-termini.md)); ricevute PEC (`daticert.xml`, `postacert.eml`) e abbinamento delle risposte su Message-ID, In-Reply-To, codice pratica e mittente ([02](02-pec.md)); slot settimanale per ente e scheduler di campagna ([04](04-campagne-scheduler.md)); mappatura enti IndicePA ([06](06-mappatura-enti.md)); testi e impaginazione dei modelli di richiesta, sollecito, riesame, segnalazione; regole su firma e documento d'identità (art. 65 CAD) ([10](10-profilo-documenti-estensioni.md)).
- **Colla**: adattatori fra le librerie della sezione 2, procedura guidata `accessocivico init`, configurazione, permessi condivisi fra API e MCP ([07](07-api-sicurezza.md)).

Tutto il resto (parsing MIME, IMAP, coda, cron, macchina a stati, PDF, crittografia, festività, HTTP, autenticazione, OpenAPI, protocollo MCP) si fa con le librerie.

## 7. Requisiti

**DEP-R50.** Il pacchetto si installa con `uv tool install accessocivico` o `pipx install accessocivico` su Ubuntu 24.04, Windows 11 e macOS 14, con Python 3.12, senza compilatori né librerie di sistema.
*Accettazione:* job CI su tre sistemi operativi che installa da wheel su una macchina pulita ed esegue `accessocivico --version`.

**DEP-R51.** Nessun servizio esterno obbligatorio: niente Redis, server di database, broker o Docker. Con tutti gli extra disattivati il programma apre connessioni solo verso i server PEC configurati (e IndicePA, quando l'utente aggiorna l'anagrafica).
*Accettazione:* test con rete filtrata che consente solo un server PEC di prova: ciclo completo invio → ricevute → risposta senza errori.

**DEP-R52.** La base ha al massimo **70** pacchetti transitivi.
*Accettazione:* `pip install --dry-run --report` in CI fallisce sopra 70.

**DEP-R53.** Tutte le licenze, base ed extra, sono compatibili con AGPL-3.0.
*Accettazione:* `pip-licenses` in CI con elenco ammesso; un pacchetto fuori elenco blocca la build. Eccezioni esplicite, verificate a mano, per i pacchetti con licenza solo nei classifier o campo vuoto (huey MIT, django-ninja MIT, Jinja2 BSD-3), che altrimenti risultano UNKNOWN.

**DEP-R54.** La base non richiede librerie di sistema: il PDF si genera con fpdf2, non con WeasyPrint.
*Accettazione:* DEP-R50 passa su Windows senza MSYS2/GTK; i PDF di richiesta, sollecito, riesame e segnalazione si generano.

**DEP-R55.** Gli extra `[server]`, `[llm]`, `[telegram]`, `[ocr]`, `[firma-digitale]` sono indipendenti: con un extra non installato la funzione relativa è disattivata con un messaggio chiaro, non un errore di import.
*Accettazione:* test con la sola base: avvio, procedura guidata e invio funzionano; la pagina «componenti» mostra gli extra come non installati.

**DEP-R56.** Ogni componente della sezione 2 usa la libreria indicata; un componente scritto da zero al suo posto richiede una voce in `DECISIONI.md` con il motivo.
*Accettazione:* revisione del codice; nel repository non ci sono client IMAP, parser MIME, code o scheduler propri.

**DEP-R57.** Codice nostro solo per logica di dominio italiana e colla (sezione 6). Ogni libreria esterna è usata da un solo modulo adattatore.
*Accettazione:* controllo in CI (es. `import-linter` [da verificare]) che vieta l'import diretto di `imap_tools`, `huey`, `fpdf`, `openai`, `mcp` fuori dai rispettivi adattatori.

**DEP-R58.** Le versioni sono fissate: intervallo con versione maggiore bloccata in `pyproject.toml` e file di lock (`uv.lock`) nel repository. Nessuna dipendenza da git.
*Accettazione:* CI fallisce se `pyproject.toml` contiene URL git o versioni senza limite superiore.

**DEP-R59.** Una dipendenza nuova rispetta la regola della sezione 5; la richiesta di modifica riporta licenza, pacchetti transitivi nuovi, ultimo rilascio e alternative scartate, e aggiorna la tabella della sezione 2.
*Accettazione:* modello della richiesta di modifica con questi campi; CI segnala la differenza nel numero di pacchetti.

**DEP-R60.** Il modulo MCP non importa i moduli di invio PEC, approvazione e segnalazione ANAC (decisione 4; vedi [07](07-api-sicurezza.md)).
*Accettazione:* regola `import-linter` dedicata.

**DEP-R61.** L'immagine della firma si elabora solo con Pillow nella base; nessun modello di rimozione dello sfondo (rembg, onnxruntime).
*Accettazione:* `pip install` della base non installa onnxruntime (con la 15 v0.2 onnxruntime entra negli extra `[ocr]` e `[visione]`: criterio da rivedere [proposta per Fabio]).

**DEP-R62.** Gli aggiornamenti di sicurezza delle dipendenze si controllano ogni settimana.
*Accettazione:* `pip-audit` in CI pianificata; una vulnerabilità alta apre un ticket.

## 8. Punti aperti (proposte per Fabio)

1. Django 5.x (come in 09) o 6.1 [da verificare compatibilità di django-ninja e huey].
2. structlog nella base, in `[server]` o niente (solo logging stdlib).
3. MCP nella base (come qui, perché richiesto anche in locale) o in un extra `[mcp]` (circa −15 pacchetti [S]).
4. **Riallineare la 09** con questa sezione:
   - un processo `accessocivico serve` (locale) contro `aco-web`, `aco-worker`, `aco-imap`, `aco-bot` separati (ARC-R01, ARC-R20, DEP-R03): distinguere modalità locale e server, vedi [12](12-locale-desktop.md);
   - nome del comando `accessocivico` contro `aco` (CLI-R01);
   - uvicorn contro «Caddy davanti a gunicorn» (DEP-R04);
   - imap-tools contro imapclient (elenco licenze di 09);
   - Telegram con httpx diretto contro python-telegram-bot (elenco licenze di 09);
   - lock `flock` su `/var/lib/aco/worker.lock` (ARC-R01): non esiste su Windows, contrasta con DEP-R50;
   - Litestream (binario esterno) in DEP-R03: solo modalità server, facoltativo;
   - `prometheus-client`: assente da base ed extra, da mettere in `[server]` o togliere;
   - WeasyPrint/Pango ancora citati in DEP-R01 e in altri punti di 09.
5. Tetto di DEP-R52 (70) con 65 misurati: rivederlo o alleggerire la base (certvalidator, MCP in extra, `httpx2` unico client).

## 9. Fonti

- froide: <https://github.com/okfde/froide> (ramo `main`, 1/12/2026), file linkati in sezione 1.
- Alaveteli: <https://github.com/mysociety/alaveteli> (ramo `develop`, 1/12/2026), file linkati in sezione 1.
- PyPI JSON API: `https://pypi.org/pypi/<nome>/json`, 1/12/2026.
- huey: <https://huey.readthedocs.io/en/latest/api.html#SqliteHuey>
- imap-tools: <https://github.com/ikvk/imap_tools>
- python-statemachine: <https://github.com/fgmacedo/python-statemachine>
- fpdf2: <https://py-pdf.github.io/fpdf2/>
- WeasyPrint, dipendenze di sistema: <https://doc.courtbouillon.org/weasyprint/stable/first_steps.html>
- pyHanko: <https://github.com/MatthiasValvekens/pyHanko>
- holidays: <https://holidays.readthedocs.io/>
- MCP Python SDK: <https://github.com/modelcontextprotocol/python-sdk>
- openai-python (`base_url`): <https://github.com/openai/openai-python>
- Telegram Bot API: <https://core.telegram.org/bots/api>
- Pillow ImageOps: <https://pillow.readthedocs.io/en/stable/reference/ImageOps.html>

## Registro delle revisioni

**0.2 (1/12/2026), revisione.**

Correzioni applicate da una revisione su PyPI JSON, `pip install --dry-run --report` (Python 3.12.3, Linux) e `gh api`: firma in froide (`FoiLaw.requires_signature`, app `letter`); `mcp` dipende da `httpx2`, non da `httpx`; dipendenze di pyhanko-certvalidator (6, con aiohttp e oscrypto) e obbligatorietà di aiohttp/lxml in pyHanko; oscrypto contro la regola 3 della § 5; motivo dello scarto di transitions e di django-fsm; licenze di huey, django-ninja, Jinja2 ed eccezioni per `pip-licenses`; versioni di django-ninja, certvalidator, ocrmypdf (17.14.2, 12 dirette); fastmcp; conteggio misurato di 65 pacchetti; chiusura del thread del consumer huey; elenco dei contrasti con 09; nota su `LICENSE.txt` di Alaveteli.

Nessuna correzione scartata: le versioni già dichiarate (Django, uvicorn, huey, python-statemachine, imap-tools, fpdf2, Pillow, pyHanko, pypdf, holidays, sentry-sdk, httpx, openai, mcp, litellm) sono confermate e restano invariate. Il 1/12/2026 (decisione C) `keyring` è stato tolto anche dall'elenco delle versioni confermate. Restano [da verificare]: oscrypto con OpenSSL 3, transitive di fastmcp, API di `httpx2`, django-fsm-2.


- **Revisione 1/12/2026 (bis).** Riga LLM: tre vie (adattatore OpenAI, CLI via subprocess, app desktop via MCP) ed extra `[llm-tutti]`; riga segreti senza keyring confermata.
- **Revisione 1/12/2026 (ter).** Conteggi rimisurati: base 60 pacchetti con pydantic-settings (margine 10 su DEP-R52); litellm 1.111.1 con 60 pacchetti; riga segreti con 2 pacchetti nuovi.
- **Revisione 1/12/2026 (decisioni G e J).** `cryptography` resta nella base **solo** per la verifica S/MIME delle ricevute PEC e la lettura dei certificati X.509 (02): è verifica di firme, non cifratura. Tolti ogni uso per cifrare (AES-GCM a busta, `segreti.env.enc`, scrypt) e la fonte su Fernet; nessuna 2FA, quindi nessun `django-otp` (non era nella base). Conteggio invariato: **60 pacchetti** (nessun pacchetto entra o esce) [da verificare con una nuova misura `pip install --dry-run --report`].
- **Revisione 1/12/2026 (oscuramento 0.2).** Righe e extra per l'oscuramento dei dati noti: PyMuPDF e RapidFuzz in base; `[ocr]` esteso (pytesseract, RapidOCR, opencv-headless, pillow-heif); nuovi extra facoltativi `[visione]`, `[ner]`, `[vlm]`. RapidFuzz aggiunge 1 pacchetto alla base [da rimisurare].

**Revisione 1/12/2026 (M1).** python-statemachine: licenza MIT e manutenzione verificate su PyPI (3.2.2 del 14/10/2026); `pyproject.toml` passa da `>=2.3,<3` a `>=3.2,<4`, allineato alla versione di questa tabella. Usata in `aco/pratiche/transizioni.py`, con il trigger SQLite generato dalla stessa tabella.

- **0.6 (9/12/2026), #21.** **PyMuPDF** (`pymupdf>=1.24,<2`, AGPL-3.0 come ACO) dichiarata nella base, come previsto dalla riga «Oscuramento dei dati noti» e da 15 § 4: toglie davvero il testo sotto i riquadri dei PDF pubblicati (`add_redact_annot`, `apply_redactions`, `scrub`; ANO-R13) nella pipeline minima di 15 § 12. Regola di DEP-R59: licenza AGPL-3.0, nessuna dipendenza transitiva (wheel autocontenuta per Linux, macOS e Windows), 1 pacchetto in più (base 43), ultimo rilascio provato 1.28.2; alternative scartate: pypdf da solo (non rimuove il testo sotto un riquadro, si vedrebbe ancora estraendolo), pdf-redactor e pdf-redact-tools (§ 4quater di 15), rasterizzare tutto con Pillow (PDF pesanti e illeggibili). RapidFuzz resta da aggiungere con la corrispondenza approssimata delle scansioni (15 § 4bis).
- **0.5 (9/12/2026), #21.** `jsonschema` (`>=4.18,<5`, MIT) dichiarata nella base: `aco.risposte.motore` la usa per validare l'output dei pacchetti LLM (05 LLM-R13) dalla 20, ma arrivava solo come dipendenza transitiva (di `mcp` nell'extra `[test]`); senza, `aco serve` di un'installazione pulita si fermava all'import (job CI `installazione` rosso dal 9/12/2026). Regola di DEP-R59: licenza MIT, 5 pacchetti in più (`attrs`, `jsonschema-specifications`, `referencing`, `rpds-py`, wheel per i tre sistemi), base 42; alternativa scartata: validazione a mano dello schema (codice nostro da mantenere).
- **0.4 (9/12/2026), D-32.** Firme digitali come rumore tecnico: nessuna verifica S/MIME; tolta la dipendenza di base `pyhanko-certvalidator` (non più usata: −11 pacchetti, base misurata 37); `asn1crypto` resta per sbustare i `.p7m`, `cryptography` per i PDF cifrati AES di pypdf e per i test.
- **0.3 (2/12/2026), categorie di richiesta (17).** Nuova dipendenza di base **PyYAML** (`pyyaml>=6,<7`, MIT, nessuna dipendenza transitiva, wheel per Linux, macOS e Windows): legge e scrive le categorie in YAML (17 CAT-R06). Regola di DEP-R59: licenza MIT, 1 pacchetto in più (base 61, margine 9 su DEP-R52), ultimo rilascio 6.0.4; alternative scartate ruamel.yaml (più pesante) e solo JSON (meno leggibile). La validazione usa pydantic, già presente.
