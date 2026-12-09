---
title: "Specifica tecnica 07 — API, sicurezza e privacy"
description: "API pubbliche e private (risorse, endpoint, token, ruoli, webhook, OpenAPI), gestione dei segreti PEC, protezione dei documenti d'identità con i permessi dei file, audit append-only, GDPR: basi giuridiche, oscuramento prima della pubblicazione, conservazione."
---

# 07 — API, sicurezza e privacy

**Versione 0.12 (9/12/2026), bozza per revisione; attuata in M4 e nei residui di #12 (chiusa), invii reali da fare.** Dettaglia il § 9 (API), il § 11 (requisiti non funzionali) della [specifica funzionale](../specifica.md) e il § 6 dell'[analisi legale](../legale/analisi.md).

Convenzioni:
- i requisiti hanno un codice: `API-Rnn` (API), `SEC-Rnn` (sicurezza), `PRIV-Rnn` (privacy);
- **[proposta]** = scelta tecnica proposta, da confermare con Fabio;
- **[da verificare]** = fatto non ancora controllato su fonte primaria.

Decisioni fisse che questa sezione rispetta: Python; **solo SQLite**; AGPL-3.0; solo PEC; massimo 1 richiesta ogni N giorni per ente (predefinito 7) su tutta la piattaforma; **segnalazioni ANAC mai automatiche**; riuso massimo di librerie; primo cliente via API: `analisi-spesa-ict`.

Nomi condivisi con le altre spec (non ridefiniti qui): ruoli e tipi di comunicazione da [01-dominio-dati](01-dominio-dati.md) (`ruolo_utente`, tipo `segnalazione_anac`); formato del codice pratica da 01 (`ACO-2026-7K3Q9M`); stati della campagna da [04-campagne-scheduler](04-campagne-scheduler.md) CAM-R06.

## 1. Librerie (riuso, poco codice nostro)

| funzione | libreria | note |
|---|---|---|
| web, auth, admin, migrazioni | **Django** (scelta confermata in 11 § 2; versione in 11 § 8) | rispetto a Starlette/FastAPI/Litestar dà gratis utenti, sessioni, admin, CSRF e migrazioni su SQLite (11 § 2) |
| MCP | SDK `mcp` (o `fastmcp`, 11 § 2) montato nella stessa app ASGI | **stesse funzioni e permessi** dell'API, vedi § 4bis e [13](13-mcp.md) |
| API REST + OpenAPI | **django-ninja** | schemi pydantic → OpenAPI generato; le versioni recenti dovrebbero emettere OpenAPI 3.1.0 [da verificare sulla versione che si blocca in `uv.lock`] |
| limitazione di frequenza | limite nel reverse proxy (Caddy o nginx `limit_req`) per IP; contatori per token in una tabella SQLite con `INSERT … ON CONFLICT DO UPDATE` [proposta] | django-ratelimit richiede una cache condivisa con incremento atomico: se `DatabaseCache`/`FileBasedCache` siano accettate senza avvisi di sistema è [da verificare]; finché non è verificato non si usa |
| filtri sugli elenchi | `ninja.FilterSchema` | |
| hash dei token | `hashlib.sha256` + `secrets` (stdlib) | i token API sono casuali a 256 bit: basta SHA-256, non serve un KDF lento |
| password utenti | hasher di Django predefinito (PBKDF2), unica via | `argon2-cffi` scartato: estensione C non necessaria (11 § 2) |
| firma dei webhook | `hmac` (stdlib) | schema compatibile con *Standard Webhooks* [proposta] |
| invio dei webhook senza SSRF | client `httpx` con transport dedicato che risolve una volta e si connette all'IP verificato, oppure una libreria esistente [da verificare quale sia mantenuta] | vedi API-R28 |
| protezione dei file privati | nessuna libreria: permessi del sistema (`0600`/`0700`, utenti Unix distinti) | **niente cifratura** di base dati e file (decisione J del 1/12/2026) |
| password PEC | nessuna libreria: colonna `casella_pec.password` in `dati.db` | vedi SEC-R01, SEC-R04; niente cifratura (decisione J) |
| altri segreti (chiavi LLM, token) | variabili d'ambiente e `segreti.env` 0600 (SEC-R01b) | le password PEC invece stanno in `dati.db` (SEC-R01) |
| oscuramento PDF (extra `[server]`, solo per le pagine pubbliche) | **PyMuPDF** (`add_redact_annot` + `apply_redactions`) | rimuove davvero il testo, non lo copre; licenza AGPL-3.0, compatibile |
| riconoscimento dati personali (extra `[server]`) | **Presidio**, solo riconoscitori a pattern (`IT_FISCAL_CODE`, `IT_VAT_CODE`, `IBAN_CODE`, `EMAIL_ADDRESS`, `PHONE_NUMBER`); NER spaCy (`it_core_news_*`) opzionale | che i riconoscitori a pattern girino senza modello spaCy è [da verificare sulla versione corrente]; qualità in italiano [da verificare]. Nessuna regex nostra che duplichi questi riconoscitori |
| coda dei webhook | **huey** con `SqliteHuey` su `coda.db` | come nel resto della piattaforma |
| test del contratto API | **schemathesis** su `openapi.json` in CI | |

## 2. API: principi

- **API-R01** Base URL versionata: `/api/v1/`. Un cambio incompatibile crea `/api/v2/`; `v1` resta attiva almeno 6 mesi con le intestazioni `Deprecation` (RFC 9745) e `Sunset` (RFC 8594).
- **API-R02** Due superfici, **schema unico per tutta la piattaforma** (la 04 CAM-R01, che cita `/api/privata/campagne`, va allineata a `/api/v1/campagne`):
  - **pubblica** `/api/v1/pub/…`: solo lettura, senza autenticazione, solo dati di **campagne pubbliche** già oscurati;
  - **privata** `/api/v1/…`: token, ruoli, lettura e scrittura.
- **API-R03** Formato JSON UTF-8, date in ISO 8601 con fuso (`2026-12-01T10:15:00+01:00`); date legali (scadenze) come `YYYY-MM-DD`.
- **API-R04** Identificatori: stringhe stabili, mai l'id interno SQLite. Campagna: `slug` (es. `contratti-cloud-2026`); pratica: codice pratica nel formato di 01 (es. `ACO-2026-7K3Q9M`); ente: codice IPA (es. `c_e472`).
- **API-R05** Paginazione a cursore: `?limit=100&cursor=<opaco>`, `limit` massimo 1000. La risposta contiene `next_cursor` (null alla fine). Ordine stabile per `(creato_il, id)`.
- **API-R06** Errori secondo RFC 9457 (`application/problem+json`). Esempio (approvazione senza prova recente, vedi § 4.2):
  ```json
  {"type": "https://accessocivico.example/errori/prova-scaduta",
   "title": "Prova a secco mancante o scaduta",
   "status": 409,
   "detail": "L'ultima prova della campagna è del 2026-11-20: ne serve una degli ultimi 7 giorni",
   "campagna": "contratti-cloud-2026"}
  ```
- **API-R07** Idempotenza: ogni `POST` privato accetta `Idempotency-Key` (UUID). Stessa chiave e stesso corpo entro 24 h → stessa risposta, nessun duplicato. Stessa chiave e corpo diverso → `422`. Le chiavi si salvano in tabella `idempotenza(chiave, token_id, hash_corpo, risposta, scade_il)`.
- **API-R08** Concorrenza ottimistica sulle modifiche: `ETag` in lettura, `If-Match` obbligatorio su `PATCH`; se non coincide → `412`.
- **API-R09** OpenAPI pubblicata a `/api/v1/openapi.json`, documentazione navigabile a `/api/v1/docs`. Il file si versiona anche in git (`docs/api/openapi-v1.json`); la CI fallisce se il file generato differisce da quello committato senza aggiornare il registro delle modifiche.

## 3. Risorse

