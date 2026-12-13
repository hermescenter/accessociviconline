---
title: "Contribuire"
description: "Come provare Accesso Civico Online da zero e contribuire con il proprio agente AI: un prompt da copiare, le regole, il modello di pull request. Nessuna PEC reale."
---

# Contribuire con il tuo agente AI

**Versione 0.1 (13/12/2026).** Decisione di Fabio Pietrosanti del 13/12/2026, comune ai progetti dell'Osservatorio Nazionale Sovranità Digitale e di Hermes Center ([#23]({{ site.repo }}/issues/23)).

Basta un agente AI (Claude Code, Codex, Gemini CLI, Cursor, Copilot, Aider o un altro) e uno dei due prompt di **[AGENT-QUICKSTART.md]({{ site.repo }}/blob/main/AGENT-QUICKSTART.md)**: lo copi, lo dai al tuo agente e stai già provando o contribuendo.

| prompt | che cosa fa l'agente |
|---|---|
| **1. Provare ACO da zero** | installa il programma (Python 3.12), crea la [demo](demo.html) con `aco demo crea --scala piccola`, la apre e ti mostra campagne, pratiche e prova a secco; se il tuo client lo permette si collega anche all'[MCP](api.html) della demo |
| **2. Contribuire** | fork, branch, ambiente verde (`pytest`, `tools/controlla_docs.py`), sceglie un'issue `good first issue` o `help wanted`, la prenota con un commento, fa la modifica con test e specifica aggiornata, apre la pull request con il modello |

## Le regole

- **Nessuna PEC reale** e nessun contatto con gli enti. La demo e i test usano caselle e server finti.
- **Un'issue per ogni lavoro**, aperta prima di iniziare e citata nei commit.
- **Pull request da un branch**: le approva Fabio Pietrosanti. Mai merge della propria.
- **Specifica e sito allineati** nella stessa pull request: se cambia un comportamento, cambia la [specifica tecnica](spec/) con la sua versione e il registro delle revisioni.
- **Dichiarazione**: agente e modello usati, che cosa hai verificato, che cosa no.
- Le decisioni di perimetro, metodo e testo legale restano a Fabio e alla revisione legale: una proposta resta «proposta» finché non decide.

Regole complete: [AGENTS.md]({{ site.repo }}/blob/main/AGENTS.md) (§ 7 per i contributori esterni). Riassunto per le persone: [CONTRIBUTING.md]({{ site.repo }}/blob/main/CONTRIBUTING.md).

## Dopo la pull request

La CI la prova su Linux, macOS e Windows (test, documenti, browser, installazione). L'agente di Fabio prepara un'analisi del rendiconto e dei rischi per gli enti; Fabio decide se unirla.

## Registro delle revisioni

| versione | data | modifica |
|---|---|---|
| 0.1 | 13/12/2026 | prima versione: due prompt, regole, modello di pull request (#23) |
