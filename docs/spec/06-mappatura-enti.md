---
title: "Specifica tecnica 06 — Mappatura degli enti"
description: "Import di IndicePA, crawler rispettoso della sezione Accesso civico (ufficio, modulo, RPCT, potere sostitutivo, registro), regole di instradamento, open data, dashboard e interfaccia con il monitoraggio della trasparenza di analisi-spesa-ict (issue #87)."
---

# 06 — Mappatura degli enti

**Versione 0.5 (2/12/2026), bozza per revisione; import IndicePA attuato (M1, M6, #13), crawler dopo l'MVP** (registro delle revisioni in fondo). Dettaglia il § 6 della [specifica funzionale](../specifica.md).

## 0. Perimetro e decisioni a monte

- Scopo: sapere **a chi** mandare ogni richiesta (ufficio e PEC) e **con quale modulo**, motivando la scelta nella pratica.
- Decisione di Fabio (DECISIONI.md, 1/12/2026): la **misura sistematica** di ufficio accesso civico e registro degli accessi sta nel monitoraggio della trasparenza di analisi-spesa-ict (issue #87). Qui la mappatura serve **solo all'instradamento**. Per non fare due crawler, § 6 definisce lo scambio dati fra i due progetti.
- Vincoli: Python, solo SQLite, AGPL-3.0, poco codice nostro.

## 1. Fonti

| fonte | cosa dà | come |
|---|---|---|
| IndicePA open data (indicepa.gov.it) | codice IPA, CF, denominazione, categoria, regione/comune, sito istituzionale, domicilio digitale (PEC), unità organizzative (UO) con PEC | download periodico dei file open data [da verificare: URL, formato CSV/JSON e nomi dei campi esatti dei dataset «enti», «unità organizzative», «aree organizzative omogenee»] |
| Sezione AT > Altri contenuti > Accesso civico dell'ente | ufficio, modulo, RPCT, potere sostitutivo, registro | crawler (§ 3) o dati di analisi-spesa-ict (§ 6) |
| Correzioni manuali | override motivati; enti senza codice IPA | tabella `mappatura_correzione` (admin Django) |
| INI-PEC o inserimento manuale | CF e PEC dei soggetti dell'art. 2-bis c. 2-3 d.lgs. 33/2013 non presenti in IndicePA (società in controllo pubblico, enti di diritto privato, gestori di servizi) | [da verificare: licenza di riuso di INI-PEC]; in mancanza, solo inserimento manuale con prova |

## 2. Import IndicePA

### Requisiti

- **ENT-R01** Il comando `manage.py importa_indicepa` scarica i file open data, salva l'originale nell'archivio content-addressed (sha256) e registra fonte, URL, data, sha256 nella tabella `import_fonte`.
- **ENT-R02** Upsert idempotente per `codice_ipa` (chiave naturale degli enti IPA; la chiave primaria interna è un `id` surrogato, vedi modello dati). Rieseguire lo stesso file non cambia nulla (nessuna riga di storico nuova).
- **ENT-R03** Ogni cambio di campo rilevante (PEC, denominazione, sito, categoria) genera una riga in `ente_storico` (campo, vecchio, nuovo, import_id). Gli enti spariti da IndicePA vengono marcati `cessato_il`, mai cancellati. È l'unico indicatore: non esiste un campo `attivo`, un ente è presente se `cessato_il IS NULL` (decisione di Fabio, 1/12/2026: la data dice anche quando l'ente è sparito); se ricompare, `cessato_il` torna NULL e il cambio va in `ente_storico`.
- **ENT-R03b** Guardia contro file difettosi: se in un import sparisce più del 2 % degli enti attivi (parametro `ipa_max_spariti`, valore proposto), l'import si annulla per intero (transazione), nessun ente viene cessato e l'amministratore riceve un avviso. Se IndicePA pubblica un dataset degli enti cessati [da verificare], le cessazioni si prendono da lì e la sola scomparsa dal file non basta. Test: file troncato al 50 % → nessun `cessato_il` scritto, `import_fonte.esito=annullato`.
- **ENT-R04d** Categoria dal file «amministrazioni.txt» (issue #13): il file porta la categoria solo in parole (`tipologia_istat` = nome della categoria, `tipologia_amm` = tipologia). Il codice (`L6`, `L4`…) si ricava dalla tabella open data «categorie-enti» (dataset `1c7034cd-…`), tenuta **così com'è** nell'export CSV del datastore in `src/aco/enti/categorie-enti.csv` (sha256 `9889989d…2ab6ee`, verificato da un test insieme all'unicità dei codici): 53 categorie (la revisione 0.4 diceva 54 per errore); il nome è ambiguo solo per «Gestori di Pubblici Servizi» (L37 o S01G), che decide la tipologia: senza `tipologia_amm` resta non riconosciuta. Una categoria non riconosciuta lascia `categoria_ipa` com'è, ma `ente_locale_o_regione` si ricalcola sempre dalla categoria tenuta; le righe non riconosciute si contano nella nota dell'import (le 10 coppie più frequenti) e danno un avviso all'amministratore nel log. I numeri si rigenerano con `aco conta_categorie_ipa <file> [--sha256 …]` (nessuna scrittura nel database). Sul file scaricato il 2/12/2026 (`amministrazioni.txt`, sha256 `7eb11dd324079acacc42cea25fa02a0f710aefe9c03fa10a7f1f64bdc6ddb2e4`): 23.779 enti, tutti con categoria, nessuna non riconosciuta; 8.210 enti locali o regioni; `L6` + `Lazio` = 395 enti (394 con PEC). I numeri della revisione 0.4 (23.775 / 8.209) venivano da un file precedente, sha256 `ef7b1a8d…` non conservato per intero.
- **ENT-R04** Le UO con PEC propria si importano in `unita_organizzativa` (ente, codice UO, nome, PEC). Servono a riconoscere l'URP o l'ufficio accesso civico per nome (§ 4).
- **ENT-R04b** Le aree organizzative omogenee (AOO) si importano in `aoo` (ente, codice AOO, nome, PEC). Il protocollo informatico è organizzato per AOO, ognuna con la sua casella: un ente con più AOO (ASL, università, ministeri) non va instradato su una PEC qualunque (regola G4b, § 4).
- **ENT-R04c** I nomi dei campi dei file IPA (enti, UO, AOO, tipo di indirizzo) si scrivono in `config/campi_ipa.yaml` **dopo averli letti da un file reale scaricato**, con sha256 del file usato. Fino ad allora sono [da verificare]; il test di import usa quel file come fixture.
- **ENT-R05** Validazione: `email-validator` controlla **solo la sintassi**, non dice se l'indirizzo è una PEC. Lo stato PEC si ricava dal tipo di indirizzo dichiarato in IPA [da verificare: nome e valori del campo «tipo mail»] o dalla prima coppia di ricevute di accettazione e consegna ([02-pec](02-pec.md)). Se manca un domicilio digitale valido, l'ente è `non_instradabile` fino a correzione.
- **ENT-R05b** Base giuridica di G5: il domicilio digitale delle PA è quello iscritto nell'IPA (art. 6-ter CAD, d.lgs. 82/2005 [da verificare il riferimento puntuale]). G5 usa **solo** il domicilio digitale principale dell'ente, mai un altro indirizzo email presente in IPA (Mail2…). Test: ente con PEC principale e Mail2 → G5 restituisce la principale; ente senza PEC principale ma con Mail2 → `non_instradabile`.
- **ENT-R06** Frequenza: settimanale (huey periodic task). Se il file non cambia (stesso sha256) il job termina subito.
- **ENT-R07** Se una PEC cambia mentre ci sono pratiche in coda verso quell'ente, le pratiche non inviate ricalcolano l'instradamento; quelle già inviate restano invariate (la prova è la ricevuta).

### Modello dati (SQLite, modelli Django)

```
ente(id PK, codice_ipa NULL UNIQUE, cf, denominazione, categoria, regione, provincia, comune,
     sito_url, pec, pec_tipo, fonte[indicepa|inipec|manuale], ente_locale_o_regione BOOL,
     cessato_il, aggiornato_il)
aoo(id, ente_id FK, codice_aoo, nome, pec, UNIQUE(ente_id, codice_aoo))
unita_organizzativa(id, ente_id FK, codice_uo, nome, pec, email)
ente_storico(id, ente_id, campo, valore_prima, valore_dopo, import_id, ts)
import_fonte(id, fonte, url, sha256, scaricato_il, righe, esito)
```

`ente_locale_o_regione` si deriva dalla categoria IPA: regioni e province autonome (L4), province (L5), comuni (L6), città metropolitane (L45), codici presi da «categorie-enti.xlsx» (ENT-R04d). Le Camere di commercio (L35) ne sono uscite il 2/12/2026: erano state messe per errore. Serve al difensore civico (art. 5 c. 8).

Tutte le tabelle di questa specifica (e lo `slot` di [04](04-campagne-scheduler.md)) puntano a `ente.id`, non a `codice_ipa`: così entrano anche i soggetti senza codice IPA, e il limite settimanale si conta sull'id interno.

## 3. Crawler della sezione Accesso civico

### Cosa cerca

Per ogni ente, partendo da `sito_url`:

| campo | esempio | come si riconosce |
|---|---|---|
| `pagina_accesso_civico_url` | `https://www.comune.x.it/amministrazione-trasparente/altri-contenuti/accesso-civico` | link con testo «Amministrazione trasparente», poi «Altri contenuti», poi «Accesso civico» (struttura dell'allegato alla delibera ANAC 1310/2016; gli schemi standard successivi, delibera 495/2024 [da verificare], possono cambiare percorsi ed etichette). Le regole stanno in `config/riconoscimento_at.yaml`, versionato. Se la catena di link fallisce, si cerca «accesso civico» in tutte le pagine visitate del sito (entro i limiti di ENT-R12) |
| `ufficio_nome`, `ufficio_pec`, `ufficio_email` | «Ufficio Relazioni con il Pubblico, urp@pec.comune.x.it» | indirizzi nello **stesso elemento HTML a blocco** (`p`, `li`, `td`, `div` senza figli a blocco) di «accesso civico» o «ufficio», oppure entro N = 300 caratteri di testo (parametro); confidenza `alta` se l'indirizzo coincide con una PEC IPA dell'ente (ente, AOO o UO), `media` se contiene la parola «pec» nel dominio o nell'etichetta accanto. Fixture di test per ogni caso |
| `ufficio_tipo` | `dedicato` / `urp` / `protocollo` / `altro` | parole chiave nel nome |
| `modulo` (0..n) | `modulo_accesso_generalizzato.pdf` | link a PDF/DOCX/ODT con «modulo», «istanza», «generalizzato» nel testo o nel nome; scaricato, sha256, tipo (`semplice`/`generalizzato`/`documentale`/`sconosciuto`) |
| `modulo_online_url` | portale istanze dell'ente | link a form online; **non** si compila mai in automatico |
| `rpct_ruolo`, `rpct_recapito` | «segretario generale», rpct@pec.comune.x.it | testo vicino a «Responsabile della prevenzione della corruzione e della trasparenza» o «RPCT» |
| `potere_sostitutivo_ruolo`, `_recapito` | «Segretario generale» | testo vicino a «potere sostitutivo» (art. 2 c. 9-bis L. 241/90) |
| `registro_url`, `registro_ultima_data` | `registro_accessi_2026_S1.xlsx`, 30/6/2026 | link con «registro degli accessi»; data più recente trovata nel nome file, nel testo o nel contenuto (xlsx/csv/pdf) |

Estrazioni con **confidenza** (`alta` se trovata con regola esatta, `media` se per vicinanza nel testo, `bassa` se proposta dall'LLM). L'LLM (interfaccia unica di [05/LLM], configurabile) si usa solo sul residuo che le regole non risolvono, con output a JSON Schema; la sua estrazione non instrada mai da sola (§ 4, ENT-R31).

### Librerie (riuso)

- Scaricamento: **Scrapy**, che ha già `DOWNLOAD_DELAY`, `CONCURRENT_REQUESTS_PER_DOMAIN=1`, AutoThrottle, retry, cache HTTP su disco, ripresa del job (`JOBDIR`) e rispetto di robots.txt con `protego` (supporta wildcard e `$`, a differenza di `urllib.robotparser`). Al posto di httpx + hishel + scheduler nostro. Il rispetto selettivo di robots.txt (ENT-R11) si fa con un downloader middleware nostro, piccolo, che usa `protego`. [da verificare: integrazione di Scrapy (reactor Twisted) con i task huey; in alternativa il crawler gira come processo separato lanciato da huey]
- Parsing HTML: `lxml` (via i selettori `parsel` di Scrapy); testo pulito con `trafilatura`.
- Documenti: `pypdf` (testo PDF), `python-docx`, `openpyxl`; `python-magic` per il tipo reale.
- Date in italiano: `dateparser`.
- Siti che richiedono JavaScript: `playwright` headless (via `scrapy-playwright` [da verificare]), solo come secondo tentativo.
- Valutare il riuso del crawler di analisi-spesa-ict (§ 6) prima di scriverne uno [da verificare cosa espone].

### Rispetto dei siti

- **ENT-R10** User-Agent identificabile: `AccessoCivicoOnline/<versione> (+https://<url progetto>/crawler)` con pagina che spiega scopo, frequenza e contatto. Se un sito di AT rifiuta lo UA non da browser, si usa uno UA da browser **con** l'URL del progetto in coda, come da regola di analisi-spesa-ict (AGENTS.md § 3), e il blocco si registra. Lo UA da browser vale **solo per URL AT** (definizione in ENT-R11).
- **ENT-R11** robots.txt: letto e archiviato (sha256) a ogni visita. Fuori dalla sezione AT vale sempre. Per la sezione «Amministrazione trasparente» l'art. 9 c. 1 d.lgs. 33/2013 vieta filtri che impediscano l'indicizzazione: un robots.txt che la escluda **non** blocca la raccolta, ma si registra come evidenza (`blocco` con URL, data, risposta, robots.txt). L'articolo parla di motori di ricerca: estenderlo a un crawler di terzi è un'interpretazione (la stessa adottata in analisi-spesa-ict) [da verificare con la revisione legale del progetto che valga qui].
  - Un URL «è AT» se ha come prefisso (schema, host, percorso) l'URL di destinazione del link «Amministrazione trasparente» trovato sulla home, salvato in `visita.at_prefisso`; se la sezione è ospitata da un fornitore, il prefisso è quello del fornitore. Test: robots.txt che esclude `/` → la pagina AT si scarica, una pagina fuori prefisso no; lo UA da browser compare solo nelle richieste AT.
- **ENT-R12** Ritmo: ≥ 5 s fra richieste allo stesso host, 1 sola connessione per host, al massimo 30 pagine e 10 documenti per ente per visita, documenti ≤ 20 MB. Orari: finestra **obbligatoria** configurabile (`crawler_finestra`, proposta: 20:00–07:00 nei feriali, tutto il giorno nel weekend, ora di Roma). Test: con orologio simulato nessuna richiesta parte fuori finestra.
- **ENT-R13** **Mai** risolvere CAPTCHA, ruotare IP o proxy, usare credenziali, entrare in aree riservate. Su 403/429/CAPTCHA/WAF: stop per quell'host, `blocco` registrato, nuovo tentativo non prima di 7 giorni. Su 429 si rispetta `Retry-After`.
- **ENT-R14** Frequenza e freschezza: una sola tabella di parametri in `config/` (proposta):

  | parametro | valore | usato da |
  |---|---|---|
  | `visita_completa_min_giorni` | 90 | distanza minima fra due visite complete |
  | `eta_max_instradamento` | 90 giorni | G2–G4, ENT-R51 (dato esterno) |
  | `registro_max_mesi` | 6 | ENT-R43 |

  La visita mirata (solo la pagina accesso civico, con `If-Modified-Since`/`ETag`) si fa prima di un invio **solo** se il dato supera `eta_max_instradamento`.
- **ENT-R15** Ogni risposta HTTP (pagine e documenti) va nell'archivio content-addressed; in SQLite solo URL, stato, sha256, data. Il job è ripartibile: il progresso sta nella tabella `visita`.
- **ENT-R16** Guardia disco: il crawler si ferma (e avvisa l'amministratore) se lo spazio libero scende sotto `disco_min_libero` (proposta: 40 GB, come in analisi-spesa-ict). Test: con spazio libero simulato sotto soglia nessuna nuova richiesta parte e la visita resta `parziale`, ripartibile.

### Modello dati

```
visita(id, ente_id, at_prefisso, inizio, fine, esito[ok|parziale|bloccato|irraggiungibile|non_trovata],
       pagine, byte, robots_sha256)
risorsa(id, visita_id, url, http_status, content_type, sha256, scaricata_il)
mappatura(id, ente_id, visita_id, campo, valore, fonte[crawler|regola|llm|analisi-spesa-ict|manuale],
          confidenza[alta|media|bassa], url_prova, sha256_prova, valida_dal, sostituita_da)
blocco(id, ente_id, url, ts, http_status, tipo[robots|waf|captcha|429|altro], sha256_risposta)
mappatura_correzione(id, ente_id, campo, valore, motivo, autore, ts)
```

`mappatura` è append-only: un valore nuovo crea una riga e chiude la precedente (`sostituita_da`). La vista `mappatura_corrente` dà l'ultimo valore per campo, con le correzioni manuali sopra a tutto.

## 4. Regole di instradamento

Funzione pura `instrada(ente, tipo_accesso) -> Instradamento(pec, ufficio, modulo, regola, motivazione, prove[])`, testata a tabella.

**Accesso generalizzato (art. 5 c. 2-3):**

| ordine | regola | condizione |
|---|---|---|
| G1 | correzione manuale | esiste in `mappatura_correzione` |
| G2 | ufficio dedicato accesso civico | `ufficio_tipo=dedicato`, PEC valida, confidenza alta o media, dato ≤ `eta_max_instradamento` |
| G3 | ufficio indicato in AT | `ufficio_tipo` altro/protocollo con PEC indicata in AT |
| G4 | URP | PEC URP da AT o da UO IndicePA con nome «URP»/«Relazioni con il pubblico» |
| G4b | PEC dell'AOO protocollo generale | ente con più AOO: l'AOO indicata in AT o, in mancanza, quella marcata come protocollo generale [da verificare: come IPA la distingue; altrimenti correzione manuale] |
| G5 | domicilio digitale IndicePA (art. 6-ter CAD) | solo PEC principale, se ENT-R05 è ok |

**Accesso semplice (art. 5 c. 1):** RPCT (recapito PEC da AT) → PEC istituzionale con «alla c.a. del RPCT» nell'oggetto.
**Riesame (art. 5 c. 7, solo generalizzato):** sempre RPCT, stessa catena; per enti locali e regioni in alternativa il difensore civico (c. 8). **Potere sostitutivo (solo accesso semplice):** in caso di ritardo o mancata risposta all'accesso semplice si usa il titolare del potere sostitutivo (art. 2 c. 9-bis L. 241/90, come indicato dalle Linee guida ANAC 1309/2016 [da verificare il punto esatto]): recapito mappato → PEC istituzionale. Non si usa per il generalizzato.

- **ENT-R30** La pratica salva regola usata, motivazione in italiano e URL/sha256 delle prove. Esempio: «G2: ufficio "Accesso civico" indicato in AT (pagina https://…/accesso-civico, sha256 3fa1…, visitata il 12/11/2026)».
- **ENT-R31** Un valore con confidenza `bassa` (LLM) non basta per G2–G4: la pratica va in coda di revisione umana, oppure scende a G5.
- **ENT-R32** La versione 1 **non compila** i moduli degli enti. Se l'ente indica un modulo, la richiesta lo cita (URL e sha256) e usa il modello di [modello-richiesta](../legale/modello-richiesta.md): il modulo non è obbligatorio e l'ente non può imporlo (art. 5 c. 3; Circolare FP 2/2017 [da verificare il punto esatto]). La compilazione dei moduli è la fase 8 della [roadmap](../roadmap.md); la rappresentazione dei campi e il criterio di scelta sono in 10 § 7. Il modulo online non si usa mai in automatico.
- **ENT-R33** Il limite di 1 richiesta ogni N giorni si conta per **ente destinatario** (`ente.id`), non per PEC: due uffici dello stesso ente contano come uno. Al contrario, due righe `ente` con la **stessa** PEC destinataria (doppioni di IndicePA) contano anch'esse come uno: il trigger `trg_slot_n_giorni` (01 § 6) confronta sia `ente_id` sia `pec_norm`. Le due regole insieme: un ente non riceve più di 1 richiesta ogni N giorni, né direttamente né attraverso un suo doppione.
- **ENT-R34** Una PEC trovata in AT è accettata se coincide con una PEC IPA dell'ente (ente, AOO o UO). Altrimenti serve confidenza alta più prova, o va in revisione. Il dominio non conta: molte PEC comunali stanno su domini dei gestori (`comune.x@legalmail.it`, `@pec.it`), diversi dal dominio del sito.
- **ENT-R35** Gli errori di consegna si classificano come in [02-pec](02-pec.md): transitori (casella piena, temporaneamente non disponibile) o definitivi (indirizzo inesistente). Solo un errore **definitivo** fa scendere alla regola seguente e abbassa la confidenza della mappatura. Il nuovo tentativo è un nuovo invio e occupa lo slot della settimana dopo (coerente con LIM-01), a meno che Fabio decida che un messaggio mai consegnato non consuma lo slot (`decisione-fabio`).

### Casi limite

- Ente che rimanda a un altro sito (es. AT ospitata da un fornitore come `trasparenza.<fornitore>.it`): seguire il link, il dominio diverso è ammesso per la pagina ma l'ente resta quello IPA.
- Comune che ha delegato trasparenza o accesso all'Unione di comuni (PEC dell'Unione, altro codice IPA): la PEC dell'Unione è ammessa solo con prova in AT del Comune e confidenza alta. Il limite si conta sull'ente destinatario (il Comune). Proposta: contarlo anche sull'ente titolare della casella (l'Unione), per non saturarla (`decisione-fabio`).
- Più PEC nella pagina (protocollo, URP, ufficio tecnico): vince quella nello stesso elemento a blocco di «accesso civico»; a parità, la più vicina in caratteri (vedi § 3).
- Modulo solo per accesso documentale (L. 241/90): non si usa per il generalizzato.
- RPCT indicato con nome ma senza recapito: si usa la PEC istituzionale «alla c.a. del RPCT».
- Pagina inesistente (404) o AT assente: `esito=non_trovata`, si instrada con G5 e il fatto diventa dato pubblico (non un'accusa: «non trovata dal crawler il …»).
- Ente cessato in IndicePA: nessun invio; avviso al proprietario della campagna.
- Sito irraggiungibile: 3 tentativi in 3 giorni diversi, poi `irraggiungibile`.

## 5. Open data e dashboard

- **ENT-R40** Export settimanale `mappatura-enti.csv` e `.json` (licenza CC BY 4.0), con dizionario dei campi che riporta l'attribuzione a IndicePA per i campi che ne derivano (licenza del dataset IPA [da verificare, probabilmente CC BY 4.0]), data di generazione e sha256; un file per versione, mai sovrascritto. Campi: codice IPA, denominazione, categoria, regione, PEC IndicePA, ufficio tipo/nome/PEC, modulo (URL, sha256), RPCT (solo ruolo e recapito istituzionale), potere sostitutivo, registro (URL, ultima data), data visita, esito, fonte, confidenza.
- **ENT-R41** Dati personali: per RPCT e potere sostitutivo il database memorizza **solo ruolo e recapito istituzionale**, che bastano per instradare. I nomi restano soltanto nelle pagine archiviate (prova) e non diventano campi strutturati. Test: verifica dello schema, nessuna colonna `*_nome` per persone. [da verificare con la revisione legale]
- **ENT-R42** API pubblica (django-ninja, sola lettura): `GET /api/v1/enti?regione=&categoria=&ha_ufficio=`, `GET /api/v1/enti/{codice_ipa}` (mappatura corrente, storico, prove), `GET /api/v1/enti/{codice_ipa}/instradamento`.
- **ENT-R43** Dashboard (pagina Django; grafici con **Chart.js** servito in locale, la stessa libreria di 08 [proposta: scelta unica per tutto il progetto]): % enti con ufficio dedicato, con modulo, con registro aggiornato negli ultimi `registro_max_mesi` mesi (aggiornamento almeno semestrale indicato da Linee guida ANAC 1309/2016 e Circolare FP 2/2017 [da verificare il punto esatto]), esiti delle visite, blocchi; filtri per regione e categoria; ogni numero porta la data di misura e il link all'export che lo produce.

## 6. Fonte arricchita: open data «accesso civico» di analisi-spesa-ict (decisione di Fabio, 1/12/2026)

Il crawler della sezione Accesso civico **non vive qui**: lo gestisce il monitoraggio della trasparenza di analisi-spesa-ict, che pubblica un open data specificato in [opendata-accesso-civico](https://analisi-spesa-ict.mxmap.it/progetto/opendata-accesso-civico/) (schema 1.0, ticket [#87](https://github.com/mxmap-it/analisi-spesa-ict/issues/87)). Accesso Civico Online lo usa come **versione arricchita («enhanced»)** per **contatti** (ufficio, PEC, canale online, RPCT, potere sostitutivo) e **modelli** (moduli dell'ente). È una **dipendenza dichiarata ma facoltativa**.

- **ENT-R50** Livelli di funzionamento: **base** = solo IndicePA (PEC istituzionale); **arricchito** = open data accesso civico caricato e valido. Ogni pratica registra il livello, la versione dello schema e lo sha256 del file usato.
- **ENT-R51** Ingresso: `aco enti aggiorna` scarica `ultimo/enti.json`, `moduli.csv` e i moduli da `https://analisi-spesa-ict.mxmap.it/dati/accesso-civico/` (URL configurabile, anche file locale per l'uso offline), verifica sha256 e `schema_versione` (accetta la stessa versione principale; altrimenti avvisa e resta al livello base).
- **ENT-R52** Validità: si usa un campo solo se `confidenza ≥ 0,7` e il dato ha meno di 90 giorni (parametri configurabili); altrimenti ripiego su `pec_ipa`. L'instradamento segue `instradamento_consigliato` dell'open data, motivato nella pratica.
- **ENT-R53** Moduli: se l'ente ha un modulo e la funzione «usa il modulo dell'ente» è attiva (fase successiva all'MVP), si compila quello; altrimenti si usa il nostro modello e si allega, se utile, il riferimento al modulo dell'ente.
- **ENT-R54** Ritorno: PEC rimbalzate, risposte «ufficio non competente» e correzioni degli utenti si esportano (API privata / file) verso analisi-spesa-ict come **segnalazioni con prova**, senza modificare l'open data; nessuna segnalazione ad ANAC parte da qui.
- **ENT-R55** Nessun crawler di siti degli enti nel codice di Accesso Civico Online all'MVP: la § 3 resta come specifica di riferimento per il crawler di analisi-spesa-ict e per un'eventuale modalità autonoma futura.
- **ENT-R56** Test: con open data assente, scaduto, di versione principale diversa o con sha256 errato la piattaforma resta al livello base e lo mostra nella dashboard; con open data valido l'instradamento cambia di conseguenza (test a tabella).

## 7. Criteri di accettazione

1. Import di un file IndicePA reale: tutti gli enti attivi presenti, reimport identico senza righe nuove in `ente_storico`; cambio simulato di PEC → 1 riga storico e ricalcolo delle pratiche in coda.
2. Test del crawler su un campione di siti salvati (fixture HTML, nessuna rete), stratificato per categoria (comuni piccoli e grandi, ASL, università, ministeri) e per piattaforma AT (i principali fornitori di software per la trasparenza), fissato in un file con sha256: ≥ 90 % dei campi attesi estratti con confidenza corretta [soglia da verificare dopo il primo campione].
3. Test con server HTTP locale: intervallo misurato ≥ 5 s fra richieste allo stesso host; 429 e CAPTCHA fermano l'host e creano un `blocco`; robots.txt archiviato.
4. `instrada()` con test a tabella per ogni regola G1–G5, accesso semplice, riesame e ogni caso limite del § 4; confidenza bassa non produce mai G2–G4.
5. Due uffici dello stesso ente entro N giorni: il secondo invio slitta (trigger `trg_slot_n_giorni` di 01 § 6, parametro LIM-01 di [04](04-campagne-scheduler.md)).
6. Export CSV/JSON valido rispetto al dizionario, senza nomi di persone, con sha256 pubblicato.
7. Round trip `accessocivico.mappatura/1`: export → import produce la stessa mappatura corrente.
8. Su un campione di 100 enti reali (prova pilota, approvata da Fabio): visite completate senza blocchi del server condiviso, tempo e byte medi per ente misurati e pubblicati.
9. Import IPA con oltre il 2 % di enti spariti: annullato, nessuna cessazione (ENT-R03b). Guardia disco (ENT-R16) e finestra oraria (ENT-R12) testate.

## Registro delle revisioni

| versione | data | modifiche |
|---|---|---|
| 0.1 | 1/12/2026 | prima bozza |
| 0.2 | 1/12/2026 | AOO e regola G4b; base giuridica di G5 (art. 6-ter CAD); ENT-R34 su PEC IPA invece che su dominio; guardia sulle cessazioni; validazione solo sintattica; tabella unica di freschezza; errori transitori/definitivi; potere sostitutivo solo per il semplice; regole AT in config; URL AT e UA da browser limitati; requisiti testabili; precedenza lessicografica; Scrapy + protego + lxml; niente compilazione moduli in v1; chiave surrogata e enti senza IPA; Unione di comuni; guardia disco; solo ruoli RPCT; attribuzione IPA; ENT-R53 come fatto; campione stratificato; vincolo di 04 |

Tutte le osservazioni della revisione 0.1 sono state accolte. Due solo in parte. Scrapy è adottato, ma resta da verificare come si integra con huey. Per l'Unione di comuni si conta il limite sull'ente destinatario, mentre il conteggio anche sulla casella dell'Unione resta una proposta per Fabio. Le citazioni normative introdotte (art. 6-ter CAD, LG ANAC 1309/2016, Circolare FP 2/2017, delibera ANAC 495/2024) non sono state ricontrollate sui testi e restano [da verificare].


## Revisione 0.3 (1/12/2026)

Libreria dei grafici unica (Chart.js, come 08); rimando a 10 § 6 per le correzioni degli utenti e lo storico delle versioni dei moduli, e a 10 § 7 per l'uso futuro dei moduli degli enti.

## Allineamento alle decisioni del 1/12/2026

Decisioni di Fabio del 1/12/2026 (`DECISIONI.md`): costruzione da zero con design nostro ([perché](../perche-da-zero.md)), riuso massimo di librerie ([11](11-componenti-riusati.md)), uso anche locale e leggero ([12](12-locale-desktop.md)), interfaccia MCP ([13](13-mcp.md)), firma autografa in immagine ([14](14-firma-autografa.md)). In caso di conflitto sulle **librerie** vale la 11; sulla **modalità locale** la 12; su **MCP** la 13; sulla **firma** la 14.

- **ENT-R60.** L'import IndicePA funziona anche in locale (comando `accessocivico enti aggiorna`), con lo stesso file e la stessa idempotenza; client HTTP `httpx` (11).
- **ENT-R61.** Gli strumenti MCP pubblici espongono la ricerca degli enti e delle PEC in sola lettura (13 § 6.1).

**Ruoli (decisione E del 1/12/2026).** Esistono solo `utente` e `amministratore` (01 § 2, 07 § 5.2). Dove questa sezione nomina `operatore` si legge **proprietario della campagna** (chi l'ha creata) o, fuori dalle campagne, il titolare della pratica; dove nomina `revisore_legale` si legge **proprietario della campagna** (approvazione di template, riesami e segnalazione ANAC).

**Revisione 1/12/2026 (ente cessato).** Decisione di Fabio: per gli enti non più in IndicePA si tiene solo `cessato_il` (ENT-R03); tolto `ente.attivo` da 01 § 5.3 e dal codice (migrazione `aco_enti 0002`).

**Revisione 0.4 (2/12/2026, issue #13).** ENT-R04d: codice di categoria dal nome in «amministrazioni.txt» con la tabella di «categorie-enti.xlsx»; ente locale dalla categoria anche per il TSV; tolta L35 dagli enti locali. Import ripetuto sul file reale del collaudo.

**Revisione 0.5 (2/12/2026, revisione di #13).** ENT-R04d: tabella delle categorie dal CSV open data invariato (sha256 nei test, 53 categorie, non 54); categorie non riconosciute contate nella nota dell'import e nel log; ente locale ricalcolato dalla categoria anche quando la riga non la riconosce; comando `conta_categorie_ipa` per rigenerare i numeri dal file con sha256; test di reimport (L35 → non locale) e dei filtri insensibili alle maiuscole su API, lettura e campagne.