| risorsa | campi principali | pubblica | privata |
|---|---|---|---|
| `campagna` | slug, titolo, oggetto, template (id+versione), richiedente (solo nome organizzazione in pubblico), visibilità, stato (CAM-R06), conteggi | sì, se `pubblica` | sì |
| `pratica` | codice, campagna, ente, stato, esito, `data_prevista`, `scadenza_ente`, `in_ritardo` (calcolato), date PEC, parametri (es. CIG) | sì, oscurata | sì |
| `evento` | id progressivo, tipo, pratica, data, dati, sha256 dell'oggetto collegato | sì | sì |
| `documento` | sha256, nome, tipo MIME, dimensione, provenienza (inviato / ricevuto), stato di oscuramento | solo versione oscurata e approvata | originale solo con ruolo adatto |
| `messaggio_pec` | message-id, tipo ricevuta, `daticert` estratto, sha256 dell'`.eml` (nessun esito di firma: D-32) | metadati sì, `.eml` no | sì |
| `ente` | codice IPA, denominazione, categoria, PEC, mappatura accesso civico (spec 06) | sì | sì |
| `revisione` | elemento in coda di revisione umana (risposta da classificare, oscuramento, bozza riesame, bozza `segnalazione_anac`) | no | sì |
| `statistiche` | per campagna: imbuto stati, esiti, tempi | sì | sì |
| `webhook` | url, eventi, segreto (solo alla creazione), stato | no | sì |
| `token` | prefisso, nome, ruoli, campagne, scadenza, ultimo uso | no | sì (solo amministratore) |

I dati del **richiedente** (CF, residenza, documenti) non sono mai una risorsa dell'API pubblica, né leggibili con token.

## 4. Endpoint

### 4.1 Pubblici (nessuna autenticazione)

| metodo | percorso | descrizione |
|---|---|---|
| GET | `/api/v1/pub/campagne` | elenco delle campagne pubbliche |
| GET | `/api/v1/pub/campagne/{slug}` | dettaglio |
| GET | `/api/v1/pub/campagne/{slug}/pratiche?stato=&esito=&ente=&in_ritardo=` | pratiche della campagna |
| GET | `/api/v1/pub/pratiche/{codice}` | dettaglio di una pratica pubblica |
| GET | `/api/v1/pub/campagne/{slug}/eventi?dopo=<id>` | log pubblico append-only |
| GET | `/api/v1/pub/campagne/{slug}/eventi.jsonl` | export completo del log (una riga per evento) |
| GET | `/api/v1/pub/documenti/{sha256}` | file oscurato e approvato (410 se ritirato, PRIV-R08) |
| GET | `/api/v1/pub/enti/{codice_ipa}` | ente e mappatura accesso civico |
| GET | `/api/v1/pub/campagne/{slug}/statistiche` | numeri per la dashboard |

- **API-R10** Le risposte pubbliche hanno `Cache-Control: public, max-age=300` e `ETag`; il log eventi supporta `If-None-Match`.
- **API-R11** Limite di frequenza pubblico: 60 richieste/minuto per IP, 429 con `Retry-After`. Gli export `.jsonl` contano come 10 richieste. Vale la regola sull'IP del client di API-R29.
- **API-R12** Una pratica di campagna privata, o non ancora approvata per la pubblicazione, risponde **404** (non 403), per non rivelare che esiste.

### 4.2 Privati (token)

Ruoli da 01 (`ruolo_utente`), vedi § 5.2.

