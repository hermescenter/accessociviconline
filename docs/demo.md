---
title: "Demo"
description: "Istanza dimostrativa di Accesso Civico Online: un comando crea qualche mese di campagne, pratiche e PEC finte con enti e CIG reali, passando dal codice vero; credenziali, contenuto e visita guidata di ogni funzione."
---

# Istanza demo

**Versione 0.1 (9/12/2026).** Specifica: [16 § 14 — Istanza demo](spec/16-test.md#14-istanza-demo-richiesta-di-fabio-del-9122026) (DEMO-R01..R12). Richiesta di Fabio Pietrosanti del 9/12/2026.

Un'istanza completa da guardare e provare, **senza nessuna PEC reale**: tre caselle di invio e una di ricezione finte, qualche mese di campagne, richieste, ricevute, risposte degli enti, scadenze, riesami, interpretazioni ed estrazioni. Tutto è passato dal **codice vero** (macchina a stati, scheduler, invio SMTP e lettura IMAP verso server finti locali, ricevute con `daticert.xml`, eventi con catena di hash, archivio sha256) con un orologio simulato dal 6 luglio 2026.

## Crearla e aprirla

```bash
aco demo crea                   # scala «media», circa 10-20 minuti
aco serve --dati ~/.local/share/accessociviconline-demo
# poi http://127.0.0.1:8766/
```

- `aco demo crea --scala piccola` (circa 2-3 minuti, la usa la CI) o `--scala grande` (circa 1000 enti);
- `--dati CARTELLA` per un'altra cartella; mai quella vera dell'istanza: il comando la rifiuta;
- `--sostituisci` per ricrearla; `aco demo elimina` per cancellarla (solo cartelle con `DEMO.json`);
- stesso seme, stessa demo: stessi enti, codici di pratica, casi e conteggi.

| accesso | credenziali |
|---|---|
| utente | `demo@demo.invalid` / `demo-accesso-civico` |
| amministratore | `admin@demo.invalid` / `admin-accesso-civico` |
| token API e MCP, segreto del webhook | in `LEGGIMI-DEMO.md` nella cartella della demo (generati a ogni creazione) |

`LEGGIMI-DEMO.md` elenca anche, per ogni caso, i codici delle pratiche da aprire; `DEMO.json` ha i conteggi per stato e tipo e la copertura della specifica.

## Che cosa c'è dentro

| voce | contenuto |
|---|---|
| enti e CIG | **reali**: campione di IndicePA e delle richieste programmate dalle 5 campagne dell'osservatorio [analisi-spesa-ict](https://analisi-spesa-ict.mxmap.it/) (A convenzioni, B acquisti, C Polo Strategico Nazionale, D contratti incerti, E PNRR), con le loro categorie di richiesta e gli schemi di estrazione |
| richiedente | Associazione Hermes **(DEMO)**, codice fiscale fittizio, con una legale rappresentante **fittizia**, carta d'identità «FAC-SIMILE» e firma generata |
| caselle PEC | `richieste-1/2/3@pec.hermes.demo.invalid` (invio, con taratura dei limiti e storico) e `risposte@pec.hermes.demo.invalid` (ricezione); domini `.invalid`, non instradabili |
| programmazione | come l'osservatorio: prima una richiesta singola per ente, poi le campagne A-E una al mese per ente; rampa, finestra 0-24, sette giorni su sette |
| PEC | richieste, solleciti, riesami (singoli e in blocco), istanze al potere sostitutivo; ricevute di accettazione, presa in carico, consegna, mancata consegna, preavviso, virus, non accettazione; errori SMTP temporanei e definitivi, pausa per limite del gestore, casella sospesa e ridistribuzione, cambio di UIDVALIDITY, posta estranea, ricevuta orfana, risposta arrivata alla casella di invio |
| risposte degli enti | **inventate e marcate**: protocollo, risposta automatica, documenti (PDF, PDF scansionati, `.p7m`, DOCX, ODT, XLSX, ZIP annidati, email allegate), link, accoglimento parziale con ripiego soddisfatto e non, diniego per ogni motivo dell'art. 5-bis, irragionevolezza, differimento, controinteressati, chiarimenti e riformulazione, richiesta di identificazione, incompetenza con nuovo ente, richiesta di pagamento, esito del riesame, Garante |
| analisi | interpretazioni ed estrazioni di un LLM finto deterministico (`demo-llm-finto`), revisioni umane aperte e chiuse, correzioni, KPI per campagna |
| esiti | ogni stato della pratica e ogni esito di chiusura; difensore civico, segnalazione ANAC **preparata e mai inviata**, riapertura, annullamento, ritiro |
| altro | campagna pubblica (A) con pagine pubbliche oscurate e registro pubblico, webhook di esempio con consegne in attesa, token API e MCP; la campagna permanente (spec 19) non c'è perché è ancora una proposta senza codice |

## Visita guidata

Con l'istanza avviata (`http://127.0.0.1:8766`), entrando come utente demo:

1. **Cruscotto** `/`: pratiche per stato, revisioni da fare, scadenze.
2. **Campagne** `/io/campagne/`: le 5 campagne dell'osservatorio più quella delle richieste singole e una campagna breve completata. Aprire `/io/campagne/ict-c-psn-progetti/`: pool di caselle con taratura, calendario, KPI, analisi delle risposte (`analisi-kpi.csv`, `analisi-estrazioni.json`).
3. **Pratiche** `/io/pratiche/`: filtrare per stato. Per ogni caso `LEGGIMI-DEMO.md` dà i codici; per esempio un silenzio con riesame in blocco, un diniego con riesame e Garante, un potere sostitutivo, un difensore civico. Nella pagina della pratica: messaggi, ricevute con `daticert`, documenti ricevuti, scadenze, eventi con hash, PDF della richiesta con «DOCUMENTO DIMOSTRATIVO», ZIP della pratica.
4. **Revisioni** `/io/revisioni/`: risposte da confermare o correggere (proposte del LLM finto, alcune sbagliate di proposito), ripiego da valutare, segnalazione ANAC da approvare.
5. **Categorie** `/io/categorie/` e **impostazioni** `/io/impostazioni/` (come amministratore).
6. **Pagine pubbliche** `/campagne/`, `/campagne/ict-a-convenzioni-documenti/`, `/registro/`: dati oscurati, eventi pubblici. Nella demo si vedono anche in modalità locale; restano sul computer (127.0.0.1) e non indicizzabili.
7. **API** `/api/v1/docs` con il token di `LEGGIMI-DEMO.md` (`Authorization: Bearer …`); **MCP** con `aco --dati <cartella> mcp --utente demo@demo.invalid` (extra `[mcp]`).
8. **Riga di comando**: `aco --dati <cartella> pratica mostra CODICE`, `aco --dati <cartella> campagna mostra ict-d-contratti-incerti`, `aco --dati <cartella> estrazione kpi ict-c-psn-progetti`, `aco --dati <cartella> pec caselle`, `aco --dati <cartella> eventi rigioca`.

## Perché tutta questa marcatura

Gli enti e i CIG sono veri, le risposte no. Per non far credere a nessuno che un ente abbia risposto così:

- ogni pagina ha la fascia rossa **«DEMO — dati inventati, nessuna PEC reale»**, `noindex` e l'intestazione `X-Robots-Tag`;
- ogni PDF prodotto dall'istanza ha l'intestazione **«DOCUMENTO DIMOSTRATIVO»**, ogni documento allegato a una risposta la stessa scritta;
- ogni risposta inventata porta il marcatore `DEMO-Rnnnnn` e la frase «RISPOSTA DIMOSTRATIVA: testo inventato…, non è una comunicazione di» l'ente;
- l'istanza ascolta solo su questo computer, i job periodici sono spenti, le caselle puntano a domini `.invalid` e, con `demo = true`, il trasporto PEC rifiuta ogni server che non sia locale. Durante la creazione una guardia blocca e registra ogni connessione fuori dalla macchina: il test la vuole vuota.

## Copia scaricabile

La cartella si rigenera uguale con `aco demo crea` (stesso seme e stesso codice: stessi enti, codici di pratica, casi e conteggi). Una copia pronta della scala media, compressa, è preparata come asset della release `demo-2026-12-09` del repository: quando è pubblicata la si scarica, si scompatta e si avvia con `aco serve --dati <cartella>` (con una versione di ACO uguale o successiva, che applica da sé le migrazioni).

## Lacune emerse

La demo ha mostrato funzioni previste dalla specifica ma ancora senza servizio: riformulazione dopo i chiarimenti (T16), correzione del destinatario (T08), difensore civico (T25, T26), conferma di un collegamento debole, flag della segnalazione ANAC (T27), tipo per la comunicazione interlocutoria del RPCT, revisioni per ricevute orfane, posta non collegata e anomalie, pubblicazione dei documenti ricevuti con l'oscuramento (le pagine pubbliche mostrano pratiche ed eventi, non documenti), campagna permanente (spec 19, ancora una proposta). Elenco in [16 § 14.1](spec/16-test.md#141-lacune-emerse-dalla-demo).

## Registro delle revisioni

- **0.1 (9/12/2026).** Prima versione: comando, contenuto, visita guidata, marcatura, copia scaricabile.
