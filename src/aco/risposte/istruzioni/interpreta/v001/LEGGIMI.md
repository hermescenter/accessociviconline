# interpreta v001

Pacchetto di compito (05 LLM-R35): classifica la risposta di un ente in un `tipo` chiuso con citazioni
letterali. Usato solo se `llm_attivo = true` (spenta di default); prima girano le regole deterministiche
(`aco/risposte/interpreta.py`, LLM-R36) e dopo i controlli sulle citazioni (LLM-R20). Una versione pubblicata
non si modifica: un cambio crea `v002`. Misura sull'insieme di riferimento (§ 6): da fare.