| metodo | percorso | ruolo minimo | descrizione |
|---|---|---|---|
| GET | `/api/v1/campagne` | utente | campagne visibili al token |
| POST | `/api/v1/campagne` | utente (qualunque, anche campagne pubbliche, D-11) | crea campagna in stato `bozza` |
| PATCH | `/api/v1/campagne/{slug}` | proprietario della campagna | modifica finché in `bozza` o `provata` (una modifica riporta a `bozza`); `If-Match` obbligatorio (428 senza, 412 se diverso, API-R08) |
| POST | `/api/v1/campagne/{slug}/enti` | proprietario della campagna | carica elenco enti (JSON o CSV, max 50.000 righe) |
| POST | `/api/v1/campagne/{slug}/prova` | proprietario della campagna | prova a secco (04 CAM-R12): calendario previsto, nessun invio; `bozza → provata` |
| POST | `/api/v1/campagne/{slug}/approvazione` | proprietario della campagna (solo sessione web, non token); fa anche la revisione legale come attività, non come ruolo | approva template e richiedente; `provata → approvata`; **409** se manca una prova degli ultimi 7 giorni |
| POST | `/api/v1/campagne/{slug}/attivazione` | proprietario della campagna | `approvata → attiva`, o `sospesa → attiva`; non invia nulla: è lo scheduler a inviare |
| POST | `/api/v1/campagne/{slug}/sospensione` | proprietario della campagna | `attiva → sospesa`: ferma invii e solleciti |
| POST | `/api/v1/campagne/{slug}/annullamento` | proprietario della campagna | `→ annullata` da qualunque stato prima di `conclusa` |
| GET | `/api/v1/campagne/{slug}/riesame` | proprietario della campagna | anteprima del riesame in blocco delle mancate risposte (03 WF-R09): quante e quali pratiche, quante restano singole |
| POST | `/api/v1/campagne/{slug}/riesame` | proprietario della campagna (solo sessione web o CLI) | con un token risponde **403**: la conferma invia PEC agli enti ed è un'approvazione (API-R22) [proposta per Fabio, D-24] |
| POST | `/api/v1/pratiche` | utente | pratica singola in `bozza` (13 MCP-R18): `{codice, stato, data_prevista, url_approvazione}`; nessun invio |
| GET | `/api/v1/pratiche?campagna=&stato=&aggiornate_dopo=` | utente | elenco, con filtro incrementale |
| GET | `/api/v1/pratiche/{codice}` | utente | dettaglio completo (non oscurato) |
| GET | `/api/v1/pratiche/{codice}/documenti/{sha256}` | utente | originale ricevuto |
| GET | `/api/v1/pratiche/{codice}/messaggi` | utente | messaggi PEC e ricevute |
| GET | `/api/v1/pratiche/{codice}/scambi` | utente | conversazione `aco.scambi/1` (08 § 8.3): messaggi in ordine cronologico, corpo diviso in testo, citazione e coda, allegati ad albero con `url`, scheda dei metadati di ogni file (D-32) |
| GET | `/api/v1/pratiche/{codice}/messaggi/{id}/file/{n}` | utente | un file o un contenitore originale; `.p7m` già sbustati; `attachment`, `nosniff`, `no-store` |
| POST | `/api/v1/pratiche/{codice}/messaggi/{id}/file/{n}/scheda` | utente | correzione umana della scheda di un file ricevuto (20 ANR-R09b): riga nuova, la proposta resta; 422 se CIG, voci o `soddisfa` non validi |
| GET | `/api/v1/revisioni?tipo=` | proprietario della campagna | coda di revisione |
| POST | `/api/v1/revisioni/{id}/decisione` | proprietario della campagna (per `segnalazione_anac` serve anche un amministratore) | approva / respinge / corregge; per le revisioni che non sono interpretazioni (0.12, #21) `{"azione": "collega"\|"estraneo"\|"estranea"\|"chiudi", "codice", "message_id", "decisione", "nota"}`: smistamento della posta, ricevute orfane, anomalie PEC, scadenze; `segnalazione_anac` → 403 |
| POST | `/api/v1/pratiche/{codice}/difensore-civico` | titolare o proprietario della campagna | T25 (0.12): registra il ricorso depositato fuori da ACO, `{difensore, il, notificato}`; 409 se non ammesso (03 WF-R35) |
| POST | `/api/v1/pratiche/{codice}/esito-difensore` | titolare o proprietario della campagna | T26 (0.12): `{esito: fondato\|infondato\|inammissibile, il, nota}` |
| POST | `/api/v1/pratiche/{codice}/correzione-destinatario`, `/riformulazione`, `/segnalazione-anac` | — | **403** con un token (0.12): T08 e T16 rimettono in coda un invio verso l'ente, T27 prepara una segnalazione ANAC; solo da sessione web o CLI (API-R22, API-R15) |
| GET | `/api/v1/pubblicazione` | proprietario della campagna | documenti delle campagne pubbliche con la copia oscurata da rivedere (15 § 6); pubblicarli resta una decisione da web o CLI (ANO-R01) |
| GET/POST/DELETE | `/api/v1/webhook` | proprietario della campagna | gestione webhook |
| GET | `/api/v1/eventi?dopo=<id>` | utente | flusso eventi completo (alternativa ai webhook) |
| POST/DELETE | `/api/v1/token` | amministratore (sessione web) | emissione e revoca |

Non esiste alcun parametro di «invio immediato»: l'unico che invia è lo scheduler (04 SCH-R01), con i suoi orari e la sua rampa.

- **API-R13** Il caricamento enti valida ogni riga e risponde con il riepilogo: righe accettate, righe scartate con motivo (codice IPA inesistente, PEC mancante). Non si scarta in silenzio. **Stesso ente su più righe** (es. tre CIG dello stesso comune): le righe si **accorpano in una sola pratica** con più parametri, quindi in un'unica richiesta all'ente, fino al massimo di parametri per richiesta fissato dal template; le eccedenti diventano pratiche successive, una ogni N giorni [proposta]. La risposta riporta per ogni ente quante pratiche ne derivano e la data prevista dell'ultima.
- **API-R14** Il limite **1 richiesta ogni N giorni per ente** (01 LIM-R02) non si verifica nell'API ma nel database (trigger `trg_slot_n_giorni`) e nello scheduler (04 § 1, LIM-01). L'API **non fallisce mai** per il limite: pianifica sempre e restituisce per ogni pratica `data_prevista` (`YYYY-MM-DD`), calcolata dallo scheduler con le stesse regole che userà per inviare. Non si espone una «settimana utile»: con N = 7 un invio di venerdì rende impossibile il lunedì dopo. La data è indicativa (04 CAM-R12) e non rivela se l'ente è occupato da un'altra campagna.
- **API-R15** Nessun endpoint invia una segnalazione ANAC. Esiste solo la decisione su una `revisione` di tipo `segnalazione_anac` (stesso nome di 01), che richiede l'approvazione del proprietario della campagna (decisione E; funziona anche in locale con un solo utente, 12 LOC-R43; 01 ANAC-R01..03, 03 WF-R40) e **sessione web**: con un token API, `POST /api/v1/revisioni/{id}/decisione` su tipo `segnalazione_anac` risponde **403**. Così nessuno script, compreso un cliente API, può farla partire.

Esempio: `analisi-spesa-ict` crea una campagna e carica gli enti.

```http
POST /api/v1/campagne HTTP/1.1
Authorization: Bearer aco_live_7Qm2…
Idempotency-Key: 3f1c0d6e-1a8e-4f4e-9a52-6b8f0c2e7a10
Content-Type: application/json

{"slug": "contratti-cloud-2026", "titolo": "Contratti cloud 2026",
 "template": {"id": "foia-contratto-cig", "versione": 3},
 "richiedente": "rich_00012", "visibilita": "pubblica",
 "parametri_ente": ["cig", "oggetto_gara"]}
```

```http
POST /api/v1/campagne/contratti-cloud-2026/enti
Content-Type: text/csv

codice_ipa,cig,oggetto_gara
c_e472,9A1B2C3D4E,Servizi cloud IaaS
c_e472,7C6B5A4D3E,Backup in cloud
c_h501,8F7E6D5C4B,Migrazione al Polo Strategico Nazionale
```

Risposta `200` (date illustrative):

```json
{"righe_accettate": 3, "scartate": [],
 "enti": {"c_e472": {"pratiche": 1, "righe_accorpate": 2, "ultima_data_prevista": "2026-12-14"},
          "c_h501": {"pratiche": 1, "righe_accorpate": 1, "ultima_data_prevista": "2026-12-14"}}}
```

Poi la campagna passa per `prova` → `approvazione` (persona, da sessione web) → `attivazione`. `analisi-spesa-ict` legge gli esiti ogni notte con `GET /api/v1/pratiche?campagna=contratti-cloud-2026&aggiornate_dopo=2026-12-01T00:00:00Z` oppure riceve i webhook.

## 5. Autenticazione e ruoli

### 5.1 Token

- **API-R16** Formato: `aco_<ambiente>_<prefisso8>_<segreto43>` (es. `aco_live_k3J9xQ2a_…`), segreto da `secrets.token_urlsafe(32)`. Il prefisso serve a riconoscere il token nei log e con gli scanner di segreti; il segreto non si logga mai.
- **API-R17** Nel database si salva solo `sha256(token)`, il prefisso, il nome, i ruoli, l'elenco delle campagne consentite (o «tutte»), la scadenza, `ultimo_uso`, `ultimo_ip`. Il token in chiaro si mostra **una volta** alla creazione.
- **API-R18** Scadenza obbligatoria, massimo 365 giorni; avviso Telegram/email all'intestatario 14 giorni prima. Rotazione: si emette il nuovo token, il vecchio resta valido fino a revoca o scadenza.
- **API-R19** Trasporto: `Authorization: Bearer`, solo HTTPS (HSTS). Token in query string → 400 e il token viene **revocato** automaticamente (è finito nei log), con avviso immediato all'intestatario (Telegram/email) che indica prefisso e ora. Il token va tolto anche dai log del reverse proxy: il formato di log di Caddy/nginx non registra la query string sui percorsi `/api/` (o la maschera), oltre al `logging.Filter` di SEC-R05.
- **API-R20** Confronto in tempo costante (`hmac.compare_digest`) sull'hash.
- **API-R21** Limite di frequenza privato: 600 richieste/minuto per token (contatore in SQLite, § 1); 5 tentativi falliti/minuto per IP → blocco 15 minuti (nel reverse proxy o nello stesso contatore). IP secondo API-R29.
- **API-R29** IP del client: si usa `X-Forwarded-For` **solo** se la connessione arriva da un proxy fidato in elenco (configurazione); altrimenti l'IP della connessione. Gli indirizzi IPv6 si raggruppano per **/64** nei limiti di frequenza e nei blocchi, altrimenti basta cambiare indirizzo nella propria rete per aggirarli.

### 5.2 Ruoli

**Due soli ruoli** (decisione di Fabio E, 1/12/2026, principio «easy life»): `utente` e `amministratore` (01 `ruolo_utente`). Niente ruoli intermedi. Su una campagna decide **chi l'ha creata** (`campagna.creata_da`, «proprietario»): la crea, la prova, la approva, la attiva, la sospende e **fa le revisioni** (classificazioni, oscuramenti, riesami in blocco). Le altre sezioni che nominano `operatore` o `revisore_legale` si leggono così: `operatore` → proprietario della campagna; `revisore_legale` → proprietario della campagna, compresa la segnalazione ANAC.

| chi | può | non può |
|---|---|---|
| `utente` | creare pratiche singole e campagne private **e pubbliche** (D-11); sulle **proprie** campagne: tutto il ciclo, approvazione dei template, revisioni, webhook, approvazione di `segnalazione_anac` (solo da sessione web); gestire anagrafica e documenti **del proprio** richiedente | toccare campagne o pratiche di altri |
| `amministratore` | utenti, token, caselle PEC, configurazione, parametri dei limiti; sospendere account e campagne per abuso (anche bloccare una segnalazione ANAC) | leggere i documenti d'identità senza motivo registrato (SEC-R09); approvare segnalazioni di campagne altrui |

- **API-R22** Un token per sistema esterno agisce come il suo `utente` (sulle sue campagne). `amministratore` non si dà ai token (solo a utenti con sessione web). Le approvazioni (template, campagna, riesame) restano solo da sessione web.
- **API-R23** Il controllo dei permessi è in un'unica funzione `puo(attore, azione, oggetto)`, testata con una tabella di casi (matrice ruoli di 01 × azioni di § 4.2) in CI.

## 6. Webhook

- **API-R24** Eventi sottoscrivibili (nomi stabili, mai rinominati):
  `pratica.creata`, `pratica.pianificata`, `pec.accettata`, `pec.non_accettata`, `pec.consegnata`, `pec.mancata_consegna`, `risposta.ricevuta`, `risposta.classificata`, `pratica.scaduta` (termine ente superato), `pratica.chiusa`, `revisione.richiesta`, `campagna.sospesa`.
- **API-R25** Corpo:
  ```json
  {"id": "evt_000184233", "tipo": "pec.consegnata", "versione": 1,
   "creato_il": "2026-12-09T09:02:11+01:00",
   "campagna": "contratti-cloud-2026", "pratica": "ACO-2026-7K3Q9M", "ente": "c_e472",
   "dati": {"consegna_il": "2026-12-09T09:01:57+01:00", "scadenza_ente": "2027-01-08",
            "ricevuta_sha256": "9f2c…"}}
  ```
  Il webhook porta solo identificatori e metadati: **mai** dati del richiedente né contenuti non oscurati. Il cliente li legge con l'API.
- **API-R26** Firma: intestazioni `webhook-id`, `webhook-timestamp`, `webhook-signature: v1,<base64(HMAC-SHA256(segreto, id.timestamp.corpo))>`. Il ricevente rifiuta timestamp più vecchi di 5 minuti.
- **API-R27** Consegna «almeno una volta» tramite huey: timeout 10 s, nuovi tentativi a 1 min, 5 min, 30 min, 2 h, 6 h, 24 h; dopo 6 fallimenti il webhook passa a `disattivato` e il proprietario della campagna riceve una notifica. Il cliente deve deduplicare su `id`. Ordine non garantito: si usa `GET /eventi?dopo=` per ricostruire.
- **API-R28** URL di destinazione solo `https://`; nessun redirect seguito. Contro SSRF e DNS rebinding, a ogni invio: si risolve il nome **una sola volta**, si verificano **tutti** gli IP ottenuti e ci si connette **a quell'IP** mantenendo SNI e `Host` del nome originale (transport httpx dedicato o libreria esistente, § 1). Indirizzi rifiutati: IPv4 privati, loopback, link-local, `0.0.0.0/8`, CGNAT `100.64.0.0/10`; IPv6 `::1`, `::`, `fc00::/7`, `fe80::/10`, IPv4-mapped `::ffff:0:0/96` (si verifica l'IPv4 contenuto). Test: un nome che alla prima risoluzione dà un IP pubblico e alla seconda `127.0.0.1` non produce mai una connessione a `127.0.0.1`.

