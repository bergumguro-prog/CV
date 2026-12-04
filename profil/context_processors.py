from django.conf import settings

from .models import UTSNITT_FORHOLD, Dokument, Profil


def nettsted(request):
    """Gjør navnet og søkbarheten tilgjengelig i alle maler (sidetittel og meta-tagger)."""
    return {
        "nettsted_profil": Profil.objects.first(),
        "sokbar": settings.SOKBAR,
        # Formatet på forsidebildene, til CSS-en (f.eks. «16 / 9»)
        "utsnitt_forhold": f"{UTSNITT_FORHOLD[0]} / {UTSNITT_FORHOLD[1]}",
        # «Dokumenter» i menyen: skjult for besøkende når ingen dokumenter er offentlige.
        # En funksjon, så databasen bare spørres når menyen faktisk vises.
        "vis_dokumenter": lambda: _vis_dokumenter(request),
    }


def _vis_dokumenter(request):
    bruker = getattr(request, "user", None)
    return (bruker is not None and bruker.is_staff) or Dokument.objects.filter(
        synlighet=Dokument.Synlighet.OFFENTLIG
    ).exists()
