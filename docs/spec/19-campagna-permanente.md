---
title: "19 — Campagna permanente"
description: "Campagna di accesso civico che resta aperta e riceve ogni giorno righe nuove via API da un osservatorio: deduplicazione per ente, CIG e documento, approvazione per regole (proposta), digest giornaliero, limite di righe nuove, pausa immediata, campione da rivedere, ritiro automatico se il documento compare online, documenti ottenuti restituiti al cliente con sha256."
---

# 19 — Campagna permanente

**Versione 0.2 (3/12/2026), proposta: nessun codice, nessun invio.** Requisiti **PERM-Rnn**. Issue [#18](https://github.com/hermescenter/accessociviconline/issues/18). Dipende da: 01 (dati, eventi), 03 (workflow e termini), 04 (campagne, limiti, scheduler), 05 (interpretazione delle risposte), 07 (API, webhook), 15 (oscuramento), 17 (categorie di richiesta), 18 (ambito soggettivo). Primo cliente: la [pipeline giornaliera](https://analisi-spesa-ict.mxmap.it/progetto/pipeline-giornaliera/) dell'osservatorio analisi-spesa-ict (mxmap-it/analisi-spesa-ict#86).

> **Attenzione: la § 5 cambia una decisione presa.** Oggi una richiesta parte solo da una campagna che una persona ha approvato **dopo** la prova a secco delle sue righe, congelate e legate agli hash (04 CAM-R06, CAM-R12; 07 API-R22). Qui la persona approva **le regole** e le righe conformi che arrivano dopo entrano in coda senza essere viste una per una. È una **proposta per Fabio**: senza il suo sì esplicito vale l'alternativa prudente PERM-R16 (un'approvazione al giorno del lotto del giorno).

## 1. Perché

L'osservatorio rifà ogni giorno la sua analisi: nuovi contratti dalla BDNCP, nuove ricerche dei documenti sui siti degli enti (livelli L0-L6). Ogni giorno restano documenti introvabili. Con le campagne di 04, ogni lotto richiede una campagna nuova, una prova a secco e un'approvazione: centinaia di campagne l'anno, ciascuna con la sua finestra di invio e i suoi limiti. La campagna permanente è **una** campagna, approvata una volta con le sue regole, che resta aperta e riceve le righe nuove quando l'osservatorio le trova, rispettando gli stessi limiti verso gli enti (1 richiesta ogni N giorni, prima richiesta singola e poi una al mese, 04 LIM-01, CAM-R04c, CAM-R04d).

## 2. Concetti

| termine | significato |
|---|---|
| **Campagna permanente** | campagna con `tipo = permanente`: non ha una data di fine, accetta righe nuove anche quando è `attiva`, compone le pratiche al momento dello slot (§ 6). |
| **Riga** | un documento chiesto: ente + contratto (CIG, o nessuno) + tipo di documento, con la sua provenienza. Non è una pratica: una pratica nasce dall'accorpamento di più righe dello stesso ente al momento dell'invio. |
| **Chiave della riga** | `(codice fiscale dell'ente normalizzato, CIG maiuscolo o «-», codice del tipo di documento)`. Identifica un documento su tutta l'istanza. |
| **Regole** | oggetto versionato e immutabile che dice quali righe la campagna accetta da sola (§ 5). |
| **Lotto del giorno** | righe entrate in un giorno di calendario (`Europe/Rome`). |
| **Digest** | riepilogo giornaliero per il proprietario della campagna (§ 5.3). |
| **Ritiro** | uscita di una riga prima dell'invio, perché il cliente la ritira o perché il documento risulta pubblicato (§ 7). |

## 3. Campagna e righe via API

**PERM-R01.** Una campagna permanente si crea come le altre (04 CAM-R01: web, CLI, `POST /api/v1/campagne`) con `tipo: permanente`, una categoria di richiesta (17) e le regole (§ 5). Stati: `bozza → provata → approvata → attiva ⇄ in_pausa`, più `chiusa` (solo da persona) e `annullata`. Non si conclude da sola quando le righe finiscono: resta `attiva` e vuota.

