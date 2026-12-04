"""Lagring og kontroll av opplastede dokumenter.

Dokumentene ligger i en egen mappe utenfor MEDIA_ROOT (PRIVATE_MEDIA_ROOT), fordi
alt under /media/ deles ut til alle av webserveren. De sendes bare ut gjennom
visningene i views.py, som sjekker hvem som får se dem.
"""

import uuid
from dataclasses import dataclass
from pathlib import Path

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.files.storage import FileSystemStorage
from django.utils.deconstruct import deconstructible
from PIL import Image


@dataclass(frozen=True)
class Filtype:
    navn: str              # vises på siden, f.eks. «PDF»
    innholdstype: str      # Content-Type når filen sendes
    endelser: tuple        # tillatte filendelser, den første brukes på lagrede filer
    pillow: str = ""       # formatet Pillow skal finne, for bilder


FILTYPER = {
    "pdf": Filtype("PDF", "application/pdf", (".pdf",)),
    "png": Filtype("PNG", "image/png", (".png",), pillow="PNG"),
    "jpg": Filtype("JPG", "image/jpeg", (".jpg", ".jpeg"), pillow="JPEG"),
    "webp": Filtype("WebP", "image/webp", (".webp",), pillow="WEBP"),
}

ENDELSER = {endelse: nokkel for nokkel, t in FILTYPER.items() for endelse in t.endelser}

# Til «accept» på filfeltet, så filvelgeren bare viser filer som kan lastes opp
GODTATT = ",".join([*ENDELSER, *(t.innholdstype for t in FILTYPER.values())])


@deconstructible
class PrivatLager(FileSystemStorage):
    """Som vanlig fillagring, men i PRIVATE_MEDIA_ROOT og uten offentlig URL.

    Mappen leses fra innstillingene hver gang, så testene kan bytte den ut.
    """

    @property
    def base_location(self):
        return settings.PRIVATE_MEDIA_ROOT

    @property
    def location(self):
        return str(Path(self.base_location).resolve())

    @property
    def base_url(self):
        return None  # .url gir feil i stedet for en /media/-adresse som ikke virker

    def url(self, name):
        raise ValueError("Dokumenter har ingen offentlig adresse. Bruk visningene i views.py.")


privat_lager = PrivatLager()


def dokument_filnavn(instance, filename):
    """Tilfeldig navn på disken, så adressen ikke kan gjettes ut fra tittelen eller filnavnet."""
    nokkel = ENDELSER.get(Path(filename).suffix.lower(), "")
    endelse = FILTYPER[nokkel].endelser[0] if nokkel else ""
    return f"dokumenter/{uuid.uuid4().hex}{endelse}"


def gjenkjenn_filtype(fil):
    """Hvilken av FILTYPER innholdet faktisk er, ut fra de første bytene. None hvis ingen."""
    fil.seek(0)
    start = fil.read(16)
    fil.seek(0)
    if start.startswith(b"%PDF-"):
        return "pdf"
    if start.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if start.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if start[:4] == b"RIFF" and start[8:12] == b"WEBP":
        return "webp"
    return None


def storrelse_tekst(antall_byte):
    """F.eks. «240 kB» eller «1,4 MB»."""
    if antall_byte < 1024:
        return f"{antall_byte} B"
    if antall_byte < 1024 * 1024:
        return f"{round(antall_byte / 1024)} kB"
    return f"{antall_byte / 1024 / 1024:.1f} MB".replace(".", ",")


def valider_dokumentfil(fil):
    """Godtar bare PDF, PNG, JPG og WebP, og sjekker innholdet, ikke bare navnet."""
    if getattr(fil, "_committed", False):
        return  # filen er allerede lagret og sjekket; bare andre felt endres

    tillatt = "Last opp en PDF, PNG, JPG eller WebP."
    maks = settings.DOKUMENT_MAKS_STORRELSE
    if fil.size > maks:
        raise ValidationError(
            f"Filen er for stor ({storrelse_tekst(fil.size)}). Største tillatte størrelse er {storrelse_tekst(maks)}."
        )
    if fil.size == 0:
        raise ValidationError("Filen er tom.")

    endelse = Path(fil.name).suffix.lower()
    forventet = ENDELSER.get(endelse)
    if not forventet:
        beskrivelse = f"«{endelse}»" if endelse else "uten filendelse"
        raise ValidationError(f"Filtypen {beskrivelse} er ikke tillatt. {tillatt}")

    funnet = gjenkjenn_filtype(fil)
    if funnet != forventet:
        raise ValidationError(
            f"Innholdet i filen stemmer ikke med filendelsen {endelse}. "
            f"Filen er ikke en ekte {FILTYPER[forventet].navn}-fil. {tillatt}"
        )

    if FILTYPER[forventet].pillow:
        try:
            with Image.open(fil) as bilde:
                format_ = bilde.format
                bilde.verify()  # leser hele filen og finner skadede eller forfalskede bilder
        except (OSError, SyntaxError, ValueError, Image.DecompressionBombError):
            raise ValidationError(f"Bildet er skadet eller kan ikke leses. {tillatt}")
        finally:
            fil.seek(0)
        if format_ != FILTYPER[forventet].pillow:
            raise ValidationError(f"Innholdet i filen stemmer ikke med filendelsen {endelse}. {tillatt}")