## 7. Sicurezza

### 7.1 Segreti PEC

- **SEC-R01** Le credenziali IMAP/SMTP delle caselle PEC stanno **in `dati.db`**, nella tabella `casella_pec` (`utente`, `password`, in chiaro; 01 § casella_pec, 02 § 4.1; decisioni H e J di Fabio, 1/12/2026). Un solo modello, uguale per caselle dell'istanza e dei richiedenti: niente `segreto_ref`, niente password PEC in `segreti.env`. La protezione sono i permessi di `dati.db` (`0600`/`0660` per il gruppo dell'applicazione, cartella `0700`/`0750`) e il fatto che nessun serializzatore API/MCP, log o evento espone il campo (SEC-R05, 16 TST-R82).
- **SEC-R01b** Meccanismo unico per gli **altri** segreti (chiavi API LLM, token Telegram, chiave di sessione Django; decisione C di Fabio, 1/12/2026), uguale su server e computer personale; le password PEC no, stanno nel database (SEC-R01): prima la variabile d'ambiente (`ACO_…`), poi il file `segreti.env` (permessi `0600`, cartella `0700`; se i permessi sono più larghi il programma si ferma), nessuna cifratura del file (decisione J: la protezione sono i permessi; 12 LOC-R40..R41c). **Mai** il portachiavi del sistema operativo (Keychain, Credential Manager, Secret Service): nessuna dipendenza `keyring`. 
- **SEC-R02** Web e worker leggono la stessa `dati.db`, quindi anche il web può leggere la password PEC: è una conseguenza dichiarata della decisione J («easy life»), non una garanzia di separazione. Regole che restano: il web scrive la password solo dal modulo della casella e non la rilegge mai per mostrarla (il campo resta vuoto, «lascia vuoto per non cambiarla»); nessun serializzatore API o MCP include la colonna `password` (test dedicato, 16 TST-R82).
- **SEC-R03** Connessioni solo TLS con verifica del certificato (`ssl.create_default_context()`); `STARTTLS` fallito → errore, mai ripiego in chiaro.
- **SEC-R04** Il richiedente che usa la **propria** casella PEC la configura dall'interfaccia web come in un normale programma di posta (decisione H): host, porta, TLS, utente e password di SMTP e IMAP, salvati in `casella_pec` (SEC-R01) dopo la prova di login (02 PEC-R07). Niente passaggio via coda, niente `segreti.env`. Se la password cambia, la casella va in `sospesa` al primo errore di autenticazione (02 PEC-R24b) e gli invii di quella casella si fermano finché il richiedente non inserisce la password nuova.
- **SEC-R05** Log: mai password, token, corpo completo delle PEC. Un filtro `logging.Filter` maschera pattern noti (`aco_live_…`, `password=`); per il reverse proxy vale API-R19.

### 7.2 Documenti d'identità e dati del richiedente

- **SEC-R06** Documenti d'identità, deleghe, visure: **nessuna cifratura** (decisione J di Fabio, 1/12/2026, principio «easy life»). La protezione sono i **permessi** del sistema: file `0600`, cartelle `0700`, proprietario l'utente Unix dell'applicazione (sul server il worker; il web non li legge direttamente). Nessuna chiave master, nessuna dipendenza crittografica per i dati. In SQLite: `sha256`, `privato = 1`, tipo e scadenza del documento.
- **SEC-R07** Questi file stanno nell'archivio `archivio/blobs/sha256/…` con `privato = 1` (01 ARC-R01, RICH-R21) e **non** si servono mai da URL, API o MCP, né si copiano nelle cartelle pubblicate. Limite dichiarato: il nome per sha256 del contenuto permette a chi ha accesso alla cartella di confermare un documento noto; è accettato, perché chi ha accesso alla cartella legge comunque il file.
- **SEC-R08** Nessuna chiave da custodire. La perdita di riservatezza dipende solo da chi ha accesso al sistema e ai backup: i backup vanno su destinazioni con accesso ristretto (09 BAK). Non è un requisito dell'applicazione cifrare dischi o backup; l'amministratore resta libero di farlo con strumenti del sistema [facoltativo, fuori perimetro].
- **SEC-R09** Il documento si legge solo dal worker che compone il PDF da inviare, o su richiesta esplicita dell'`utente` titolare del richiedente stesso. Ogni lettura scrive una riga di audit con motivo (`invio pratica ACO-2026-7K3Q9M`).
- **SEC-R10** CF e dati anagrafici del richiedente: in SQLite in chiaro, ma leggibili solo dall'`utente` titolare (sessione web) e dall'`amministratore`; non esposti in nessun endpoint con token. Nessuna cifratura di colonna (decisione J): il file SQLite è protetto dai permessi (`0600`).
- **SEC-R11** Il PDF inviato all'ente contiene la copia del documento (art. 65 CAD, via firma autografa). Quel PDF è quindi riservato: nella pubblicazione si pubblica **una versione senza l'allegato documento**, generata dallo stesso template con il segnaposto «[documento d'identità allegato all'invio, non pubblicato]». Si pubblicano lo sha256 di questa versione e lo sha256 della ricevuta PEC di consegna; **non** lo sha256 del PDF effettivamente inviato (permetterebbe di confermare un file riservato a chi lo possiede, come in SEC-R07). Se serve un legame verificabile, si pubblica un HMAC del PDF inviato con chiave dell'istanza [proposta].

### 7.3 Audit

- **SEC-R12** Tabella `audit` append-only: `id`, `quando`, `attore` (utente o token con prefisso), `ip_troncato` (/24 per IPv4, /48 per IPv6), `azione`, `oggetto`, `motivo`, `esito`, `hash_precedente`, `hash`. `hash = sha256(hash_precedente || riga_canonica_json)`: catena verificabile. L'IP completo **non** sta in `audit` ma in una tabella separata `audit_ip(audit_id, ip, scade_il)`, fuori dalla catena, che il job `aco conservazione` cancella dopo 90 giorni.
- **SEC-R13** Append-only imposto in SQLite con trigger:
  ```sql
  CREATE TRIGGER audit_no_update BEFORE UPDATE ON audit
  BEGIN SELECT RAISE(ABORT, 'audit append-only'); END;
  CREATE TRIGGER audit_no_delete BEFORE DELETE ON audit
  BEGIN SELECT RAISE(ABORT, 'audit append-only'); END;
  ```
  La stessa regola vale per la tabella degli eventi pubblici. Non vale per `audit_ip`.
- **SEC-R14** Si registrano: login (anche falliti), emissione/revoca token, ogni scrittura via API, ogni decisione di revisione, ogni lettura di documento privato, ogni pubblicazione e ritiro di un documento, ogni modifica di caselle PEC e configurazione LLM.
- **SEC-R15** Ogni giorno il cron scrive l'ultimo `hash` della catena in `stato/audit-AAAA-MM-GG.txt` e lo pubblica nel log pubblico come evento `audit.ancora`: chi ha copia del log può accorgersi di una riscrittura.
- **SEC-R16** Comando `aco verifica-audit` ricalcola la catena; in CI e nel cron notturno. Esito non valido → allarme all'amministratore.

### 7.4 Applicazione web