**PERM-R02.** Le righe si aggiungono con `POST /api/v1/campagne/{codice}/righe` (token del proprietario, JSON o CSV, al massimo 5.000 righe per chiamata) in **ogni** stato tranne `chiusa` e `annullata`, anche `attiva`. Campi: `codice_ipa` o `cf` (almeno uno), `cig` (facoltativo), `tipo_documento` (codice della categoria, 17 CAT-R11), `oggetto`, `anno`, `importo`, `priorita` (0-100), `chiave_cliente` (identificativo del cliente, unico per campagna), `provenienza` (oggetto libero: versione della pipeline, livelli di ricerca già fatti con data ed esito, URL e sha256 dell'elenco da cui viene la riga). Le colonne sconosciute diventano variabili della riga come in 04.

**PERM-R03.** La risposta riporta per ogni riga uno solo di questi esiti, con motivo: `accettata` (in coda), `da_approvare` (fuori regola, § 5.2), `in_attesa_quota` (oltre il limite di righe nuove del giorno, § 5.3), `duplicata` (§ 4), `gia_ottenuta`, `gia_pubblicata`, `scartata` (ente sconosciuto, ente fuori ambito per 18, senza PEC, campo non valido). Nessun esito invia nulla.

**PERM-R04.** Idempotenza: ripetere la stessa `chiave_cliente` con gli stessi campi risponde con l'esito già registrato e non crea eventi; con campi diversi risponde 409 (`riga_modificata`): una riga non si modifica, si ritira e se ne aggiunge un'altra. Le chiamate accettano `Idempotency-Key` come le altre scritture (07).

**PERM-R05.** Lettura: `GET /api/v1/campagne/{codice}/righe?stato=&aggiornate_dopo=` (incrementale, per il cliente che riparte) e `GET …/righe/{chiave_cliente}` con la storia della riga (eventi). Ritiro dal cliente: `POST …/righe/{chiave_cliente}/ritiro` con `motivo` e, se c'è, `url` e `sha256` del documento trovato (§ 7). Nessuna di queste azioni è disponibile via MCP in scrittura (13).

## 4. Deduplicazione

**PERM-R06.** Registro `documento_chiesto`, unico per l'istanza, con chiave della riga, prima campagna, pratica, data di invio ed esito. Una riga con una chiave già presente in una pratica **inviata** di qualunque campagna (permanente o no) è `duplicata`: lo stesso documento dello stesso contratto non si chiede due volte allo stesso ente. Vale anche fra righe in coda: la seconda è `duplicata` della prima.

**PERM-R07.** Registro `documento_noto`, importato ogni giorno dal cliente (`aco permanente documenti-noti --da-url URL` o via API `POST /api/v1/documenti-noti`): chiave della riga, `url`, `sha256`, `fonte` (`ottenuto_accesso_civico`, `pubblicato_online`), data e livello di acquisizione del cliente (per l'osservatorio L0-L7). Una riga che corrisponde a un documento noto è `gia_ottenuta` o `gia_pubblicata` e non entra in coda. Import idempotente per sha256 del file, come 18 AMB-R04.

**PERM-R08.** Un documento ottenuto da una pratica di questa istanza entra da solo in `documento_noto` con `fonte = ottenuto_accesso_civico` (§ 8). Una chiave con esito di **diniego** o di documento inesistente non si richiede in automatico: una riga nuova con la stessa chiave è `da_approvare` con il motivo «già negata il …» e il riferimento alla pratica.

**PERM-R09.** La normalizzazione della chiave è la stessa della ricerca (18 AMB-R05 per il codice fiscale; CIG in maiuscolo, senza spazi; tipo di documento dal codice della categoria, non dal testo). Test con varianti di scrittura.

## 5. Regole e approvazione (proposta per Fabio)

### 5.1 Le regole

**PERM-R10.** Le regole sono un oggetto versionato e immutabile (come la categoria di 17), in YAML o JSON, con:
- `categorie` e `tipi_documento` ammessi (codici di 17);
- `importo_minimo` e, se serve, `importo_massimo`; `anni` ammessi;
- `enti`: filtri ammessi (categorie IPA, esito dell'ambito soggettivo di 18 uguale a `includere`, elenco di codici fiscali esclusi con motivo); un ente con ambito `incerto` o a rischio alto è sempre fuori regola;
- `testo`: modello di richiesta e versione, versione della categoria, con sha256;
- `righe_nuove_giorno` (limite giornaliero, § 5.3), `campione` (percentuale e minimo al giorno, § 5.3);
- `scadenza`: data oltre la quale le regole non valgono più e le righe nuove vanno tutte `da_approvare` (proposta: 90 giorni dall'approvazione).

**PERM-R11.** Approvare le regole è un'approvazione come CAM-R06: solo il proprietario, solo da sessione web o CLI, mai da token o MCP (403). Prima dell'approvazione serve una **prova a secco delle regole** su un insieme di righe di esempio caricate in `bozza` (almeno 20, consigliato il primo lotto reale): testi composti, PDF in fac-simile, esiti di PERM-R03. Cambiare regole, modello, categoria o pool di caselle crea una nuova versione delle regole che richiede una nuova approvazione; le righe già `accettata` e non ancora inviate si rivalutano con la nuova versione al momento della composizione (§ 6).

### 5.2 Righe conformi e fuori regola

**PERM-R12.** Con la campagna `attiva` e regole approvate e non scadute, una riga che rispetta **tutte** le regole è `accettata` ed entra in coda senza altra approvazione. Ogni riga registra la versione delle regole che l'ha accettata (`regole_sha256`).

**PERM-R13.** Una riga che viola almeno una regola è `da_approvare`, con l'elenco delle regole violate. La persona la approva o la respinge da web o CLI, una per una o in blocco con un filtro (per motivo, per ente, per categoria); l'approvazione in blocco mostra prima il numero di righe e cinque testi di esempio. Le righe `da_approvare` non scadono da sole; il digest le conta.

### 5.3 Limite giornaliero, campione, digest, pausa

**PERM-R14.** Limite di righe nuove al giorno (`righe_nuove_giorno`, proposta 50 nei primi 30 giorni): oltre il limite le righe conformi restano `in_attesa_quota` e passano nei giorni successivi in ordine di priorità e poi di arrivo. È un limite **sulle righe che entrano in coda**, in aggiunta ai limiti di invio di 04 (per ente, per casella, rampa), che restano tutti.

**PERM-R15.** Campione: ogni giorno una parte delle righe accettate (proposta 5 %, almeno 3, scelte a caso con seme registrato) va `in_revisione` e non entra in coda finché una persona non la conferma. Se la persona **respinge** una riga del campione perché le regole hanno sbagliato (non per un caso isolato dichiarato tale), la campagna va `in_pausa` per le righe nuove; gli invii già in coda e i seguiti delle pratiche aperte continuano. La ripresa è da persona.

**PERM-R16.** Alternativa prudente, valida finché Fabio non approva PERM-R12: ogni riga conforme va `da_approvare` e il digest offre «approva il lotto di oggi» (un'approvazione al giorno, da web o CLI, con le stesse garanzie di CAM-R06). Si passa a PERM-R12 con un parametro di istanza (`permanente_approvazione = regole | lotto`, default `lotto`).

**PERM-R17.** Digest giornaliero al proprietario (email non PEC se attiva, Telegram facoltativo, sempre una pagina `/io/campagne/{codice}/digest/AAAA-MM-GG`): righe ricevute per esito (PERM-R03), righe fuori regola per motivo, campione da rivedere, invii di ieri e previsti per domani, ritiri con motivo, risposte arrivate, documenti ottenuti, anomalie (caselle in pausa, consegne fallite). Il digest non contiene dati del richiedente.

**PERM-R18.** Pausa immediata: `POST /api/v1/campagne/{codice}/sospensione` (già in 07, ammessa anche con token perché ferma e non invia), web, CLI e un collegamento nel digest. Effetto entro un minuto: nessuna pratica nuova, nessuna riga nuova in coda (restano `in_attesa_quota`); i seguiti già approvati con scadenza vicina proseguono come in 04 § 7. La ripresa è solo da persona (CAM-R06).

## 6. Calendario e composizione delle pratiche

**PERM-R19.** Le pratiche si compongono **al momento dello slot** (04 SCH-R02), non al caricamento: quando un ente può ricevere una richiesta (LIM-01, CAM-R04d), lo scheduler prende le sue righe in coda e compone la pratica: la prima richiesta all'ente è singola (la riga di priorità più alta, CAM-R04c); le successive accorpano fino a 10 CIG e 5 tipi di documento (CAM-R04, CAM-R04b), a 30 giorni di distanza. Le righe arrivate dopo si aggiungono alla richiesta successiva.

**PERM-R20.** Il testo si compone con le variabili lette in quel momento (come 18 AMB-R11); il PDF che parte si archivia con sha256 e resta fisso. Prova a secco quotidiana automatica del giorno dopo (senza slot né messaggi): una pratica che non si compone (variabili mancanti, ente senza PEC) torna `da_approvare` con il motivo.

**PERM-R21.** Giorni e ore di invio: quelli di 04 e della politica di invio, senza regole proprie. Con la decisione di Fabio del 3/12/2026 (D-29, attuazione in 04 0.15) si invia sette giorni su sette, 0-24; le esclusioni (fine settimana, festivi, prefestivi, 5-25 agosto) restano opzioni dell'istanza. Se la consegna di notte o nei festivi sposti la decorrenza dei termini lo dice la revisione legale ([analisi legale](../legale/analisi.md) § 3 punto 8).

## 7. Ritiro automatico

**PERM-R22.** Una riga non ancora inviata esce dalla coda (`ritirata`, con motivo ed evidenza) quando: (a) il cliente la ritira (PERM-R05); (b) l'import di `documento_noto` (PERM-R07) contiene la sua chiave; (c) l'ente esce dall'ambito o perde la PEC. Il controllo si fa all'import, alla composizione della pratica e di nuovo **subito prima dell'invio SMTP**, sull'ultimo `documento_noto` importato da non più di 24 ore; se l'import più recente è più vecchio, la pratica slitta di un giorno e il digest lo segnala.

**PERM-R23.** Se tutte le righe di una pratica sono ritirate prima dell'invio, la pratica non parte e **lo slot non è consumato** (diversamente da D-07, che riguarda una PEC già avviata). Se il documento compare online **dopo** l'invio, nessuna azione automatica verso l'ente: la pratica riceve l'annotazione «pubblicato il … a URL, sha256» e la revisione decide se comunicarlo all'ente.

## 8. Risposte e documenti restituiti al cliente

**PERM-R24.** Ogni riga ha un esito proprio, derivato dalla classificazione della risposta (05 con revisione umana sui casi critici, o classificazione manuale): `ottenuto`, `ottenuto_parziale`, `rinvio_a_pubblicato` (l'ente indica un URL), `inesistente`, `diniego`, `silenzio` (termine scaduto), `in_corso`. Solleciti, riesame e segnalazioni seguono 03 e restano approvazioni umane.

**PERM-R25.** Documento ottenuto: il file ricevuto è già nell'archivio sha256 (01); la riga registra `sha256`, tipo MIME, dimensione, pratica, messaggio PEC e la pagina o l'allegato da cui viene. Evento e webhook nuovi `riga.esito` e `riga.documento_ottenuto` (nomi stabili, 07 API-R24) con solo identificatori e sha256; il cliente scarica l'originale con `GET /api/v1/pratiche/{codice}/documenti/{sha256}` e lo registra nei suoi dati come acquisito con l'accesso civico (per l'osservatorio, livello L7).

**PERM-R26.** Per `rinvio_a_pubblicato` la piattaforma non scarica l'URL indicato dall'ente: lo passa al cliente nell'esito, che lo archivia con i suoi strumenti e lo restituisce in `documento_noto`. Nulla si pubblica senza l'oscuramento di 15.

## 9. Trasparenza e misure

**PERM-R27.** La pagina della campagna (pubblica se la campagna è pubblica) mostra la versione corrente delle regole e lo storico delle approvazioni (chi, quando, sha256), i contatori per giorno (righe ricevute per esito, in coda, inviate, ritirate, risposte, documenti ottenuti) e i tempi di risposta per ente; l'export aperto è quello di 08.

**PERM-R28.** Metriche di salute, mostrate nel digest e nella pagina: quota di righe `duplicata` e `gia_pubblicata` sul totale ricevuto (se cresce, il cliente cerca male prima di chiedere), quota di righe ritirate dopo l'ingresso in coda, quota di campione respinto, giorni di coda (età della riga più vecchia in coda), richieste per ente negli ultimi 365 giorni (massimo e distribuzione).

## 10. Rischi

| rischio | mitigazione |
|---|---|
| richieste «massive» o ripetitive verso lo stesso ente (analisi legale § 2) | LIM-01, prima singola e poi una al mese (CAM-R04c/d), deduplicazione su tutta l'istanza (PERM-R06), nessuna richiesta ripetuta dopo un diniego (PERM-R08); revisione legale prima dell'attivazione |
| errore della pipeline del cliente che manda migliaia di righe sbagliate | limite di righe nuove al giorno (PERM-R14), campione con pausa (PERM-R15), idempotenza (PERM-R04), pausa immediata (PERM-R18) |
| documento chiesto mentre è già pubblicato | ritiro all'import, alla composizione e prima dell'invio (PERM-R22); metrica PERM-R28 |
| regole approvate e poi dimenticate | scadenza delle regole (PERM-R10), digest quotidiano, campione |
| uso automatizzato vietato dal contratto di alcune caselle (D-27) | pool di caselle e taratura di 02/04; scelta delle caselle spetta a Fabio |
| ente fuori ambito o a rischio alto (18) | sempre fuori regola: approvazione esplicita |

## 11. Criteri di accettazione

1. Una campagna `permanente` attiva accetta `POST …/righe`; la stessa `chiave_cliente` ripetuta non crea eventi; con campi diversi dà 409.
2. Una riga con chiave già inviata in un'altra campagna è `duplicata`; una riga presente in `documento_noto` è `gia_ottenuta` o `gia_pubblicata`; varianti di scrittura del codice fiscale e del CIG danno la stessa chiave.
3. Con `permanente_approvazione = lotto` nessuna riga entra in coda senza l'approvazione del lotto da web o CLI; con un token l'approvazione risponde 403.
4. Con `permanente_approvazione = regole`, 60 righe conformi in un giorno con limite 50: 50 in coda (meno il campione), 10 `in_attesa_quota` che passano il giorno dopo; una riga fuori regola resta `da_approvare`.
5. Respingere una riga del campione mette la campagna `in_pausa` per le righe nuove; i seguiti con scadenza vicina proseguono.
6. Una riga che compare in `documento_noto` dopo l'ingresso in coda è `ritirata` prima dell'invio; una pratica con tutte le righe ritirate non parte e non consuma lo slot; con `documento_noto` più vecchio di 24 ore la pratica slitta.
7. La prima pratica verso un ente ha una sola riga; la seconda parte dopo 30 giorni con le righe accumulate (fino a 10 CIG, 5 tipi).
8. Un documento ricevuto produce `riga.documento_ottenuto` con lo sha256 dell'allegato e scaricabile dall'API; il documento entra in `documento_noto`.
9. Il digest del giorno riporta conteggi uguali a quelli calcolati dagli eventi.

## 12. Decisioni per Fabio

| # | decisione | proposta |
|---|---|---|
| P-1 | approvazione per regole (PERM-R12) al posto dell'approvazione di ogni campagna con le sue righe (CAM-R06, CAM-R12) | sì, dopo un periodo con l'alternativa PERM-R16 (un'approvazione al giorno del lotto) di almeno 30 giorni senza righe respinte |
| P-2 | valori iniziali | 50 righe nuove al giorno, campione 5 % con minimo 3, scadenza delle regole 90 giorni |
| P-3 | invio sette giorni su sette (PERM-R21) | deciso da Fabio il 3/12/2026 (D-29); resta il parere della revisione legale sulla decorrenza dei termini |
| P-4 | revisione legale della campagna permanente (richieste generate da un programma, nel tempo, verso molti enti) | prima dell'attivazione, insieme al modello di richiesta (#1) |
| P-5 | pubblica o privata | privata finché la fase 7 della roadmap non è chiusa, come la prima campagna |

## Registro delle revisioni

| versione | data | cambiamento |
|---|---|---|
| 0.2 | 2026-12-03 | PERM-R21 e P-3 allineati alla decisione di Fabio sull'invio sette giorni su sette (D-29, 04 0.15) |
| 0.1 | 2026-12-03 | prima stesura, proposta (obiettivo di Fabio del 3/12/2026, #18): tipo `permanente`, righe via API in ogni stato attivo, deduplicazione su tutta l'istanza, regole versionate con approvazione per regole (proposta, cambia CAM-R06) e alternativa prudente per lotto giornaliero, limite di righe nuove, campione, digest, pausa, composizione allo slot, ritiro automatico, esiti per riga e documenti restituiti al cliente |
