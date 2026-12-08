"""Geocodificação reversa (OpenStreetMap Nominatim): coordenada -> bairro. Máx. 1 req/s, com cache."""
from __future__ import annotations

import json
import logging

from radar import http

log = logging.getLogger(__name__)
URL = "https://nominatim.openstreetmap.org/reverse"


def _reverso(lat: float | None, lng: float | None) -> dict:
    if lat is None or lng is None:
        return {}
    try:
        dado = http.baixar(URL, params={"lat": f"{lat:.6f}", "lon": f"{lng:.6f}", "format": "jsonv2",
                                        "zoom": "16", "accept-language": "pt-BR"},
                           cache_horas=24 * 90, checar_robots=False)
    except Exception as e:  # noqa: BLE001
        log.warning("Nominatim falhou: %s", e)
        return {}
    return (json.loads(dado) if dado else {}).get("address") or {}


def endereco(lat: float | None, lng: float | None) -> str | None:
    """Rua e número aproximados (usado quando o GeoSampa não traz o endereço do lote)."""
    end = _reverso(lat, lng)
    rua = end.get("road")
    if not rua:
        return None
    return " ".join(x for x in (rua, end.get("house_number")) if x) + " (aprox.)"


def bairro(lat: float | None, lng: float | None) -> str | None:
    end = _reverso(lat, lng)
    return end.get("suburb") or end.get("neighbourhood") or end.get("quarter") or end.get("city_district")


def buscar(texto: str) -> list[dict]:
    """Endereço digitado -> até 5 resultados em São Paulo [{rotulo, lat, lng}]. Cache de 90 dias."""
    if not (texto or "").strip():
        return []
    try:
        dado = http.baixar("https://nominatim.openstreetmap.org/search",
                           params={"q": texto, "format": "jsonv2", "limit": "5", "countrycodes": "br",
                                   "viewbox": "-46.83,-23.36,-46.36,-24.01", "bounded": "1",
                                   "accept-language": "pt-BR"},
                           cache_horas=24 * 90, checar_robots=False)
    except Exception as e:  # noqa: BLE001
        log.warning("Nominatim busca falhou: %s", e)
        return []
    return [{"rotulo": r.get("display_name"), "lat": float(r["lat"]), "lng": float(r["lon"])}
            for r in (json.loads(dado) if dado else [])]