- **SEC-R17** Protezioni di Django attive: CSRF, `SECURE_*`, cookie `Secure`/`HttpOnly`/`SameSite=Lax`, CSP restrittiva (`django-csp`).
- **SEC-R18** **Nessuna autenticazione a due fattori** (decisione G di Fabio, 1/12/2026): né per l'`amministratore`, né per i proprietari di campagna, né per le approvazioni (campagna, template, riesame, segnalazione ANAC). Le approvazioni restano possibili **solo da sessione web** con password (mai con token API o MCP) e restano nell'audit. Nessuna dipendenza `django-otp`. La 08 OPS-R07 va letta così.
- **SEC-R19** Gli allegati ricevuti dagli enti sono dati non fidati: si servono con `Content-Disposition: attachment`, `X-Content-Type-Options: nosniff`, mai inline come HTML. Il parsing (PDF, office) gira nel worker con limiti di tempo e memoria.
- **SEC-R20** Testo delle risposte passato all'LLM: trattato come dati, mai come istruzioni. L'output dell'LLM non può innescare azioni verso l'esterno: produce solo classificazioni e bozze in coda di revisione (coerente con API-R15).
- **SEC-R21** Dipendenze bloccate (`uv.lock` o `requirements.txt` con hash), `pip-audit` in CI.

## 8. Privacy e GDPR

### 8.1 Ruoli e basi giuridiche

Titolare: chi gestisce l'istanza della piattaforma (analisi legale § 6). Le basi giuridiche sotto sono **[proposta, da verificare con il revisore legale]**.

| trattamento | interessati | base giuridica proposta | note |
|---|---|---|---|
| account utente | utenti | art. 6.1.b GDPR (servizio richiesto) | |
| anagrafica e documento del richiedente, invio PEC | richiedente (persona fisica, o rappresentante) | art. 6.1.b (esecuzione del servizio); il documento serve per l'art. 65 CAD | conservare solo il necessario |
| pubblicazione di richieste e risposte nelle campagne pubbliche | dati di terzi eventualmente presenti nelle risposte (funzionari, controinteressati) | art. 6.1.f (interesse legittimo alla trasparenza), con **bilanciamento documentato (LIA)** in `docs/legale/` | l'art. 85 GDPR non è una base giuridica: rinvia al diritto nazionale (artt. 136 e seguenti del Codice privacy, giornalismo ed espressione accademica o letteraria). Che la piattaforma vi rientri è solo un'ipotesi [da verificare] |
| nome dei funzionari firmatari delle risposte | dipendenti pubblici | art. 6.1.f, con LIA | riferimento: Linee guida del Garante sulla trasparenza nella PA (2014, delibera n. 243) [da verificare: numero e data]. Default: oscurati, salvo RPCT già pubblicato in Amministrazione trasparente |
| interpretazione con LLM | come sopra | stesso trattamento; il fornitore LLM esterno è responsabile ex art. 28 | trasferimento extra-UE: vedi PRIV-R03 |
| log tecnici (IP) | utenti e pubblico | art. 6.1.f (sicurezza) | 90 giorni |

- **PRIV-R01** Registro dei trattamenti (art. 30) mantenuto in `docs/legale/registro-trattamenti.md`, aggiornato a ogni nuovo trattamento.
- **PRIV-R02** Informativa (artt. 13-14) pubblicata e accettata alla creazione del richiedente. Nella richiesta all'ente compare la frase che le risposte possono essere pubblicate dopo oscuramento (domanda aperta 3 dell'analisi legale). L'informativa riporta anche il limite di PRIV-R09 sui backup.
- **PRIV-R03** Fornitori LLM: per ogni fornitore configurato si registrano sede del trattamento, contratto ex art. 28 e **base del trasferimento** secondo il capo V GDPR (decisione di adeguatezza, EU-US Data Privacy Framework con il fornitore certificato, o clausole contrattuali tipo). Se una base non c'è, il fornitore **non si può configurare** sulle campagne con dati personali. Configurazione per campagna `llm.solo_locale: true` impone modelli locali quando le risposte possono contenere dati personali. Default proposto: risposte con allegati → solo locale [proposta].
- **PRIV-R04** Le CLI in abbonamento (spec 10.1) non si usano su dati personali in produzione: i termini d'uso per uso automatizzato lato server [da verificare].

### 8.2 Oscuramento prima della pubblicazione

Flusso per ogni documento ricevuto in una campagna pubblica:

1. **Estrazione** del testo (PyMuPDF; OCR con `ocrmypdf` se il PDF è una scansione).
2. **Rilevazione** automatica: riconoscitori a pattern di Presidio (codice fiscale, partita IVA, IBAN, email, telefoni), nomi propri (NER spaCy opzionale), dati del richiedente noti (il suo CF e indirizzo cercati esplicitamente).
3. **Proposta** di oscuramento: rettangoli sulle aree trovate.
4. **Revisione umana** obbligatoria (coda `revisione` tipo `oscuramento`): il revisore vede originale e proposta, aggiunge o toglie aree.
5. **Applicazione** con `apply_redactions()` di PyMuPDF (il testo sotto viene eliminato) + rimozione metadati (`doc.set_metadata({})`, `scrub()`).
6. **Controllo** automatico: si ri-estrae il testo dal PDF oscurato e si verifica che nessuna stringa marcata sia ancora presente. Se c'è → blocco e nuova revisione.
7. **Pubblicazione**: il file oscurato entra nell'archivio pubblico con il suo sha256 e un evento `documento.pubblicato` che lega sha256 originale (non scaricabile) e sha256 oscurato.

- **PRIV-R05** Nulla si pubblica senza i passi 4 e 6. Lo stato di default di ogni documento è `non_pubblicato`.
- **PRIV-R06** Formati non gestibili (fogli di calcolo, archivi ZIP, immagini senza OCR affidabile): non pubblicati automaticamente; il revisore può convertirli in PDF e farli ripassare dal flusso, o pubblicare solo i metadati.
- **PRIV-R07** Testo delle email (corpo della PEC di risposta): stesso flusso, su testo.
- **PRIV-R08** Ritiro: un amministratore può ritirare un documento pubblicato (evento `documento.ritirato` con sha256 e motivo obbligatorio, senza dati personali). È un'**eccezione dichiarata** alla regola dell'archivio append-only: il blob ritirato si **cancella fisicamente** dall'archivio pubblico; l'API pubblica risponde 410 Gone; il file è escluso dagli export notturni successivi (08 DL-R02). La pagina pubblica del documento dice che le copie già scaricate (export precedenti, mirror di terzi) non si possono richiamare.

Caso limite: un comune risponde con la scansione di un contratto con firme autografe e numero di cellulare del funzionario. L'OCR trova il numero; la firma è un'immagine → la regola «aree di firma» propone l'oscuramento, ma è il revisore a confermarla. Soglie [proposta]: area di firma = riquadro nel 25 % inferiore della pagina con meno di 20 caratteri di testo estratto e almeno un'immagine o un tracciato vettoriale. Se la confidenza media dell'OCR sulla pagina (Tesseract, scala 0-100) è sotto 70, la pagina si marca «da controllare a vista» e la revisione non si può chiudere senza averla aperta.

### 8.3 Conservazione

| dato | durata proposta [proposta] | motivo |
|---|---|---|
| documenti d'identità del richiedente | finché il richiedente è attivo + 12 mesi dall'ultimo invio, poi cancellazione del **file** (PRIV-R09) | servono solo per gli invii |
| anagrafica del richiedente | durata delle pratiche + 10 anni [da verificare: termini di prescrizione rilevanti] | difesa in giudizio (ricorsi TAR, contestazioni) |
| `.eml` delle PEC e ricevute | come sopra | prova di invio e consegna |
| documenti ricevuti, originali | come sopra | prova; mai pubblici |
| documenti oscurati pubblicati | illimitata, salvo ritiro (PRIV-R08) | trasparenza; contenuto pubblico per natura |
| log tecnici con IP | 90 giorni | sicurezza |
| audit | illimitata, con IP già troncato nella riga (/24 IPv4, /48 IPv6) | IP completo in `audit_ip`, cancellato dopo 90 giorni (SEC-R12) |
| chiamate LLM (input/output) | 12 mesi, poi solo hash e classificazione | riproducibilità |
| backup (Litestream, snapshot: 04 SCH-R63, 01 DATI-R03) | 30 giorni [proposta] | ripristino; è il limite massimo della cancellazione effettiva (PRIV-R09) |

