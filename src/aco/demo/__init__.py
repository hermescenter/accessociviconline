# SPDX-License-Identifier: AGPL-3.0-or-later
"""Istanza dimostrativa (spec 16 § 9, DEMO-R01..R12): ``aco demo crea`` costruisce in una cartella dati separata
un'istanza con tutto ciò che la specifica prevede, passando dal codice reale (macchina a stati, scheduler, invio SMTP
e lettura IMAP verso server finti locali, ricevute con daticert, eventi con catena di hash, archivio sha256) con un
orologio simulato su qualche mese. Enti e CIG sono reali (campione di IndicePA e delle campagne dell'osservatorio
analisi-spesa-ict, in ``dati/``); richiedente, caselle, risposte degli enti e documenti sono inventati e marcati
«DEMO». Nessuna connessione esce dalla macchina durante la creazione (``ambiente.rete_solo_locale``).
"""
