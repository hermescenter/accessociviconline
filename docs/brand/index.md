---
title: Kit di identità
description: "Logo, avatar, copertine social, colori, caratteri e testi pronti per il canale e il bot Telegram di Accesso Civico Online."
---

# Kit di identità

Tutti i file sono liberi (CC BY 4.0) e generati da sorgenti SVG in questa cartella: si rigenerano con `brand/genera.sh`.

## Logo

| file | uso |
|---|---|
| <img src="logo.svg" width="48" alt=""> [logo.svg](logo.svg) · PNG [16](png/logo-16.png) [32](png/logo-32.png) [64](png/logo-64.png) [192](png/logo-192.png) [512](png/logo-512.png) [1024](png/logo-1024.png) · [favicon.ico](png/favicon.ico) | logo principale, icone, favicon |
| <img src="logo-negativo.svg" width="48" alt="" style="background:#0066CC;padding:4px"> [logo-negativo.svg](logo-negativo.svg) · [PNG](png/logo-negativo.png) | su fondo blu o scuro |
| [logotipo.svg](logotipo.svg) · [PNG](png/logotipo.png) | logo + nome, intestazioni e documenti |
| [logotipo-negativo.svg](logotipo-negativo.svg) · [PNG](png/logotipo-negativo.png) | logo + nome su fondo scuro |
| [simbolo-blu.svg](simbolo-blu.svg) · [simbolo-bianco.svg](simbolo-bianco.svg) | solo il simbolo (busta + spunta) |

<img src="png/logotipo.png" alt="Logotipo Accesso Civico Online" style="max-width:100%;width:420px">

## Profili social e Telegram

| file | dimensione | uso |
|---|---|---|
| [avatar-canale-640.png](png/avatar-canale-640.png) · [512](png/avatar-canale-512.png) | 640×640 | **foto del canale Telegram** (il ritaglio circolare non taglia il simbolo) |
| [avatar-bot-640.png](png/avatar-bot-640.png) · [512](png/avatar-bot-512.png) | 640×640 | **foto del bot Telegram** (con etichetta BOT) |
| [telegram-bot-descrizione.png](png/telegram-bot-descrizione.png) | 640×360 | immagine della descrizione del bot (BotFather → Edit Description Picture) |
| [profilo-400.png](png/profilo-400.png) · [profilo-1080.png](png/profilo-1080.png) | 400 / 1080 | foto profilo X, Mastodon, LinkedIn, Instagram, YouTube |
| [copertina-x-mastodon.png](png/copertina-x-mastodon.png) | 1500×500 | copertina X / Mastodon / Bluesky |
| [copertina-linkedin.png](png/copertina-linkedin.png) | 1584×396 | copertina pagina LinkedIn |
| [copertina-facebook.png](png/copertina-facebook.png) | 1640×624 | copertina Facebook |
| [copertina-youtube.png](png/copertina-youtube.png) | 2560×1440 | copertina YouTube |
| [anteprima-social.png](png/anteprima-social.png) | 1200×630 | anteprima dei link (Open Graph) |
| [anteprima-github.png](png/anteprima-github.png) | 1280×640 | anteprima social del repository GitHub (Settings → Social preview) |

<img src="png/avatar-canale-640.png" width="120" alt="Avatar canale" style="border-radius:50%"> <img src="png/avatar-bot-640.png" width="120" alt="Avatar bot" style="border-radius:50%">

## Colori e caratteri

| nome | valore | uso |
|---|---|---|
| Blu Italia | `#0066CC` | colore principale (lo stesso di Bootstrap Italia) |
| Blu scuro | `#004D99` | barre, fasce, stati attivi |
| Blu notte | `#17324D` | testi scuri, piè di pagina |
| Azzurro chiaro | `#E6F0FA` | sfondi di evidenza |
| Verde conferma | `#008055` | esiti positivi, etichetta BOT |

Carattere: **Titillium Web** (quello di Designers Italia); ripiego: DejaVu Sans / sans-serif. Tono: semplice, in italiano, con numeri e date; mai toni assoluti.

## Telegram: testi pronti

**Canale** (aggiornamenti pubblici)
- Nome: `Accesso Civico Online`
- Descrizione (≤ 255 caratteri): `Aggiornamenti di Accesso Civico Online: piattaforma libera per richieste di accesso civico (FOIA) via PEC. Ora: sviluppo. Poi: andamento delle campagne pubbliche. Sito: hermescenter.github.io/accessociviconline`
- Foto: `avatar-canale-640.png`

**Bot** (impostazioni da BotFather)
- Nome: `Accesso Civico Online` · username proposto: `@AccessoCivicoOnlineBot`
- About (≤ 120): `Aggiornamenti su sviluppo e campagne di Accesso Civico Online: richieste FOIA via PEC, tracciate e trasparenti.`
- Description: `Questo bot pubblica gli aggiornamenti di Accesso Civico Online. Nella fase iniziale: avanzamento dello sviluppo. Poi: riepiloghi quotidiani e settimanali delle campagne pubbliche, risposte ricevute, documenti ottenuti. Scrivi /aiuto per i comandi.`
- Foto: `avatar-bot-640.png` · Description picture: `telegram-bot-descrizione.png`
- Comandi (`/setcommands`):
```
start - Iscriviti agli aggiornamenti
aiuto - Cosa fa il bot
sviluppo - Ultimi aggiornamenti dello sviluppo
campagne - Campagne pubbliche in corso
riepilogo - Riepilogo della settimana
stop - Smetti di ricevere aggiornamenti
```

**Fasi d'uso**: ora il bot pubblica nel gruppo una **sintesi AI dello sviluppo** (commit e issue riassunti in italiano semplice, tre volte al giorno, solo se c'è qualcosa di nuovo; spec [08 § 6.0](../spec/08-trasparenza-notifiche-ui.html#60-canale-di-sviluppo-attivo-dal-1122026)) e i rilasci; con la prima campagna pubblica passano ai **riepiloghi di campagna** (§ 8 della [specifica](../specifica.html)). La chat di discussione resta [quella del progetto]({{ site.telegram }}).
