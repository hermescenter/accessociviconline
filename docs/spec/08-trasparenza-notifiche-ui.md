---
title: "Specifica tecnica 08: trasparenza, notifiche e interfaccia"
description: "Pagine pubbliche e dashboard di campagna, log pubblico append-only, download e open data, bot Telegram pubblico, notifiche personali con riepiloghi, interfaccia web per operatori e code di revisione."
---

# 08 — Trasparenza, notifiche e interfaccia

**Versione 0.11 (15/12/2026, indicizzazione, anteprime social e dati strutturati della piattaforma: § 3.1, PUB-R63..R72, #30; 0.10 15/12/2026, interfaccia rifatta con Bootstrap Italia 2.18: OPS-R30..R36, #29; 0.9 14/12/2026, istantanea pubblica settimanale dei dati, DL-R06..R09, #24; 0.8 9/12/2026, code web delle revisioni di ogni tipo, della pubblicazione con oscuramento e delle estrazioni, #21; 0.7 scambi della pratica e firme digitali come rumore tecnico, D-32; 0.6 canale di sviluppo su Telegram; 0.5 collaudo in browser; 0.4 correzioni di M5; 0.3 M5; 0.2 e 0.1 del 1/12/2026).** Dettaglia i § 7-8 della [specifica funzionale](../specifica.md). Riferimenti: [04 — Campagne e scheduler](04-campagne-scheduler.md), [05 — LLM](05-llm.md), [analisi legale](../legale/analisi.md) (dati personali), `DECISIONI.md`.

Prefissi dei requisiti: **PUB-** (pagine pubbliche), **LOG-** (log pubblico), **DL-** (download), **TG-** (Telegram), **NOT-** (notifiche personali), **OPS-** (interfaccia operatori). Ciò che non è verificato è marcato [da verificare].

## 1. Principi

1. **Una sola fonte**: tutto ciò che si vede (pagine, log, bot, notifiche) nasce dalla tabella `evento` (append-only, specifica § 3). Nessun canale ha uno stato suo che possa divergere. Eccezioni dichiarate, tutte stato operativo e non contenuto: `log_pubblico` (proiezione ricostruibile da `evento`), `elemento_revisione` (stato mutabile delle code, § 8), `consegna_notifica` e `cursore` (avanzamento degli invii).
2. **Pubblico solo dopo il controllo dei dati personali**: niente esce senza `visibilita='pubblica'` decisa da regola o da persona (analisi legale § dati personali).
3. **Poco codice nostro**: Django (template server-rendered, admin, auth), django-ninja (API), django-tables2 e django-filter (tabelle e filtri), Chart.js per i grafici (serviti in locale), python-telegram-bot con `AIORateLimiter`, huey per i job periodici. CSS: Bootstrap Italia.
4. **Fasi**: prima lo sviluppo (notifiche agli sviluppatori, nessuna campagna pubblica), poi le campagne (§ 7).

## 2. Modello dati (aggiunte)

```sql
-- la tabella degli eventi è `evento` di 01 § 7 (append-only, catena di hash): qui non si ridefinisce.

-- catena hash pubblica, una per campagna (LOG-R02)
CREATE TABLE log_pubblico (
  campagna_id INTEGER NOT NULL, seq INTEGER NOT NULL,
  evento_id INTEGER NOT NULL REFERENCES evento(id),
  foglia TEXT NOT NULL, sha256_prec TEXT NOT NULL, sha256 TEXT NOT NULL,
  UNIQUE(campagna_id, seq)
);
CREATE TRIGGER log_pubblico_no_update BEFORE UPDATE ON log_pubblico BEGIN SELECT RAISE(ABORT,'append-only'); END;
CREATE TRIGGER log_pubblico_no_delete BEFORE DELETE ON log_pubblico BEGIN SELECT RAISE(ABORT,'append-only'); END;

-- contenuto cancellabile davvero in caso di ritiro (LOG-R05): sale e testo
-- pubblico stanno qui, non in eventi, così la cancellazione non tocca la catena
CREATE TABLE contenuto_pubblico (
  evento_id INTEGER PRIMARY KEY REFERENCES evento(id),
  sale TEXT NOT NULL, pubblico_json TEXT NOT NULL
);

CREATE TABLE iscrizione_notifica (
  id INTEGER PRIMARY KEY, utente_id INTEGER NOT NULL,
  canale TEXT NOT NULL CHECK (canale IN ('telegram','email')),
  ambito TEXT NOT NULL,              -- 'pratica:123', 'campagna:foia-cloud-2027', 'revisioni', 'anomalie'
  frequenza TEXT NOT NULL CHECK (frequenza IN ('subito','quotidiano','settimanale')),
  UNIQUE(utente_id, canale, ambito)
);
CREATE TABLE collegamento_telegram (
  utente_id INTEGER PRIMARY KEY, chat_id INTEGER UNIQUE,
  token TEXT UNIQUE, token_scade TEXT, collegato_il TEXT
);
CREATE TABLE consegna_notifica (       -- idempotenza e riconciliazione degli invii
  evento_id INTEGER, destinazione TEXT,
  critica INTEGER NOT NULL DEFAULT 0,
  esito TEXT NOT NULL CHECK (esito IN ('in_invio','inviata','errore')),
  creata_il TEXT NOT NULL, inviato_il TEXT, tentativi INTEGER NOT NULL DEFAULT 1,
  PRIMARY KEY (evento_id, destinazione)
);
CREATE TABLE cursore (                 -- servizio bot: ultimo evento letto
  nome TEXT PRIMARY KEY, ultimo_id INTEGER NOT NULL
);
CREATE TABLE elemento_revisione (      -- stato mutabile delle code (§ 8)
  id INTEGER PRIMARY KEY,
  coda TEXT NOT NULL CHECK (coda IN ('classificazione','pubblicazione','anomalie_pec',
                                     'bozze_legali','segnalazioni_anac','mappatura_enti')),
  pratica_id INTEGER, evento_origine_id INTEGER REFERENCES evento(id),
  stato TEXT NOT NULL CHECK (stato IN ('aperto','deciso','scartato')),
  preso_da INTEGER, preso_il TEXT, versione INTEGER NOT NULL DEFAULT 0,
  scadenza TEXT, creato_il TEXT NOT NULL
);
-- segnalazioni ANAC: tabelle `segnalazione` e `segnalazione_pratica` di 01 § 5.11 e 03 § 8.3.
-- Approvazione: DUE eventi `approvazione` di utenti distinti (proprietario della campagna + amministratore), 03 WF-R40.
-- Qui si aggiungono solo i campi dell'invio manuale:
--   segnalazione.inviata_da, segnalazione.inviata_il, motivazione NOT NULL <> ''
```

## 3. Pagine pubbliche e dashboard di campagna

### URL stabili

| URL | contenuto |
|---|---|
| `/campagne/` | elenco delle campagne pubbliche |
| `/campagne/<slug>/` | dashboard della campagna |
| `/campagne/<slug>/pratiche/` | tabella delle pratiche, filtrabile |
| `/campagne/<slug>/log/` | log pubblico (§ 4) |
| `/pratiche/<id_pubblico>/` | pagina della pratica |
| `/enti/<codice_ipa>/` | storico pubblico verso l'ente (tutte le campagne pubbliche) |
| `/limiti/` | limiti di invio applicati (politica di invio) |
| `/pratiche/<codice>/documenti/<id>/scheda/` | scheda di un documento pubblicato (dalla 0.11) |
| `/robots.txt`, `/sitemap.xml`, `/llms.txt`, `/og/…png` | indicizzazione e anteprime (§ 3.1) |

- **PUB-R01** Gli URL sopra non cambiano mai. Se `slug` cambia resta un redirect 301 dal vecchio. `id_pubblico` è un identificativo **casuale** (`secrets.token_urlsafe(12)`), per non rivelare né il volume né la data e il ritmo di creazione delle pratiche (un ULID li rivelerebbe: i primi 48 bit sono il timestamp).
- **PUB-R02** Una campagna privata o una pratica privata risponde **404** (non 403), per non rivelarne l'esistenza.
- **PUB-R03** La dashboard mostra: oggetto, richiedente (solo denominazione dell'organizzazione o nome scelto per la pubblicazione), template inviato (PDF), limiti applicati, data di inizio, **imbuto degli stati** (in coda → inviate → consegnate → risposta → chiuse), **esiti** (accolta, parziale, non detenuto, rifiutata, differita, silenzio), **tempi di risposta** (mediana e distribuzione dalla consegna PEC), **scadenze dei prossimi 7 giorni**, anomalie PEC (conteggio per tipo), ripartizione per regione e per categoria IPA, enti più rapidi e più lenti, ultimi documenti ricevuti.
- **PUB-R04** Gli indicatori sono calcolati da la tabella aggregata `statistica_campagna` (10 § 8), ricalcolata da `evento` e `pratica`; la pagina è servita con cache di 5 minuti (cache di Django su file o tabella SQLite). Non si salvano contatori a parte. SQLite non ha una funzione mediana: mediana e distribuzione si calcolano in Python (`statistics.median`, `statistics.quantiles`) sui giorni estratti dalla query. Test di prestazione: dashboard **senza cache** sotto 2 s su 50.000 pratiche.
- **PUB-R05** «In ritardo» è **calcolato**, mai salvato. I 30 giorni (art. 5 c. 6 d.lgs. 33/2013) decorrono dalla «presentazione dell'istanza»; per la PEC si conta dalla ricevuta di consegna [da verificare con la sezione legale: artt. 45 e 48 del CAD]. Se c'è un evento `controinteressati.comunicazione`, il termine è **sospeso** fino a 10 giorni dalla comunicazione (art. 5 c. 5) e la pagina mostra «sospeso fino al <data>». La pagina mostra sempre la data di scadenza e la regola usata. Esempio: consegna 3/2/2027, comunicazione ai controinteressati 20/2, sospensione fino al 2/3 [da verificare: modalità esatta di computo della sospensione]: la pratica non è «in ritardo» il 5/3.
- **PUB-R06** La «classifica» degli enti mostra solo numeri (giorni dalla consegna alla risposta, n. pratiche), con data del calcolo; niente aggettivi («peggiore», «inadempiente»). In classifica entrano solo enti con **almeno 5 pratiche chiuse** [proposta per Fabio], e si mostra sempre n. Le pratiche senza risposta a termine scaduto contano come «nessuna risposta» (non si escludono dal calcolo), altrimenti la mediana premierebbe chi non risponde.
- **PUB-R07** Pagina della pratica: ente (con link IndicePA), stato, esito, cronologia eventi, PDF inviato, ricevute PEC (scaricabili, con sha256), risposte e documenti **solo se pubblicabili**, sintesi dell'LLM marcata «interpretazione automatica, rivista: sì/no».
- **PUB-R08** Accessibilità WCAG 2.1 AA (specifica § 11): ogni grafico ha accanto la tabella dei dati; contrasto verificato; navigabile da tastiera. Mobile first. I test automatici coprono solo una parte dei criteri WCAG [da verificare: la quota spesso citata è 30-50 %]: per questo, oltre a axe-core in CI, prima di F1 si fa una verifica manuale da tastiera e con screen reader per ogni modello di pagina.
- **PUB-R09** Le pagine funzionano senza JavaScript (i grafici degradano alla tabella). I file statici (Chart.js compreso) sono serviti dal nostro server (`collectstatic`), versione fissata nel lock: nessun CDN, così l'IP dei visitatori non va a terzi e il sito non dipende da altri.
- **PUB-R10** (AGPL-3.0 § 13) Ogni pagina ha nel footer il link «Codice sorgente» al repository con il commit o tag in esecuzione; lo stesso link è nella risposta a `/start` del bot.

**Esempio.** Campagna `foia-contratti-cloud-2027`, 7.912 enti: la dashboard mostra «inviate 2.400, consegnate 2.381, risposte 312 (13 %), mediana 21 giorni, scadono questa settimana 540». [cifre di esempio, non reali]

**Casi limite.**
- Pratica passata da pubblica a privata (es. documento con dati sensibili scoperto dopo): la pagina diventa 404; nel log dell'evento resta solo la foglia (§ 4, LOG-R05).
- Documento con dati personali già finito in un export notturno: si registra l'evento di ritiro, si cancellano contenuto e sale (LOG-R05), si rigenerano i file datati successivi senza quel documento e il `manifest.json` riporta una nota («ritirato il <data>, id evento, motivo generico»). Le copie già scaricate da terzi non si possono recuperare: per questo i dati personali non devono mai entrare in `pubblico_json` (LOG-R03).
- Campagna con 50.000 pratiche: la tabella pratiche è paginata lato server (django-tables2), mai caricata intera.
- Ente soppresso in IndicePA durante la campagna: la pagina ente resta, con nota «cessato il <data> secondo IndicePA».

### 3.1 Indicizzazione, anteprime e dati strutturati (richiesta di Fabio del 15/12/2026, #30)

Un link alla piattaforma condiviso su Telegram, Mastodon o LinkedIn deve dire subito di che cosa si tratta; le campagne pubbliche devono farsi trovare dai motori di ricerca e dagli assistenti AI. Codice in `src/aco/web/indicizzazione.py`, test in `tests/test_indicizzazione.py`.

- **PUB-R63.** `/robots.txt`: in un'istanza `server` permette tutto tranne l'area personale (`/io/`, `/benvenuto/`, `/uscita/`, `/accesso/demo/`, `/api/v1/io/`, `/mcp`) e indica la sitemap; in modalità locale `Disallow: /`.
- **PUB-R64.** `/sitemap.xml` è un indice dinamico: `sitemap-pagine.xml` (pagina d'accesso, campagne, registro) e, per ogni sezione (`campagne`, `enti`, `pratiche`, `documenti`), sotto-sitemap da 10 000 URL (`sitemap-<sezione>-<n>.xml`) con `lastmod`. Entrano solo campagne pubbliche non in bozza e ciò che ne fa parte; nulla di privato (PUB-R02).
- **PUB-R65.** Ogni pagina ha `description`, `robots`, URL canonico (da `url_pubblico`), Open Graph (`og:title`, `og:description`, `og:url`, `og:image` 1200×630 con `alt`), Twitter card `summary_large_image`, `theme-color`, icone e `manifest.webmanifest`. L'area personale è sempre `noindex, nofollow`.
- **PUB-R66.** Immagini di anteprima disegnate al volo con Pillow e il Titillium Web già servito (`/og/sito.png`, `/og/campagne.png`, `/og/campagna/<codice>.png`, `/og/pratica/<codice>.png`, `/og/ente/<ipa>.png`, `/og/documento/<codice>/<id>.png`): marchio, titolo, cifre principali (richieste, esiti, accolte, documenti), indirizzo dell'istanza; nell'istanza demo la scritta «DEMO · dati inventati». Stesse regole di visibilità delle pagine: privato = 404.
- **PUB-R67.** Pagine pubbliche nuove: **ente** (`/enti/<codice_ipa>/`: dati IndicePA, esiti, richieste delle campagne pubbliche; 404 se l'ente non ha pratiche pubbliche) e **scheda del documento** pubblicato (formato, dimensione, data, ente, campagna, impronta SHA-256, scaricamento della sola copia oscurata).
- **PUB-R68.** JSON-LD (schema.org) in ogni pagina pubblica: `Organization`, `WebSite` e `WebApplication` nella pagina d'accesso; `CollectionPage` con `ItemList` per le campagne; `Dataset` per la campagna e per il registro, con le distribuzioni JSON dell'API pubblica; `CreativeWork` per la pratica, con l'ente come `GovernmentOrganization` (identificativo IPA); `ProfilePage` e `GovernmentOrganization` per l'ente; `DigitalDocument` per il documento; `BreadcrumbList` ovunque. Il JSON è scritto con `<`, `>` e `&` codificati, così un titolo non può chiudere lo `<script>`. La licenza dei dati non si dichiara finché DL-R03 resta una proposta.
- **PUB-R69.** `/llms.txt`: che cos'è la piattaforma, dove sono OpenAPI e API pubblica, elenco delle campagne pubbliche, avvertenze (nessun invio da API o assistenti); nell'istanza demo dice che i dati sono inventati e non vanno citati come fatti.
- **PUB-R70.** Meta tag di verifica dei motori (Google Search Console, Bing Webmaster, Yandex, Pinterest, Facebook, Baidu, Seznam, Naver) dalla tabella `[verifiche_motori]` del `config.toml`; solo questi nomi e solo in modalità server, così il file di configurazione non può iniettare altro nella `<head>`.
- **PUB-R71.** Pagina d'accesso di un'istanza server come porta della piattaforma: titolo, presentazione in quattro punti, link a campagne pubbliche, registro e sito del progetto; il modulo di accesso accanto.
- **PUB-R72.** Varianti filtrate o paginate non duplicano le pagine: il canonico ignora i filtri (`?stato=`, `?dopo=`) e tiene solo `?pagina=` oltre la prima; le viste filtrate sono `noindex`.

**Esempio.** Su un'istanza vera, `https://aco.esempio.it/campagne/foia-contratti-cloud-2027/` ha anteprima con «128 richieste · 97 con esito · 61 accolte · 214 documenti» e JSON-LD `Dataset`; su `piattaforma.accessociviconline.it`, che è la demo, la stessa pagina ha l'anteprima con «DEMO» ma è `noindex` e non è nella sitemap (16 DEMO-R14). [cifre di esempio, non reali]

## 4. Log pubblico

- **LOG-R01** Il log pubblico di una campagna è la tabella `log_pubblico` di quella campagna, in ordine di `seq`. Contiene solo eventi pubblici di quella campagna: niente eventi privati o di altre campagne, così un terzo può verificarla tutta.
- **LOG-R02** La catena si calcola sulle foglie, non sul contenuto: `foglia = sha256(sale || json_canonico(pubblico_json))` con `sale` casuale di 16 byte, e `sha256 = sha256(sha256_prec || foglia)`. Per `seq = 1`, `sha256_prec` = sha256 della definizione pubblica della campagna. Ogni riga pubblicata riporta `sale`, contenuto, `foglia` e `sha256`; chiunque riverifica la catena con lo script `tools/verifica_log.py` (pubblicato).
- **LOG-R03** `pubblico_json` contiene **solo** questi campi, validati con schema chiuso (pydantic, `extra="forbid"`): `id`, `ts`, `pratica` (id pubblico), `ente` (codice IPA), `tipo`, `stato`, `sha256_documento` (se c'è un file). Mai dati personali. I documenti si pubblicano solo dopo la coda `pubblicazione` (§ 8.1).
- **LOG-R04** Formati: HTML paginato, **JSON Lines** (`/campagne/<slug>/log.jsonl`), CSV, feed **Atom** (via `django.contrib.syndication`). Parametro `?dopo=<id>` per leggere solo gli eventi nuovi.
- **LOG-R05** Ritiro dalla pubblicazione: si aggiunge un evento `pubblicazione.ritirata` che indica l'`id` interessato e si cancella la riga di `contenuto_pubblico` (contenuto e sale; la cancellazione è l'unica ammessa e si fa solo con questo evento). Da quel momento la riga del log mostra solo `id`, `seq`, `foglia`, `sha256` e `"ritirato": true`. La catena resta verificabile da terzi, perché usa la foglia; il contenuto non è più ricostruibile, nemmeno da noi. Copie già scaricate: vedi i casi limite del § 3.
- **LOG-R06** `log.chiusura_giorno` vale **per campagna**: un giorno (Europe/Rome) senza eventi della campagna non produce nulla; ogni giorno con eventi termina con una riga `log.chiusura_giorno` che contiene l'ultimo hash della catena di quella campagna (ancora utile per terzi che lo archiviano).

**Esempio di riga JSONL**
```json
{"id":10452,"ts":"2027-02-03T09:14:07Z","pratica":"01JK7Q…","ente":"c_h501","tipo":"pec.consegna","stato":"consegnata","sha256_documento":"9f2c…","sale":"5be1…","foglia":"0c4d…","sha256":"a71e…"}
```

**Criterio di accettazione.** Con il log scaricato e lo script, la catena di 50.000 eventi si verifica in meno di 1 minuto; modificando un byte di un evento lo script indica l'`id` esatto; un evento ritirato (solo foglia) non interrompe la verifica.

## 5. Download e open data

- **DL-R01** Per ogni campagna pubblica: `pratiche.csv` (una riga per pratica: ente, codice IPA, regione, stato, esito, date di invio/consegna/risposta, giorni), `log.jsonl`, `documenti/` (file pubblicati, nome = sha256), `manifest.json` (elenco file con sha256 e dimensione).
- **DL-R02** Esportazione completa notturna (job huey) in **ZIP** con **solo CSV e JSONL**; niente Parquet (eviterebbe `pyarrow`, dipendenza pesante: chi lo vuole lo ottiene con DuckDB). I file datati non si sovrascrivono (`pratiche-2027-02-03.csv`), salvo il ritiro (casi limite del § 3).
- **DL-R03** Licenza dei dati pubblicati: proposta **CC BY 4.0** [decisione di Fabio]. Il regime di riuso dei documenti ottenuti dagli enti con l'accesso generalizzato è tutto [da verificare con la revisione legale: linee guida ANAC 1309/2016, d.lgs. 36/2006, limiti dell'art. 7-bis d.lgs. 33/2013 sui dati personali].
- **DL-R04** Le API pubbliche (specifica § 9) danno gli stessi dati in JSON; download e API usano la stessa query, per non divergere.
- **DL-R05** Nessun file scaricabile contiene CF, indirizzi o documenti d'identità del richiedente persona fisica, né dati personali di terzi (dipendenti, controinteressati) nei documenti degli enti. Il controllo usa lo stesso riconoscitore della sezione 05/07 (regole + Presidio) sulla stessa estrazione testo, **OCR compreso** per gli scansionati: nessun secondo motore.
- **DL-R06** Istantanea pubblica (decisioni di Fabio del 13/12/2026, comune ai progetti, e del 14/12/2026 per ACO, #24): `aco istantanea esporta --out CARTELLA` scrive la **sola proiezione pubblica** dell'istanza con le stesse letture dell'API pubblica (DL-R04, `aco/api/istantanea.py`), mai la cartella dati. Formato `aco.istantanea-pubblica/1`: `campagne.json`, `registro.jsonl` (registro pubblico), `categorie/<codice>.json` (17 CAT-R07), `LEGGIMI.md`, `manifest.json` (sha256 e dimensione di ogni file) e, per ogni campagna pubblica uscita dalla bozza, `campagna.json`, `pratiche.csv` e `pratiche.jsonl` (DL-R01, senza richiedente), `log.jsonl` (eventi pubblici), `statistiche.json`, `kpi.json` (solo aggregati, 20 ANR-R33), `documenti.csv` e `documenti/<sha256>` (solo le copie oscurate pubblicate dopo la revisione umana, lo stesso filtro della pagina pubblica, 15).
- **DL-R07** Pubblicazione settimanale: `tools/release/weekly_snapshot.sh` (cron della domenica) esporta l'istantanea in `pubblicazione/dati`, aggiunge il repository come bundle git in `pubblicazione/git` e la pubblica con lo strumento comune degli altri progetti (`tools/release/snapshot.py`, configurazione `pipeline/snapshot.json`): pacchetti `tar.zst` deterministici deduplicati per sha256, verifica, 3 settimane tenute, `SNAPSHOTS.md` su GitHub con i comandi di replica (`pipeline/replica.sh`). Sotto 25 GB liberi non si fa.
- **DL-R08** Controllo bloccante prima di pubblicare (`aco istantanea controlla`, eseguito anche da `esporta`): nessun file fuori dall'elenco di DL-R06; nessun documento che non sia una copia oscurata pubblicata (nome = sha256 del contenuto); nessuna stringa riservata letta dal database (codici fiscali e dati personali dei richiedenti, nome e caselle PEC delle persone fisiche, password e utenze delle caselle, segreti dei webhook, impronte dei token, email degli utenti, identificativi esterni e codici delle campagne non pubbliche, codici di pratiche non pubbliche, chiavi private). Le stringhe riservate restano in memoria; l'errore indica il file e la posizione, mai la stringa. Se il controllo fallisce non si pubblica nulla quella settimana.
- **DL-R09** Ritiro (LOG-R05) e istantanee: un file ritirato non compare più nelle istantanee successive; le settimane già pubblicate che lo contengono si cancellano dallo store insieme ai pacchetti non più referenziati [da attuare con il primo ritiro reale]. Le caselle PEC di invio di un richiedente **persona giuridica** compaiono negli eventi pubblici di creazione della campagna (come nell'API pubblica); quelle di una persona fisica bloccano il controllo di DL-R08 [da decidere con Fabio se toglierle dagli eventi pubblici].

## 6. Telegram

Libreria: **`httpx` diretto sulla Bot API** (11 § 2, extra `[telegram]`, nessun pacchetto nuovo), con limite di frequenza nostro minimo (coda huey, 1 messaggio/s per chat [da verificare sui limiti della Bot API]). python-telegram-bot scartato perché sovradimensionato (11). Testo precedente, per memoria: python-telegram-bot con `AIORateLimiter` per rispettare i limiti e gestire i `RetryAfter`. Processo separato (`servizio bot`, gestito da systemd) che legge `evento` con un cursore (`id > ultimo_id`, salvato nella tabella `cursore`): nessun canale da huey, una sola fonte.

### 6.0 Canale di sviluppo (attivo dal 1/12/2026)

Prima delle campagne pubbliche il bot `@AccessoCivicoOnlineBot` scrive solo nel gruppo Telegram del progetto: una **sintesi AI dello sviluppo** (commit e issue dall'ultima sintesi, riassunti in italiano semplice da un modello, link costruiti dal codice e mai dal modello) tre volte al giorno, alle 9:07, 13:07 e 19:07, solo se c'è qualcosa di nuovo (`strumenti/sintesi_telegram.py`, cron sul server del progetto); i rilasci arrivano dal workflow `telegram.yml`. Non è una funzione della piattaforma e non tocca dati di pratiche: i requisiti TG-R qui sotto valgono per le campagne pubbliche (fase 7 della roadmap).

### 6.1 Bot pubblico

- **TG-R01** Un bot per istanza, con **un canale Telegram per campagna pubblica** (o un canale unico con hashtag `#<slug>`, scelta per istanza). Il bot pubblica solo ciò che è in `pubblico_json`. Un bot non può creare canali: alla creazione della campagna una persona crea il canale a mano, aggiunge il bot come amministratore e registra l'id del canale; la prova a secco (sezione 04) controlla che il bot sia amministratore del canale.
- **TG-R02** Eventi «notevoli» pubblicati subito: avvio della campagna, primo documento ricevuto, ogni diniego, riesame inviato, campagna sospesa (es. per anomalie PEC, sezione 04), chiusura. Gli eventi di routine (accettazione, consegna) **non** vanno nel canale, solo nei riepiloghi.
- **TG-R03** Riepilogo **quotidiano** alle 18:00 (Europe/Rome) e **settimanale** il lunedì alle 09:00, solo se ci sono variazioni. Se la campagna è sospesa quel giorno, il riepilogo si invia comunque, con il motivo della sospensione. Esempio:
  ```
  #foia-contratti-cloud-2027 — 3/2/2027
  Inviate oggi 340 (tot. 2.400) · consegnate 338
  Risposte nuove 41: 18 accolte, 9 parziali, 6 non detenuto, 8 dinieghi
  Scadono nei prossimi 7 giorni: 540
  Dashboard: https://…/campagne/foia-contratti-cloud-2027/
  ```
- **TG-R04** Limite di frequenza: massimo 20 messaggi/ora per canale; oltre, gli eventi notevoli si accorpano nel messaggio successivo («e altri 12 dinieghi»). Telegram impone limiti propri: la FAQ indicava circa 30 messaggi/s in totale e circa 20 messaggi/min per gruppo [da verificare: valori attuali]; il nostro limite è molto più prudente. I `RetryAfter` si gestiscono con `AIORateLimiter` (non è automatico senza).
- **TG-R05** Nessun nome di persona fisica nei messaggi pubblici; gli enti si citano per denominazione IndicePA.
- **TG-R06** Il bot pubblico non accetta comandi che rivelino dati non pubblici; risponde a `/campagne`, `/stato <slug>`, `/ente <codice_ipa>` con gli stessi dati delle pagine pubbliche. I bot non ricevono comandi nei canali: i comandi funzionano solo in chat privata o nei gruppi. Limite di frequenza per utente sui comandi, uguale a quello delle API pubbliche (sezione 07).

### 6.2 Notifiche personali

- **NOT-R01** Collegamento dell'account con il deep-link standard: l'interfaccia web mostra `https://t.me/<bot>?start=<token>`, con `token = secrets.token_urlsafe(32)` (43 caratteri, entro il limite di 64), monouso, valido 15 minuti; il bot riceve `/start <token>`, lo confronta a tempo costante (`hmac.compare_digest`) e salva `chat_id`. Niente `/collega` con codice scritto a mano. `/scollega` cancella il collegamento. Un `chat_id` è legato a un solo utente.
- **NOT-R02** Canali: Telegram e email (Django `send_mail`, SMTP ordinario, **non** PEC: le notifiche non sono comunicazioni con gli enti).
- **NOT-R03** Eventi notificabili e frequenza predefinita:

| evento | destinatari | predefinito |
|---|---|---|
| risposta ricevuta su una mia pratica | utente proprietario | subito |
| scadenza dell'ente fra 3 giorni / scaduta | proprietario | quotidiano |
| scadenza **nostra** (riesame, TAR) fra 7, 3, 1 giorni | proprietario, revisore legale | subito |
| elemento nuovo in coda di revisione | revisori del ruolo | quotidiano |
| anomalia PEC (non accettazione, mancata consegna, nessuna ricevuta in 24 h) | proprietario della campagna | subito |
| campagna sospesa in automatico | proprietario della campagna, amministratori | subito |
| proposta di segnalazione ANAC pronta | revisore legale | subito (mai invio automatico) |
| errore di sistema (casella PEC non raggiungibile, LLM non disponibile) | amministratori | subito |

- **NOT-R04** Riepilogo quotidiano personale alle 08:00 e settimanale il lunedì: raccoglie gli eventi con frequenza `quotidiano`/`settimanale`; non si invia se vuoto.
- **NOT-R05** Ore silenziose configurabili (predefinito 22:00-07:00): gli eventi `subito` non urgenti slittano; le scadenze **nostre** a 1 giorno e le sospensioni di campagna passano comunque. Le anomalie PEC slittano alle 07:00 (gli invii avvengono solo in orario di lavoro, quindi il caso è raro).
- **NOT-R06** Idempotenza e riconciliazione: prima di inviare si inserisce `(evento_id, destinazione)` con `esito='in_invio'`; se il vincolo fallisce, non si reinvia. Dopo l'invio `esito` passa a `inviata` o `errore`. All'avvio (e ogni 5 minuti) si riconciliano le righe `in_invio` da più di 10 minuti: le **critiche** (scadenze nostre, sospensioni, anomalie PEC, errori di sistema) si reinviano (meglio un doppione che una scadenza persa); le altre passano a `errore` senza reinvio e compaiono nel cruscotto amministratori.
- **NOT-R07** Telegram: le chat con i bot non hanno cifratura end-to-end, quindi le notifiche personali Telegram contengono solo l'id della pratica, il tipo di evento e il link all'interfaccia autenticata, nessun contenuto. Le email possono contenere dati della pratica, ma mai il documento d'identità né le credenziali PEC. Conservazione: `chat_id`, righe di `consegna_notifica` e iscrizioni si cancellano quando l'utente viene rimosso; i tempi si indicano nell'informativa [da verificare: tempi con la revisione legale].
- **NOT-R08** Webhook per i sistemi esterni (es. analisi-spesa-ict) sono definiti nella sezione API; qui si riusa lo stesso flusso di eventi.

**Casi limite.** Utente che blocca il bot: l'errore `Forbidden` scollega la chat e notifica per email. Mille risposte arrivate in un'ora sulla stessa campagna: per il proprietario della campagna si invia un unico messaggio aggregato ogni 15 minuti.

## 7. Fasi

| fase | cosa è attivo | criterio per passare oltre |
|---|---|---|
| **F0 sviluppo** | bot di sviluppo (token separato), notifiche solo agli sviluppatori su eventi di test e errori; nessuna pagina pubblica indicizzabile (`noindex`) | test end-to-end su caselle PEC di prova verdi |
| **F1 prima campagna pilota** | pagine pubbliche e log della sola campagna pilota; canale Telegram pubblico; notifiche personali ai proprietari delle campagne | 2 settimane senza invii duplicati; a fine F1, revisione a campione di N documenti pubblicati [proposta per Fabio: N = 50] fatta da una persona diversa dal proprietario della campagna, con zero rilievi |
| **F2 campagne** | tutte le campagne pubbliche, riepiloghi, API pubbliche, download | decisione di Fabio |

- **FAS-R01** La fase è un'impostazione dell'istanza (`FASE=F0|F1|F2`); in F0 il bot pubblico rifiuta di pubblicare su canali non marcati «test».

## 8. Interfaccia web per operatori

Server-rendered con Django + template Bootstrap Italia; **htmx** per le azioni senza ricaricare la pagina [da verificare: se serve davvero o bastano form normali]. L'**admin di Django** copre le anagrafiche (enti, template, caselle, utenti); le schermate qui sotto sono le sole fatte su misura.

### 8.0 Aspetto, usabilità e accessibilità (richiesta di Fabio del 15/12/2026, #29)

L'interfaccia segue il design kit di **Bootstrap Italia** (Designers Italia) e le sue linee guida. È pensata per computer e telefono e per i requisiti di accessibilità WCAG 2.1 AA.

- **OPS-R30** Bootstrap Italia 2.18.3 completo è **servito dalla piattaforma** (`aco/web/static/`, `aco.web.statici`, cache di una settimana, URL con la versione): CSS, icone SVG, font Titillium Web e Roboto Mono. Il foglio di stile di ACO (`aco.css`) ha nell'URL l'impronta del contenuto. Nessun CDN, come chiede PUB-R09: la decisione aperta D-20 si chiude così. `ACO_CSS_URL` resta per sostituire il foglio di Bootstrap Italia.
- **OPS-R31** Impaginazione:
  - su computer: testata con marchio e utente, menu laterale con icone e contatori (pratiche, campagne, da rivedere);
  - su telefono: menu orizzontale scorrevole;
  - sempre: percorso (breadcrumb), intestazione di pagina con azioni e piede.

  Funziona senza JavaScript (PUB-R09).
- **OPS-R32** Stati, esiti, tipi di revisione e di scadenza ed eventi **non compaiono mai come codice interno** (`riesame_da_decidere`): li mostrano badge con **etichetta leggibile, icona e colore**. Il colore non è mai l'unica informazione (WCAG 1.4.1). Tabella unica in `aco.web.templatetags.aco_ui`.
- **OPS-R33** Dati in forma visiva:
  - cruscotto con numeri chiave (pratiche aperte, in attesa dell'ente, da rivedere, quota di esiti positivi);
  - barra impilata degli stati nell'ordine del ciclo di vita, con legenda, numeri e percentuali;
  - barre degli esiti, prossime scadenze, revisioni per tipo, campagne recenti con avanzamento, attività recente, caselle PEC;
  - per ogni campagna: numeri chiave, passi di preparazione, avanzamento, esiti, limiti, capacità residua delle caselle, KPI;
  - pratica con stato, prossimo termine, dati, scadenze, conversazione e cronologia.

  Ogni grafico ha l'equivalente testuale (`role="img"` con descrizione, legenda con numeri).
- **OPS-R34** Filtri dell'elenco delle pratiche con **elenchi veri**: stato ed esito con le etichette leggibili, campagna per titolo, ricerca per ente, codice IPA o codice della pratica; filtri attivi mostrati come chip; paginazione numerata. Niente segnaposto inventati: i campi hanno etichette e testi di aiuto (`aria-describedby`).
- **OPS-R35** Moduli: le classi di Bootstrap Italia sono applicate dal filtro `widget_bi`, con `aria-invalid` sugli errori. Le azioni della pratica (invio, riformulazione, difensore civico, ANAC, ripiego) sono riquadri con titolo e icona; le conferme restano caselle esplicite.
- **OPS-R36** Accessibilità verificata da axe-core nei test nel browser, su computer e telefono, senza violazioni serie o critiche. Riguarda contrasto ≥ 4,5:1, regioni scorrevoli raggiungibili con la tastiera, valori ARIA validi, un solo `h1` per pagina e niente scorrimento orizzontale della pagina su telefono.

### 8.1 Code di revisione

| coda | origine | chi | azioni |
|---|---|---|---|
| `classificazione` | LLM con confidenza bassa o disaccordo (sezione 05) | proprietario della campagna | conferma / correggi stato ed esito |
| `pubblicazione` | documento o risposta prima della pubblicazione (oscuramento) | proprietario della campagna | pubblica / oscura area / tieni privato |
| `anomalie_pec` | non accettazione, mancata consegna, nessuna ricevuta | proprietario della campagna | riprova (rispettando il limite di 1 richiesta ogni N giorni per ente; la PEC non partita ha già consumato lo slot, D-07), cambia PEC da IndicePA, chiudi |
| `bozze_legali` | sollecito, riesame, istanza al potere sostitutivo | revisore legale | approva / modifica / rifiuta |
| `segnalazioni_anac` | proposte (specifica § 10.2) | revisore legale | approva con nome e motivazione / scarta |
| `mappatura_enti` | ufficio accesso civico incerto (sezione 06) | proprietario della campagna | conferma indirizzo |

- **OPS-R01** Ogni elemento ha: pratica, ente, motivo dell'ingresso in coda, proposta (se c'è), evidenze (messaggio originale, allegati, sha256), età in coda. Ordinamento predefinito per **scadenza più vicina**, poi età.
- **OPS-R02** Presa in carico: chi apre un elemento lo blocca per 30 minuti (`preso_da`, `preso_il` in `elemento_revisione`); gli altri lo vedono come occupato. Evita doppie decisioni. `elemento_revisione` è stato mutabile, eccezione dichiarata al principio 1: ogni decisione genera comunque un evento (OPS-R03).
- **OPS-R03** Ogni decisione crea un evento con `deciso_da` e motivazione (obbligatoria per correzioni, rifiuti, segnalazioni ANAC). Nessuna decisione si cancella; si corregge con una nuova decisione.
- **OPS-R04** Le code `segnalazioni_anac`, `pubblicazione` e `bozze_legali` non hanno azioni di massa; `segnalazioni_anac` nemmeno scorciatoie da tastiera per «approva»: un elemento alla volta, con conferma esplicita. Approvare una segnalazione ANAC **non** la invia: l'invio è un'azione manuale separata, fatta da una persona fuori dalla piattaforma e registrata (`inviata_a_mano`, `inviata_da`, `inviata_il`). Nessun task huey né endpoint API invia segnalazioni.
- **OPS-R05** Le code `classificazione`, `anomalie_pec` e `mappatura_enti` permettono azioni di massa su selezione filtrata, con anteprima del numero e un evento per pratica. La confidenza dichiarata dall'LLM non è calibrata: per le `classificazione` in blocco, prima di confermare si revisiona a mano un campione (es. il 5 %, almeno 5 elementi); se il campione ha errori, niente conferma in blocco.
- **OPS-R06** Scorciatoie da tastiera nella coda `classificazione` (j/k per scorrere, numeri per l'esito) per smaltire volumi alti.
- **OPS-R07** Ruoli: solo `utente` e `amministratore` (decisione E, 07 § 5.2). Ogni utente vede e decide le code delle **proprie** campagne (ne fa anche la revisione legale, come attività); l'amministratore vede tutte le code. Qualunque utente può creare campagne pubbliche (D-11). Nelle campagne il riesame per mancata risposta si decide in blocco (D-05, 03 WF-R09).
- **OPS-R08** Cruscotto del proprietario della campagna: numero di elementi per coda, i più vecchi, scadenze **nostre** nei prossimi 7 giorni, stato delle caselle PEC, uso del limite per ente (enti contattati negli ultimi N giorni, `giorni_fra_richieste_per_ente`, predefinito 7).

**Esempio.** Arriva una risposta del Comune X con un PDF; l'LLM la classifica «parziale» con confidenza 0,55. Entra in `classificazione`; il proprietario della campagna apre, legge il PDF accanto alla proposta, corregge in «rifiutata», scrive «diniego motivato con art. 5-bis c. 2 lett. c». La pratica passa a esito `rifiutata`, nasce in `bozze_legali` la bozza del riesame, l'utente riceve la notifica «scadenza riesame consigliata il …».

### 8.3 Scambi della pratica (decisione D-32 di Fabio del 9/12/2026)

Dalla ricezione il software collega alla pratica sia le email e le PEC in quanto tali sia i **documenti** che contengono. La pagina della pratica (`/io/pratiche/<codice>/`, sezione «Scambi con l'ente») e l'API (`GET /api/v1/pratiche/{codice}/scambi`, formato `aco.scambi/1`) leggono la stessa struttura (`aco.risposte.scambi`).

- **OPS-R20** **Conversazione**: ogni messaggio della pratica, in uscita (richiesta, sollecito, riesame, istanza al potere sostitutivo, …) e in entrata (messaggi dell'ente, posta ordinaria, messaggi non riconosciuti collegati), in **ordine cronologico** (data di invio o di ricezione; quelli non ancora partiti in fondo), ciascuno con mittente, destinatario, data, oggetto e, per quelli in uscita, lo stato di consegna in parole («consegnato all'ente il …»). La direzione si legge nel titolo («Inviato» / «Ricevuto»), non solo nel colore.
- **OPS-R21** **Corpo in testo semplice leggibile**: il `text/plain` se c'è, altrimenti l'HTML ridotto a testo (mai markup, script o stili dell'ente nella pagina: tutto è testo con l'escape di Django). Le **citazioni** dei messaggi precedenti («Il giorno … ha scritto:», «-----Messaggio originale-----», intestazioni Da/Inviato di Outlook, righe «>») e la **coda** (firma email dopo «-- », avvertenze di riservatezza e privacy, «prima di stampare») sono **ripiegate** in un `<details>` che si apre con la tastiera. Regole conservative in `aco.risposte.corpo`: nel dubbio la riga resta nel testo, e il testo non resta mai vuoto per colpa delle regole.
- **OPS-R22** **Allegati separati dal corpo**, come elenco: nome (link di scaricamento), tipo in parole (PDF, Documento Word, Archivio ZIP, Email allegata, …), dimensione, data del messaggio, pagine, e **anteprima del testo** ripiegata (primi 3.000 caratteri). Un file senza testo dice perché in parole («è una scansione: il testo non è stato estratto», «protetto da password», …). Lo scaricamento risponde sempre come `attachment` con `X-Content-Type-Options: nosniff`, `Content-Security-Policy: sandbox` e `Cache-Control: private, no-store`: un HTML o un SVG dell'ente non gira mai nell'origine dell'applicazione. Gli allegati **in uscita** (contengono firma autografa e documento d'identità) si aprono e si scaricano solo dal titolare; chi vede la pratica senza esserne titolare ne vede solo i nomi.
- **OPS-R23** **Contenitori ad albero**: ZIP ed email allegate (`.eml`) sono nodi con il loro contenuto, cartelle comprese; ogni file si scarica da solo e si scarica anche il contenitore originale. Le **firme digitali sono rumore tecnico** (02 § 8): un `.p7m` non compare, al suo posto c'è il documento interno col nome senza `.p7m`; `smime.p7s`, `.p7s` staccate, `daticert.xml`, `postacert.eml` e la busta di trasporto non compaiono mai; nessuno stato «firma verificata/non verificata».
- **OPS-R24** **Scheda di ogni file** (anche dentro i contenitori), dai metadati estratti dall'LLM (20 ANR-R08): che cos'è in parole semplici (nel titolo del riquadro), tipo di documento, titolo, ente o autore, data, protocollo, CIG, voci della richiesta, se soddisfa la richiesta o il ripiego, sintesi, citazioni, fonte e confidenza, controlli falliti, e i **campi dello schema di estrazione** della campagna (20 § 4.2) in una tabella. Senza scheda dell'LLM si mostra la classificazione del documento fatta dall'interpretazione (20 ANR-R07). Il modulo «Correggi la scheda» (che cos'è, titolo, autore, data, protocollo, soddisfa, sintesi, nota) registra una correzione umana (20 ANR-R09b).
- **OPS-R25** **Accessibilità** (WCAG 2.1 AA, PUB-R08): un solo `h1`, titoli in ordine (`h2` sezione, `h3` messaggio, `h4` allegati), ogni messaggio in un `article` con nome, liste annidate per l'albero, etichette per ogni campo con `id` univoci, testo nascosto per i lettori di schermo dove il nome del file serve a distinguere riquadri e pulsanti, contrasto ≥ 4,5:1, aree scorrevoli raggiungibili con la tastiera, nessuno scorrimento orizzontale al telefono. Collaudo con axe-core in Chromium su computer e telefono con tutti i riquadri aperti (`tests/test_browser.py`).

**Esempio.** Il Comune risponde con una PEC in HTML che cita la nostra richiesta, una firma email e una nota sulla privacy, e allega `contratto.pdf.p7m` e `atti.zip` (con `atti/determina.pdf.p7m` e `offerta.txt`). La pagina mostra prima la nostra richiesta (consegnata il 2/3), poi il messaggio dell'ente con due righe di testo, «Mostra il messaggio citato» e «Mostra firma e avvertenze in calce» chiusi; negli allegati `contratto.pdf` (PDF, 182 kB) con la scheda «Che cos'è: Contratto per il servizio di posta elettronica in cloud», poi `atti.zip` con la cartella `atti/` e `determina.pdf`, e `offerta.txt`. Nessuna traccia di `.p7m`.

### 8.2 Casi limite

- Due operatori decidono insieme nonostante il blocco (blocco scaduto): vince la prima transazione (`UPDATE elemento_revisione SET versione = versione + 1, … WHERE id = ? AND versione = ?`), il secondo riceve «elemento già deciso, ricarica».
- Correzione di un esito già pubblicato: nuovo evento pubblico `esito.corretto` con il valore precedente e il nuovo.
- Utente sospeso dall'amministratore con elementi presi: i blocchi decadono subito.

## 9. Criteri di accettazione

1. Un evento inserito in `evento` compare nella dashboard entro 5 minuti, nel log JSONL subito, nel canale Telegram (se notevole) entro 1 minuto, salvo superamento del limite di TG-R04: in quel caso compare nel primo messaggio accorpato, entro 60 minuti.
2. Un `UPDATE` o `DELETE` su `evento` e `log_pubblico` fallisce (test automatico). Un `pubblico_json` con un campo fuori da LOG-R03 è rifiutato.
3. Una pratica privata risponde 404 su pagina, log, API e download (test su tutti e quattro).
4. Uccidendo il servizio bot fra l'inserimento in `consegna_notifica` e l'invio: al riavvio la notifica critica viene reinviata e quella non critica risulta `errore` nel cruscotto; nessuna notifica già `inviata` arriva due volte.
5. Lo script di verifica del log rileva un byte modificato e verifica la catena anche con eventi ritirati (solo foglia).
6. Nessun CF nel testo estratto, OCR compreso, dei file pubblici (stesso riconoscitore di DL-R05).
7. Una segnalazione ANAC non può passare a «approvata» senza `approvato_da` e motivazione (`CHECK (stato <> 'approvata' OR (approvato_da IS NOT NULL AND motivazione <> ''))`); l'interfaccia non offre azioni di massa sulle code `segnalazioni_anac`, `pubblicazione`, `bozze_legali`; un test verifica che nessun task huey né endpoint API invii una segnalazione.
8. Zero violazioni rilevate da axe-core (tramite pa11y-ci) sulle pagine pubbliche, più la verifica manuale da tastiera e con screen reader di ogni modello di pagina prima di F1 (PUB-R08).
10. La dashboard senza cache risponde in meno di 2 s su 50.000 pratiche (PUB-R04).
11. Ogni pagina e la risposta a `/start` riportano il link al sorgente con il commit in esecuzione (PUB-R10).
9. In fase F0 nessun messaggio arriva a canali non di test.

## 10. Librerie

| bisogno | libreria |
|---|---|
| pagine, auth, admin, ruoli | Django |
| API, OpenAPI | django-ninja |
| tabelle paginate e filtri | django-tables2, django-filter [da verificare: non sono nel conteggio di 11 § 3; in alternativa `Paginator` di Django] |
| feed Atom | `django.contrib.syndication` |
| grafici | Chart.js, serviti in locale (`collectstatic`), versione fissata nel lock |
| interazioni leggere | htmx [da verificare] |
| job periodici (riepiloghi, esportazioni) | huey (SqliteHuey, `@periodic_task`) |
| Telegram | `httpx` diretto sulla Bot API (11), extra `[telegram]` |
| validazione di `pubblico_json` | pydantic (`extra="forbid"`) |
| accessibilità in CI | pa11y-ci con runner axe-core |
| tema | Bootstrap Italia |

## Registro delle revisioni

**0.2 (1/12/2026).** Accolte tutte le correzioni della revisione, con questi adattamenti:
- Catena hash: tabella `log_pubblico` per campagna, catena sulle foglie; sale e contenuto spostati in `contenuto_pubblico`, l'unica tabella da cui si cancella (solo con `pubblicazione.ritirata`), perché i trigger su `evento` vietano qualunque UPDATE. Tolta la frase «ridotto a».
- SCH-R03 (motivo generico «slot per ente non disponibile» nel log pubblico, per non rivelare richieste private): la correzione riguarda la sezione 04, non questo file; da applicare lì o da decidere con Fabio.
- Nessuna correzione scartata come infondata. Restano [da verificare]: limiti della Bot API, computo esatto di decorrenza (CAD) e sospensione per controinteressati, regime di riuso dei documenti degli enti, tempi di conservazione, quota WCAG coperta dai test automatici.


**0.11 (15/12/2026).** Nuovo § 3.1 (PUB-R63..R72, #30), richiesta di Fabio: robots, sitemap dinamiche, llms.txt, meta tag e Open Graph, immagini di anteprima generate, JSON-LD, tag di verifica dei motori, pagine pubbliche dell'ente e del documento, pagina d'accesso come porta della piattaforma; i dati della demo non si indicizzano (16 DEMO-R14).

**0.10 (15/12/2026).** § 8.0 (OPS-R30..R36, #29): interfaccia rifatta con Bootstrap Italia 2.18.3 servito dalla piattaforma, badge leggibili per stati ed esiti, cruscotto e campagne con dati visivi, filtri con elenchi, accessibilità verificata con axe-core; D-20 chiusa.

**0.9 (14/12/2026).** Istantanea pubblica settimanale (DL-R06..R09, #24): proiezione pubblica con le letture dell'API pubblica, controllo bloccante con le stringhe riservate dal database, pubblicazione con lo strumento comune degli altri progetti e `SNAPSHOTS.md`. Decisioni di Fabio del 13/12/2026 (istantanea settimanale in ogni progetto) e del 14/12/2026 (per ACO solo le campagne pubbliche; cron settimanale).

**0.8 (9/12/2026).** Lacune emerse dalla demo (#21), § 11: code web per le revisioni di ogni tipo, per la pubblicazione con oscuramento (coda `pubblicazione` di § 8.1) e per le estrazioni campo per campo; riquadri della pratica per T08, T16, T25, T26 e T27; pagina pubblica della pratica con i documenti oscurati pubblicati dopo la revisione (`/pratiche/<codice>/documenti/<id>/`, solo la copia oscurata, nome rinominato).

**0.7 (9/12/2026).** Decisione D-32 di Fabio (#20): nuova § 8.3 «Scambi della pratica» (OPS-R20-R25): conversazione cronologica con corpo in testo semplice, citazioni e firme email ripiegate, allegati separati con anteprima, contenitori ad albero, scheda dei metadati di ogni file con correzione umana, firme digitali mai mostrate, accessibilità collaudata con axe-core; § 11 aggiornato.

**0.6 (2/12/2026).** § 6.0: canale di sviluppo con la sintesi AI (commit e issue) al posto delle notifiche per commit.

### 0.3 (1/12/2026) — allineamento fra sezioni

Nomi delle tabelle al singolare (convenzione di 01 § 1): `evento` (non più ridefinita qui), `contenuto_pubblico`, `iscrizione_notifica`, `collegamento_telegram`, `consegna_notifica`, `cursore`, `elemento_revisione`; segnalazioni ANAC con approvazione del proprietario (03 WF-R40, decisione E); `operatore_campagna` tolto (solo `utente` e `amministratore`); Chart.js come unica libreria dei grafici; indicatori da `statistica_campagna` (10 § 8). La coda `bozze_legali` resta senza azioni di massa, tranne il riesame in blocco su template già approvato (03 WF-R09, proposta D-05).

## Allineamento alle decisioni del 1/12/2026

Decisioni di Fabio del 1/12/2026 (`DECISIONI.md`): costruzione da zero con design nostro ([perché](../perche-da-zero.md)), riuso massimo di librerie ([11](11-componenti-riusati.md)), uso anche locale e leggero ([12](12-locale-desktop.md)), interfaccia MCP ([13](13-mcp.md)), firma autografa in immagine ([14](14-firma-autografa.md)). In caso di conflitto sulle **librerie** vale la 11; sulla **modalità locale** la 12; su **MCP** la 13; sulla **firma** la 14.

- **PUB-R60.** Le pagine pubbliche, il log pubblico e Telegram esistono solo in **modalità server**; in locale l'interfaccia è privata, su `127.0.0.1` (12 LOC-R31).
- **PUB-R61.** Le versioni pubbliche dei PDF non contengono mai la firma autografa né i dati personali (14 § 3.7); l'evento `firma_apposta` è privato e non entra in `log_pubblico`.
- **PUB-R62.** Le stesse informazioni pubbliche sono leggibili via MCP pubblico in sola lettura (13 § 6.1).
- **UI-R60.** Nel profilo del richiedente c'è la pagina **Firma** (`/io/richiedenti/<id>/firma/`): caricamento della foto, anteprima ritagliata, conferma, revoca (14 § 3.1-3.3, 10 PRF-R04).

**Ruoli (decisione E del 1/12/2026).** Esistono solo `utente` e `amministratore` (01 § 2, 07 § 5.2). Dove questa sezione nomina `operatore` si legge **proprietario della campagna** (chi l'ha creata) o, fuori dalle campagne, il titolare della pratica; dove nomina `revisore_legale` si legge **proprietario della campagna** (approvazione di template, riesami e segnalazione ANAC).

**Revisione 1/12/2026 (D, E — ruoli).** OPS-R07 a due ruoli; code e notifiche al proprietario della campagna; limite per ente a parametro unico N giorni (D-01), slot non partito consumato (D-07), riesame in blocco (D-05).

## 11. Implementazione M5 (codice in `src/aco/web/`)

**0.3 (2/12/2026).** Interfaccia web con template Django (nessuna libreria nuova: `django.contrib.auth`, `sessions`, `messages`, `forms`, `Paginator`), italiano, mobile first; Bootstrap Italia 2.8.8 da CDN come il sito, sostituibile con `ACO_CSS_URL` per servirlo in locale (PUB-R09 chiede niente CDN: **da decidere**, vedi indice § 6). Logica solo nei servizi già usati da CLI e API.

- **Login semplice**, niente 2FA: account Django con username = email, collegato a `utente` per email; il primo account si crea dalla procedura guidata ed è amministratore; gli altri con `aco createsuperuser` o `crea_account`.
- **Procedura guidata** `/benvenuto/` (12 § 3): account, anagrafica, persona giuridica e rapporto (facoltativa, delega in archivio privato), casella PEC con prova (solo login SMTP e IMAP, PEC-R07), documento d'identità (blob privato), firma da foto o generata con **anteprima animata** (rivelazione da sinistra a destra in CSS, spenta con `prefers-reduced-motion`; PNG servito solo alla sessione, `no-store`, foto temporanea cancellata alla conferma, FIR-R07) e avvertenza FIR-R27, parametro `giorni_fra_richieste_per_ente` (minimo 7) con la spiegazione «per non dare noia all'ente». Il passo corrente si ricava dai dati: si riprende dove ci si era fermati.
- **Pratiche** `/io/pratiche/`: elenco filtrabile e paginato, creazione in bozza, dettaglio con scadenze, messaggi e cronologia degli eventi, anteprima PDF (`seguiti.anteprima`), **invio con conferma**: casella da spuntare e approvazione sullo sha256 mostrato (T01), poi accodamento (T02); parte solo con lo scheduler.
- **Campagne** `/io/campagne/`: creazione, righe da CSV (testo o file), prova a secco, approvazione con conferma (`mezzo="web"`, API-R22), avvio, sospensione e ripresa con nota, avanzamento per stato ed esito, **riesame in blocco** dei silenzi con selezione e conferma (D-05).
- **Scambi della pratica** (0.7, § 8.3): la tabella «Messaggi» della pagina della pratica è sostituita dalla conversazione con allegati ad albero e schede (`templates/web/_scambi.html`, `_nodo.html`); scaricamento `/io/pratiche/<codice>/messaggi/<id>/file/<n>/`, correzione della scheda `…/file/<n>/scheda/` (POST); test `tests/test_scambi.py` e `tests/test_browser.py::test_scambi_della_pratica_accessibili`.
- **Coda di revisione** `/io/revisioni/`: risposte da classificare (`registro.da_classificare`), testo oscurato, proposta con citazioni, conferma o correzione con motivo obbligatorio (OPS-R03) via `interpreta.conferma`; elenco delle altre revisioni aperte.
- **Code nate dalla demo** (0.8, #21): `/io/revisioni/altre/<id>/` per le revisioni che non sono interpretazioni (posta da smistare o collegata in modo debole: collega a una pratica o «estraneo»; ricevuta orfana: estranea o collegata al Message-ID; anomalie PEC, scadenze, segnalazioni ANAC preparate: decisione e nota), con i servizi di `aco/pec/smistamento.py` e `aco/pratiche/revisioni.py`; coda `pubblicazione` `/io/pubblicazione/` (15 § 6): originale e copia oscurata affiancati, scaricamento della copia, «pubblica» con conferma, «ripeti» con parole da oscurare in più, «non pubblicare»; nessuna azione di massa (OPS-R04); coda delle **estrazioni** `/io/estrazioni/` (20): ogni campo con valore, citazione e confidenza, correzione del valore o rimozione del campo (riga nuova, la proposta resta), conferma o scarto. Nella pagina della pratica i riquadri per T08 (correzione del destinatario), T16 (riformulazione con conferma), T25 e T26 (difensore civico, solo regioni ed enti locali) e T27 (segnalazione ANAC preparata, mai inviata).
- **Impostazioni** `/io/impostazioni/`: prova delle caselle; per l'amministratore `giorni_fra_richieste_per_ente` e **cancellazione della posta estranea, spenta di default** (decisione di Fabio: «deve diventare un settings che di default è a off»). I valori stanno in `parametro_istanza` con evento `impostazione.cambiata`; se la configurazione (`ACO_CANCELLA_POSTA_ESTRANEA`) la accende, l'interfaccia non la spegne.
- **Pagine pubbliche** solo in modalità server (PUB-R60, altrimenti 404): `/campagne/`, `/campagne/<codice>/` (conteggi per stato ed esito, pratiche paginate), `/pratiche/<codice>/` (dalla 0.8 con i documenti ricevuti pubblicati dopo la revisione umana, solo copia oscurata: `/pratiche/<codice>/documenti/<id>/`), `/registro/`; dati dalle letture dell'API pubblica, privato = 404 (PUB-R02), link al sorgente nel piè di pagina (PUB-R10).
- **Test** `tests/test_web.py` (13) con il client di Django su ogni pagina principale.

Non ancora fatto: dashboard completa di PUB-R03 (tempi di risposta, regioni, grafici Chart.js), pagina ente e `/limiti/`, log pubblico per campagna con catena (LOG), presa in carico con blocco di 30 minuti (OPS-R02), scorciatoie da tastiera (OPS-R06), code `anomalie_pec`, `bozze_legali`, `pubblicazione`, `mappatura_enti`, firma disegnata (signature_pad, FIR-R31), cursore della soglia e sfondo a scacchi (FIR-R07), verifica manuale da tastiera e screen reader (PUB-R08; axe-core in CI fatto in 0.5), `id_pubblico` casuale (oggi l'URL usa il codice della pratica, PUB-R01), commit nel link al sorgente.

**0.4 (2/12/2026), correzioni dalle revisioni di M5** (9 test nuovi):
- primo account dalla pagina `/benvenuto/` solo in modalità locale e da 127.0.0.1/::1, controllo e creazione in un'unica transazione; in modalità server si crea con `aco createsuperuser` (403 con istruzioni);
- passo «Limite per ente»: tutti leggono la spiegazione, solo l'amministratore cambia il valore (parametro d'istanza); «procedura completata» è per utente (`dati_personali.guidata_completata`), non più per istanza;
- impostazioni: se `ACO_CANCELLA_POSTA_ESTRANEA` la accende, il salvataggio da web non la scrive nel database (togliendola dalla configurazione torna spenta); i due valori si salvano in una transazione;
- righe CSV: modulo non valido, file non UTF-8 (es. cp1252 da Excel) o testo vuoto danno un messaggio, non un errore 500;
- persona giuridica rimandata con la stessa organizzazione: si aggiorna il collegamento, nessun doppione; messaggio neutro se il codice fiscale è di un altro utente;
- password della casella mai rimandata al browser (`render_value=False`); campo vuoto = password invariata;
- l'amministratore vede le pratiche di tutti, ma anteprima, PDF, approvazione e invio restano al titolare (o a chi ha creato la campagna);
- foto della firma non confermate cancellate dopo un'ora (FIR-R07);
- `ACO_ALLOWED_HOSTS` (nomi separati da virgola) per il dominio in modalità server; codice di campagna duplicato riconosciuto da `IntegrityError`.
Verificato e non cambiato: il doppio clic su «Approva e invia» è già protetto da `transita` (rilettura dello stato dentro la transazione IMMEDIATE). Resta aperto: SRI o file locali per il CSS (D-20).

**0.5 (2/12/2026), collaudo in browser e accessibilità di base** (#14):
- `tests/test_browser.py`: Playwright (Apache-2.0) con Chromium, a schermo da computer (1280×900) e da telefono (375×740, touch): accesso, pratica, coda di revisione, classificazione di un diniego **con le etichette** come farebbe una persona, download dello ZIP; le richieste del browser le serve il client di test di Django nello stesso thread (il registro eventi append-only non permette un database transazionale), il foglio di stile arriva dal CDN;
- accessibilità con axe-core (MPL-2.0, tramite `axe-playwright-python`) su accesso, cruscotto, pratiche, nuova pratica, campagne, nuova campagna, revisioni, revisione, impostazioni: **zero violazioni «critical» e «serious»**, `lang="it"`, un solo `h1`, nessuno scorrimento orizzontale sul telefono. Corrette: tabelle scorrevoli raggiungibili da tastiera (`tabindex="0"`, `role="region"`), gruppi di caselle in `fieldset` con `legend`;
- extra `[browser]` e job `browser` in CI su Linux (`playwright install --with-deps chromium`); senza l'extra il test si salta. Scostamento: axe-core via Playwright invece di pa11y-ci (stesso motore, nessun Node);
- pratica: riquadri per T14 (fine della sospensione) e T22 (parere del Garante) e link allo ZIP (10 § 10).

Ancora da fare per PUB-R08: verifica manuale da tastiera e con screen reader per ogni modello di pagina (prima di F1), pagine pubbliche e procedura guidata nel test del browser, criteri «moderate».
