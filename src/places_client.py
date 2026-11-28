"""
src/places_client.py
--------------------
Client per Google Places API (New) - Text Search.
Utilizza requests per chiamate dirette, più flessibili ed economiche della libreria deprecata.
"""

import os
import requests
from typing import Optional

from .categories import CATEGORIES, PLACE_FIELDS

# Endpoint ufficiale Places API (New)
PLACES_API_URL = "https://places.googleapis.com/v1/places:searchText"

class PlacesAPIError(Exception):
    """Eccezione sollevata per errori nelle chiamate API."""


def get_api_key() -> str:
    """Recupera la API key dalle variabili d'ambiente."""
    api_key = os.getenv("GOOGLE_API_KEY")
    if not api_key:
        raise PlacesAPIError(
            "GOOGLE_API_KEY non trovata. "
            "Impostala nel file .env o nelle variabili d'ambiente di Windows."
        )
    return api_key


def search_places(
    query: str,
    location_bias: dict[str, float],  # {"latitude": 40.95, "longitude": 17.30}
    included_types: Optional[list[str]] = None,
) -> list[dict]:
    """
    Esegue una Text Search su Google Places API (New).
    Restituisce una lista di dizionari con i dati delle attività.
    """
    api_key = get_api_key()
    
    headers = {
        "Content-Type": "application/json",
        "X-Goog-Api-Key": api_key,
        # Field mask CRUCIALE per controllare i costi
        "X-Goog-FieldMask": PLACE_FIELDS
    }
    
    payload = {
        "textQuery": query,
        "locationBias": {
            "circle": {
                "center": location_bias,
                "radius": 6000  # 6 km di raggio, copre Monopoli/Polignano
            }
        },
        "maxResultCount": 60  # Massimo consentito per chiamata
    }
    
    if included_types:
        payload["includedTypes"] = included_types

    try:
        response = requests.post(PLACES_API_URL, json=payload, headers=headers, timeout=15)
        response.raise_for_status()
        data = response.json()
        
        # Estrai e normalizza i risultati
        places = []
        for place in data.get("places", []):
            # Gestione sicura dei campi opzionali
            location = place.get("location", {})
            places.append({
                "place_id": place.get("id"),
                "nome": place.get("displayName", {}).get("text", "Sconosciuto"),
                "indirizzo": place.get("formattedAddress", ""),
                "lat": location.get("latitude"),
                "lng": location.get("longitude"),
                "telefono": place.get("nationalPhoneNumber", ""),
                "sito_web": place.get("websiteUri", ""),
                "rating": place.get("rating"),
                "n_recensioni": place.get("userRatingCount", 0),
                "place_url": f"https://www.google.com/maps/place/?q=place_id:{place.get('id')}"
            })
        return places
        
    except requests.exceptions.HTTPError as e:
        if response.status_code == 403:
            raise PlacesAPIError("API Key non valida o Places API non abilitata in Google Cloud.")
        elif response.status_code == 400:
            raise PlacesAPIError(f"Richiesta non valida: {response.text}")
        else:
            raise PlacesAPIError(f"Errore HTTP {response.status_code}: {response.text}")
    except requests.exceptions.RequestException as e:
        raise PlacesAPIError(f"Errore di connessione: {e}")