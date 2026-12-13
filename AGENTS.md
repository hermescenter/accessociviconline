# AGENTS.md — regole per chi lavora su questo repository (persone e agenti AI)

Vale per qualunque agente (Claude Code, Codex, Cursor, Copilot, Gemini…) e per le persone. Per partire da zero con il proprio agente: [AGENT-QUICKSTART.md](AGENT-QUICKSTART.md) (un prompt per provare ACO, uno per contribuire). `CLAUDE.md` rimanda qui: se una regola cambia, si cambia **qui** e si annota il perché in `DECISIONI.md`.

## 1. Prima di iniziare

1. Leggi `DECISIONI.md` (decisioni prese e aperte) e lo stato reale nella [specifica tecnica § 5.0](docs/spec/index.md#50-stato-reale).
2. Guarda le [issue aperte](https://github.com/hermescenter/accessociviconline/issues). **Un ticket GitHub per ogni lavoro** (regola di Fabio del 13/12/2026, valida per tutti i progetti): ogni funzionalità, correzione, base dati o analisi ha un'issue aperta prima di iniziare, ben documentata (che cosa, perché, piano a caselle, quando è fatto), tenuta aggiornata (caselle, commenti con commit e numeri) e chiusa alla fine con l'esito. Se lo stesso tema riprende più avanti si apre un'issue nuova che rimanda alla vecchia («Seguito di #n»), senza riaprirla. Ogni commit cita la sua issue (`#n`).
3. Un altro agente può lavorare in parallelo: `git pull --rebase` prima di ogni push e committa **solo i file che hai toccato** (niente `git add -A`).

## 2. Specifica e sito sempre allineati (regola permanente, Fabio 2/12/2026)

**Ogni modifica di comportamento o decisione aggiorna, nello stesso commit:**

1. la **spec interessata** in `docs/spec/NN-*.md`: requisito, **versione in testa** (`**Versione X.Y (data)**`) e voce nel **registro delle revisioni**;
2. `docs/spec/index.md`: lo **stato** (§ 5.0: tabella di M1-M6 e issue aperte), la tabella delle sezioni se cambia una sezione, il conteggio dei requisiti (`python tools/controlla_docs.py --conta`), la sua versione e il suo registro;
3. `docs/roadmap.md` se cambia lo stato di una fase o un criterio di uscita;
4. `DECISIONI.md` se è una decisione (data, chi, perché, spec toccate); una proposta resta marcata come **proposta** finché Fabio non decide;
5. le **pagine del sito toccate**: home (`docs/index.html`), `README.md`, `docs/specifica.md`, `docs/limiti-di-invio.md`, `docs/api.md`, `docs/campagna-via-api.md`, `docs/legale/*`, navigazione in `docs/_layouts/default.html`;
6. `docs/llms.txt`: ogni pagina nuova del sito va in llms.txt (o in `ESCLUSE` di `tools/controlla_docs.py` con il motivo).

**Niente push con il sito disallineato.** Prima di ogni push: `python tools/controlla_docs.py` deve dire «tutto allineato» (link interni, versioni e registri delle spec, llms.txt, indice della specifica). La CI lo esegue nel job `documenti`.

I numeri (test, requisiti, enti, versioni) si scrivono con la data e si prendono da un comando, non a memoria (`python -m pytest --collect-only -q | tail -1`, `tools/controlla_docs.py --conta`).

## 3. Codice e test

- Riuso massimo di librerie esistenti (spec 11); codice nostro solo come colla e logica di dominio. Una dipendenza nuova segue la regola di 11 (DEP-R59) e va in `DECISIONI.md`.
- **Test verdi** prima del push: `python -m pytest` in locale; ogni funzione nuova ha i suoi test (spec 16).
- **CI verde su tre sistemi** (Linux, macOS, Windows: job `test`, `installazione`, `browser`, `documenti`): dopo il push controlla con `gh run list` / `gh run watch` e correggi subito se è rossa. Su macOS i test PEC sono lenti (circa 30 minuti), non bloccati.
- I file temporanei vanno in `.lavoro/` o `lavoro/`, mai in `/tmp`.

## 4. Sicurezza verso gli enti

- **Nessuna PEC reale** verso un ente, nessuna approvazione di campagna e nessun invio senza il via libera esplicito di Fabio Pietrosanti. Collaudi solo con server finti o con le caselle di prova indicate da lui (#9).
- Invio, approvazioni e segnalazioni ANAC mai via token API o MCP (API-R22, 13 § 5).
- Nessuna comunicazione verso enti o terzi (email, PR su repository altrui, post) senza approvazione di Fabio.
- Le decisioni di perimetro, metodo e testo legale spettano a Fabio e alla revisione legale: proponi, non decidere.

## 5. Commit

- Messaggi **in italiano**, piccoli e frequenti, con il riferimento all'issue (`#n`) quando c'è.
- Un commit contiene il codice **e** la documentazione allineata (§ 2).

## 6. Dati per ente da altri progetti (IndicePA arricchito)

- Ambito soggettivo, enti fuori IndicePA, uffici e successori, recapiti per l'accesso civico arrivano dal rilascio mensile **IndicePA arricchito** di transparency-monitor (`data/releases/indicepa-arricchito/AAAA-MM/`, release `indicepa-arricchito-AAAA-MM`; regola completa in AGENTS.md di mxmap-it/transparency-monitor, issue #4). Non si correggono qui i dati degli altri progetti: un errore si segnala al progetto che lo produce. Chi importa un rilascio **dichiara la versione usata** in `config/indicepa-arricchito.txt` (`AAAA-MM`): `tools/indicepa_enriched/check_consumers.py` di transparency-monitor segnala se è indietro.

## 7. Contributori esterni e loro agenti (decisione di Fabio, 13/12/2026, #23)

Stessa impostazione degli altri progetti (osservatorio analisi-spesa-ict #93, mxmap.it #38, transparency-monitor, opensource1st).

- Si parte da [AGENT-QUICKSTART.md](AGENT-QUICKSTART.md): un prompt da dare al proprio agente per **provare** ACO da zero con la demo, uno per **contribuire**. Riassunto per le persone in [CONTRIBUTING.md](CONTRIBUTING.md) e nella pagina [Contribuire](docs/contribuire.md).
- I contributori esterni lavorano da un fork su un branch e aprono una pull request con il [modello](.github/PULL_REQUEST_TEMPLATE.md); entra solo con l'approvazione di Fabio, che riceve la richiesta di revisione (`.github/CODEOWNERS`). Mai merge della propria pull request. Le sessioni di Fabio, agenti compresi, restano autorevoli e lavorano su `main` come sempre.
- **La coda dei compiti sono le issue** con etichetta `good first issue` o `help wanted`. Si prenota con un commento nell'issue (nome e modello); una prenotazione senza aggiornamenti per 21 giorni decade.
- **Le verifiche di un contributo** sono i job della CI: `test` (`python -m pytest`), `documenti` (`python tools/controlla_docs.py`), `browser` e `installazione`. In locale bastano i primi due; la demo (`aco demo crea --scala piccola`, circa 2 minuti) prova il flusso intero senza PEC reali.
- Valgono per tutti § 2 (specifica e sito allineati nella stessa pull request) e § 4 (nessuna PEC reale, nessun contatto con gli enti, decisioni di perimetro, metodo e testo legale a Fabio e alla revisione legale).
- **Chi migliora il modo di lavorare lo documenta nella stessa pull request**: questo file se cambia come lavorano gli agenti, la spec interessata con il suo registro, un test.
- Nella pull request si dichiarano l'agente e il modello usati, che cosa si è verificato e che cosa no.
- Solo italiano per documentazione, commit e pull request.

**Per l'agente di Fabio che rivede una pull request esterna:** leggi il rendiconto, controlla che la CI sia verde sui tre sistemi, rifai in locale `pytest` e `controlla_docs.py` sul branch, verifica che nessun file tocchi invio, approvazioni, ANAC o caselle PEC senza che la pull request lo dica, e scrivi una breve analisi (che cosa cambia, rischi per gli enti e per il metodo, raccomandazione *unire* / *modifiche richieste* / *respingere*). Poi aspetta il «procedi» di Fabio.
