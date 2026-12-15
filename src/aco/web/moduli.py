# SPDX-License-Identifier: AGPL-3.0-or-later
"""Moduli Django (validazione riusata dal framework, nessuna logica di dominio)."""
import re

from django import forms

from aco.firme import FONT
from aco.pratiche.models import TIPI_INTERPRETAZIONE, CasellaPec

CF = re.compile(r"^([A-Z]{6}\d{2}[A-EHLMPR-T]\d{2}[A-Z]\d{3}[A-Z]|\d{11})$")


def _cf(v: str) -> str:
    v = v.strip().upper()
    if not CF.match(v):
        raise forms.ValidationError("codice fiscale non valido: 16 caratteri (persona) o 11 cifre (ente o società)")
    return v


class Account(forms.Form):
    email = forms.EmailField(label="Email")
    nome = forms.CharField(label="Nome da mostrare", max_length=100)
    password = forms.CharField(label="Password", widget=forms.PasswordInput, min_length=10,
                               help_text="almeno 10 caratteri; niente secondo fattore (scelta del progetto)")


class Anagrafica(forms.Form):
    denominazione = forms.CharField(label="Nome e cognome", max_length=200)
    codice_fiscale = forms.CharField(label="Codice fiscale", max_length=16)
    luogo_nascita = forms.CharField(label="Luogo di nascita", required=False)
    data_nascita = forms.DateField(label="Data di nascita", required=False, widget=forms.DateInput(attrs={"type": "date"}))
    residenza = forms.CharField(label="Residenza (indirizzo completo)")
    luogo = forms.CharField(label="Luogo della firma", required=False, help_text="es. Roma; va nel riquadro della firma")
    nome_pubblico = forms.CharField(label="Nome da mostrare nelle pagine pubbliche", required=False)

    def clean_codice_fiscale(self):
        return _cf(self.cleaned_data["codice_fiscale"])


class PersonaGiuridica(forms.Form):
    denominazione = forms.CharField(label="Denominazione dell'organizzazione", max_length=200)
    codice_fiscale = forms.CharField(label="Codice fiscale o partita IVA", max_length=16)
    sede = forms.CharField(label="Sede legale")
    rapporto = forms.ChoiceField(label="Il tuo rapporto con l'organizzazione", choices=[
        ("legale_rappresentante", "legale rappresentante"), ("delegato", "delegato"),
        ("socio", "socio"), ("dipendente", "dipendente")])
    delega = forms.FileField(label="Delega o visura (PDF)", required=False,
                             help_text="serve se non sei il legale rappresentante")

    def clean_codice_fiscale(self):
        return _cf(self.cleaned_data["codice_fiscale"])


class Casella(forms.ModelForm):
    # mai rimandata al browser; vuota = resta quella salvata
    password = forms.CharField(label="Password", required=False, widget=forms.PasswordInput(render_value=False),
                               help_text="lascia vuoto per non cambiarla")

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        from aco.pec import taratura

        scelte = [("", "non indicato")]
        try:
            import yaml

            dati = yaml.safe_load(taratura.PRESET.read_text(encoding="utf-8")) or {}
            scelte += [(p["id"], f"{p['gestore']}: {p['piano']}") for p in dati.get("preset", [])]
        except (OSError, ValueError, KeyError, ImportError):
            pass
        self.fields["preset"] = forms.ChoiceField(label=self.fields["preset"].label, choices=scelte, required=False)
        self.fields["ruolo"].required = False  # vuoto = resta quello salvato, o «invio e ricezione» (PEC-R03f)

    def clean_ruolo(self):
        return self.cleaned_data.get("ruolo") or (self.instance.ruolo if self.instance and self.instance.pk
                                                   else "invio_ricezione")

    def clean_preset(self):
        return self.cleaned_data.get("preset") or None

    def clean_password(self):
        pw = self.cleaned_data.get("password")
        if not pw and not (self.instance and self.instance.pk):
            raise forms.ValidationError("serve la password della casella")
        return pw

    class Meta:
        model = CasellaPec
        fields = ["indirizzo", "utente", "password", "smtp_host", "smtp_porta", "smtp_tls", "imap_host",
                  "imap_porta", "imap_tls", "max_per_giorno", "ruolo", "preset", "e_domicilio_digitale"]
        labels = {"indirizzo": "Indirizzo PEC", "utente": "Nome utente (di solito l'indirizzo)",
                  "smtp_host": "Server SMTP (invio)", "smtp_porta": "Porta SMTP", "smtp_tls": "Sicurezza SMTP",
                  "imap_host": "Server IMAP (ricezione)", "imap_porta": "Porta IMAP", "imap_tls": "Sicurezza IMAP",
                  "max_per_giorno": "Invii al giorno al massimo",
                  "ruolo": "Ruolo (invio, ricezione o entrambi)",
                  "preset": "Gestore e piano (facoltativo: tetto della taratura dei limiti)",
                  "e_domicilio_digitale": "È il mio domicilio digitale iscritto in INAD o INI-PEC"}
        widgets = {"smtp_tls": forms.Select(choices=[(x, x) for x in CasellaPec.TLS]),
                   "ruolo": forms.Select(choices=[("invio_ricezione", "invio e ricezione"), ("invio", "solo invio"),
                                                  ("ricezione", "solo ricezione (domicilio per le risposte)")]),
                   "imap_tls": forms.Select(choices=[(x, x) for x in CasellaPec.TLS]),
                   "indirizzo": forms.EmailInput, "utente": forms.TextInput,
                   "smtp_host": forms.TextInput, "imap_host": forms.TextInput}


