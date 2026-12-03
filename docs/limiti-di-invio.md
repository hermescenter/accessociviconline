---
description: "Politica di invio di Accesso Civico Online: al massimo una richiesta ogni N giorni per ente pubblico (predefinito 7), pochi documenti individuati, invii distribuiti nelle 24 ore da più caselle PEC con limiti misurati, sospensione automatica."
title: Politica di invio
---

# Politica di invio: limiti per non pesare sugli enti

**Versione 0.11 (3/12/2026).** Questi limiti sono **pubblici** e sono il default della piattaforma. Una campagna può renderli più restrittivi; una **campagna pubblica non può allentarli**. Un'istanza privata può cambiarli, ma la dashboard pubblica mostra sempre i limiti effettivi di ogni campagna.

## Il parametro principale: 1 richiesta ogni N giorni per ente

| parametro | default | a cosa serve |
|---|---|---|
| `giorni_fra_richieste_per_ente` | **7** | **serve a non dare noia all'ente.** Fra due richieste nuove allo stesso ente passano almeno N giorni, contando **tutte** le campagne e tutti i richiedenti della piattaforma. Così il carico su ogni ufficio resta quello di un cittadino qualunque. |

È un solo numero, facile da cambiare (decisione di Fabio Pietrosanti, 1/12/2026, D-01). Esempio con N = 7: se il Comune X riceve una richiesta venerdì 4/12, la successiva parte non prima di venerdì 11/12. Non c'è più una seconda regola sulla «settimana di calendario».

**Una PEC che non è mai partita consuma comunque lo slot** (D-07): se l'invio fallisce (quota del gestore, non accettazione), l'ente non riceve un nuovo tentativo prima di N giorni. È la scelta prudente: meglio un ritardo che due messaggi ravvicinati.

## Gli altri limiti

| limite | default | perché |
|---|---|---|
| richieste aperte per ente, per campagna | 1 | una richiesta alla volta per lo stesso tema |
| tipi di documento per richiesta (`tipi_documento_per_richiesta`) | ≤ 5, individuati per nome (es. «contratto con il capitolato», «offerta economica aggiudicata») | carico prevedibile, niente «tutti gli atti» |
| contratti (CIG) dello stesso ente per richiesta (`cig_per_richiesta`) | ≤ 10, ciascuno con gli stessi tipi di documento | meno richieste allo stesso ente; i contratti dello stesso ente si cercano negli stessi archivi |
| richiesta singola (`richiesta_singola`) | no; una campagna la può accendere | la prima richiesta a un ente chiede **un solo tipo di documento per al massimo un contratto** |
| prima la richiesta singola (`prima_richiesta_singola`) | no; una campagna la può accendere | le richieste aggregate partono verso un ente solo dopo la sua richiesta singola; con `giorni_fra_richieste_per_ente` = 30 nella campagna, **una richiesta al mese per ente** |
| invii per giorno, stesso dominio PEC destinatario (`invii_giorno_dominio`) | **nessun limite** (default, decisione di Fabio del 2/12/2026; valore 0); un'istanza lo può accendere con un valore positivo, una campagna lo può accendere o stringere | il limite vale per ente, non per gestore o dominio PEC: vedi sotto |
| invii per casella mittente (`max_per_minuto`, `max_per_ora`, `max_per_giorno`) | quelli del contratto della casella; se non noti 5 / 60 / 150; con la **taratura** si parte da 2 / 20 / 50 e si sale piano (vedi sotto) | rispettare i limiti e l'antispam del gestore PEC mittente ([limiti dei gestori PEC](analisi/limiti-gestori-pec.md)) |
| invii per giorno, totale della campagna | ≤ 500 (rampa: 50 → 200 → 500 nelle prime tre settimane) | assorbire risposte e anomalie |
| orario di invio (`finestra_oraria`) | **tutti i giorni**, **0-24**, invii distribuiti in modo uniforme con variazione casuale e a ritmo costante (decisioni di Fabio del 2/12/2026 e del 3/12/2026); una campagna può restringerlo, per esempio a 9-12 | nessun picco sullo stesso protocollo; i limiti della casella si rispettano su tutta la giornata |
| invii di sabato e domenica, nei festivi, il giorno prima di festivi e dal 5 al 25 agosto | **sì** di default (decisione di Fabio del 3/12/2026); ogni esclusione resta un'opzione dell'istanza, spenta | il carico sull'ente non cambia (protocolla nei suoi giorni lavorativi e i termini decorrono dalla consegna); il software non ha ragioni tecniche per fermarsi. L'effetto della consegna nei festivi sui termini è una domanda per la [revisione legale](legale/analisi.md) |
| sospensione automatica | dinieghi per irragionevolezza > 2 %, o anomalie PEC > 5 % in un giorno | revisione umana prima di proseguire |
| sollecito | 1, al giorno 25 | promemoria, non pressione |

