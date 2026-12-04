from django.contrib import admin
from django.db.models import Count
from django.urls import reverse
from django.utils.html import format_html

from .forms import DokumentSkjema, ForsidebildeSkjema
from .models import (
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


@admin.register(Profil)
class ProfilAdmin(admin.ModelAdmin):
    list_display = ["navn", "tittel", "epost"]
    readonly_fields = ["lyd_manus"]


@admin.register(Egenskap)
class EgenskapAdmin(admin.ModelAdmin):
    search_fields = ["navn"]


class ErfaringEgenskapInline(admin.StackedInline):
    model = ErfaringEgenskap
    autocomplete_fields = ["egenskap"]
    extra = 0


class VervEgenskapInline(admin.StackedInline):
    model = VervEgenskap
    autocomplete_fields = ["egenskap"]
    extra = 0


class UtdanningEgenskapInline(admin.StackedInline):
    model = UtdanningEgenskap
    autocomplete_fields = ["egenskap"]
    extra = 0


class FagInline(admin.StackedInline):
    model = Fag
    extra = 0


@admin.register(Erfaring)
class ErfaringAdmin(admin.ModelAdmin):
    list_display = ["stilling", "arbeidsgiver", "fra_dato", "til_dato"]
    inlines = [ErfaringEgenskapInline]


@admin.register(Verv)
class VervAdmin(admin.ModelAdmin):
    list_display = ["rolle", "organisasjon", "fra_dato", "til_dato"]
    inlines = [VervEgenskapInline]


@admin.register(Utdanning)
class UtdanningAdmin(admin.ModelAdmin):
    list_display = ["studie", "skole", "fra_dato", "til_dato"]
    inlines = [FagInline, UtdanningEgenskapInline]


class IdrettslagEgenskapInline(admin.StackedInline):
    model = IdrettslagEgenskap
    autocomplete_fields = ["egenskap"]
    extra = 0


class IdrettshendelseEgenskapInline(admin.StackedInline):
    model = IdrettshendelseEgenskap
    autocomplete_fields = ["egenskap"]
    extra = 0


@admin.register(Idrettslag)
class IdrettslagAdmin(admin.ModelAdmin):
    list_display = ["idrett", "lag", "rolle", "fra_dato", "til_dato"]
    inlines = [IdrettslagEgenskapInline]


@admin.register(Idrettshendelse)
class IdrettshendelseAdmin(admin.ModelAdmin):
    list_display = ["navn", "dato", "resultat"]
    inlines = [IdrettshendelseEgenskapInline]


@admin.register(Ferdighet)
class FerdighetAdmin(admin.ModelAdmin):
    list_display = ["navn", "niva"]
    list_editable = ["niva"]


@admin.register(Prosjekt)
class ProsjektAdmin(admin.ModelAdmin):
    list_display = ["tittel", "dato", "lenke"]


@admin.register(Forsidebilde)
class ForsidebildeAdmin(admin.ModelAdmin):
    form = ForsidebildeSkjema
    list_display = ["alt_tekst", "bildetekst", "rekkefolge", "aktiv"]
    list_editable = ["rekkefolge", "aktiv"]


@admin.register(Dokumentkategori)
class DokumentkategoriAdmin(admin.ModelAdmin):
    list_display = ["navn", "rekkefolge", "antall"]
    list_editable = ["rekkefolge"]
    search_fields = ["navn"]

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(antall_dokumenter=Count("dokumenter"))

    @admin.display(description="dokumenter", ordering="antall_dokumenter")
    def antall(self, kategori):
        return kategori.antall_dokumenter


@admin.register(Dokument)
class DokumentAdmin(admin.ModelAdmin):
    form = DokumentSkjema
    list_display = ["tittel", "kategori", "synlighet", "dato", "fil_info", "rekkefolge"]
    list_editable = ["synlighet", "rekkefolge"]
    list_filter = ["synlighet", "kategori"]
    search_fields = ["tittel", "beskrivelse", "filnavn"]
    readonly_fields = ["apne", "filnavn", "storrelse", "lastet_opp"]
    actions = ["lag_nye_lenker"]

    @admin.display(description="fil")
    def fil_info(self, dokument):
        return f"{dokument.filtype_navn} · {dokument.storrelse_tekst}"

    @admin.display(description="åpne")
    def apne(self, dokument):
        if not dokument.pk:
            return "–"
        return format_html('<a href="{}" target="_blank" rel="noopener">{}</a>',
                           reverse("profil:dokument_fil", args=[dokument.pk]), dokument.filnavn)

    @admin.action(description="Lag ny hemmelig lenke (de gamle slutter å virke)")
    def lag_nye_lenker(self, request, dokumenter):
        for dokument in dokumenter:
            dokument.ny_lenke()
        self.message_user(request, f"Nye lenker laget for {len(dokumenter)} dokument(er).")
