"""
src/categories.py
-----------------
Mapping delle categorie italiane ai parametri di ricerca Google Places API (New).
"""

from typing import TypedDict

class CategoryConfig(TypedDict):
    keyword: str          # Termine di ricerca per Text Search
    included_types: list[str]  # Filtri opzionali per affinare i risultati

# Configurazione per Monopoli e Polignano a Mare
CATEGORIES = {
    "bar": CategoryConfig(
        keyword="bar caffe",
        included_types=["cafe", "bar"]
    ),
    "pasticcerie": CategoryConfig(
        keyword="pasticceria",
        included_types=["bakery", "cafe"]
    ),
    "gelaterie": CategoryConfig(
        keyword="gelateria artigianale",
        included_types=["food"]
    ),
    "panifici": CategoryConfig(
        keyword="panificio forno",
        included_types=["bakery"]
    ),
    "ristoranti": CategoryConfig(
        keyword="ristorante",
        included_types=["restaurant"]
    ),
    "pizzerie": CategoryConfig(
        keyword="pizzeria",
        included_types=["restaurant"]
    ),
    "hotel_bb": CategoryConfig(
        keyword="hotel bed and breakfast",
        included_types=["lodging"]
    ),
    "lidi": CategoryConfig(
        keyword="lido stabilimento balneare spiaggia",
        included_types=["establishment"]
    ),
    "sale_ricevimento": CategoryConfig(
        keyword="sala ricevimenti villa eventi",
        included_types=["establishment"]
    ),
    "creperie": CategoryConfig(
        keyword="creperia",
        included_types=["cafe", "restaurant"]
    ),
    "jogurterie": CategoryConfig(
        keyword="yogurteria gelato",
        included_types=["cafe", "restaurant"]
    ),
}

# Campi richiesti a Google per MINIMIZZARE i costi (Livello "Basic" = $0.017/request)
# Se servono telefono e sito web, si passa al livello "Advanced" ($0.032/request), 
# comunque gratuito entro le prime 10.000 chiamate/mese.
PLACE_FIELDS = "id,displayName,formattedAddress,location,rating,userRatingCount,websiteUri,nationalPhoneNumber"