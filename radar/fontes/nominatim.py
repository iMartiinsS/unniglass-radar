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
    try:
        return (json.loads(dado) if dado else {}).get("address") or {}
    except ValueError:  # resposta que não é JSON (limite de uso, página de erro)
        log.warning("Nominatim devolveu resposta inválida para %s,%s", lat, lng)
        return {}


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
    try:
        itens = json.loads(dado) if dado else []
    except ValueError:
        log.warning("Nominatim devolveu resposta inválida para %r", texto)
        return []
    return [{"rotulo": r.get("display_name"), "lat": float(r["lat"]), "lng": float(r["lon"])} for r in itens]


def geocodificar_sem_coordenada(con) -> int:
    """Prédios que vieram só da planilha não têm lat/lng: busca pelo endereço (sem o texto entre
    parênteses) + bairro, em São Paulo. Máx. 1 consulta/s, cache de 90 dias. Devolve quantos achou."""
    import re
    import time
    from radar import regioes
    from radar.util import distancia_m, partes_bairro
    centros = regioes.centros(con)
    achados = 0
    for p in con.execute("SELECT id, endereco, bairro, regiao, (SELECT bairro FROM fontes f WHERE f.predio_id=predios.id "
                         "AND f.tipo='planilha' AND f.bairro IS NOT NULL LIMIT 1) bairro_planilha "
                         "FROM predios WHERE (lat IS NULL OR lng IS NULL) "
                         "AND endereco IS NOT NULL AND padrao IN ('Alto','Bom')").fetchall():
        end = re.sub(r"\([^)]*\)?", " ", p["endereco"]).strip(" ,")
        bairro = sorted(partes_bairro(p["bairro_planilha"] or p["bairro"]))[:1]
        for texto in (f"{end}, {bairro[0]}, São Paulo" if bairro else None, f"{end}, São Paulo"):
            if not texto:
                continue
            res = buscar(texto)
            time.sleep(1.1)
            # Com vários resultados, fica o mais perto do centro da região do bairro (a rua
            # "Marquês de Olinda" existe no Ipiranga e em Santo André); longe demais (> 5 km) não serve.
            c = centros.get(p["regiao"] or "")
            if c:
                res = sorted((r for r in res if distancia_m(r["lat"], r["lng"], *c) <= 5000),
                             key=lambda r: distancia_m(r["lat"], r["lng"], *c))
            if res:
                lat, lng = res[0]["lat"], res[0]["lng"]
                con.execute("UPDATE predios SET lat=?, lng=? WHERE id=?", (lat, lng, p["id"]))
                # Grava também na fonte sem coordenada (a consolidação recalcula lat/lng das fontes)
                con.execute("UPDATE fontes SET lat=?, lng=? WHERE predio_id=? AND lat IS NULL", (lat, lng, p["id"]))
                achados += 1
                break
    return achados
