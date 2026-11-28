"""Controlli operativi senza dipendenze dall'interfaccia."""
import math
import unicodedata


def coordinate_valide(lat, lng):
    try:
        a, b = float(lat), float(lng)
        return math.isfinite(a) and math.isfinite(b) and -90 <= a <= 90 and -180 <= b <= 180
    except (ValueError, TypeError):
        return False


def chiave_csv(riga):
    def norm(value):
        return ' '.join(unicodedata.normalize('NFKC', str(value or '')).casefold().split())
    # Solo corrispondenze esatte con indirizzo: niente fusioni probabilistiche.
    indirizzo = norm(riga.get('indirizzo'))
    if not indirizzo:
        return None
    return (norm(riga.get('nome')), norm(riga.get('comune')), indirizzo)
