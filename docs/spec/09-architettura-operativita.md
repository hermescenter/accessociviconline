---
title: "Specifica tecnica 09 — Architettura e operatività"
description: "Processi (web, worker, scheduler, IMAP, bot), struttura del repository e dei pacchetti Python, configurazione, CLI di amministrazione, deploy su Linux, backup, osservabilità, integrazione con analisi-spesa-ict, piano di test, criteri di accettazione per fase e MVP minimo."
---

# 09 — Architettura e operatività

**Versione 0.2 (1/12/2026), bozza per revisione.** Dettaglia i § 10 e § 11 della [specifica funzionale](../specifica.md). Requisiti con prefisso **ARC-Rnn** (architettura), **CFG-Rnn** (configurazione), **CLI-Rnn**, **DEP-Rnn** (deploy), **BAK-Rnn** (backup), **OBS-Rnn** (osservabilità), **INT-Rnn** (integrazione), **TST-Rnn** (test). Ciò che non è verificato è marcato [da verificare].

Decisioni fisse (`DECISIONI.md`, 1/12/2026): Python; SQLite autocontenuto, niente server di database; AGPL-3.0; solo PEC; al massimo 1 richiesta ogni N giorni per ente su tutta la piattaforma (`giorni_fra_richieste_per_ente`, predefinito 7, D-01); LLM configurabili; segnalazioni ANAC mai automatiche; riuso massimo, poco codice nostro.

**Nota di allineamento.** La specifica funzionale (§ 10) indica «FastAPI o simile»; la [04](04-campagne-scheduler.md) usa già admin Django e huey. Questa sezione fissa la scelta **Django + django-ninja**: admin, autenticazione, form e migrazioni sono già pronti, quindi meno codice nostro. La scelta è confermata dalla [11](11-componenti-riusati.md) § 2, che ha confrontato Starlette + SQLAlchemy, FastAPI e Litestar (D-02 risolta). Il § 10 della specifica funzionale va aggiornato di conseguenza.

**Due modalità (12).** Questa sezione descrive la **modalità server**. In **modalità locale** (predefinita) un solo processo `accessocivico serve` esegue web, API, MCP, consumer huey e lettura IMAP, ascolta solo su `127.0.0.1` e tiene tutto in una cartella dati (12 LOC-R20, LOC-R30); vedi § 5bis. Il comando è `accessocivico`, con alias `aco` (13); dove qui si legge `python -m aco` si intende `accessocivico`.

## 1. Architettura dei processi

Un solo server Linux, un solo utente di sistema (`aco`), cinque processi gestiti da systemd. Nessun broker, nessun server di database.

| processo | comando | cosa fa | scrive su |
|---|---|---|---|
| `aco-web` | `accessocivico web` (uvicorn, ASGI; 11 § 2) | pagine pubbliche, admin, API pubblica e privata | `dati.db` (scritture brevi) |
| `aco-worker` | `python -m aco run_huey -w 2` | consumer huey: invio PEC, generazione PDF, chiamate LLM, webhook, notifiche | `dati.db`, `archivio/` |
| `aco-scheduler` | incluso in `aco-worker` (task periodici huey) | calendario invii (04 § 6), scadenze, solleciti, allarmi | `dati.db` (`slot_invio`, `pratiche`) + `coda.db` |
| `aco-imap` | `python -m aco imap-ascolta` | IMAP IDLE sulle caselle PEC, salva ogni messaggio grezzo, accoda il parsing | `archivio/`, `coda.db` |
| `aco-bot` | `accessocivico telegram` | bot Telegram (`httpx` sulla Bot API, polling; extra `[telegram]`) | `dati.db` (solo tabella collegamenti) |

**ARC-R01.** Lo scheduler **non** è un processo nostro: sono `@periodic_task` di huey eseguiti dal consumer (`aco-worker`). Esiste una sola istanza del consumer per istanza della piattaforma; un secondo consumer avviato per errore non deve inviare due volte. Il vincolo UNIQUE di LIM-R01 (04) protegge solo lo slot per ente; non copre solleciti (che non prendono slot, LIM-R04), allarmi, webhook, import IndicePA. Per questo il consumer all'avvio prende un lock di processo esclusivo (file di blocco nella cartella dati, portabile anche su Windows come 12 LOC-R23 [da verificare: `msvcrt.locking` su Windows, `fcntl.flock` altrove, oppure `huey.lock_task` globale]): se il lock è occupato, il secondo consumer esce con errore. In più i task periodici usano `huey.lock_task`. Test: due consumer avviati insieme, nessun sollecito parte due volte.

**ARC-R02.** Due file SQLite separati: `dati.db` (dominio) e `coda.db` (huey, `SqliteHuey`). Entrambi in WAL. Pragma all'apertura di ogni connessione:

```
journal_mode=WAL  busy_timeout=5000  synchronous=NORMAL  foreign_keys=ON
```

Si richiede **Django ≥ 5.1** [da verificare sulle note di rilascio], che avrebbe introdotto per SQLite le opzioni `OPTIONS: {"init_command": "...", "transaction_mode": "IMMEDIATE"}` (note di rilascio 5.1). I valori vanno confermati con il test di carico TST-R09.

**ARC-R03.** Nessuna operazione lenta dentro una transazione: PEC, LLM, PDF, HTTP girano fuori; la transazione registra solo l'esito. Le transazioni di scrittura durano meno di 100 ms (misurato in TST-R09).

**ARC-R04.** L'archivio dei file è **content-addressed e append-only**: `archivio/sha256/ab/cd/abcdef….eml|pdf|xml`. Un file non si sovrascrive né si cancella; in `dati.db` si salvano sha256, dimensione, tipo MIME, origine. Scrittura atomica, in quest'ordine: 1) scrivere il file temporaneo nella stessa cartella; 2) `fsync` del file; 3) `os.replace` sul nome finale; 4) `fsync` della cartella. Senza il passo 2 un crash può lasciare un file vuoto con il nome giusto. Test: dopo la scrittura si rilegge il file e lo sha256 deve coincidere col nome.

### 1.0 Job periodici: un solo elenco, un solo processo

