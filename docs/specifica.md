---
title: Specifica funzionale
---

# Specifica funzionale

**Versione 0.1 (1/12/2026), per revisione collaborativa.**

## 1. Scopo

Gestire richieste di accesso civico generalizzato via PEC, singole o in **campagne** fino a decine di migliaia di enti, seguendo ogni pratica dall'invio alla chiusura (documenti ricevuti, diniego, riesame, segnalazione), con misure, dashboard, open data e trasparenza pubblica opzionale.

## 2. Attori

| attore | cosa fa |
|---|---|
| **Utente** | account sulla piattaforma; crea pratiche e campagne; riceve notifiche personali |
| **Richiedente** | soggetto giuridico della richiesta: persona fisica, oppure persona giuridica rappresentata da una persona fisica (rapporto: legale rappresentante, delegato, socio, dipendente) |
| **Revisore legale** | approva template, varianti, riesami ed esposti |
| **Operatore di campagna** | carica la campagna, controlla le anomalie, decide le escalation |
| **Sistema esterno** | es. analisi-spesa-ict: crea campagne e legge esiti via API privata |
| **Pubblico** | consulta campagne pubbliche, log, documenti, bot Telegram pubblico |

## 3. Oggetti

- **Profilo utente**: identità di accesso, ruoli, preferenze di notifica (email, Telegram personale).
- **Richiedente**: anagrafica (persona fisica: nome, CF, nascita, residenza; persona giuridica: denominazione, CF/P.IVA, sede) + **documenti della persona fisica** (documento d'identità, scadenza; delega o visura per la persona giuridica) + rapporto persona fisica ↔ persona giuridica.
- **Casella PEC**: uno o più account (IMAP/SMTP del gestore), legati a un richiedente; limiti del gestore; stato di salute.
- **Ente**: da IndicePA (codice IPA, CF, PEC, categoria) + **mappatura accesso civico** (§ 6).
- **Template**: modello legale versionato (richiesta, sollecito, riesame, esposto), con revisione legale registrata.
- **Campagna**: oggetto, elenco enti con parametri per ente (es. CIG), template, richiedente, casella, limiti di invio, visibilità (pubblica/privata), calendario.
- **Pratica**: una richiesta a un ente; ha il PDF unico, i messaggi PEC, gli stati, le scadenze, i documenti ricevuti, l'interpretazione delle risposte.
- **Messaggio PEC**: busta, `daticert.xml`, ricevute, messaggio originale, allegati, sha256 di tutto.
- **Documento ricevuto**: file o link, con sha256, tipo, esito dell'oscuramento, visibilità.
- **Evento**: ogni cambio di stato, append-only (base del log pubblico e delle statistiche).

## 4. Stati

### 4.1 Stati PEC di ogni messaggio inviato

`in coda → inviato → accettazione ricevuta → consegna ricevuta` ; rami di errore: `non accettazione`, `mancata consegna` (casella piena, destinatario inesistente, non PEC), `preavviso di mancata consegna`, `rilevazione virus`, `nessuna ricevuta entro 24 h` (anomalia).

La piattaforma **sbusta** ogni messaggio in arrivo: riconosce il tipo dalla busta (`X-Ricevuta`, `X-Trasporto`), legge `daticert.xml`, verifica la firma S/MIME del gestore, estrae `postacert.eml` e gli allegati, collega il messaggio alla pratica (Message-ID, `X-Riferimento-Message-ID`, codice pratica nell'oggetto).

**Anomalie misurate e allertate**: ricevute mancanti o tardive; firma del gestore non valida; destinatario non PEC (risposta da casella ordinaria); PEC dell'ente in IndicePA errata; caselle piene; rimbalzi ripetuti sullo stesso dominio; ritardo medio di consegna per gestore.

### 4.2 Stati della pratica (workflow legale)

```
bozza → approvata → in coda → inviata → consegnata
  → [risposta] → documenti forniti | link fornito | richiesta chiarimenti → riformulata
                 | controinteressati (termine sospeso) | diniego motivato | diniego non motivato
                 | differimento | rinvio ad altro ente | risposta senza documenti
  → [giorno 25 senza risposta] sollecito inviato
  → [giorno 31 senza risposta o diniego contestabile] riesame RPCT inviato
  → [RPCT risponde] esito riesame | [giorno 20+ silenzio] silenzio RPCT
  → [decisione umana] segnalazione ANAC (RPCT in copia) | ricorso/difensore civico (fuori piattaforma, registrato)
  → chiusa (con esito finale)
```

I termini si calcolano in giorni di calendario dalla **ricevuta di consegna**, con sospensione per controinteressati (fino a 10 giorni) e regole configurabili.

## 5. Interpretazione delle risposte (LLM)

Ogni messaggio in arrivo (testo + allegati estratti) passa a un LLM con istruzioni versionate che restituisce un JSON:
`{tipo: documenti|link|chiarimenti|diniego|differimento|controinteressati|incompetenza|ricevuta_protocollo|altro, motivi_diniego: [art. 5-bis ...], documenti_citati, link, scadenze_nuove, sintesi, confidenza}`.

- confidenza alta + tipo non critico (es. ricevuta di protocollo) → stato aggiornato automaticamente;
- dinieghi, chiarimenti, confidenza bassa → **coda di revisione umana**;
- la sintesi è mostrata nella pratica e, per campagne pubbliche, nel log pubblico;
- modello, versione delle istruzioni e input sono registrati (riproducibilità).

## 6. Mappatura degli enti

Un crawler rispettoso visita Amministrazione trasparente > Altri contenuti > Accesso civico di ogni ente e registra:
- se esiste un **ufficio dedicato** all'accesso civico (nome, PEC, email) o se si usa l'**URP** o il protocollo generale;
- il **modulo** che l'ente chiede di usare (PDF/DOCX/online), con sha256 e campi riconosciuti;
- il **registro degli accessi** (presenza, ultima data di aggiornamento);
- il nome del **RPCT** e il suo recapito.

Regola di instradamento: ufficio dedicato > ufficio indicato in AT > URP > PEC istituzionale IndicePA. Ogni scelta è motivata nella pratica.

Prodotti: **open data** (CSV/JSON, CC BY) e **dashboard** della mappatura (quanti enti hanno ufficio, modulo, registro aggiornato; per regione, categoria).

## 7. Campagne

- Caricamento da CSV/JSON o API: una riga per ente con le variabili del template.
- **Prova a secco** obbligatoria: genera tutti i PDF, controlla i limiti, mostra il calendario di invio.
- Approvazione (operatore + revisore legale per template nuovi).
- Invio secondo la [politica di invio](limiti-di-invio.md); sospensione automatica sulle soglie.
- **Dashboard di campagna**: imbuto degli stati, esiti per tipo, tempi di risposta (mediana, distribuzione), scadenze imminenti, anomalie PEC, mappa per regione, classifica degli enti più rapidi e più lenti, documenti ricevuti.

## 8. Trasparenza delle campagne pubbliche

- Pagina pubblica della campagna: oggetto, limiti applicati, richiedente (nome dell'organizzazione), stato di ogni pratica, PDF inviati, risposte (oscurate), documenti scaricabili.
- **Log pubblico** append-only (eventi con data, pratica, stato, sha256), esportabile.
- **Bot Telegram pubblico** della campagna: riepilogo quotidiano e settimanale, eventi notevoli (primo documento ricevuto, dinieghi, riesami).
- Notifiche **personali** dell'utente (bot privato): scadenze, revisioni da fare, anomalie.

## 9. API

- **Pubblica** (lettura, senza autenticazione): campagne pubbliche, pratiche, eventi, documenti, mappatura enti, statistiche.
- **Privata** (token, ruoli): creare campagne e pratiche, caricare elenchi, approvare, leggere code di revisione, webhook sugli eventi.
- OpenAPI 3.1 pubblicata; formato degli eventi stabile per l'integrazione con altri progetti.

## 10. Architettura proposta

| componente | scelta proposta (da valutare) |
|---|---|
| backend e API | Python (FastAPI) + PostgreSQL |
| code e scheduler | worker con coda su PostgreSQL (niente servizi esterni obbligatori) |
| PEC | IMAP/SMTP del gestore; parser della busta e verifica S/MIME |
| PDF | template HTML → PDF (WeasyPrint), firma digitale opzionale (PAdES) |
| LLM | interfaccia astratta: modello remoto o locale |
| archivio | file content-addressed (sha256), append-only |
| frontend | web app; pagine pubbliche statiche rigenerate |
| Telegram | bot API, un bot pubblico per istanza + bot personale |

Componenti riusabili da valutare prima di scrivere codice: librerie Python per PEC (parsing `daticert.xml`), esperienze FOIA esistenti (es. piattaforme tipo Alaveteli/FragDenStaat per i workflow), strumenti IndicePA.

## 11. Requisiti non funzionali

- ogni pratica e ogni stato riproducibili dagli eventi; nessuna cancellazione;
- sicurezza: documenti d'identità cifrati a riposo, mai pubblici; segreti delle caselle PEC fuori dal database;
- scala: 50.000 pratiche per campagna, 500 invii/giorno, risposte elaborate entro 1 ora;
- accessibilità delle pagine pubbliche (WCAG 2.1 AA).
