from django.contrib.auth.decorators import user_passes_test
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from .forms import TYPER
from .models import (
    Dokument,
    Dokumentkategori,
    Erfaring,
    Ferdighet,
    Forsidebilde,
    Idrettshendelse,
    Idrettslag,
    Profil,
    Prosjekt,
    Utdanning,
    Verv,
)


def forside(request):
    return render(request, "profil/forside.html", {
        "profil": Profil.objects.first(),
        "forsidebilder": list(Forsidebilde.objects.filter(aktiv=True)),
        "erfaringer": Erfaring.objects.prefetch_related("egenskaper__egenskap"),
        "verv": Verv.objects.prefetch_related("egenskaper__egenskap"),
        "utdanninger": Utdanning.objects.prefetch_related("fag", "egenskaper__egenskap"),
        "idrettslag": Idrettslag.objects.prefetch_related("egenskaper__egenskap"),
        "idrettshendelser": Idrettshendelse.objects.prefetch_related("egenskaper__egenskap"),
        "ferdigheter": Ferdighet.objects.all(),
    })


def om_meg(request):
    return render(request, "profil/om_meg.html", {"profil": Profil.objects.first()})


def prosjekter(request):
    return render(request, "profil/prosjekter.html", {"prosjekter": Prosjekt.objects.all()})


def kontakt(request):
    return render(request, "profil/kontakt.html", {"profil": Profil.objects.first()})


er_admin = user_passes_test(lambda bruker: bruker.is_staff)


def dokumenter(request):
    """Dokumentene gruppert etter kategori. Besøkende ser bare de offentlige."""
    admin = request.user.is_staff
    synlige = Dokument.objects.select_related("kategori")
    if not admin:
        synlige = synlige.filter(synlighet=Dokument.Synlighet.OFFENTLIG)

    kategorier = list(Dokumentkategori.objects.all())
    annet = next((k for k in kategorier if k.navn.lower() == Dokumentkategori.ANNET.lower()), None)
    grupper = {k.pk: {"kategori": k, "navn": k.navn, "nokkel": str(k.pk), "dokumenter": []} for k in kategorier}
    for dokument in synlige:
        # Uten kategori (f.eks. etter at kategorien er slettet): under «Annet»
        pk = dokument.kategori_id or (annet.pk if annet else None)
        if pk not in grupper:
            grupper[pk] = {"kategori": None, "navn": Dokumentkategori.ANNET, "nokkel": "annet", "dokumenter": []}
        grupper[pk]["dokumenter"].append(dokument)

    # Tomme kategorier vises bare for deg, så du kan endre eller slette dem
    grupper = [g for g in grupper.values() if g["dokumenter"] or (admin and g["kategori"])]
    med_innhold = [g for g in grupper if g["dokumenter"]]
    valgt = request.GET.get("kategori", "")
    if valgt:
        grupper = [g for g in grupper if g["nokkel"] == valgt]

    return render(request, "profil/dokumenter.html", {
        "grupper": grupper,
        # Filteret vises bare når det er noe å velge mellom
        "filter": med_innhold if len(med_innhold) > 1 else [],
        "valgt": valgt,
        "antall": sum(len(g["dokumenter"]) for g in med_innhold),
    })


def dokument_fil(request, pk):
    """Åpner et offentlig dokument. Andre får 404, så det ikke avsløres at filen finnes."""
    dokument = get_object_or_404(Dokument, pk=pk)
    if dokument.synlighet != Dokument.Synlighet.OFFENTLIG and not request.user.is_staff:
        raise Http404
    return _send_dokument(request, dokument)


def delt_dokument(request, token):
    """Åpner et dokument med den hemmelige lenken. Private dokumenter virker ikke med lenke."""
    dokument = get_object_or_404(Dokument, token=token)
    if dokument.synlighet == Dokument.Synlighet.PRIVAT and not request.user.is_staff:
        raise Http404
    return _send_dokument(request, dokument)


def _send_dokument(request, dokument):
    try:
        fil = dokument.fil.open("rb")
    except (FileNotFoundError, ValueError):
        raise Http404
    # Vises i nettleseren (PDF og bilder), eller lastes ned med ?last_ned=1
    response = FileResponse(
        fil, as_attachment="last_ned" in request.GET, filename=dokument.pent_filnavn,
        content_type=dokument.innholdstype,
    )
    response["X-Content-Type-Options"] = "nosniff"
    if dokument.synlighet == Dokument.Synlighet.OFFENTLIG:
        response["Cache-Control"] = "public, max-age=3600"
    else:
        response["Cache-Control"] = "private, no-store"
        response["X-Robots-Tag"] = "noindex, nofollow"
        response["Referrer-Policy"] = "no-referrer"  # lenker i en PDF skal ikke få se den hemmelige adressen
    return response


@er_admin
@require_POST
def ny_lenke(request, pk):
    """Lager en ny hemmelig lenke. Den gamle slutter å virke."""
    dokument = get_object_or_404(Dokument, pk=pk)
    dokument.ny_lenke()
    return redirect(reverse("profil:dokumenter") + f"#dokument-{dokument.pk}")


@er_admin
def rediger(request, innhold, pk=None):
    if innhold not in TYPER:
        raise Http404
    type_ = TYPER[innhold]
    objekt = get_object_or_404(type_.modell, pk=pk) if pk else type_.modell()

    data = request.POST if request.method == "POST" else None
    filer = request.FILES if request.method == "POST" else None
    form = type_.skjema()(data, filer, instance=objekt)
    form_ok = data is not None and form.is_valid()
    formsets = [
        (tittel, formset(data, filer, instance=form.instance, prefix=prefix))
        for tittel, prefix, formset in type_.formsets
    ]

    if form_ok and all(fs.is_valid() for _, fs in formsets):
        objekt = form.save()
        for _, fs in formsets:
            fs.instance = objekt
            fs.save()
        if "fortsett" in request.POST:
            return redirect("profil:rediger", innhold=innhold, pk=objekt.pk)
        return redirect(reverse(type_.side) + f"#{innhold}")

    navn = type_.modell._meta.verbose_name
    return render(request, "profil/rediger.html", {
        "form": form,
        "formsets": formsets,
        "objekt": objekt,
        "innhold": innhold,
        "overskrift": f"Rediger {navn}" if objekt.pk else f"Legg til {navn}",
        "tilbake": reverse(type_.side) + f"#{innhold}",
    })


@er_admin
def slett(request, innhold, pk):
    if innhold not in TYPER or innhold == "profil":
        raise Http404
    type_ = TYPER[innhold]
    objekt = get_object_or_404(type_.modell, pk=pk)
    if request.method == "POST":
        objekt.delete()
        return redirect(reverse(type_.side) + f"#{innhold}")
    return render(request, "profil/slett.html", {"objekt": objekt, "innhold": innhold})