**Perché i tipi e non i contratti** (decisione di Fabio Pietrosanti, 2/12/2026). Il lavoro dell'ufficio cresce soprattutto con i **tipi** di documento da cercare (contratto, offerta, documentazione tecnica): per i contratti dello stesso ente si aprono gli stessi archivi e gli stessi fascicoli. Esempio: 3 tipi di documento per 10 CIG del Comune X sono **una** richiesta, invece di 10 richieste che, con 1 richiesta ogni 7 giorni, durerebbero più di due mesi. Oltre 10 CIG la richiesta non si spezza: i contratti restanti vanno in una campagna o in un giro successivo, che rispetta il limite per ente.

**Nessun limite per dominio PEC** (decisione di Fabio Pietrosanti del 2/12/2026; la 0.6 la indicava ancora come proposta). Il limite di invio vale per **ente** destinatario (1 richiesta ogni N giorni), non per gestore o dominio PEC: molti enti condividono il dominio di un gestore (`pec.it`, `legalmail.it`) o di una rete regionale (`pec.regione.lombardia.it`) e un limite per dominio rallenterebbe le campagne senza proteggere il singolo ente. L'antispam dei gestori si governa con i limiti della casella mittente. Esempio: 10 comuni con PEC `@pec.it` partono lo stesso giorno, se la rampa e la casella lo consentono.

- Default: `invii_giorno_dominio` = 0 (nessun limite).
- Un'istanza può riaccenderlo con un valore positivo nella riga `invii_giorno_dominio` di `parametro_istanza` (es. 3: i 10 comuni partono in 4 giorni, 3+3+3+1); una campagna lo può accendere o stringere, mai allargarlo.

In ogni caso la prova a secco mostra il carico per dominio e una campagna può solo stringere il limite.

Solleciti, riesami e segnalazioni relativi a una richiesta già inviata **non** contano nel limite: sono il seguito della stessa pratica. Il riesame è previsto dall'art. 5 c. 7 d.lgs. 33/2013 (<https://www.normattiva.it/uri-res/N2Ls?urn:nir:stato:decreto.legislativo:2013-03-14;33>); il sollecito non ha una norma specifica ed è una nostra scelta di prassi; la segnalazione ad ANAC segue la sua disciplina [da verificare la base normativa precisa]. Se una campagna vorrebbe scrivere a un ente contattato negli ultimi N giorni, l'invio slitta e la dashboard lo mostra.

## La casella del richiedente

I limiti della casella vengono dal **contratto del gestore** PEC, non dalla piattaforma. Se non si conoscono, valgono 5 invii al minuto, 60 all'ora e 150 al giorno: sono sotto i limiti pubblicati più stretti delle caselle ordinarie (6 al minuto per Legalmail, 200 al giorno per Postecertifica Base). Fino alla versione 0.8 il default era 100 al giorno, un valore senza fonte.