class Documento(forms.Form):
    tipo = forms.ChoiceField(label="Tipo", choices=[("carta_identita", "carta d'identità"),
                                                    ("passaporto", "passaporto"), ("patente", "patente")])
    file = forms.FileField(label="File (PDF o immagine)")
    scade_il = forms.DateField(label="Scade il", widget=forms.DateInput(attrs={"type": "date"}))


COLORI = [("blu", "blu"), ("nero", "nero")]


class FirmaFoto(forms.Form):
    foto = forms.ImageField(label="Foto della firma su carta bianca")
    colore = forms.ChoiceField(label="Colore", choices=COLORI)


class FirmaGenerata(forms.Form):
    font = forms.ChoiceField(label="Stile", choices=[(k, k.replace("-", " ")) for k in FONT])
    colore = forms.ChoiceField(label="Colore", choices=COLORI)
    seme = forms.IntegerField(required=False, widget=forms.HiddenInput)


class Parametri(forms.Form):
    giorni_fra_richieste_per_ente = forms.IntegerField(
        label="Giorni fra due richieste allo stesso ente", min_value=7, max_value=365,
        help_text="Al massimo 1 richiesta ogni N giorni allo stesso ente, per non dare noia all'ente: "
                  "un ufficio piccolo che riceve molte richieste insieme risponde peggio e più tardi. "
                  "Predefinito 7; si può solo aumentare.")


class Impostazioni(Parametri):
    cancella_posta_estranea = forms.BooleanField(
        label="Cancella la posta estranea alle pratiche dopo 24 ore", required=False,
        help_text="Spenta di default. Se la accendi, dei messaggi che non riguardano nessuna pratica restano "
                  "solo mittente, data e sha256.")


class Pratica(forms.Form):
    ente = forms.CharField(label="Codice IPA dell'ente", help_text="es. c_h501 per Roma Capitale")
    pec = forms.EmailField(label="PEC del destinatario", required=False, help_text="vuoto = PEC di IndicePA")
    tipo = forms.ChoiceField(label="Tipo di accesso", choices=[("generalizzato", "generalizzato"),
                                                              ("semplice", "semplice")])
    documenti = forms.CharField(label="Documenti richiesti (uno per riga)", widget=forms.Textarea(attrs={"rows": 4}))
    periodo = forms.CharField(label="Periodo", required=False, help_text="es. 2024-2025: limita i documenti")
    finalita = forms.CharField(label="Finalità (facoltativa)", required=False)

    def clean_documenti(self):
        from aco.pratiche.ragionevolezza import MAX_DOCUMENTI

        righe = [x.strip() for x in self.cleaned_data["documenti"].splitlines() if x.strip()]
        if len(righe) > MAX_DOCUMENTI:  # CAM-R04, come l'API: oltre, la richiesta diventa «massiva»
            raise forms.ValidationError(f"{len(righe)} documenti: al massimo {MAX_DOCUMENTI} per richiesta (CAM-R04)")
        return self.cleaned_data["documenti"]