- **PRIV-R09** Conflitto fra archivio append-only e diritto alla cancellazione: per i dati riservati si **cancella il file** del blob (01 ARC-R03) e si azzerano i campi personali; per i pubblicati vale il ritiro (PRIV-R08). Niente cancellazione crittografica (non c'è cifratura, decisione J). Limite: repliche e snapshot conservano il file finché non scadono; la cancellazione è **effettiva solo alla scadenza dei backup** (massimo 30 giorni [proposta]) e l'informativa lo dice.
- **PRIV-R10** Diritti dell'interessato (accesso, rettifica, cancellazione, opposizione): richiesta all'email del titolare; l'amministratore usa il comando `aco interessato esporta|cancella <cf>` che produce un JSON di tutto ciò che riguarda quel CF e un rapporto di cosa è stato cancellato o perché è trattenuto (es. pratica con termine di ricorso aperto).
- **PRIV-R11** Job notturno `aco conservazione` applica la tabella (compresa la cancellazione da `audit_ip`) e scrive l'esito in audit. È idempotente.

## 9. Casi limite

| caso | comportamento atteso |
|---|---|
| token revocato durante una richiesta lunga (upload CSV) | la richiesta in corso termina; le successive → 401 |
| due `POST /attivazione` concorrenti sulla stessa campagna | il secondo trova lo stato già `attiva` → 409; nessun invio doppio (gli invii li fa solo lo scheduler, con il vincolo `UNIQUE` sugli slot) |
| `POST /approvazione` con l'ultima prova di 8 giorni prima | 409 (API-R06); serve una nuova `POST /prova` |
| `Idempotency-Key` riusata dopo 24 h | trattata come chiave nuova |
| richiesta di rendere privata una campagna pubblica | **vietata** (409): il log pubblico è append-only e una campagna pubblica non può allentare le garanzie (`limiti-di-invio.md`). Si può solo sospendere, annullare o concludere; il log resta pubblico |
| webhook verso `https://10.0.0.5/` o `https://[fd00::1]/` | rifiutato alla creazione (400) |
| webhook valido il cui DNS poi punta a 127.0.0.1 | invio bloccato, tentativo registrato come fallito (API-R28) |
| caricamento di un ente già contattato in settimana da **un'altra** campagna o da un altro utente | pianificata alla prima data utile, restituita come `data_prevista`; nessun dettaglio dell'altra campagna rivelato al token, nessun 409 |
| stesso ente su più righe della stessa campagna (più CIG dello stesso comune) | righe accorpate in una pratica (API-R13); la risposta dice quante pratiche e fino a quale data |
| cliente chiede `GET /pratiche/{codice}` di un'altra campagna fuori ambito | 404 |
| permessi dei file privati più larghi di `0600` all'avvio del worker | il worker non parte (errore esplicito, come 12 LOC-R41); il web parte ma gli invii restano in coda |
| documento con dati personali sfuggiti dopo la pubblicazione | ritiro (PRIV-R08), nuovo flusso di oscuramento, evento in audit; valutazione di data breach (artt. 33-34) a cura del titolare |

## 10. Criteri di accettazione

1. `schemathesis run /api/v1/openapi.json` passa senza errori 5xx e senza violazioni di schema.
2. Test della matrice ruoli × azioni (API-R23, ruoli di 01): ogni cella attesa «nega» restituisce 403/404, ogni «consente» 2xx.
3. Nessuna chiamata con token può portare una revisione di tipo `segnalazione_anac` allo stato `approvata`: `POST /api/v1/revisioni/{id}/decisione` con token → 403 (test dedicato, API-R15).
4. Fixture con un documento d'identità di prova noto e una stringa marcatore (`MARCATORE-ACO-7Q2`) nel suo contenuto e nella password PEC di prova: dopo un invio di prova, né lo sha256 del documento in chiaro né la stringa marcatore né un token in chiaro compaiono nel dump di `dati.db`, nel file `-wal`, in `coda.db` e nei log (`grep -c` = 0).
5. Test di caricamento di 50.000 enti in una campagna: riepilogo restituito in meno di 60 s [valore da verificare con test di carico], nessuna riga scartata senza motivo.
6. Webhook: con un ricevente che risponde 500 per 3 volte e poi 200, l'evento arriva una volta con lo stesso `id` e firma valida; con un ricevente sempre in errore, il webhook è `disattivato` dopo 6 tentativi. Test di DNS rebinding e di indirizzi IPv6 vietati (API-R28).
7. `UPDATE audit …` e `DELETE FROM audit …` falliscono; `aco verifica-audit` rileva una riga alterata a mano su una copia del file; `aco conservazione` cancella le righe scadute di `audit_ip` senza rompere la catena.
8. Oscuramento: su un corpus di test di 20 PDF con dati personali noti, dopo il flusso nessuna stringa marcata è estraibile dal PDF pubblicato (controllo del passo 6); un PDF con sola copertura grafica (senza `apply_redactions`) è rilevato come non conforme.
9. Cancellazione: dopo `aco interessato cancella`, il file del documento d'identità non esiste più nell'archivio e l'audit riporta l'operazione. Lo stesso test si ripete su un backup ripristinato più vecchio di 30 giorni (file assente) e si documenta che su un backup più recente c'è ancora (PRIV-R09).
10. La pagina pubblica di una pratica non contiene mai CF, residenza o documento del richiedente (test su HTML e JSON).
11. Con un client che invia `X-Forwarded-For` falso senza passare dal proxy fidato, il limite si applica al suo IP reale; 70 richieste da indirizzi diversi dello stesso /64 IPv6 ricevono 429 (API-R29).

## 11. Domande aperte per Fabio

1. ~~Django + django-ninja al posto di FastAPI~~: risolta dalla 11 § 2 (Django + django-ninja, 1/12/2026).
2. Pubblicare i nomi dei funzionari che firmano le risposte o oscurarli di default?
3. Durate di conservazione della tabella § 8.3, compresa la durata dei backup (30 giorni proposti).
4. ~~«Settimana»~~: deciso, un solo parametro N giorni (D-01).
5. Più righe dello stesso ente in una campagna: accorparle in un'unica richiesta (proposta) o tenerle separate e diluirle su più settimane?

## Revisione

Revisione del 1/12/2026 (coerenza con le spec 01, 04, 08 e con `limiti-di-invio.md`). Correzioni applicate in questo file: ruoli presi da 01; 2FA unica (SEC-R18); schema `/api/v1/` confermato; stati e endpoint della campagna come in 04 (prova, approvazione con 409 se la prova ha più di 7 giorni, attivazione, annullamento); codice pratica nel formato di 01; `data_prevista` al posto della settimana ISO; tolto l'invio immediato; IP completo in `audit_ip` fuori dalla catena; ritiro come eccezione dichiarata all'append-only; limite dei backup sulla cancellazione crittografica; passaggio della password PEC con sealed box e lettura al volo; divieto di rendere privata una campagna pubblica; SSRF con risoluzione unica e IPv6; RFC 9745 per `Deprecation`; limiti di frequenza senza dipendere da django-ratelimit non verificato; IP dietro proxy e /64 IPv6; Presidio a pattern al posto delle regex nostre; versione OpenAPI tolta dal titolo finché non verificata; base giuridica 6.1.f con LIA e art. 85/136 come ipotesi; capo V per i fornitori LLM; niente sha256 pubblico del PDF inviato; avviso e mascheramento nel proxy per i token in query string; criteri 4 e 9 resi testabili, soglie di firma e OCR come [proposta]; nome `segnalazione_anac`; caso dello stesso ente su più righe. [superato dalla decisione G del 1/12/2026: nessuna 2FA]

Nessuna osservazione della revisione è stata scartata come infondata. Due precisazioni:
- il punto «ANAC: nessun problema» era già coerente: si è cambiato solo il nome del tipo;
- per Presidio, OpenAPI 3.1, django-ratelimit e le Linee guida del Garante non sono state fatte ricerche sulle fonti: restano [da verificare].

Da fare in altre spec: 01 resta la fonte dei ruoli (solo `utente` e `amministratore`, senza ambito campagna: superato dalla decisione E, vedi sotto); 08 OPS-R07 allineata (`operatore_campagna` tolto; 2FA come SEC-R18); 04 CAM-R01 va portata a `/api/v1/campagne`; 04 CAM-R06 cita un ruolo `approva` che non esiste in 01 e va allineato all'approvazione del `revisore_legale` qui descritta. [superato dalla decisione G del 1/12/2026: nessuna 2FA]

## Registro delle revisioni

| versione | data | modifica |
|---|---|---|
| 0.12 | 9/12/2026 | lacune emerse dalla demo (#21): decisione via API anche sulle revisioni che non sono interpretazioni (`azione`), T25 e T26 via API, 403 per T08, T16 e T27, elenco della coda di pubblicazione; `segnalata_anac` e `segnalazione_riferimento` nel dettaglio della pratica |
| 0.1 | 1/12/2026 | prima stesura |
| 0.2 | 1/12/2026 | revisione di coerenza con 01, 04, 08: ruoli, stati e percorsi unificati, `data_prevista`, audit IP separato, ritiro e backup, SSRF, basi giuridiche (vedi «Revisione») |
| 0.7 | 2/12/2026 | attuati webhook, Idempotency-Key (7 giorni, come SCH-R53), limiti di frequenza, tabella `audit` (issue #12; dettaglio in fondo) |
| 0.11 | 9/12/2026 | decisione D-32 (#20): `GET /pratiche/{codice}/scambi`, scaricamento dei file dei messaggi e correzione della scheda dei metadati; nessun esito di firma fra i dati dei messaggi |
| 0.10 | 2/12/2026 | `POST /api/v1/pratiche` con `cig` facoltativo (≤ 10, 04 CAM-R04b); rapporto di caricamento delle righe con `tipi_documento` e `cig` per ente; limiti `tipi_documento_per_richiesta` e `cig_per_richiesta` nella campagna |
| 0.8 | 2/12/2026 | correzioni dalla revisione di #12: segreto del webhook mai salvato nell'idempotenza, chiave prenotata prima della vista (409 se in corso), limite per IP sulle rotte pubbliche anche con token, 429 e blocchi in audit, token in query bloccato e contato, webhook su più IP, eliminazione con evento e audit |


### 0.3 (1/12/2026)

Schema di cifratura unico con 01 (Fernet abbandonato); `operatore_campagna` tolto anche dalla 08; API per i parametri per ente (es. CIG) e mappatura risposte→parametri in 10 § 11; registrazione, abusi e termini d'uso in 10 § 9. [superato dalla decisione J del 1/12/2026: nessuna cifratura]

## Allineamento alle decisioni del 1/12/2026

Decisioni di Fabio del 1/12/2026 (`DECISIONI.md`): costruzione da zero con design nostro ([perché](../perche-da-zero.md)), riuso massimo di librerie ([11](11-componenti-riusati.md)), uso anche locale e leggero ([12](12-locale-desktop.md)), interfaccia MCP ([13](13-mcp.md)), firma autografa in immagine ([14](14-firma-autografa.md)). In caso di conflitto sulle **librerie** vale la 11; sulla **modalità locale** la 12; su **MCP** la 13; sulla **firma** la 14.

### § 4bis. MCP: stesse funzioni e permessi dell'API

- **API-R60.** Ogni strumento o risorsa MCP ([13](13-mcp.md) § 6) chiama la **stessa funzione di servizio** dell'endpoint REST corrispondente, con lo stesso controllo dei permessi (§ 5): nessuna logica duplicata.
- **API-R61.** Profilo pubblico (`/mcp/pub`) senza token e in sola lettura, come l'API pubblica; profilo privato (`/mcp`, e stdio in locale) con token e ambito `mcp` (13 MCP-R13).
- **API-R62.** Invio, approvazioni, segnalazioni ANAC e sospensione di campagne **mai** via MCP (13 § 5). In locale anche l'API HTTP richiede per queste azioni una conferma umana nell'interfaccia (12 LOC-R35).
- **API-R63.** Ogni chiamata MCP finisce nell'audit come le chiamate REST, con `canale = mcp` (13 § 7).
- **API-R64.** Nessuna risorsa API o MCP restituisce la firma autografa o il documento d'identità (14 FIR-R11).

### § 7bis. Modalità locale

In modalità locale (12) valgono le eccezioni di 12 LOC-R43 (un solo utente, ascolto su `127.0.0.1`, password PEC in `dati.db` e altri segreti in `segreti.env` come sul server) e i controlli `Host`/`Origin` di 12 LOC-R36. Tutto il resto di questa sezione vale uguale.

*Accettazione:* CA-API-60, per ogni strumento MCP privato esiste un endpoint REST con lo stesso permesso e un test che lo confronta; CA-API-61, un token senza ambito `mcp` è rifiutato su `/mcp`.

### Registro delle revisioni (0.3)

- **0.3 (1/12/2026).** Allineata a 11-14: librerie (niente argon2-cffi e PyNaCl; PyMuPDF e Presidio nell'extra `[server]`), MCP (§ 4bis), modalità locale (§ 7bis), firma mai esposta.

### 0.4 (1/12/2026)
- Decisioni di Fabio del 1/12: ruoli ridotti a `utente` e `amministratore`, il proprietario della campagna fa le revisioni, campagne pubbliche aperte a tutti (D-11, § 5.2); limite per ente con un solo parametro N giorni (D-01, API-R14); segreti senza portachiavi (§ 7bis, 12 § 6).
**Ruoli (decisione E del 1/12/2026).** Esistono solo `utente` e `amministratore` (01 § 2, 07 § 5.2). Dove questa sezione nomina `operatore` si legge **proprietario della campagna** (chi l'ha creata) o, fuori dalle campagne, il titolare della pratica; dove nomina `revisore_legale` si legge **proprietario della campagna** (approvazione di template, riesami e segnalazione ANAC).
- 1/12/2026 (decisione C): aggiunto SEC-R01b, segreti solo da variabili d'ambiente e `segreti.env` 0600, mai portachiavi del sistema (la «cifratura facoltativa» di allora è superata dalla decisione J). [superato dalla decisione J del 1/12/2026: nessuna cifratura; password PEC in `dati.db`, SEC-R01]
- 1/12/2026 (decisioni H e J, revisione «H+I PEC»): password PEC nel database in chiaro (SEC-R01 riscritto, niente `segreto_ref`); SEC-R02 dichiara che il web può leggerla; SEC-R04 senza coda huey; `segreti.env` resta solo per chiavi LLM, token e chiave di sessione.

**Revisione 1/12/2026 (D, E — ruoli).** Tabella endpoint senza `operatore`/`revisore_legale`: agisce il proprietario della campagna; chiunque crea campagne pubbliche (D-11); seconda approvazione ANAC da un amministratore [proposta per Fabio].

Correzioni del 1/12/2026 (sera): SEC-R01 senza secondo store (un solo `segreti.env` del worker, riletto all'uso per le password dei richiedenti); SEC-R02 con file distinti per web e worker; SEC-R18 con 2FA per ogni approvazione; API-R15 con seconda firma da un amministratore diverso e casi senza secondo amministratore o in locale. [superato dalle decisioni G e E del 1/12/2026 e dalla revisione G+J: nessuna 2FA, una sola approvazione del proprietario, password PEC in `dati.db`]

**Revisione 1/12/2026 (decisioni G e J, «easy life»).** Tolta la 2FA ovunque (SEC-R18 riscritta, `django-otp` tolto dalla tabella § 1, endpoint e ruoli senza 2FA; le approvazioni restano solo da sessione web). Tolta ogni cifratura di base dati e file: SEC-R06..R09 riscritti (permessi `0600`/`0700`, file privati nell'archivio con `privato = 1`, niente chiave master), SEC-R04 senza busta X25519, SEC-R01b senza `segreti.env.enc`, PRIV-R09 con cancellazione del file al posto della cancellazione crittografica. La verifica S/MIME delle ricevute PEC (02) non è cifratura e resta.

### 0.5 (1/12/2026) — M4
Attuati § 4.1, § 4.2 (senza PATCH e webhook), § 5.1 (API-R16..R20); in più `GET /pub/enti?testo=`, `GET /pub/registro`, `GET/POST /classificazioni` (richiesti da 13). Esempi in `docs/api.md`.

### 0.6 (1/12/2026) — correzioni dopo la revisione di M4
Registro pubblico solo per campagne pubbliche uscite da bozza e prova a secco (API-R12); token in query revocato anche sulle rotte pubbliche (API-R19); input non validi (CSV non UTF-8, `parametri_json` rotto, limiti non numerici, classificazioni malformate) → 422 invece di 500; `POST /classificazioni` → 404 se il messaggio non esiste, 409 per gli altri rifiuti (parità con MCP, CA-3); attivazione di una campagna sospesa con token → 403. Da fare: cache ed ETag (API-R10), limiti di frequenza (API-R11, R21), ambiti dei token.

### 0.7 (2/12/2026) — webhook, idempotenza, limiti, audit (issue #12)
Attuati con codice di sola colla (stdlib `hmac`, `ipaddress`, `socket`; `httpx`; huey; SQLite):
- **Webhook** (§ 6): `GET/POST/DELETE /api/v1/webhook` sulle proprie campagne; segreto `whsec_<base64>` solo nella risposta di creazione; firma Standard Webhooks (API-R26, verificabile con la libreria `standardwebhooks`); eventi di API-R24 ricavati dagli eventi interni (`pec.errore` → `pec.non_accettata`/`pec.mancata_consegna`, `scadenza.superata` → `pratica.scaduta`, `revisione.aperta` → `revisione.richiesta`, `pratica.stato_cambiato` verso `in_coda`/`chiusa` → `pratica.pianificata`/`pratica.chiusa`); corpo con soli identificatori e metadati in elenco chiuso (API-R25); job huey `webhook_consegna` ogni minuto e `aco webhook consegna`; tentativi a 1 min, 5 min, 30 min, 2 h, 6 h; al 6° fallimento consegna `fallita`, webhook `disattivato` ed evento `webhook.disattivato` (la notifica al proprietario arriva con i canali di M6). SSRF (API-R28): solo https senza credenziali, risoluzione unica, tutti gli IP controllati (privati, loopback, link-local, CGNAT, `::ffff:0:0/96` con l'IPv4 contenuto), connessione all'IP con `Host` e SNI del nome (`sni_hostname` di httpx), nessun redirect.
- **Idempotency-Key** (API-R07): middleware su ogni `POST` privato; UUID obbligatorio (altrimenti 422), stessa chiave e stesso corpo → stessa risposta con `Idempotency-Replayed: true`, corpo diverso → 422. Durata **7 giorni** come 04 SCH-R53 (più recente delle 24 h scritte qui). Nessun pacchetto adottato: quelli trovati per Django sono legati a DRF; tabella `idempotenza` con `token_hash` (sha256 del token, come `api_token.hash`) al posto di `token_id`.
- **Limiti di frequenza** (API-R11, R21, R29): tabella `contatore_frequenza`, finestra fissa di un minuto con `INSERT … ON CONFLICT DO UPDATE … RETURNING`; 60/min per IP (export `.jsonl` = 10), 600/min per token, 429 con `Retry-After`; oltre 5 token non validi al minuto per IP, blocco di 15 minuti; `X-Forwarded-For` solo da `proxy_fidati`; IPv6 per /64. Valori in configurazione (`limite_pubblico_minuto`, `limite_token_minuto`, 0 = spento). Il limite nel reverse proxy resta consigliato (09).
- **Audit** (SEC-R12..R16, API-R63, MCP-R25): tabella `audit` con colonna `canale` (api, mcp, cli, sistema) e catena di hash come gli eventi, trigger append-only; `audit_ip` fuori dalla catena. Si registrano le chiamate private non GET e i 401/403 con token, e ogni chiamata MCP. `aco verifica-audit` (codice 1 se alterata) e `aco conservazione` / job notturno: IP oltre 90 giorni, contatori, chiavi scadute, verifica della catena e ancora giornaliera in `stato/audit-AAAA-MM-GG.txt` con evento `audit.ancora` (non pubblico finché il log pubblico non esiste).
### 0.8 (2/12/2026) — correzioni dalla revisione di #12
- **Idempotenza:** la chiave si prenota (`stato_http = 0`) prima di eseguire la vista; una seconda richiesta con la stessa chiave mentre la prima è in corso riceve `409`. Se la vista fallisce (eccezione, 5xx, 401, 429) la prenotazione si cancella. Nella risposta salvata il campo `segreto` diventa `null`: il segreto `whsec_` compare solo nella prima risposta (§ 4.3) e non finisce nei backup.
- **Limiti (API-R11, R21):** sulle rotte `/pub/` si conta sempre l'IP, anche se c'è un `Bearer` (lì un token falso non dà 401, quindi token inventati non danno più un contatore nuovo); il contatore per token vale solo sulle rotte private, dove un token falso dà 401 e conta come tentativo fallito. Un IP bloccato è respinto anche con il token in query (API-R19), e un token in query conta come tentativo fallito.
- **Audit (SEC-R12):** con una credenziale si registrano anche i 429 (limite e blocco per forza bruta) e i 400. La scrittura dell'audit parte con transazione `IMMEDIATE` (opzione `transaction_mode` del backend SQLite, già attiva): due scritture concorrenti non leggono lo stesso ultimo id.
- **Webhook:** se la connessione al primo IP risolto non parte si prova il successivo (host misti IPv4/IPv6; tutti gli IP restano controllati prima). Due esecuzioni sovrapposte di `consegna_tutte` possono consegnare due volte: ammesso dalla consegna «almeno una volta» (API-R27), il cliente deduplica su `webhook-id`. `DELETE /webhook/{id}` scrive l'evento `webhook.eliminato` e la riga di audit `webhook.elimina`.

Restano da fare: cache/ETag (API-R10), ambiti dei token, PATCH della campagna, riesame in blocco via API, profilo MCP HTTP con token, lettura dei documenti d'identità registrata in audit (SEC-R09), pubblicazione dell'ancora nel log pubblico, notifica al proprietario per webhook disattivato (M6), allarme all'amministratore oltre il log.

### 0.9 (2/12/2026) — residui di #12
Codice di colla sulle librerie già in uso (funzioni di cache di Django, SDK `mcp`), nessuna dipendenza nuova:
- **Cache ed ETag** (API-R10, API-R08): nel middleware dell'API, con `set_response_etag` e `get_conditional_response` di Django (le stesse di `ConditionalGetMiddleware`), ogni GET 200 ha un `ETag` e risponde 304 a `If-None-Match`; pubbliche `Cache-Control: public, max-age=300`, private `private, no-cache` con `Vary: Authorization`.
- **Ambiti dei token** (13 MCP-R13, proposta accolta come predefinito): `ambiti` ∈ {`api`, `mcp`}, predefinito entrambi; `aco token crea --ambito api|mcp`. Un token senza `api` riceve 403 sull'API, senza `mcp` 403 su `/mcp`. La migrazione `0007` porta i token esistenti (`campagne`, `pratiche`) a `["api", "mcp"]`.
- **PATCH della campagna**: titolo, descrizione, pubblica, limiti (solo più stretti, CAM-R05), `ident_esterno`, casella del richiedente; solo in `bozza` o `prova_a_secco`, altrimenti 409; la modifica riporta a `bozza` ed è registrata nell'evento `campagna.modificata` (campi cambiati, stato precedente). L'`ETag` della campagna è lo sha256 della sua rappresentazione privata, lo stesso in `GET` e in `PATCH`; `If-Match` mancante → 428, diverso → 412, controllato nella stessa transazione della modifica.
- **Riesame in blocco via API**: `GET …/riesame` restituisce l'anteprima (stessa selezione `seguiti.silenzi_da_riesaminare` della web e della CLI); `POST …/riesame` con un token → 403, come l'approvazione della campagna: un riesame parte verso l'ente, quindi lo conferma una persona (API-R22) [proposta per Fabio, D-24].
- **Bozza di pratica** `POST /api/v1/pratiche` (richiesto da 13 MCP-R20 per `crea_bozza_pratica`): stessa funzione `aco.api.azioni.crea_bozza` dello strumento MCP; evento `pratica.bozza_creata` con `origine` (`api`/`mcp`) e `data_prevista` calcolata, non riservata (MCP-R20c); idempotenza con `Idempotency-Key` (API-R07) o `chiave_idempotenza` nel corpo. Corpo: `documenti` sono i tipi di documento (1-5, 04 CAM-R04); `cig`, facoltativo, fino a 10 CIG dello stesso ente con gli stessi tipi per ciascuno (CAM-R04b), oltre → 422; i CIG diventano le variabili `cig`, `contratti` e `riferimento` della pratica.
- **SEC-R09**: ogni lettura del documento d'identità o della delega per comporre un PDF scrive una riga di audit `documento.lettura` con oggetto e motivo (`richiesta_generalizzato pratica ACO-…`); il fac-simile della prova a secco non legge il documento.
- **SEC-R15**: l'evento `audit.ancora` (solo hash e data) è pubblico ed esce in `GET /api/v1/pub/registro` e nella pagina `/registro/`; il trigger `trg_evento_pubblico` (01 EVT-R03) lo ammette solo senza pratica né campagna.
- **MCP su HTTP** (§ 4bis, API-R61): vedi 13 rev. 0.8; stessi contatori di frequenza dell'API (MCP-R26), token in query revocato (API-R19), 401 contati come tentativi falliti (API-R21), 401/403 in audit.

Restano da fare: notifica al proprietario per webhook disattivato (canali di M6), allarme all'amministratore oltre il log (SEC-R16), `aco interessato esporta|cancella` (PRIV-R10).
