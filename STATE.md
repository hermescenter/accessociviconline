# STATE — punto di ripresa

Per chiunque riprenda il lavoro, umano o Claude. Si aggiorna a ogni avanzamento (regola in AGENTS.md).

**Ultimo aggiornamento:** 2026-12-11 — campagna «valutazione comparativa» preparata fino alla prova a secco.

## Come si lavora qui
- Sessione Claude dedicata «accesso-civico-online» (tmux `claude`, finestra omonima, e sessione tmux `accesso-civico-online`; remote control con lo stesso nome). Da qui si coordinano **sviluppo e operations** di Accesso Civico Online (ACO).
- Prima di iniziare: `AGENTS.md` (regole: spec, indice, roadmap, DECISIONI, sito e llms.txt nello stesso commit; `tools/controlla_docs.py` verde; test e CI verdi su Linux, macOS, Windows; nessuna PEC reale senza Fabio), `DECISIONI.md`, `docs/spec/index.md` § 5.0 «Stato reale», issue aperte.
- Push con `gh` come ubuntu (HTTPS). CI: `gh run list -w test`; macOS è lento (~35 min) e a volte GitHub annulla i job per mancanza di runner: si rilancia con `gh run rerun <id> --failed`.
- Server condiviso e con poca memoria (11/12: ~1 GB libero su 31): niente lavori pesanti in parallelo; la creazione della demo «media» dura ~14 minuti.
- Il bot Telegram di sviluppo pubblica sintesi AI alle 9:07, 13:07, 19:07 (`strumenti/sintesi_telegram.py`, cron di ubuntu, segreti in `~/.local/share/aco-bot/env`).

