"""Estações de metrô e CPTM (GeoSampa, camadas estacao_metro e estacao_trem), em cache local.

Usadas no modo "a pé": a rota termina na estação mais próxima do último prédio.
"""
from __future__ import annotations

import json
import logging

import config
from radar import http
from radar.util import distancia_m

log = logging.getLogger(__name__)
_CAMADAS = {"estacao_metro": "Metrô", "estacao_trem": "CPTM"}
_cache: list[dict] | None = None


def baixar() -> list[dict]:
    out = []
    for camada, empresa in _CAMADAS.items():
        dado = http.baixar(config.GEOSAMPA_WFS, params={
            "service": "WFS", "version": "2.0.0", "request": "GetFeature",
            "typeNames": f"geoportal:{camada}", "outputFormat": "application/json", "srsName": "EPSG:4326"},
            cache_horas=24 * 30, checar_robots=False)
        for f in json.loads(dado or b"{}").get("features", []):
            p, g = f["properties"], f.get("geometry") or {}
            if g.get("type") != "Point" or p.get("tx_situacao_metro_trem") not in (None, "OPERANDO"):
                continue
            lng, lat = g["coordinates"][:2]
            out.append({"nome": p["nm_estacao_metro_trem"].title(), "linha": (p.get("nm_linha_metro_trem") or "").title(),
                        "empresa": empresa, "lat": lat, "lng": lng})
    return out


def todas() -> list[dict]:
    """Lista de estações; baixa do GeoSampa na primeira vez e guarda em dados/estacoes.json."""
    global _cache
    if _cache is None:
        if config.ESTACOES_JSON.exists():
            _cache = json.loads(config.ESTACOES_JSON.read_text(encoding="utf-8"))
        else:
            _cache = baixar()
            config.ESTACOES_JSON.parent.mkdir(parents=True, exist_ok=True)
            config.ESTACOES_JSON.write_text(json.dumps(_cache, ensure_ascii=False), encoding="utf-8")
            log.info("%d estações salvas em %s", len(_cache), config.ESTACOES_JSON)
    return _cache


def mais_proxima(lat: float, lng: float, estacoes: list[dict] | None = None) -> dict | None:
    est = estacoes if estacoes is not None else todas()
    if not est:
        return None
    e = min(est, key=lambda s: distancia_m(lat, lng, s["lat"], s["lng"]))
    return {**e, "distancia_m": round(distancia_m(lat, lng, e["lat"], e["lng"]))}
