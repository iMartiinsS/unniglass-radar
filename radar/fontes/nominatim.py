"""Geocodificação reversa (OpenStreetMap Nominatim): coordenada -> bairro. Máx. 1 req/s, com cache."""
from __future__ import annotations

import json
import logging

from radar import http

log = logging.getLogger(__name__)
URL = "https://nominatim.openstreetmap.org/reverse"


def bairro(lat: float | None, lng: float | None) -> str | None:
    if lat is None or lng is None:
        return None
    try:
        dado = http.baixar(URL, params={"lat": f"{lat:.6f}", "lon": f"{lng:.6f}", "format": "jsonv2",
                                        "zoom": "16", "accept-language": "pt-BR"},
                           cache_horas=24 * 90, checar_robots=False)
    except Exception as e:  # noqa: BLE001
        log.warning("Nominatim falhou: %s", e)
        return None
    end = (json.loads(dado) if dado else {}).get("address") or {}
    return end.get("suburb") or end.get("neighbourhood") or end.get("quarter") or end.get("city_district")
