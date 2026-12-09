# descrivi v001

Pacchetto di compito (05 LLM-R35, 20 ANR-R08): descrive **un file** ricevuto (anche dentro ZIP, `.p7m` o email
allegate, e anche negli allegati di messaggi non classificati come risposta) con la scheda dei metadati
`aco.metadati-documento/1`: che cos'è in parole semplici, categoria, titolo, ente o autore, data, protocollo, CIG,
voci della richiesta a cui corrisponde, se soddisfa la richiesta o il ripiego, sintesi, citazioni letterali,
confidenza. Decisione D-32 di Fabio del 9/12/2026.

- Controlli del software dopo la chiamata (20 ANR-R08): citazioni presenti alla lettera nel testo del file (le
  altre si tolgono e la confidenza scende a 0), CIG fra quelli della pratica, voci richieste esistenti, voce di
  ripiego esistente, data normalizzata. Gli errori restano registrati nella scheda.
- Le firme digitali non sono un metadato: il file arriva già sbustato dal `.p7m` (D-32).
- Esempi sintetici (`"sintetico": true`).
- Misura: da fare con i primi documenti reali (#9, #10).
