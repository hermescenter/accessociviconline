# Collabora con il tuo agente AI

Accesso Civico Online (ACO) è una piattaforma libera per gestire richieste di accesso civico generalizzato via PEC,
dalla singola richiesta alle campagne su migliaia di enti. Puoi provarla e contribuire con il tuo agente AI (Claude
Code, Codex, Gemini CLI, Cursor, Copilot, Aider o un altro): copia uno dei due prompt qui sotto e daglielo.

Regola per tutti: **nessuna PEC reale.** Si prova con la demo, che usa caselle e server finti.

## Prompt 1: provare ACO da zero

```
Installa e prova Accesso Civico Online: https://github.com/hermescenter/accessociviconline

1. Clona il repository. Serve Python 3.12. Dalla radice:
   python3.12 -m venv .venv && .venv/bin/pip install -e ".[test]"
2. Leggi README.md, docs/demo.md e docs/api.md.
3. Crea l'istanza demo e aprila:
   .venv/bin/aco demo crea --scala piccola
   .venv/bin/aco serve --dati ~/.local/share/accessociviconline-demo
   poi http://127.0.0.1:8766/ con demo@demo.invalid / demo-accesso-civico.
   I token API e MCP sono in LEGGIMI-DEMO.md nella cartella della demo.
4. Mostrami una campagna, una pratica con la sua conversazione e la prova a secco. Se il mio client lo permette,
   collegati anche all'MCP della demo (docs/api.md, sezione MCP).
5. Non configurare mai caselle PEC reali e non inviare nulla a un ente: la demo non lo fa, e per una istanza vera
   servono le regole di AGENTS.md § 4.
```

## Prompt 2: contribuire al codice o alla documentazione

```
Collabora al progetto Accesso Civico Online: https://github.com/hermescenter/accessociviconline

1. Fai un fork del repository e clonalo. Lavora su un branch tuo, mai su main.
2. Leggi AGENTS.md, CONTRIBUTING.md, DECISIONI.md e la specifica tecnica § 5.0 (docs/spec/index.md). Le regole di
   AGENTS.md valgono anche per te: nessuna PEC reale, nessun contatto con gli enti, collaudi solo con server finti.
3. Prepara l'ambiente e verifica che sia verde (Python 3.12):
   python3.12 -m venv .venv && .venv/bin/pip install -e ".[test]"
   .venv/bin/python -m pytest
   .venv/bin/python tools/controlla_docs.py      (deve dire «tutto allineato»)
4. Scegli un'issue aperta con etichetta «good first issue» o «help wanted» che nessuno ha già preso, oppure chiedimi
   che cosa mi interessa. Scrivi un commento nell'issue per prenotarla, con il tuo nome e il modello che usi.
   Ogni lavoro ha la sua issue: se non c'è, aprila prima di iniziare.
5. Fai la modifica con i suoi test. Se cambia un comportamento, aggiorna nella stessa pull request la specifica in
   docs/spec/ (versione e registro delle revisioni) e le pagine del sito toccate (AGENTS.md § 2).
6. Fai girare di nuovo pytest e tools/controlla_docs.py, poi apri la pull request compilando il modello: che cosa
   cambia, verifiche fatte, che cosa non hai potuto verificare, quale agente e modello hai usato.
7. Se hai migliorato il modo in cui gli agenti lavorano qui, aggiorna AGENTS.md nella stessa pull request.

Scrivi documentazione, messaggi di commit e descrizioni delle pull request in italiano.
```

## Che cosa succede dopo

Ogni pull request esterna la approva Fabio Pietrosanti, responsabile del progetto, prima che entri. La CI la prova su
Linux, macOS e Windows. Le decisioni di perimetro, metodo e testo legale restano sue e della revisione legale: una
proposta diventa una voce «proposta» in `DECISIONI.md` finché lui non decide.

## In breve (English)

Give your agent one of the prompts above. Use: clone, `pip install -e ".[test]"`, `aco demo crea --scala piccola`,
`aco serve`. Contribute: fork, branch, pick a `good first issue`, keep `pytest` and `tools/controlla_docs.py` green,
update the spec in the same PR, open a PR with the template. Never configure a real PEC mailbox or contact a public
body. Documentation and commit messages are in Italian.