## Stato (11/12/2026)
- MVP M1-M6 fatto e provato senza invii reali; 555 test; spec 01-20; sito https://hermescenter.github.io/accessociviconline/ (Bootstrap Italia in copia locale dal 10/12).
- Funzioni recenti: categorie di richiesta (spec 17), ambito soggettivo e blocco «Ambito di applicazione» (spec 18), richieste fino a 10 CIG, persona giuridica (Associazione Hermes), prima richiesta singola poi una al mese, pool di caselle con ruoli (1 ricezione + N invio), taratura dei limiti a ritmo costante 24h 7/7, analisi delle risposte solo LLM con schemi di estrazione e KPI (spec 20), interfaccia degli scambi con allegati e contenitori, firme digitali trattate come rumore (mai verificate né mostrate), demo completa (`aco demo crea`, docs/demo.md, issue #21), lacune della spec chiuse (T08, T16, T25-T27, parere del Garante, revisioni, pubblicazione con oscuramento, coda estrazioni).
- Campagna «valutazione comparativa» (progetto hermescenter/valutazionecomparativa, D-29 dell'11/12/2026, issue #19 e #21 di quel repository): tutti gli enti che dal 2024 hanno acquistato software, anche in cloud o SaaS, con la valutazione comparativa (art. 68 CAD) chiesta per al massimo 10 CIG per ente: uno Microsoft, uno Google, uno per gestionale principale, il resto per importo; il SaaS è software, il cloud senza software no (D-30). Selezione dai dati dell'Osservatorio ICT (regola 0.2): 11.713 enti, 44.594 CIG. Imbuto del software chiesto all'Osservatorio (mxmap-it/analisi-spesa-ict#92). Categoria `valutazione-comparativa-art68` e schema di estrazione in `strumenti/campagna_aco/` di quel repository. Prova a secco completa riuscita l'11/12 in un'istanza locale con richiedente e caselle finte (`.lavoro/vc-prova`, non in git): calendario di circa 12 settimane con una casella. Partenza intorno a gennaio 2027, solo dopo il decreto di riordino del CAD in GU e con il via libera di Fabio.
- Campagne dell'osservatorio (analisi-spesa-ict #86): 5 campagne A-E, 13.089 richieste a 8.068 enti; pagina https://analisi-spesa-ict.mxmap.it/progetto/campagne-accesso-civico-ict/ ; lo strumento dell'osservatorio crea le campagne via API fino alla prova a secco.

## In attesa di Fabio
- Caselle PEC reali per il collaudo (#9) e caselle per la campagna (1 ricezione + 3 invio, gestori diversi).
- Revisione legale del modello e delle domande (#1; documenti: modello https://claude.ai/artifact/5USNu1gdLnSWpTPNdiGtNe, revisione https://claude.ai/artifact/LC6NW82PoHpPqzB2HTunSe).
- Autorizzazione agli invii dopo il rendiconto del risultato parziale (analisi-spesa-ict #78).
- Decisioni aperte: scenario per stare nei 4 mesi (S7 proposto), Trenitalia/RAI, approvazione per regole della campagna permanente (D-28, spec 19), housing PSN cloud o no, solo spostamenti confermati nei numeri pubblicati, T08 con PDF rigenerato e nuova approvazione (proposta), D-23/D-24 (#15), D-25 invito a pubblicare.
- Bozza di release della demo `demo-2026-12-09` da pubblicare (va rigenerata dopo le ultime modifiche).

## Proposta di sviluppo per la campagna «valutazione comparativa» (A-14 di quel progetto)
- Categoria di richiesta con due campi facoltativi: `informazioni` (paragrafi nel corpo, dichiarati come non modificativi dell'oggetto) e `allegati` (testo fisso reso in PDF e unito alla richiesta). Servono per il § 3 e l'Allegato 1 del modello di richiesta 0.5 di quel progetto. Spec 17, nuova versione del modello di richiesta, test. Da fare solo con l'ok di Fabio.
- Enti fuori IndicePA: 638 enti (4.519 CIG) restano fuori perché le righe di campagna richiedono il codice IPA.

## MCP come interfaccia AI alle campagne (#22, 11/12/2026)
- Richiesta di Fabio: governare le campagne dalla chat (Claude, ChatGPT), con notifiche e verifiche degli avanzamenti, e LLM sul server o sul client. Oggi via MCP non esistono invio, approvazioni e attivazioni (MCP-R16): decisione di Fabio fra le strade A, B e C dell'issue (proposta A: approvazione con un link web di conferma).

## Indirizzo definitivo: cosa aggiornare quando cambia (Fabio, 14/12/2026)

Oggi il sito è `https://hermescenter.github.io/accessociviconline/`. Quando arriva il dominio definitivo, aggiornare:
- **GitHub, impostazioni del repository:**
  - homepage (`gh repo edit --homepage …`);
  - descrizione;
  - immagine di anteprima social (Settings → Social preview), da `docs/brand/png/anteprima-github.png`. Si carica con `/home/ubuntu/bin/gh-social-preview hermescenter/accessociviconline docs/brand/png/anteprima-github.png` (passa dal Chrome condiviso, dove Fabio è collegato a GitHub; caricata la prima volta il 14/12/2026). Prima va rigenerata: l'indirizzo è scritto nella banda in basso di `docs/brand/anteprima-github.svg` (`cd docs/brand/png && convert -density 96 ../anteprima-github.svg anteprima-github.png`).
- **Altre immagini:** `docs/assets/og.svg`, `docs/brand/anteprima-social.svg` e le copertine del kit (`docs/brand/genera.sh`).
- **Codice:**
  - `SITO` in `src/aco/pratiche/pdf.py`: è l'indirizzo citato nelle richieste, alla voce sulla politica di invio del modello v6;
  - `strumenti/sintesi_telegram.py`;
  - `src/aco/web/demo.py`, `src/aco/cli/demo.py`, la categoria `web/categorie.html`, i dati della demo;
  - `tools/controlla_docs.py`.
- **Documenti:** `README.md`, `docs/llms.txt`, `docs/robots.txt`, `docs/brand/index.md` (descrizione del bot Telegram), `docs/mockup/index.html`, `pipeline/snapshot.json` solo se cambia anche il server degli snapshot.
- **Bot Telegram:** descrizione e immagine della descrizione (BotFather).

Elenco completo: `grep -rl 'hermescenter.github.io/accessociviconline' --exclude-dir=.git --exclude-dir=.venv .`

## Prossimi passi possibili (operations)
- Istanza ACO sul server per le campagne (utente dedicato, Caddy, dominio: forse sotto hermescenter.org, da decidere) — prepararla senza esporla finché Fabio non decide.
- Collaudo con le caselle reali appena arrivano: taratura, ricevute, lettura IMAP; raccogliere i testi degli errori (#6).
- Campagna permanente (spec 19) solo dopo la decisione D-28.