class Campagna(forms.Form):
    codice = forms.SlugField(label="Codice (breve, senza spazi)")
    titolo = forms.CharField(label="Titolo, è anche l'oggetto delle richieste")
    descrizione = forms.CharField(label="Descrizione", required=False, widget=forms.Textarea(attrs={"rows": 3}))
    tipo = forms.ChoiceField(label="Tipo di accesso", choices=[("generalizzato", "generalizzato"),
                                                              ("semplice", "semplice")])
    pubblica = forms.BooleanField(label="Campagna pubblica (pagina e registro visibili a tutti)", required=False)
    casella = forms.ModelChoiceField(label="Casella PEC di invio principale", queryset=CasellaPec.objects.none())
    caselle_invio = forms.ModelMultipleChoiceField(
        label="Altre caselle di invio (pool, facoltative)", queryset=CasellaPec.objects.none(), required=False,
        help_text="le nuove richieste vanno alla casella con più capacità residua (04 CAM-R03b)")
    casella_ricezione = forms.ModelChoiceField(
        label="Casella di ricezione (domicilio per le risposte, facoltativa)", queryset=CasellaPec.objects.none(),
        required=False, help_text="vuota = la casella da cui parte la richiesta (04 CAM-R03c)")
    finestra_inizio = forms.IntegerField(label="Ora di inizio degli invii (facoltativa)", required=False,
                                         min_value=0, max_value=23, help_text="vuota = tutto il giorno (0-24)")
    finestra_fine = forms.IntegerField(label="Ora di fine degli invii", required=False, min_value=1, max_value=24)
    giorni_fra_richieste_per_ente = forms.IntegerField(label="Giorni fra richieste allo stesso ente",
                                                       required=False, min_value=7)
    invii_giorno_campagna = forms.IntegerField(label="Invii al giorno al massimo", required=False, min_value=1)
    categoria_richiesta = forms.ChoiceField(
        label="Categoria di richiesta (facoltativa)", required=False,
        help_text="destinatari, documenti richiesti ed esclusi, ripiego per i motivi ostativi (spec 17); "
                  "si usa l'ultima versione")

    def __init__(self, *a, caselle=None, **k):
        from aco.campagne import categorie

        super().__init__(*a, **k)
        if caselle is not None:
            self.fields["casella"].queryset = caselle.exclude(ruolo="ricezione")
            self.fields["caselle_invio"].queryset = caselle.exclude(ruolo="ricezione")
            self.fields["casella_ricezione"].queryset = caselle.exclude(ruolo="invio")
        self.fields["categoria_richiesta"].choices = [("", "nessuna")] + [
            (c["codice"], f"{c['nome']} (v{c['versione']})") for c in categorie.elenco()]


class CategoriaImporta(forms.Form):
    testo = forms.CharField(label="Categoria in YAML o JSON", required=False,
                            widget=forms.Textarea(attrs={"rows": 10, "spellcheck": "false"}))
    file = forms.FileField(label="oppure un file .yaml o .json", required=False)


class Ripiego(forms.Form):
    """Confronto con il ripiego (17 § 6): voci arrivate e decisione; vuota = proposta delle regole."""
    ricevute = forms.MultipleChoiceField(label="Voci del ripiego arrivate dall'ente", required=False,
                                         widget=forms.CheckboxSelectMultiple, choices=[])
    decisione = forms.ChoiceField(label="Decisione", required=False, choices=[
        ("", "segui la proposta delle regole"), ("parziale_utile", "ripiego soddisfatto: chiudi come «parziale, utile»"),
        ("riesame", "ripiego non soddisfatto: prepara il riesame")])
    nota = forms.CharField(label="Nota (obbligatoria se chiudi con voci mancanti)", required=False)

    def __init__(self, *a, voci=(), **k):
        super().__init__(*a, **k)
        self.fields["ricevute"].choices = [(v["voce"], f"{v['voce']} — {v['etichetta']}"
                                            + (" (forse presente nella risposta)" if v.get("indizio") else ""))
                                           for v in voci]


class Righe(forms.Form):
    csv = forms.CharField(label="Righe in CSV (codice_ipa e colonne libere, es. cig)",
                          widget=forms.Textarea(attrs={"rows": 6}), required=False)
    file = forms.FileField(label="oppure un file CSV", required=False)
    documento_comune = forms.CharField(label="Documento richiesto a tutti (facoltativo)", required=False)


CLASSI = [(t, t.replace("_", " ")) for t in TIPI_INTERPRETAZIONE]


class Classifica(forms.Form):
    tipo = forms.ChoiceField(label="Classificazione", choices=CLASSI)
    sintesi = forms.CharField(label="Nota (obbligatoria se correggi)", required=False)
    motivi_diniego = forms.MultipleChoiceField(
        label="Motivi del diniego (solo per diniego o differimento)", required=False,
        widget=forms.CheckboxSelectMultiple, choices=[])
    sospensione_inizio = forms.DateField(
        label="Controinteressati: inizio della sospensione", required=False,
        widget=forms.DateInput(attrs={"type": "date"}),
        help_text="data della comunicazione ai controinteressati indicata dall'ente; vuota = oggi (T13)")
    sospensione_fine = forms.DateField(label="Controinteressati: fine della sospensione, se nota", required=False,
                                       widget=forms.DateInput(attrs={"type": "date"}))

    def __init__(self, *a, **k):
        from aco.risposte.registro import MOTIVI

        super().__init__(*a, **k)
        self.fields["motivi_diniego"].choices = [(m, m.replace("_", " ")) for m in sorted(MOTIVI)]

    def clean(self):
        from aco.pratiche import termini

        d = super().clean()
        try:
            termini.valida_sospensione(d.get("sospensione_inizio"), d.get("sospensione_fine"))
        except ValueError as e:
            self.add_error("sospensione_fine", str(e))
        return d


class DataFacoltativa(forms.Form):
    data = forms.DateField(label="Data", required=False, widget=forms.DateInput(attrs={"type": "date"}),
                           help_text="vuota = oggi")
