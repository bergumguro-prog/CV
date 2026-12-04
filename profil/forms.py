from dataclasses import dataclass, field

from django import forms
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.forms import BaseInlineFormSet, inlineformset_factory, modelform_factory
from django.forms.widgets import Script

from .dokumentfiler import FILTYPER, GODTATT
from .models import (
    MIN_BREDDE,
    UTSNITT_FORHOLD,
    Dokument,
    Dokumentkategori,
    Egenskap,
    Erfaring,
    ErfaringEgenskap,
    Fag,
    Ferdighet,
    Forsidebilde,
    Idrettshendelse,
    IdrettshendelseEgenskap,
    Idrettslag,
    IdrettslagEgenskap,
    Profil,
    Prosjekt,
    Utdanning,
    UtdanningEgenskap,
    Verv,
    VervEgenskap,
)


class EgenskapForm(forms.ModelForm):
    """Egenskapen skrives inn som tekst, og lages automatisk hvis den ikke finnes fra før."""

    navn = forms.CharField(label="Egenskap", max_length=50)
    field_order = ["navn", "forklaring"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk:
            self.fields["navn"].initial = self.instance.egenskap.navn

    def save(self, commit=True):
        navn = self.cleaned_data["navn"].strip()
        egenskap = Egenskap.objects.filter(navn__iexact=navn).first()
        self.instance.egenskap = egenskap or Egenskap.objects.create(navn=navn)
        return super().save(commit)


class EgenskapFormSet(BaseInlineFormSet):
    def clean(self):
        super().clean()
        brukt = set()
        for form in self.forms:
            if not hasattr(form, "cleaned_data") or self._should_delete_form(form):
                continue
            navn = form.cleaned_data.get("navn", "").strip().lower()
            if not navn:
                continue
            if navn in brukt:
                raise ValidationError("Samme egenskap er lagt inn to ganger.")
            brukt.add(navn)


class PeriodeForm(forms.ModelForm):
    """Legger til «Pågår nå», siden et datofelt er vanskelig å tømme i noen nettlesere."""

    pagar = forms.BooleanField(label="Pågår nå", required=False)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["til_dato"].help_text = ""
        self.fields["pagar"].initial = self.instance.pk is not None and self.instance.til_dato is None
        rekkefolge = list(self.fields)
        rekkefolge.remove("pagar")
        rekkefolge.insert(rekkefolge.index("til_dato") + 1, "pagar")
        self.order_fields(rekkefolge)

    def clean(self):
        data = super().clean()
        if data.get("pagar"):
            data["til_dato"] = None
            self.errors.pop("til_dato", None)
        return data


def _egenskaper(forelder, kobling):
    return inlineformset_factory(
        forelder, kobling, form=EgenskapForm, formset=EgenskapFormSet,
        fields=["forklaring"], extra=1, can_delete=True,
    )


UTSNITT_FELT = ["utsnitt_x", "utsnitt_y", "utsnitt_bredde", "utsnitt_hoyde"]


class UtsnittWidget(forms.ClearableFileInput):
    """Filfelt med forhåndsvisning og en ramme for å velge utsnittet (se utsnitt.js)."""

    template_name = "profil/widgets/utsnitt.html"

    def __init__(self, original_url="", attrs=None):
        super().__init__(attrs)
        self.original_url = original_url

    def get_context(self, name, value, attrs):
        context = super().get_context(name, value, attrs)
        context["widget"].update({
            "original_url": self.original_url,
            "forhold": UTSNITT_FORHOLD,
            "min_bredde": MIN_BREDDE,
        })
        return context

    @property
    def media(self):
        return forms.Media(css={"all": ["profil/utsnitt.css"]}, js=[Script("profil/utsnitt.js", defer=True)])


class ForsidebildeSkjema(forms.ModelForm):
    """Brukes både på «Rediger»-siden og i admin."""

    class Meta:
        model = Forsidebilde
        fields = ["bilde", *UTSNITT_FELT, "alt_tekst", "bildetekst", "rekkefolge", "aktiv"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        original = self.instance.bilde.url if self.instance.pk and self.instance.bilde else ""
        if "bilde" in self.fields:
            widget = UtsnittWidget(original_url=original)
            widget.is_required = self.fields["bilde"].required  # ellers vises en «Fjern»-boks
            self.fields["bilde"].widget = widget
        for navn in UTSNITT_FELT:
            if navn in self.fields:
                self.fields[navn].widget = forms.HiddenInput()

    def clean(self):
        data = super().clean()
        # Nytt bilde uten nytt utsnitt (f.eks. uten JavaScript): bruk et midtstilt utsnitt
        if "bilde" in self.changed_data and not set(UTSNITT_FELT) & set(self.changed_data):
            for navn in UTSNITT_FELT:
                data[navn] = None
        return data


class ForslagInput(forms.TextInput):
    """Tekstfelt med forslag (<datalist>), men man kan også skrive noe nytt."""

    template_name = "profil/widgets/forslag.html"

    def __init__(self, forslag=(), liste_id="forslag", attrs=None):
        super().__init__({"autocomplete": "off", **(attrs or {}), "list": liste_id})
        self.forslag = list(forslag)
        self.liste_id = liste_id

    def get_context(self, name, value, attrs):
        context = super().get_context(name, value, attrs)
        context["widget"].update({"forslag": self.forslag, "liste_id": self.liste_id})
        return context


class DokumentSkjema(forms.ModelForm):
    """Brukes både på «Rediger»-siden og i admin.

    Kategorien skrives inn som tekst, og lages automatisk hvis den ikke finnes fra før
    (som egenskapene i EgenskapForm). «cv» og «CV» blir samme kategori.
    """

    kategori_navn = forms.CharField(
        label="Kategori", max_length=50, required=False,
        help_text="Velg fra listen eller skriv en ny. La stå tom for «Annet».",
    )

    class Meta:
        model = Dokument
        fields = ["tittel", "fil", "beskrivelse", "dato", "synlighet", "rekkefolge"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.order_fields(["tittel", "kategori_navn"])
        self.fields["kategori_navn"].widget = ForslagInput(
            Dokumentkategori.objects.values_list("navn", flat=True), liste_id="dokumentkategorier",
        )
        if self.instance.kategori:
            self.fields["kategori_navn"].initial = self.instance.kategori.navn

        if "fil" in self.fields:
            # Vanlig filfelt: det innebygde viser en lenke til filen, men dokumenter har ingen offentlig adresse
            self.fields["fil"].widget = forms.FileInput(attrs={"accept": GODTATT})
            typer = ", ".join(t.navn for t in FILTYPER.values())
            if self.instance.pk and self.instance.fil:
                self.fields["fil"].help_text = (
                    f"Nå: {self.instance.filnavn} ({self.instance.filtype_navn} · {self.instance.storrelse_tekst}). "
                    "Velg en ny fil bare hvis du vil bytte den ut."
                )
            else:
                self.fields["fil"].help_text = f"{typer}, høyst {settings.DOKUMENT_MAKS_STORRELSE // 1024 // 1024} MB."

    def clean_kategori_navn(self):
        return " ".join(self.cleaned_data["kategori_navn"].split())

    def save(self, commit=True):
        navn = self.cleaned_data["kategori_navn"]
        self.instance.kategori = Dokumentkategori.hent_eller_lag(navn) if navn else None
        return super().save(commit)


FagFormSet = inlineformset_factory(
    Utdanning, Fag, fields=["emnekode", "navn", "beskrivelse"], extra=1, can_delete=True,
)


@dataclass
class Type:
    """Hva som kan redigeres for én type innhold, og hvor man sendes tilbake etterpå."""

    navn: str
    modell: type[models.Model]
    felt: list[str]
    side: str = "profil:forside"
    formsets: list[tuple[str, str, type]] = field(default_factory=list)
    grunnskjema: type = forms.ModelForm

    def skjema(self):
        datoer = [f for f in self.felt if isinstance(self.modell._meta.get_field(f), models.DateField)]
        widgets = {f: forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d") for f in datoer}
        form = PeriodeForm if "til_dato" in self.felt else self.grunnskjema
        # Uten datofelt sendes ingen widgets, så grunnskjemaets egne widgets beholdes
        return modelform_factory(self.modell, form=form, fields=self.felt, widgets=widgets or None)


TYPER = {
    "profil": Type("profil", Profil, ["navn", "tittel", "bilde", "om_meg", "epost", "github", "linkedin"]),
    "erfaring": Type(
        "erfaring", Erfaring,
        ["stilling", "arbeidsgiver", "fra_dato", "til_dato", "beskrivelse", "detaljer"],
        formsets=[("Egenskaper", "egenskaper", _egenskaper(Erfaring, ErfaringEgenskap))],
    ),
    "verv": Type(
        "verv", Verv,
        ["rolle", "organisasjon", "fra_dato", "til_dato", "beskrivelse", "detaljer"],
        formsets=[("Egenskaper", "egenskaper", _egenskaper(Verv, VervEgenskap))],
    ),
    "utdanning": Type(
        "utdanning", Utdanning,
        ["studie", "skole", "fra_dato", "til_dato", "beskrivelse", "detaljer"],
        formsets=[
            ("Relevante fag", "fag", FagFormSet),
            ("Egenskaper", "egenskaper", _egenskaper(Utdanning, UtdanningEgenskap)),
        ],
    ),
    "idrettslag": Type(
        "idrettslag", Idrettslag,
        ["idrett", "lag", "rolle", "fra_dato", "til_dato", "beskrivelse", "detaljer"],
        formsets=[("Egenskaper", "egenskaper", _egenskaper(Idrettslag, IdrettslagEgenskap))],
    ),
    "idrettshendelse": Type(
        "idrettshendelse", Idrettshendelse,
        ["navn", "dato", "resultat", "beskrivelse"],
        formsets=[("Egenskaper", "egenskaper", _egenskaper(Idrettshendelse, IdrettshendelseEgenskap))],
    ),
    "ferdighet": Type("ferdighet", Ferdighet, ["navn", "niva"]),
    "forsidebilde": Type(
        "forsidebilde", Forsidebilde, ForsidebildeSkjema.Meta.fields, grunnskjema=ForsidebildeSkjema,
    ),
    "prosjekt": Type("prosjekt", Prosjekt, ["tittel", "dato", "beskrivelse", "lenke"], side="profil:prosjekter"),
    "dokument": Type(
        "dokument", Dokument, DokumentSkjema.Meta.fields, side="profil:dokumenter", grunnskjema=DokumentSkjema,
    ),
    "dokumentkategori": Type("dokumentkategori", Dokumentkategori, ["navn", "rekkefolge"], side="profil:dokumenter"),
}
