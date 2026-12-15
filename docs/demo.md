---
title: "Demo"
description: "Istanza dimostrativa di Accesso Civico Online: un comando crea qualche mese di campagne, pratiche e PEC finte con enti e CIG reali, passando dal codice vero; credenziali, contenuto e visita guidata di ogni funzione."
---

# Istanza demo

**Versione 0.4 (15/12/2026).** Specifica: [16 § 14 — Istanza demo](spec/16-test.md#14-istanza-demo-richiesta-di-fabio-del-9122026) (DEMO-R01..R12). Richiesta di Fabio Pietrosanti del 9/12/2026.

Un'istanza completa da guardare e provare, **senza nessuna PEC reale**: tre caselle di invio e una di ricezione finte, qualche mese di campagne, richieste, ricevute, risposte degli enti, scadenze, riesami, interpretazioni ed estrazioni. Tutto è passato dal **codice vero** (macchina a stati, scheduler, invio SMTP e lettura IMAP verso server finti locali, ricevute con `daticert.xml`, eventi con catena di hash, archivio sha256) con un orologio simulato dal 6 luglio 2026.

## Provarla online

La demo è pubblicata su **[piattaforma.accessociviconline.it]({{ site.piattaforma }}/accesso/)** (09 DEP-R08).
- Si entra con il pulsante **«Entra nella demo»**, senza scrivere niente, oppure con utente `demo@demo.invalid` e password `demo-accesso-civico`.
- Le iscrizioni sono disattivate e apriranno con le prime campagne pubbliche.
- L'istanza online non invia nulla: niente scheduler, PEC, IMAP o webhook.
- Ogni notte torna allo stato iniziale.
- Le credenziali dell'amministratore elencate sotto valgono solo per la demo creata sul proprio computer.

## Crearla e aprirla

```bash
aco demo crea                   # scala «media», circa 15 minuti
aco serve --dati ~/.local/share/accessociviconline-demo
# poi http://127.0.0.1:8766/
```

- `aco demo crea --scala piccola` (35 enti, 2 minuti, la usa la CI) o `--scala grande` (circa 900 enti, un'ora circa [stima]);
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
| esiti | ogni stato della pratica e ogni esito di chiusura; correzione del destinatario dopo un errore di invio, riformulazione dopo i chiarimenti, difensore civico con esito e termine per confermare il diniego, parere del Garante con proroga del riesame, segnalazione ANAC **preparata e mai inviata** (segno sulla pratica), riapertura, annullamento, ritiro |
| revisioni | da classificare (proposte del LLM finto), posta da smistare (PEC di terzi, newsletter, collegamento debole da confermare), ricevuta orfana, anomalie PEC (consegna ad alias, busta di anomalia), pratiche ferme da 60 giorni e termine del difensore superato, segnalazioni ANAC da inviare a mano: alcune decise, altre aperte da provare |
| pubblicazione | documenti delle risposte della campagna pubblica (A) oscurati in automatico (nome, codice fiscale e PEC del richiedente), pubblicati solo dopo la revisione della persona; uno ripetuto con una parola in più, uno lasciato privato, qualcuno ancora da decidere |
| altro | campagna pubblica (A) con pagine pubbliche oscurate, documenti pubblicati e registro pubblico, webhook di esempio con consegne in attesa, token API e MCP; la campagna permanente (spec 19) non c'è perché è ancora una proposta senza codice |

## I numeri della scala media (9/12/2026)

Misurati da `DEMO.json` della demo creata il 9/12/2026 dopo la chiusura delle lacune (seme 20261209, 832 s su un server condiviso), tempo simulato dal 6/7 al 2/12/2026:

| voce | numero |
|---|---|
| enti reali nelle campagne / nell'anagrafe | 276 / 1.017 (campione di IndicePA) |
| pratiche | 746: 699 chiuse, 28 riesame da decidere, 10 da classificare, 3 in attesa di risposta, 1 riesame inviato, 1 escalation da decidere, 3 annullate, 1 bozza |
| esiti delle chiuse | 429 accolta, 38 accolta con link, 16 parziale, 11 differita, 64 diniego motivato, 1 non motivato, 2 per irragionevolezza, 1 non detenuto, 8 rinviata ad altro ente, 124 silenzio, 1 ritirata, 4 non consegnabile |
| PEC e ricevute | 4.462: 1.219 inviate (744 richieste, 18 riformulazioni, 282 solleciti, 173 riesami, 2 istanze al potere sostitutivo), 809 in entrata (807 risposte, 1 posta ordinaria, 1 busta di anomalia), 2.434 ricevute dei gestori |
| interpretazioni | 1.436, fra cui 2 «parere del Garante» (641 confermate o corrette da una persona); 10 da classificare |
| altre revisioni | 26 scadenze (pratiche ferme da 60 giorni, termine dopo il difensore civico) e 2 segnalazioni ANAC preparate, aperte; posta da smistare, ricevuta orfana e anomalie PEC decise, una busta di anomalia ancora da smistare |
| documenti delle risposte della campagna pubblica | 32: 21 pubblicati nella copia oscurata dopo la revisione, 11 lasciati privati |
| estrazioni dei campi | 1.086 (412 confermate, 77 scartate, 597 da decidere) |
| `invio.rinviato` | 1 (seconda richiesta allo stesso ente nei 7 giorni): prima si ripeteva a ogni giro |
| eventi | 22.702, con catena di hash |
| copertura della specifica | 166/167 voci; l'unica esclusa per scelta è lo stato «archiviata» delle campagne (nessuna regola lo decide) |

La scala piccola (35 enti, 100 pratiche, 574 PEC e ricevute) copre le stesse 166 voci in circa 2 minuti.

## Visita guidata

Con l'istanza avviata (`http://127.0.0.1:8766`), entrando come utente demo:

1. **Cruscotto** `/`: pratiche per stato, revisioni da fare, scadenze.
2. **Campagne** `/io/campagne/`: le 5 campagne dell'osservatorio più quella delle richieste singole e una campagna breve completata. Aprire `/io/campagne/ict-c-psn-progetti/`: pool di caselle con taratura, calendario, KPI, analisi delle risposte (`analisi-kpi.csv`, `analisi-estrazioni.json`).
3. **Pratiche** `/io/pratiche/`: filtrare per stato. Per ogni caso `LEGGIMI-DEMO.md` dà i codici; per esempio un silenzio con riesame in blocco, un diniego con riesame e Garante, un potere sostitutivo, un difensore civico. Nella pagina della pratica: messaggi, ricevute con `daticert`, documenti ricevuti, scadenze, eventi con hash, PDF della richiesta con «DOCUMENTO DIMOSTRATIVO», ZIP della pratica.
4. **Revisioni** `/io/revisioni/`: risposte da confermare o correggere (proposte del LLM finto, alcune sbagliate di proposito), ripiego da valutare; sotto, le altre revisioni (posta da smistare con «collega» ed «estraneo», anomalie PEC, pratiche ferme, segnalazioni ANAC preparate) e i collegamenti alle code **Estrazioni** `/io/estrazioni/` (ogni campo con citazione e confidenza, da correggere o togliere) e **Pubblicazione** `/io/pubblicazione/` (originale e copia oscurata affiancati, «pubblica», «ripeti», «non pubblicare»).
5. **Categorie** `/io/categorie/` e **impostazioni** `/io/impostazioni/` (come amministratore).
6. **Pagine pubbliche** `/campagne/`, `/campagne/ict-a-convenzioni-documenti/`, `/registro/`: dati oscurati, eventi pubblici; nella pagina di una pratica della campagna A i documenti pubblicati, solo nella copia oscurata. Nella demo si vedono anche in modalità locale; restano sul computer (127.0.0.1) e non indicizzabili.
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

## Lacune emerse e chiuse

La prima versione della demo aveva mostrato funzioni previste dalla specifica ma senza servizio, che la demo eseguiva con scorciatoie: correzione del destinatario (T08), riformulazione dopo i chiarimenti (T16), difensore civico (T25, T26), segno della segnalazione ANAC sulla pratica (T27), conferma di un collegamento debole, comunicazione del RPCT sul parere del Garante, revisioni per ricevute orfane, posta non collegata e anomalie, pubblicazione dei documenti con l'oscuramento, coda web delle estrazioni e l'evento `invio.rinviato` ripetuto a ogni giro. **Sono state colmate il 9/12/2026 nel codice vero** (servizi, web, API, CLI e test) e la demo ora usa quei servizi, senza scorciatoie: copertura completa. Restano fuori solo, per scelta o perché non decise, l'invio della segnalazione ANAC (mai automatico), lo stato «archiviata» delle campagne e la campagna permanente (spec 19). Dettaglio in [16 § 14.1](spec/16-test.md#141-lacune-emerse-dalla-demo).

## Registro delle revisioni

- **0.4 (15/12/2026).** Pulsante «Entra nella demo» (16 DEMO-R13, #27).
- **0.3 (14/12/2026).** Demo pubblicata su piattaforma.accessociviconline.it (09 DEP-R08): senza invii, ripristinata ogni notte, iscrizioni disattivate.
- **0.2 (9/12/2026).** Lacune chiuse nel codice e demo senza scorciatoie: correzione del destinatario, riformulazione, difensore civico, segnalazione ANAC preparata, collegamento debole, parere del Garante, revisioni aperte dal codice, pubblicazione con oscuramento, coda delle estrazioni; numeri della scala media rimisurati.
- **0.1 (9/12/2026).** Prima versione: comando, contenuto, visita guidata, marcatura, copia scaricabile.
