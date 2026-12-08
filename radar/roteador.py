"""Distância/tempo reais e desenho da rota por um serviço externo, escolhido pela variável ROTEADOR.

  ROTEADOR=linha   (padrão) nada externo: linha reta × fator de desvio do modo
  ROTEADOR=ors     OpenRouteService; chave em ORS_API_KEY        (api.openrouteservice.org)
  ROTEADOR=google  Google Routes API; chave em GOOGLE_ROUTES_API_KEY (routes.googleapis.com)

Se o serviço falhar, a rota continua com a estimativa em linha reta (e o app avisa "linha").
Os hosts do serviço escolhido precisam estar liberados na rede de onde o app roda.
"""
from __future__ import annotations

import logging
import os

import requests

import config

log = logging.getLogger(__name__)

_PERFIL_ORS = {"walking": "foot-walking", "bicycling": "cycling-electric", "driving": "driving-car"}
_MODO_GOOGLE = {"walking": "WALK", "bicycling": "BICYCLE", "driving": "DRIVE"}


def nome() -> str:
    return (os.environ.get("ROTEADOR") or config.ROTEADOR_PADRAO).lower()


def calcular(pontos: list[dict], travelmode: str) -> dict | None:
    """pontos: [{lat, lng}, ...] na ordem. Retorna {km, min, caminho:[[lat,lng]], nome} ou None."""
    r = nome()
    try:
        if r == "ors":
            return _ors(pontos, travelmode)
        if r == "google":
            return _google(pontos, travelmode)
    except Exception as e:  # noqa: BLE001
        log.warning("roteador %s falhou (%s); usando linha reta", r, e)
    return None


def _ors(pontos, travelmode):
    chave = os.environ["ORS_API_KEY"]
    url = f"https://api.openrouteservice.org/v2/directions/{_PERFIL_ORS[travelmode]}/geojson"
    resp = requests.post(url, json={"coordinates": [[p["lng"], p["lat"]] for p in pontos]},
                         headers={"Authorization": chave, "User-Agent": config.USER_AGENT}, timeout=30)
    resp.raise_for_status()
    f = resp.json()["features"][0]
    s = f["properties"]["summary"]
    return {"km": s["distance"] / 1000, "min": s["duration"] / 60, "nome": "ors",
            "caminho": [[lat, lng] for lng, lat in f["geometry"]["coordinates"]]}


def _google(pontos, travelmode):
    chave = os.environ["GOOGLE_ROUTES_API_KEY"]
    ll = lambda p: {"location": {"latLng": {"latitude": p["lat"], "longitude": p["lng"]}}}  # noqa: E731
    corpo = {"origin": ll(pontos[0]), "destination": ll(pontos[-1]),
             "intermediates": [ll(p) for p in pontos[1:-1]], "travelMode": _MODO_GOOGLE[travelmode],
             "polylineEncoding": "GEO_JSON_LINESTRING"}
    resp = requests.post("https://routes.googleapis.com/directions/v2:computeRoutes", json=corpo, timeout=30,
                         headers={"X-Goog-Api-Key": chave,
                                  "X-Goog-FieldMask": "routes.distanceMeters,routes.duration,routes.polyline"})
    resp.raise_for_status()
    rt = resp.json()["routes"][0]
    return {"km": rt["distanceMeters"] / 1000, "min": float(rt["duration"].rstrip("s")) / 60, "nome": "google",
            "caminho": [[lat, lng] for lng, lat in rt["polyline"]["geoJsonLinestring"]["coordinates"]]}
