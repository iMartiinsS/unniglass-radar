"""GeoSampa (WFS): SQL do IPTU -> endereço e polígono do lote fiscal."""
from __future__ import annotations

import json
import logging
import re

import config
from radar import http
from radar.util import centroide, distancia_m

log = logging.getLogger(__name__)


def separar_sql(sql: str) -> tuple[str, str, str] | None:
    """'042.064.0002-4' -> ('042', '064', '0002')"""
    m = re.match(r"\s*(\d{3})\.?(\d{3})\.?(\d{4})", str(sql or ""))
    return (m.group(1), m.group(2), m.group(3)) if m else None


def _quadra(setor: str, quadra: str) -> list[dict]:
    dado = http.baixar(config.GEOSAMPA_WFS, params={
        "service": "WFS", "version": "2.0.0", "request": "GetFeature",
        "typeNames": "geoportal:lote_cidadao", "outputFormat": "application/json",
        "srsName": "EPSG:4326", "count": "500",
        "CQL_FILTER": f"cd_setor_fiscal='{setor}' AND cd_quadra_fiscal='{quadra}'",
    }, cache_horas=config.CACHE_HORAS_PREFEITURA, checar_robots=False)
    return json.loads(dado).get("features", []) if dado else []


def _anel(geom: dict) -> list[list[float]]:
    if geom["type"] == "Polygon":
        return geom["coordinates"][0]
    return max((p[0] for p in geom["coordinates"]), key=len)  # MultiPolygon: maior anel


def lote(sql: str) -> dict | None:
    """Retorna endereço, centroide e polígono do lote. Se o lote virou condomínio
    (o SQL original some depois da incorporação), devolve o lote mais próximo do
    centro da quadra com aviso de precisão menor."""
    partes = separar_sql(sql)
    if not partes:
        return None
    setor, quadra, num = partes
    try:
        feats = _quadra(setor, quadra)
    except Exception as e:  # noqa: BLE001 - GeoSampa às vezes cai; seguimos sem coordenadas
        log.warning("GeoSampa falhou para %s: %s", sql, e)
        return None
    if not feats:
        return None
    alvo = next((f for f in feats if f["properties"].get("cd_lote") == num), None)
    preciso = alvo is not None
    if alvo is None:
        # Condomínios aparecem como lote 0000 com cd_condominio; pega o maior da quadra
        condos = [f for f in feats if f["properties"].get("cd_lote") == "0000"]
        alvo = max(condos or feats, key=lambda f: len(_anel(f["geometry"])))
    p = alvo["properties"]
    anel = _anel(alvo["geometry"])
    lat, lng = centroide(anel)
    endereco = " ".join(x for x in [(p.get("nm_logradouro_completo") or "").title(),
                                     (p.get("cd_numero_porta") or "").lstrip("0")] if x)
    return {"endereco": endereco, "lat": lat, "lng": lng, "poligono": anel if preciso else None,
            "preciso": preciso, "uso": p.get("dc_tipo_uso_imovel"),
            "raio_m": 0 if preciso else max(distancia_m(lat, lng, q[1], q[0]) for q in anel)}
