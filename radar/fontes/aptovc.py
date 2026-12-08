"""apto.vc: listagens por bairro + página do empreendimento (JSON __NEXT_DATA__ embutido)."""
from __future__ import annotations

import json
import logging
import re

import config
from radar import http, perfil
from radar.util import data_iso, numeros, preco

log = logging.getLogger(__name__)
BASE = "https://apto.vc"
MAX_PAGINAS = 20


def _next_data(html: str) -> dict:
    m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', html, re.S)
    return json.loads(m.group(1))["props"]["pageProps"] if m else {}


def listar_bairro(bairro: str) -> list[dict]:
    itens = []
    for pagina in range(1, MAX_PAGINAS + 1):
        url = f"{BASE}/br/sp/sao-paulo/{bairro}"
        html = http.texto(url, params={"page": pagina} if pagina > 1 else None,
                          cache_horas=config.CACHE_HORAS_LISTAGEM)
        if not html:
            break
        pp = _next_data(html)
        dados = (pp.get("realties") or {}).get("data") or []
        itens.extend(dados)
        if not (pp.get("pagination") or {}).get("hasNextPage") or not dados:
            break
    return itens


def detalhe(permalink: str) -> dict:
    html = http.texto(permalink, cache_horas=config.CACHE_HORAS_DETALHE)
    return (_next_data(html).get("data") or {}) if html else {}


def sinal(d: dict) -> tuple[str, str]:
    status = ((d.get("status") or {}).get("name") or d.get("statusLabel") or "")
    txt = f"status '{status}', entrega {d.get('ready') or '?'}"
    if "pronto" in status.lower() or "entregue" in status.lower():
        return "portal_entregue", txt
    return "portal_data", txt


def coletar(con, bairros: list[str], anos_alvo: set[str], gravar) -> int:
    n = 0
    for b in bairros:
        try:
            itens = listar_bairro(b)
        except http.Bloqueado as e:
            log.warning("robots.txt bloqueia %s", e)
            continue
        log.info("apto.vc %s: %d empreendimentos na listagem", b, len(itens))
        for it in itens:
            if ((it.get("status") or {}).get("name") or "").lower().startswith("lan"):
                continue  # lançamento: entrega costuma ser em 3+ anos
            d = detalhe(it["permalink"])
            if not d:
                continue
            entrega = data_iso(d.get("ready"))
            if entrega and entrega[:4] not in anos_alvo:
                continue
            areas = numeros(d.get("unitText")) or numeros(d.get("area"))
            areas = [a for a in areas if 15 <= a <= 2000]
            texto = " ".join(str(d.get(k) or "") for k in ("unitText", "condoText", "slogan", "name",
                                                           "suites", "parking", "moreHighlights"))
            texto += " " + " ".join(h.get("name", "") for h in d.get("highlights") or [])
            social = bool(d.get("housingAssistance")) or perfil.eh_social(texto)
            pf = perfil.classificar(max(areas) if areas else None, perfil.suites(str(d.get("suites"))),
                                    perfil.vagas(str(d.get("parking"))), perfil.tem_varanda(texto), social,
                                    area_min=min(areas) if areas else None)
            # Só incorporação/construção (a página também lista arquitetos e paisagistas)
            empresas = [c["name"] for s in d.get("companySections") or []
                        if re.search(r"incorpora|constru", s.get("name") or "", re.I)
                        for c in s.get("companies") or []]
            s, txt = sinal(d)
            gravar(con, "aptovc", str(d.get("id") or it["id"]), url=it["permalink"], nome=d.get("name"),
                   endereco=d.get("address"),
                   bairro=((d.get("neighborhoods") or [{}])[0]).get("name"),
                   lat=d.get("latitude"), lng=d.get("longitude"),
                   construtora=", ".join(empresas) or None,
                   area_min=min(areas) if areas else None, area_max=max(areas) if areas else None,
                   preco_min=preco(d.get("price")), data_prevista=entrega, sinal=s, detalhe=txt,
                   padrao=pf.padrao, padrao_obs=pf.obs,
                   unidades=d.get("units"),
                   dados_json={k: d.get(k) for k in ("status", "ready", "release", "units", "floors", "towers",
                                                       "updatedAt", "area", "unitText", "suites", "parking",
                                                       "housingAssistance")})
            n += 1
    return n