**ARC-R20.** I job periodici sono tutti task huey `@periodic_task` ed esistono **solo** in questo elenco. Li esegue **un solo** consumer, `aco-worker-periodici` (`run_huey -w 1`), mentre gli altri consumer (`aco-worker`, `run_huey -w 2 --no-periodic` [da verificare il nome dell'opzione nella versione scelta]) eseguono solo i task accodati (04 SCH-R07).

| job | frequenza | sezione |
|---|---|---|
| giro dello scheduler di invio | ogni 5 minuti, solo lun-ven 9-12 | 04 SCH-R01 |
| scadenze, solleciti, timeout ricevute 24 h | ogni 15 minuti | 03, 02 |
| controllo anomalie e sospensioni | ogni 15 minuti + fine giornata | 04 SCH-R40 |
| ricalcolo `statistica_campagna` | ogni 10 minuti (solo campagne con eventi nuovi) | 10 § 8 |
| riepiloghi personali | 08:00 ogni giorno, lunedì per il settimanale | 08 NOT-R04 |
| chiusura giornaliera del log e ancora di audit | 00:05 | 08 LOG-R06, 07 SEC-R15 |
| esportazione open data | 02:00 | 08 DL-R02 |
| verifica dell'archivio (campione) | 03:00 | 01 § 3 |
| import IndicePA | lunedì 04:00 | 06 § 2 |

Il «cron» citato in 07 SEC-R15 è questo job, non un crontab di sistema. `aco-imap` e il bot Telegram restano processi separati (non sono job periodici).

### 1.1 Flusso di un invio (esempio)

1. Lo scheduler (ogni 5 minuti, 04 SCH-R01) trova la pratica 812 per il Comune di Latina, controlla la distanza minima di N giorni (predefinito 7) dall'ultimo invio all'ente (04 LIM-01), riserva lo slot `(ente=c_e472, giorno=2026-12-09)` nella stessa transazione, marca la pratica `in_invio` (entrambe le scritture su `dati.db`) e accoda `invia_pec(812)`.
2. Il worker genera il PDF (fpdf2, con la firma autografa se presente, 14), lo salva nell'archivio, genera il `Message-ID` con `email.utils.make_msgid(domain=...)`, **lo salva** in `messaggio_pec` con stato `in_invio`, poi invia con `smtplib.SMTP_SSL`.
3. `aco-imap` riceve `ACCETTAZIONE:` e poi `CONSEGNA:`; salva gli `.eml`, accoda `elabora_ricevuta(sha256)`.
4. Il worker sbusta (`email` + `lxml` su `daticert.xml`), verifica la firma (§ 1.3), collega la ricevuta con `X-Riferimento-Message-ID`, aggiorna lo stato PEC e fissa la scadenza legale dalla data della consegna.
5. Il worker accoda le notifiche (webhook, Telegram, evento nel log pubblico).

### 1.2 Idempotenza e ripartenza

**ARC-R05.** Ogni task huey prende solo identificativi (`pratica_id`, `sha256`), mai oggetti, e ricontrolla lo stato prima di agire. `invia_pec` non invia se esiste già un `messaggio_pec` con quel `pratica_id` in stato diverso da `fallito_prima_di_smtp`.

**ARC-R06.** Caso limite «crash fra SMTP e commit»: il messaggio è partito ma lo stato è ancora `in_invio`. Alla ripartenza il task **non** reinvia; dopo 30 minuti, se è arrivata la ricevuta di accettazione con quel Message-ID lo stato si corregge da solo; altrimenti la pratica va in `richiede_revisione` con allarme. Meglio una revisione umana che un doppio invio.

**ARC-R06b. Riconciliazione all'avvio.** All'avvio del worker (e dopo la perdita di `coda.db`, BAK-R01) per ogni pratica `in_invio`: se **non** esiste un `messaggio_pec` di quella pratica, la pratica torna `in_coda` mantenendo lo slot già riservato; se esiste, si applica ARC-R06. Test: cancellare `coda.db` con pratiche in `in_invio` e riavviare; nessuna resta bloccata, nessun doppio invio.

**ARC-R07.** `aco-imap` non segna nulla come letto prima di aver salvato l'`.eml` nell'archivio e registrato lo sha256. Usa l'UID IMAP e `UIDVALIDITY` salvati in `caselle_stato`; alla ripartenza riprende dall'ultimo UID. Se `UIDVALIDITY` cambia, rilegge tutto: i duplicati si scartano per sha256. Dettagli:

- per non segnare come letto si scarica con `BODY.PEEK[]` (in imap-tools `fetch(..., mark_seen=False)` [da verificare il nome del parametro]);
- IDLE osserva una sola cartella, e alcuni gestori mettono ricevute o anomalie in cartelle diverse [da verificare per gestore]: l'elenco delle cartelle è configurabile per casella (`cartelle = ["INBOX", ...]`) e le cartelle oltre la prima si leggono in polling;
- IDLE si rinnova ogni ≤ 29 minuti (RFC 2177), perché alcuni server lo chiudono prima; in più un polling di riserva ogni 5 minuti su tutte le cartelle.

### 1.3 Verifica delle ricevute PEC

**ARC-R08.** La verifica della firma S/MIME usa `openssl cms -verify` (sottoprocesso con timeout 10 s) contro un bundle di certificati dei gestori accreditati, configurato in `pec.ca_bundle`. Alternativa da valutare: endesive [da verificare che verifichi firme S/MIME detached]. Il controllo dell'hash del certificato sull'indice LDAP AgID si aggiunge solo se il file LDIF è scaricabile [da verificare]. La fonte del bundle CA è anch'essa [da verificare]. **Regola per la Fase 0:** finché la fonte non è accertata si accetta l'esito `non_verificabile` con la sola verifica crittografica della firma (`openssl cms -verify -noverify`, cioè senza verifica della catena), registrando nell'esito che la catena non è stata verificata. Se Fabio preferisce, la fonte del bundle diventa invece un blocco esplicito della Fase 0 (domanda aperta 6).

**ARC-R09.** Esito della verifica salvato per ogni ricevuta: `valida | non_valida | non_verificabile` + messaggio. Una ricevuta `non_valida` non cambia lo stato della pratica e apre una revisione.

### 1.4 Trasporto astratto

**ARC-R10.** L'invio passa da un'interfaccia `Trasporto` con due metodi: `invia(messaggio) -> message_id` e `ricevi() -> Iterable[bytes]`. Implementazione iniziale: `TrasportoPEC`. Una futura `TrasportoREM` (eIDAS, ETSI EN 319 532) si aggiunge senza toccare il resto. In test si usa `TrasportoFinto` (§ 8).

## 2. Struttura del repository

```
accessociviconline/
├── pyproject.toml          # dipendenze, versione, entry point "aco"
├── uv.lock                 # lock delle dipendenze (uv)
├── LICENSE                 # AGPL-3.0
├── NOTICE                  # attribuzioni (froide MIT per enum stato/esito e modello campagne)
├── DECISIONI.md  STATE.md
├── config/
│   ├── esempio.toml        # configurazione di esempio, senza segreti
│   └── ca-gestori-pec.pem  # bundle CA dei gestori (aggiornato da CLI)
├── templates/              # Jinja2: richieste, solleciti, riesami, segnalazioni (versionati)
├── prompts/                # istruzioni LLM versionate (05)
├── src/aco/
│   ├── settings.py  urls.py  wsgi.py  __main__.py
│   ├── enti/               # import IndicePA, instradamento (06)
│   ├── campagne/           # campagne, pratiche, scheduler, limiti (04)
│   ├── pec/                # trasporto, parser busta/daticert, verifica firma, IMAP
│   ├── documenti/          # PDF (fpdf2), firma autografa in immagine (Pillow), PAdES opzionale (pyHanko), archivio sha256
│   ├── llm/                # fornitori openai/cli, schema, registro chiamate (05)
│   ├── scadenze/           # calcolo termini legali (holidays)
│   ├── api/                # django-ninja: pubblica e privata, webhook
│   ├── pubblico/           # pagine e log pubblico, feed
│   ├── notifiche/          # Telegram, email ordinaria (solo operatori/utenti), webhook
│   ├── anac/               # bozze di segnalazione; invio solo con approvazione del proprietario
│   └── comandi/            # CLI (§ 4)
├── tests/                  # pytest; dati/ con buste PEC reali anonimizzate
├── deploy/                 # unit systemd, Caddyfile, litestream.yml
└── docs/                   # sito Jekyll (documentazione), non toccato dal codice
```

**ARC-R11.** Ogni cartella sotto `src/aco/` è un'app Django con i suoi modelli e le sue migrazioni. Le dipendenze vanno in un solo verso: `api`, `pubblico`, `notifiche` dipendono dal dominio; `pec`, `llm`, `documenti`, `scadenze` non importano Django ORM (funzioni pure, testabili senza database).

**ARC-R12.** Dipendenze (tutte esistenti, nessuna scritta da noi):

| funzione | libreria |
|---|---|
| web, admin, ORM, migrazioni | Django (versione: 11 § 8) |
| API + OpenAPI 3.1 | django-ninja |
| coda e periodici | huey (SqliteHuey) |
| server applicativo / TLS | uvicorn / Caddy (Caddy solo in modalità server) |
| PEC | `smtplib`, `email`, `xml.etree` (stdlib), `imap-tools` |
| firma ricevute | `cryptography`, `asn1crypto`, `pyhanko-certvalidator` (11) |
| PDF | Jinja2, fpdf2 (con Pillow); pyHanko nell'extra `[firma-digitale]` |
| festivi | `holidays` |
| LLM | `openai` (SDK, `base_url`), `subprocess` per le CLI; `jsonschema` |
| validazione config/CSV | `pydantic`, `pydantic-settings` |
| Telegram | `httpx` diretto (extra `[telegram]`) |
| log | `logging` (stdlib, JSON su file); `structlog` da decidere (11 § 8) |
| metriche | `prometheus-client`, solo extra `[server]` [proposta] |
| id evento (ULID) | `python-ulid` |
| firma webhook | `standardwebhooks` (schema Standard Webhooks) |
| errori (opzionale) | `sentry-sdk` verso un GlitchTip self-hosted, extra `[server]`, disattivato per default |
| MCP | `mcp` (SDK ufficiale) o `fastmcp` (11 § 8, punto 3) |
| segreti (locale e server) | file `segreti.env` 0600 + variabili d'ambiente, cifratura opzionale con passphrase (12 § 6) |
| backup | Litestream (binario esterno, solo server e facoltativo), `sqlite3` |
| test | pytest, pytest-django, `freezegun`, `hypothesis` |

Licenze verificate su PyPI nella 11 § 2 (1/12/2026); qui le restanti attese: Litestream Apache-2.0, fpdf2 LGPL-3.0, imap-tools Apache-2.0, structlog MIT/Apache-2.0: tutte compatibili con AGPL-3.0 [da verificare con `pip-licenses`, TST-R12]. Anche la licenza MIT di froide citata nel NOTICE va confermata sul repository [da verificare].

## 3. Configurazione

**CFG-R01.** Un file TOML (`/etc/aco/aco.toml`) letto con `pydantic-settings`; ogni chiave sovrascrivibile da variabile d'ambiente `ACO_<SEZIONE>__<CHIAVE>`. All'avvio la configurazione è validata: un errore blocca l'avvio con messaggio chiaro (es. `pec.caselle[0].smtp_host mancante`).

**CFG-R02.** I segreti **non** stanno nel TOML né nel database (specifica § 11): password PEC, chiavi API LLM, token Telegram, chiave di cifratura dei documenti d'identità stanno in `/etc/aco/segreti.env` (permessi `0600`, proprietario `aco`), caricato da systemd con `EnvironmentFile=` **solo nell'unità `aco-worker`** (e `aco-imap`, stesso utente). Il processo web ha un file distinto, `/etc/aco/web.env` (proprietario l'utente Unix del web, `0600`), con solo ciò che gli serve (chiave di sessione Django, chiave pubblica del worker): così il web non riceve le password PEC (07 SEC-R02). Il file è unico per unità, non un elenco di file. systemd lo legge come root prima di avviare il processo; per questo il controllo dei permessi lo fa anche `aco controlla` (12 LOC-R41). Su server `segreti.env.enc` non è ammesso con `EnvironmentFile=` (systemd non decifra): si usa il file in chiaro con permessi ristretti. Nel TOML si indica solo il nome della variabile (`password_env = "ACO_PEC1_PASSWORD"`). Stesso meccanismo del computer personale (12 § 6): variabile d'ambiente prima, poi `segreti.env`; se i permessi sono più larghi di `0600` l'avvio si ferma; cifratura facoltativa con passphrase (`segreti.env.enc`). Mai il portachiavi del sistema operativo; `keyring` non è fra le dipendenze.

Esempio:

```toml
[istanza]
nome = "accessocivico.online"
url_base = "https://accessocivico.online"
fuso = "Europe/Rome"
cartella_dati = "/var/lib/aco"          # dati.db, coda.db, archivio/

[limiti]                                 # valori della politica di invio; un'istanza può solo restringerli per le campagne pubbliche
giorni_fra_richieste_per_ente = 7      # al massimo 1 richiesta ogni N giorni per ente: serve a non dare noia all'ente (01 LIM-R02, D-01)
invii_giorno_per_dominio = 3
invii_giorno_campagna = [50, 200, 500]   # rampa per settimana (04 SCH-R20); 500 è il tetto
finestra_invio = "lun-ven 09:00-12:00"

[[pec.caselle]]
nome = "principale"
indirizzo = "richieste@pec.esempio.it"
smtp_host = "smtps.pec.esempio.it"
imap_host = "imaps.pec.esempio.it"
password_env = "ACO_PEC1_PASSWORD"
invii_giorno_max = 200                   # limite del gestore [da verificare per gestore]
tipo_ricevuta = "completa"

[pec]
ca_bundle = "/etc/aco/ca-gestori-pec.pem"
allarme_senza_ricevuta_ore = 24

[llm]                                    # vedi 05 e specifica § 10.1
ordine = ["locale", "api"]
locale = {tipo = "openai_compatibile", base_url = "http://127.0.0.1:11434/v1", model = "qwen2.5:14b"}
api    = {tipo = "openai_compatibile", base_url = "https://api.esempio.ai/v1", api_key_env = "ACO_LLM_KEY", model = "modello-x"}

[telegram]
token_env = "ACO_TG_TOKEN"
canale_pubblico = "@accessocivicoonline"

[anac]
invio_abilitato = false                  # anche se true, serve l'approvazione umana del proprietario
```

**CFG-R03.** `giorni_fra_richieste_per_ente` (intero, predefinito 7) dice quanti giorni devono passare fra due richieste allo stesso ente su tutta la piattaforma; serve a non dare noia all'ente. Valori ammessi e conferma sotto 7 come in 01 LIM-R02 (fonte unica); una campagna può solo aumentare N. Gli altri limiti di una campagna pubblica non possono essere più larghi del default ([politica di invio](../limiti-di-invio.md)).

**CFG-R04.** Più caselle PEC sono ammesse (per il volume, vedi § 10): lo scheduler sceglie la casella con più capacità residua del giorno. Il limite per ente resta per ente, non per casella.

**CFG-R05.** `aco config mostra` stampa la configurazione effettiva con i segreti mascherati (`****`).

## 4. CLI di amministrazione

**CLI-R01.** Un unico comando `aco` (entry point = `django-admin` con settings di `aco`); i sottocomandi sono Django management command. Ogni comando che modifica dati ha `--prova` (nessuna scrittura, stampa cosa farebbe) ed è idempotente.

| comando | cosa fa | esempio |
|---|---|---|
| `aco init` | crea cartelle, database, migrazioni, superutente | `aco init --admin fabio@esempio.it` |
| `aco migra` | applica le migrazioni (backup automatico prima) | |
| `aco controlla` | salute: config, permessi, spazio disco, connessione SMTP/IMAP (login senza invio), ultima ricevuta, età del backup | `aco controlla --json` |
| `aco enti importa` | import IndicePA (06) | `aco enti importa --da file.csv` |
| `aco campagna carica` | crea campagna da YAML+CSV (04 CAM-R01) | `aco campagna carica camp.yaml enti.csv` |
| `aco campagna prova-a-secco` | calendario simulato, nessun invio (04 § 3) | |
| `aco campagna sospendi/riprendi` | | `aco campagna sospendi ict-2027 --motivo "anomalie PEC"` |
| `aco pec prova` | invia una PEC di prova a una casella nostra e attende le ricevute | |
| `aco pec rielabora` | rilegge dall'archivio e rielabora le ricevute (es. dopo un bug del parser) | `aco pec rielabora --dal 2027-01-10` |
| `aco pec aggiorna-ca` | aggiorna il bundle CA dei gestori [fonte da verificare] | |
| `aco pratica mostra` | cronologia completa con sha256 | `aco pratica mostra 812` |
| `aco token crea/revoca` | token API privata per un cliente | `aco token crea analisi-spesa-ict --utente analisi-spesa-ict` |
| `aco backup` / `aco ripristina` | snapshot e ripristino (§ 6) | |
| `aco verifica-archivio` | ricalcola gli sha256 di un campione o di tutto | `aco verifica-archivio --campione 1000` |
| `aco esporta` | esportazione open data delle campagne pubbliche (CSV/JSON) | |

**CLI-R02.** Non esiste un comando per inviare una segnalazione ANAC: si fa solo da web, con approvazione del proprietario e 2FA (01 ANAC-R01) (specifica § 10.2).

**CLI-R03.** Non esiste un comando che aggiri il limite per ente; il limite sta nel vincolo del database (04 LIM-R01). Il vincolo impedisce gli **errori dell'applicazione**, non chi ha accesso root: una shell Django o uno `smtplib` lanciato a mano possono inviare una PEC senza passare dal vincolo. Per renderlo visibile:

- trigger SQLite su `slot_invio` scrivono in `audit` a ogni `DELETE` o `UPDATE` (anche se fatti da shell, perché il trigger sta nel database);
- l'applicazione non cancella mai righe di `slot_invio`: gli slot non si liberano mai: uno slot prenotato resta `prenotato`, `usato`, `non_partito` o `fallito_consegna` come in 01 LIM-R03 (un task annullato prima della prenotazione non ha slot);
- un controllo periodico confronta i `messaggio_pec` di tipo richiesta con `slot_invio` e dà allarme se esiste un invio senza slot.

## 5. Deploy su un server Linux

**DEP-R01.** Requisiti minimi: Debian 12 o Ubuntu 24.04, 2 vCPU, 4 GB RAM (8 GB se si usa un modello locale piccolo). Un modello da 14B quantizzato a 4 bit richiede circa 9–10 GB di RAM anche su CPU [stima, da verificare]: in produzione si usa un modello remoto o un server a parte; se locale su CPU, ≥ 16 GB di RAM, 50 GB di disco, Python 3.12, `openssl`, librerie di sistema di WeasyPrint (Pango).

**DEP-R02.** Installazione con `uv` in un ambiente virtuale `/opt/aco/venv`, da tag git firmato o da wheel. Nessun Docker obbligatorio (un `Containerfile` è facoltativo, a cura della comunità).

**DEP-R03.** Unit systemd in `deploy/`: `aco-web.service`, `aco-worker.service`, `aco-imap.service`, `aco-bot.service`, `litestream.service`, più `aco-backup.timer` (giornaliero). Tutte con `User=aco`, `Restart=on-failure`, `ProtectSystem=strict`, `ReadWritePaths=/var/lib/aco`, `NoNewPrivileges=yes`, `PrivateTmp=yes`. Precisazioni: `litestream.service` ha `ReadWritePaths=/var/lib/aco` (scrive WAL e file di stato accanto al database); `aco-backup.service` ha in più `ReadWritePaths=/var/lib/aco/snapshot`; `aco-imap.service` ha `Wants=network-online.target` e `After=network-online.target`; `aco-worker.service` ha `KillSignal=SIGINT` e `TimeoutStopSec=90` (DEP-R05).

**DEP-R04.** Caddy davanti a uvicorn per HTTPS automatico (Let's Encrypt) e per servire i file statici e le pagine pubbliche statiche rigenerate.

**DEP-R05.** Aggiornamento: `aco backup` → installa nuova versione → `aco migra` → `systemctl restart aco-*`. Prima di fermare il worker: `aco campagna sospendi --tutte` non serve, perché lo stato è nel database e i task sono idempotenti (ARC-R05); basta che non ci sia un invio SMTP in corso. huey chiude subito con SIGTERM e chiude dopo aver finito i task in corso con SIGINT [da verificare sulla documentazione di huey]; systemd manda SIGTERM per default, quindi `aco-worker.service` usa `KillSignal=SIGINT` e `TimeoutStopSec=90`. Test: `systemctl stop` durante un invio finto, lo stato dell'invio risulta registrato. `aco-bot` scrive solo la tabella collegamenti e va fermato prima di `aco migra` (non scrive durante le migrazioni); poi `systemctl restart aco-*` li riavvia tutti.

**DEP-R06.** Le migrazioni sono solo additive nelle versioni 0.x: nessuna colonna cancellata in una release senza una release intermedia che la depreca.

## 6. Backup

**BAK-R01.** Litestream replica `dati.db` in continuo verso uno storage S3-compatibile (una sola destinazione per database, una sola istanza di Litestream). L'applicazione **non** forza checkpoint del WAL: li gestisce Litestream. `coda.db` non si replica: si ricostruisce dallo stato in `dati.db` (lo scheduler rigenera i task e le pratiche rimaste `in_invio` seguono la riconciliazione di ARC-R06b).

**BAK-R02.** Snapshot giornaliero con `VACUUM INTO '/var/lib/aco/snapshot/dati-AAAA-MM-GG.db'`, compresso, con sha256, conservato 30 giorni in locale e copiato fuori sede.

**BAK-R03.** L'archivio `archivio/sha256/` si copia fuori sede con `rclone copy` (mai `sync`: append-only, nessuna cancellazione remota).

**BAK-R04.** Prova di ripristino mensile automatica: `aco ripristina --verifica` ripristina l'ultimo snapshot in una cartella temporanea sotto `/var/lib/aco/prova-ripristino/`, esegue `PRAGMA integrity_check` e controlla che ogni sha256 citato in un campione di 1000 righe esista nell'archivio. Esito in `aco controlla`.

**BAK-R05.** Obiettivi: perdita massima di dati (RPO) ≤ 1 minuto per `dati.db` [stima, dipende dall'intervallo di Litestream], tempo di ripristino (RTO) ≤ 2 ore. Le PEC ricevute durante un guasto non si perdono: restano sul server IMAP del gestore e si rileggono (ARC-R07).

## 7. Osservabilità

**OBS-R01.** Log in JSON su stdout (structlog) raccolti da journald. Ogni riga ha `processo`, `evento`, e quando c'è `pratica_id`, `campagna`, `ente`, `message_id`. Nessun dato personale del richiedente nei log (solo id).

**OBS-R02.** Endpoint `/salute` (pubblico, senza dettagli: `200 ok` o `503`) e `/api/privata/metriche` (formato Prometheus, token) con almeno:

| metrica | esempio di soglia di allarme |
|---|---|
| `aco_pec_inviate_totale{casella}` | — |
| `aco_pec_senza_ricevuta` (inviate da più di 24 h senza accettazione o consegna) | > 0 |
| `aco_pec_anomalie_giorno_ratio` | > 5 % (sospensione automatica, 04) |
| `aco_coda_lunghezza`, `aco_coda_task_vecchio_secondi` | > 3600 s |
| `aco_imap_ultimo_contatto_secondi{casella}` | > 900 s |
| `aco_llm_chiamate_totale{fornitore,esito}`, `aco_llm_costo_euro` | errore > 20 % in un'ora |
| `aco_revisioni_in_attesa` | > 100 o più vecchia di 3 giorni |
| `aco_backup_eta_secondi` | > 26 h |
| `aco_disco_libero_byte` | < 5 GB |
| `aco_scadenze_legali_entro_7_giorni` | — (informativa) |

**OBS-R03.** Gli allarmi arrivano agli operatori via Telegram privato (bot dell'istanza) ed email ordinaria facoltativa. «Solo PEC» vale per le comunicazioni con gli enti; notifiche a operatori e utenti possono usare Telegram o email ordinaria. Un allarme si ripete al massimo una volta ogni 6 ore finché non viene risolto: se c'è Prometheus lo fa Alertmanager (`repeat_interval: 6h`); altrimenti è un task periodico huey nostro, dichiarato come tale.

Le metriche si espongono con `prometheus-client` (o `django-prometheus`), non a mano.

**OBS-R04.** Audit: ogni azione umana (approvazione, sospensione, modifica di template, creazione token) va in una tabella `audit` append-only con utente, ora, prima/dopo. Le modifiche a `slot_invio` sono registrate anche da trigger SQLite (CLI-R03).

## 8. Integrazione con analisi-spesa-ict (primo cliente)

Il progetto mxmap-it/analisi-spesa-ict userà la piattaforma via **API privata** per chiedere agli enti atti non pubblicati (es. contratti ICT individuati per CIG) e riceverne gli esiti.

**INT-R01.** Token dedicato, senza ruoli né ambiti: agisce come il suo `utente` (07 API-R22). Vede le campagne di quell'utente più tutte quelle pubbliche; le approvazioni restano da sessione web.

**INT-R02.** Flusso:

1. `POST /api/privata/campagne` con `ident` stabile scelto dal cliente (es. `spesaict-2027-contratti-cloud`), template, limiti, `pubblica: true|false`.
2. `POST /api/privata/campagne/{ident}/pratiche` in blocchi da ≤ 1000 righe: `{codice_ipa, documenti: [{cig: "A01B2C3D4E", anno: 2025}], rif_esterno: "..."}`. Risposta: righe accettate e rifiutate con motivo (es. `documenti > 5`, `codice_ipa sconosciuto`). Chiamata idempotente su `(ident, rif_esterno)`.
3. Prova a secco obbligatoria, poi approvazione umana da admin prima del primo invio (04).
4. Webhook `POST` all'URL del cliente per ogni evento (`pec.accettata`, `pec.consegnata`, `risposta.ricevuta`, `risposta.classificata`, `scadenza.superata`, `pratica.chiusa`), firmati secondo lo schema Standard Webhooks (libreria `standardwebhooks`: header `webhook-id`, `webhook-timestamp`, `webhook-signature`, HMAC su `id.timestamp.corpo`) invece di un formato nostro; il cliente rifiuta i messaggi con timestamp più vecchio di 5 minuti (protezione dal replay) e usa l'`id` dell'evento per scartare i duplicati; ritentati con backoff (1 min, 10 min, 1 h, 6 h, 24 h).
5. `GET /api/privata/pratiche?campagna=...&dal=...` per riallinearsi (il webhook non è l'unica via).
6. Gli allegati ricevuti si scaricano per sha256: `GET /api/privata/documenti/{sha256}`. Il cliente può così archiviarli nel suo archivio content-addressed con lo stesso hash.

**INT-R03.** Formato degli eventi versionato (`"schema": "aco.evento/1"`), con `id` univoco (ULID, `python-ulid`; serve al cliente per la deduplicazione), `ts` ISO 8601, `pratica`, `campagna`, `tipo`, `dati`. Un cambio incompatibile crea `aco.evento/2` e la versione 1 resta servita per almeno 6 mesi.

Esempio:

```json
{"schema": "aco.evento/1", "id": "01JF...", "ts": "2027-01-12T10:41:03+01:00",
 "tipo": "pec.consegnata", "campagna": "spesaict-2027-contratti-cloud",
 "pratica": 812, "rif_esterno": "cig:A01B2C3D4E",
 "dati": {"consegna": "protocollo@pec.comune.latina.it", "data_certificata": "2027-01-12T10:40:58+01:00",
          "ricevuta_sha256": "9f2c...", "scadenza_ente": "2027-02-11"}}
```

**INT-R04.** Il limite per ente vale anche per il cliente: se analisi-spesa-ict carica 3 pratiche per lo stesso ente, partono a distanza di almeno N giorni l'una dall'altra (N = `giorni_fra_richieste_per_ente`) e l'API lo dice nella risposta (`prima_data_stimata`). È una stima: il limite vale su tutta la piattaforma, quindi altre campagne possono occupare prima lo stesso ente e la data può slittare; in quel caso parte il webhook `invio.rinviato` con la nuova stima.

**INT-R05.** Le richieste del cliente al progetto (es. un campo in più) si annotano come issue del repository, non come codice specifico del cliente: nessuna logica «solo per analisi-spesa-ict».

## 9. Piano di test

**TST-R01.** pytest con copertura ≥ 80 % sui pacchetti `pec`, `scadenze`, `campagne` (limiti e scheduler). La copertura non misura la correttezza: su `scadenze` e sul codice degli slot si eseguono anche i test di mutazione (`mutmut`). I test girano in CI (GitHub Actions o equivalente) a ogni push.

**TST-R02. Parser PEC su buste reali.** Cartella `tests/dati/pec/` con almeno una busta reale (anonimizzata nel testo, firma non alterata quando possibile) per ogni tipo: accettazione, non accettazione, consegna completa/breve/sintetica, mancata consegna, preavviso 12 h, anomalia, rilevazione virus; almeno 3 gestori diversi [raccolta da fare con la casella di prova]. Ogni file ha il risultato atteso in un `.json` accanto.

**TST-R03. Scadenze legali.** Tabella di casi in `tests/scadenze/casi.yaml` verificati a mano dal revisore legale, per esempio:

| consegna | scadenza ente | motivo |
|---|---|---|
| 2027-03-02 | 2027-04-01 | 30 giorni, giorno iniziale escluso |
| 2027-03-29 | 2027-04-28 | 30 giorni; giorno iniziale festivo (Pasquetta), irrilevante perché escluso [da verificare dal revisore] |
| 2027-11-25 | 2027-12-27 | scadenza 25/12 (Natale), 26/12 S. Stefano (domenica): slitta a lunedì 27/12 |
| consegna con scadenza che cade di sabato [date da fissare col revisore] | il sabato stesso se `sabato_festivo = false`, il lunedì dopo se `true` | parametro `sabato_festivo` |

Sabato: per i termini processuali è equiparato al festivo (art. 155 c.p.c.); per l'art. 5 del d.lgs. 33/2013 [da verificare dal revisore legale]. Il calcolo ha quindi un parametro `sabato_festivo` con un caso di test per ciascun valore. Festa del patrono dell'ente: non è un festivo nazionale; se contarla è [da decidere con il revisore legale], default: non contata.

Più test con `hypothesis`: la scadenza non cade mai di domenica o in un festivo nazionale. La proprietà presuppone la proroga al primo giorno non festivo ex art. 2963 c.c. [da verificare dal revisore], che va citata come fonte nel codice.

**TST-R04. Limite per ente.** Test di concorrenza: 20 thread provano a riservare lo stesso ente nello stesso giorno; esattamente 1 riesce. Variante: 20 thread su giorni diversi entro N giorni (trigger `trg_slot_n_giorni`, 01); esattamente 1 riesce. Test che solleciti e riesami non consumano lo slot. Test con N = 7: invio venerdì, tentativo martedì → rifiutato. Test che uno slot `non_partito` resta consumato (D-07).

**TST-R05. Trasporto finto.** `TrasportoFinto` simula il gestore: genera ricevute con ritardi configurabili, perdite, duplicati, ordine invertito (consegna prima dell'accettazione). Test end-to-end di una campagna di 1000 enti con tempo simulato (`freezegun`): nessun ente riceve più di 1 richiesta ogni N giorni, ogni pratica ha uno stato coerente.

**TST-R06. Guasti.** Kill del worker fra SMTP e commit (ARC-R06): nessun doppio invio, pratica in revisione. Kill di `aco-imap` a metà: nessun messaggio perso, duplicati scartati.

**TST-R07. LLM.** Fornitore finto che restituisce JSON valido, JSON non valido, timeout: nessun crash, la pratica va in revisione. Test di contratto per ogni backend reale, eseguiti solo a mano (`pytest -m llm_reale`).

**TST-R08. ANAC.** Test concreti: 1) un trigger SQLite rifiuta l'inserimento di un `messaggio_pec` di tipo `segnalazione_anac` senza due approvazioni registrate da utenti diversi; 2) il trasporto rifiuta quel tipo se manca il flag `anac.invio_abilitato`; 3) un test prova ogni via d'ingresso (API, CLI, task huey, admin) e verifica il rifiuto. Resta [da verificare] se ANAC accetta segnalazioni sulla trasparenza via PEC a `protocollo@pec.anticorruzione.it` o richiede il proprio modulo online: in quel caso la piattaforma prepara solo la bozza e l'invio resta manuale.

**TST-R09. Carico.** Su una macchina come DEP-R01 (2 vCPU, 4 GB, disco SSD), per 30 minuti: 50.000 pratiche, 500 invii/giorno simulati, web a 20 richieste/s in lettura mentre il worker scrive. Nessun `database is locked` che arrivi all'utente; p95 pagine pubbliche < 300 ms; risposte elaborate entro 1 ora (specifica § 11).

**TST-R10. API.** Lo schema OpenAPI generato è salvato in `docs/openapi.json` e un test fallisce se cambia senza aggiornare la versione. Test di autorizzazione: un token vede solo le sue campagne private.

**TST-R11. Backup.** In CI: snapshot, ripristino, `integrity_check`.

**TST-R12. Licenze.** `pip-licenses` in CI fallisce se compare una licenza incompatibile con AGPL-3.0; il primo esito conferma l'elenco di ARC-R12.

**TST-R13. Accessibilità.** `pa11y` o `axe` sulle pagine pubbliche (WCAG 2.1 AA).

## 10. Fasi, MVP e criteri di accettazione

### Fase 0 — MVP minimo (una persona, pochi enti)

Obiettivo: provare la catena completa **richiesta → PEC → ricevute → risposta → scadenza** su un numero piccolo di enti reali, senza campagne pubbliche.

Dentro: import IndicePA; pratica singola creata da admin; template Jinja2 + PDF; invio da una casella PEC; `aco-imap`; parser e verifica delle ricevute; scadenze; limite per ente nel database; scheduler minimo (04 SCH-R01) che prende le pratiche create da admin, prenota lo slot e le rinvia; archivio sha256; classificazione delle risposte **manuale** da admin; backup giornaliero; `aco controlla`.

Fuori: LLM, campagne, API, Telegram, pagine pubbliche, firma PAdES, segnalazioni ANAC.

Criteri di accettazione:

1. 10 richieste reali a 10 enti diversi (scelte con Fabio), tutte con ricevuta di consegna verificata (anche `non_verificabile` con sola verifica crittografica, ARC-R08) e scadenza calcolata uguale a quella calcolata a mano.
2. Seconda richiesta allo stesso ente entro N giorni: rifiutata dal database, rinviata dallo scheduler alla prima data utile.
3. Ripristino da backup provato una volta.
4. TST-R02, R03, R04, R06 verdi.

### Fase 1 — Campagne private e API (primo cliente)

Dentro: campagne, prova a secco, scheduler, rampe e sospensioni (04); API privata, webhook, token; LLM con revisione umana (05); metriche e allarmi.

Accettazione: analisi-spesa-ict crea via API una campagna di ≥ 100 enti, riceve tutti gli eventi via webhook, si riallinea via `GET`; nessuna violazione del limite per ente nei log; accordo LLM–revisore misurato su ≥ 50 risposte (soglia in 05); TST-R05, R07, R09, R10 verdi.

### Fase 2 — Campagne pubbliche

Dentro: pagine e log pubblico, API pubblica, open data, bot Telegram pubblico e notifiche personali, accessibilità.

Accettazione: una campagna pubblica con log consultabile e scaricabile; ogni evento pubblico ha la ricevuta con sha256; nessun dato personale del richiedente nelle pagine pubbliche (controllo a campione di 100 pagine); TST-R13 verde.

### Fase 3 — Seguiti legali

Dentro: solleciti, riesame, difensore civico, potere sostitutivo, bozze di segnalazione ANAC con approvazione umana; firma PAdES opzionale.

Accettazione: per ogni evento della tabella legale (E1–E12 della ricerca legale, da validare con il revisore) esiste un test; TST-R08 verde; il revisore legale approva i template.

## 11. Casi limite operativi

- **Disco pieno**: sotto 5 GB liberi lo scheduler sospende i nuovi invii (i task in corso finiscono), allarme. L'elaborazione delle ricevute continua.
- **Casella PEC che rifiuta il login**: `aco-imap` riprova con backoff fino a 15 minuti, allarme dopo 3 errori; nessun invio da quella casella finché il login SMTP non torna.
- **Limite giornaliero del gestore raggiunto** (es. errore SMTP 4xx/5xx di quota): la casella si ferma fino al giorno dopo. Regola attuale (01 LIM-R03): lo slot passa a `non_partito` e **resta consumato**; la pratica va in `errore_invio` (decisione di Fabio D-07, 1/12/2026).
- **Volume**: «1 ogni N giorni» è un massimo, non un obiettivo. Si parte dal tetto: con ~23.000 enti in IndicePA [stima della ricerca PEC] e ≤ 500 invii al giorno per campagna, una campagna nazionale dura ~46 giorni lavorativi (02), circa 54 giorni validi con la rampa di SCH-R20 (04). Il numero di caselle serve a reggere il tetto giornaliero, non a «coprire ogni settimana»: con caselle da ~200/giorno [da verificare] ne servono 3 per 500/giorno (CFG-R04), oppure un contratto «invio massivo». Decisione di Fabio (costi e gestore).
- **Ora legale**: tutte le date salvate in UTC con fuso esplicito; le scadenze legali sono date (non orari) nel fuso `Europe/Rome`.
- **Ricevuta che arriva dopo mesi** o per una pratica sconosciuta: salvata nell'archivio, elencata in una coda «ricevute orfane» da admin.
- **Risposta dell'ente da una casella non PEC o a un indirizzo diverso**: se arriva nella casella PEC viene collegata per `In-Reply-To`/`References` o per numero di pratica nell'oggetto (`[ACO-812]`); altrimenti va nelle orfane.

## 12. Domande aperte (per Fabio)

1. ~~Confermare Django + django-ninja~~: risolta (11 § 2, D-02). Resta la versione: 5.2 LTS o 6.1 (11 § 8).
2. Gestore e numero di caselle PEC per il volume nazionale (§ 11).
3. Uso delle CLI in abbonamento solo per istanze personali o di sviluppo, API o modelli locali in produzione (termini d'uso [da verificare]).
4. ~~Slot liberato se l'invio non parte~~: deciso, non si libera (D-07).
5. Destinazione dei backup fuori sede (fornitore S3-compatibile, giurisdizione).
6. Fase 0: accettare ricevute `non_verificabile` con sola verifica crittografica, oppure bloccare la Fase 0 finché non c'è una fonte certa del bundle CA (ARC-R08).

## Registro delle revisioni

| versione | data | modifiche |
|---|---|---|
| 0.1 | 1/12/2026 | prima stesura |
| 0.2 | 1/12/2026 | correzioni della revisione (vedi nota «Revisione») |

## Revisione (0.2, 1/12/2026)

Accolte quasi tutte le osservazioni, confrontate con 01, 02, 04 e 05: scheduler che scrive su `dati.db`; segnale di arresto di huey (KillSignal=SIGINT, comportamento [da verificare]); lock del consumer; riconciliazione di `in_invio` (ARC-R06b); `stato` in `slot_invio` al posto del `DELETE`; CLI-R03 ridimensionato con trigger e controllo periodico; LIM-02b; rampa SCH-R20; volume calcolato dal tetto; `fsync` del file; dettagli IMAP; regola sulle ricevute `non_verificabile` in Fase 0; Django ≥ 5.1; protezione dal replay dei webhook; `prima_data_stimata`; test concreti per TST-R01/R03/R08/R09; «solo PEC» limitato alle comunicazioni con gli enti; librerie al posto di codice nostro; licenze; RAM per il 14B; unit systemd; scheduler minimo in Fase 0.

Accolte con riserva o scartate in parte:

- **Firma dei webhook.** La revisione propone sia `ts + "." + corpo` con `X-ACO-Timestamp` sia Standard Webhooks. Sono due formati per la stessa cosa: si adotta solo Standard Webhooks, che già firma `id.timestamp.corpo` e copre il replay, così non scriviamo un formato nostro.
- **Festa del patrono.** La revisione dice che 04 la esclude, ma in 04 non c'è alcuna regola sul patrono: il punto resta aperto per il revisore legale, con default «non contata».
- **Caso sabato in TST-R03.** La data attesa non è stata calcolata qui per non inventarla: va fissata dal revisore legale.
- **Licenze.** L'elenco è riportato come atteso, non come verificato: la conferma resta a `pip-licenses`.


## Revisione 0.3 (1/12/2026)

Aggiunto § 1.0 (ARC-R20): elenco unico dei job periodici e un solo consumer con i periodici; Django ≥ 5.1 marcato [da verificare]; slot `non_partito` allineato a 01 (D-07). Il § 10 (Fasi 0-3) resta come dettaglio tecnico; la definizione dell'MVP e l'ordine dei rilasci sono in [index](index.md) § 5 e nella [roadmap](../roadmap.md), che prevalgono.

## Allineamento alle decisioni del 1/12/2026

Decisioni di Fabio del 1/12/2026 (`DECISIONI.md`): costruzione da zero con design nostro ([perché](../perche-da-zero.md)), riuso massimo di librerie ([11](11-componenti-riusati.md)), uso anche locale e leggero ([12](12-locale-desktop.md)), interfaccia MCP ([13](13-mcp.md)), firma autografa in immagine ([14](14-firma-autografa.md)). In caso di conflitto sulle **librerie** vale la 11; sulla **modalità locale** la 12; su **MCP** la 13; sulla **firma** la 14.

### § 5bis. Modalità locale (sintesi di 12)

- **DEP-R20.** Installazione con un comando: `uv tool install accessocivico` o `pipx install accessocivico` (11 DEP-R50), senza Docker, Redis, server di database, compilatori o librerie di sistema. Docker resta un'opzione per il server.
- **DEP-R21.** Primo avvio con `accessocivico init`: casella PEC (prova IMAP/SMTP), anagrafica del richiedente, documenti, foto della firma, poi `accessocivico serve` (12 § 3).
- **DEP-R22.** Tutto in una cartella dati (12 LOC-R20); backup = copia della cartella a programma fermo o `accessocivico esporta` (12 § 8).
- **DEP-R23.** Componenti opzionali disattivabili e disattivati per default: Sentry, Telegram, LLM remoto, OCR, PAdES, metriche (extra di 11 § 4).
- **DEP-R24.** Nessuna porta aperta oltre `127.0.0.1` in locale (12 CA-LOC-31).

*Accettazione:* CA-DEP-20, su una macchina Windows 11 pulita con solo Python 3.12 e uv, dall'installazione al primo PDF di prova (senza invio) servono ≤ 10 minuti [S] e nessun altro programma.

### Registro delle revisioni (0.3)

- **0.3 (1/12/2026).** Allineata a 11-14: uvicorn al posto di gunicorn, imap-tools, fpdf2, verifica firme in Python, Telegram con httpx, extra `[server]` per metriche e Sentry, lock portabile, modalità locale (§ 5bis), comando `accessocivico`. D-02 risolta.

**Allineamento 1/12/2026 (sera).** Limite per ente con un solo parametro `giorni_fra_richieste_per_ente` (predefinito 7, D-01); slot `non_partito` consumato (D-07); riesame in blocco per le mancate risposte (D-05). Fonte unica: 01 § 6.

**Decisione C (1/12/2026).** CFG-R02 allineata a 12 § 6 (rev. 1/12 sera: solo il worker carica i segreti PEC; un solo file per istanza): segreti solo da variabili d'ambiente e `segreti.env` 0600, cifratura facoltativa con passphrase, mai portachiavi del sistema.

**Correzioni 1/12/2026 (revisione).** Parametro `giorni_fra_richieste_per_ente` in TOML, CFG-R03 e testi (D-01); tolto lo stato `annullato_senza_invio` (01 LIM-R03); `messaggio_pec` al singolare; TST-R04 copre giorni diversi entro N; token senza ruoli (07 API-R22); CFG-R02 con file distinti per worker e web.