Per una campagna non basta il numero: alcune caselle ordinarie **vietano per contratto l'invio da programma** (Poste/Postel, Legalmail ordinaria) e Aruba lo ammette solo con la sua approvazione. L'analisi proponeva una casella fatta per gli invii automatizzati (Legalmail Massiva, 60 messaggi al minuto e 10.000 al giorno da contratto); Fabio l'ha scartata per il costo e ha deciso più caselle economiche con limiti misurati (sezione seguente). Gestori, piani, prezzi e fonti: [limiti di invio dei gestori PEC](analisi/limiti-gestori-pec.md).

## Più caselle, limiti misurati (decisione di Fabio del 2/12/2026)

Invece di una casella «massiva» (Legalmail Massiva, 450 € + IVA l'anno, scartata per il costo) una campagna usa **più caselle PEC economiche**, anche di gestori diversi.

- **Pool di invio.** Ogni nuova richiesta parte dalla casella con più capacità libera oggi, in proporzione ai suoi limiti: con due caselle da 150 al giorno e una da 300, la terza invia metà delle richieste. Da lì in poi la pratica resta legata a quella casella; solleciti e riesami partono dalla stessa casella, o da un'altra del pool se quella è sospesa. Il limite per ente non cambia: l'ente riceve sempre al massimo una richiesta ogni N giorni, da qualunque casella parta.
- **Taratura.** I gestori non pubblicano i limiti reali di molte caselle. Una casella nuova parte da **2 invii al minuto, 20 all'ora, 50 al giorno**; dopo ogni giorno in cui li ha quasi raggiunti senza problemi i limiti crescono del 25 %, fino a un massimo scelto (default 500 al giorno) e mai oltre i limiti pubblicati dal gestore. Al primo segnale (errore di limite, rifiuto, ricevute di accettazione in forte ritardo) la casella torna all'ultimo valore che ha funzionato e ci resta. Ogni passo si registra, con il testo dell'errore del gestore.
- **24 ore, 7 giorni su 7, ritmo costante.** Gli invii si distribuiscono in tutta la giornata, ogni giorno (dal 3/12/2026 anche sabato, domenica, festivi e agosto), con istanti irregolari: con 150 invii al giorno, in media uno ogni 10 minuti. Il ritmo è **costante**: a ogni giro dello scheduler (ogni 5 minuti) parte al massimo la quota di `invii del giorno / 288`, più un margine del 20 % per la variazione casuale; se la campagna parte alle 18 o una casella resta in pausa un'ora, il tempo perso non si recupera con una raffica. Così la taratura misura i limiti inviando al valore corrente in modo uniforme: con 50 al giorno per casella, un invio ogni 28,8 minuti in media. Esempio della prima campagna: 1 casella di sola ricezione e 3 caselle di invio di gestori diversi; partono a 50 al giorno ciascuna (150 in tutto), e ogni casella sale del 25 % dopo ogni giorno in cui ha inviato almeno l'80 % del suo limite senza segnali. Se l'invio notturno cambi la decorrenza dei termini è una domanda aperta per la [revisione legale](legale/analisi.md).
- **Una casella si ferma, le altre continuano.** Se il gestore mette in pausa o sospende una casella, i nuovi invii vanno sulle altre e il proprietario della campagna riceve un avviso; la campagna si sospende solo se non resta nessuna casella di invio.
- **Casella di ricezione separata.** Una campagna può indicare una casella che riceve soltanto: è il domicilio digitale scritto nella richiesta («Domicilio digitale per ogni comunicazione relativa alla presente istanza») e l'indirizzo di risposta di ogni messaggio. Così la sospensione di una casella di invio, che per molti gestori blocca anche la ricezione, non fa perdere le risposte degli enti. La piattaforma legge comunque anche tutte le caselle di invio.

Rischi noti dalle condizioni dei gestori: alcune caselle ordinarie vietano l'invio da programma, Aruba vieta più account per aggirare i limiti, una sospensione blocca anche la ricezione. Sono registrati con le fonti nella [decisione D-27](https://github.com/hermescenter/accessociviconline/blob/main/DECISIONI.md) e nell'[analisi dei gestori](analisi/limiti-gestori-pec.md).

## Mancate risposte e riesame

Nelle campagne, quando l'ente non risponde entro 30 giorni, il riesame si decide **in blocco** per tutte le pratiche senza risposta (D-05); resta comunque un atto per singola pratica verso il responsabile della prevenzione della corruzione e della trasparenza (RPCT) dell'ente (art. 5 c. 7 d.lgs. 33/2013). I dinieghi motivati si valutano uno per uno.

## Chi può fare cosa

Esistono solo due ruoli: **utente** e **amministratore**. Qualunque utente può creare una campagna, anche pubblica (D-11). Chi crea la campagna ne è il proprietario: approva i testi, fa le revisioni (compresa la verifica legale dei testi) e decide i riesami. L'amministratore gestisce l'istanza e può sospendere qualunque campagna.

La stima del carico è scritta nella richiesta: «si chiedono N documenti già esistenti, in formato elettronico, senza elaborazione; è sufficiente indicare il link se già pubblicati».

---

*Registro delle revisioni.* 0.11 (3/12/2026): decisione di Fabio (D-29): invii 7 giorni su 7 (sabato, domenica, festivi, prefestivi e 5-25 agosto non più esclusi di default, restano opzioni dell'istanza); ritmo costante della distribuzione e della taratura; prima campagna con 1 casella di ricezione e 3 di invio (04 LIM-08, SCH-R02.6; 02 PEC-R05d, PEC-R20). 0.10 (2/12/2026): decisione di Fabio (D-27): più caselle economiche invece di Legalmail Massiva; nuova sezione «Più caselle, limiti misurati» (pool di invio, taratura da 2 / 20 / 50, casella di ricezione separata, avviso e ridistribuzione); orario di invio 0-24 con distribuzione uniforme al posto di 9-12 (04 LIM-07, CAM-R03b, CAM-R03c, SCH-R43; 02 PEC-R05d, PEC-R03f). 0.9 (2/12/2026): limiti della casella dal contratto del gestore; default 5 / 60 / 150 al posto di 100 al giorno, che non aveva fonte; nuova sezione «La casella del richiedente» con il rimando all'[analisi dei gestori PEC](analisi/limiti-gestori-pec.md) (02 PEC-R05b, 04 LIM-10; #6). 0.8 (2/12/2026): limiti di campagna `richiesta_singola` e `prima_richiesta_singola` per «prima richiesta singola, poi una aggregata al mese» (04 CAM-R04c, CAM-R04d, LIM-04c, LIM-04d; decisione di Fabio). 0.7 (2/12/2026): nessun limite per dominio PEC di default (`invii_giorno_dominio` = 0), decisione di Fabio del 2/12/2026; un'istanza o una campagna lo possono accendere (04 LIM-05, LIM-R07). 0.6 (2/12/2026, superata dalla 0.7): il limite per dominio PEC torna a 3 al giorno di default (scenario prudente); toglierlo è una proposta in attesa di decisione di Fabio, non una decisione (correzione della 0.5); due scenari descritti; spegnimento d'istanza con il valore 0 (04 LIM-05, LIM-R07). 0.5 (2/12/2026, superata dalla 0.6): tolto il limite di 3 invii al giorno per dominio PEC destinatario, ora disattivo di default (`invii_giorno_dominio` = null) e attivabile solo come limite più stretto; il limite vale per ente; resi espliciti i limiti per casella mittente (04 LIM-05, LIM-R07; decisione di Fabio). 0.4 (2/12/2026): il limite di 5 conta i tipi di documento; fino a 10 CIG dello stesso ente per richiesta, ciascuno con gli stessi tipi (04 CAM-R04, CAM-R04b; decisione di Fabio). 0.3 (1/12/2026): parametro unico `giorni_fra_richieste_per_ente` (default 7) al posto di «1 a settimana»; PEC non partita consuma lo slot; riesame in blocco per i silenzi; solo ruoli utente/amministratore; campagne pubbliche aperte a tutti. 0.2 (1/12/2026): prima versione pubblica.
