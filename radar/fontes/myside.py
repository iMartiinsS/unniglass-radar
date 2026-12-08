"""MySide: listagens por bairro + página do empreendimento (dados schema.org embutidos)."""
from __future__ import annotations

import json
import logging
import re

from bs4 import BeautifulSoup

import config
from radar import http, perfil
from radar.util import data_iso, numeros, preco

log = logging.getLogger(__name__)
BASE = "https://myside.com.br"
MAX_PAGINAS = 15


def _ld(html: str) -> list[dict]:
    out = []
    for t in BeautifulSoup(html, "lxml").find_all("script", type="application/ld+json"):
        try:
            j = json.loads(t.string or "")
        except json.JSONDecodeError:
            continue
        out.extend(j if isinstance(j, list) else [j])
    return out


def listar_bairro(bairro: str) -> list[dict]:
    """URLs dos empreendimentos do bairro (+ metragem e ano quando a listagem já traz)."""
    itens, vistos = [], set()
    for pagina in range(1, MAX_PAGINAS + 1):
        url = f"{BASE}/apartamentos-venda-{bairro}-sao-paulo-sp" + (f"/pagina-{pagina}" if pagina > 1 else "")
        html = http.texto(url, cache_horas=config.CACHE_HORAS_LISTAGEM)
        if not html:
            break
        novos = 0
        # Dados resumidos que vêm no JSON-LD (só parte dos cards)
        resumo = {}
        for j in _ld(html):
            if j.get("@type") == "SellAction":
                o = j.get("object") or {}
                area = o.get("floorSize") or {}
                resumo[o.get("url")] = {"area_max": _f(area.get("maxValue")),
                                        "ano": str(o.get("yearBuilt") or "")[:4]}
        # Todos os cards: links para a página do empreendimento
        for caminho in re.findall(r'href="(/apartamento-venda-[a-z0-9-]+-sao-paulo-sp)"', html):
            u = BASE + caminho
            if u in vistos:
                continue
            vistos.add(u)
            novos += 1
            itens.append({"url": u, **resumo.get(u, {"area_max": None, "ano": ""})})
        if novos == 0 or f"pagina-{pagina + 1}" not in html:
            break
    return itens


def detalhe(url: str) -> dict:
    html = http.texto(url, cache_horas=config.CACHE_HORAS_DETALHE)
    if not html:
        return {}
    r: dict = {"url": url}
    for j in _ld(html):
        tipo = j.get("@type")
        if tipo == "SellAction":
            o = j.get("object") or {}
            area, geo, end = o.get("floorSize") or {}, o.get("geo") or {}, o.get("address") or {}
            r.update(nome=o.get("name"), area_min=_f(area.get("minValue")), area_max=_f(area.get("maxValue")),
                     data_prevista=data_iso(o.get("yearBuilt")), endereco=end.get("streetAddress"),
                     cep=end.get("postalCode"), lat=_f(geo.get("latitude")), lng=_f(geo.get("longitude")))
        elif tipo == "Product":
            of = j.get("offers") or {}
            r.update(preco_min=preco(of.get("lowPrice")), preco_max=preco(of.get("highPrice")))
        elif tipo == "BreadcrumbList":
            for it in j.get("itemListElement", []):
                nome = (it.get("item") or {}).get("name", "")
                m = re.match(r"Apartamentos à venda (?:no|na|em) (.+)$", nome)
                if m and it.get("position") == 3:
                    r["bairro"] = m.group(1)
        elif tipo == "FAQPage":
            for q in j.get("mainEntity", []):
                pergunta = q.get("name", "")
                resposta = (q.get("acceptedAnswer") or {}).get("text", "")
                if "entreg" in pergunta.lower():
                    r["texto_entrega"] = resposta
    # Características das plantas (suíte, vaga, varanda) e sinais de habitação social
    from radar.fontes.construtora import texto_principal  # sem menu/rodapé
    texto = texto_principal(html)
    r.update(suites=perfil.suites(texto), vagas=perfil.vagas(texto), varanda=perfil.tem_varanda(texto),
             social=perfil.eh_social(texto))
    m = re.search(r"apartamentos da construtora ([^<\"]+)<", html)
    if m:
        r["construtora"] = m.group(1).strip()
    # Rótulo mostrado no card: "Entregue em Out/2026" ou "Entrega em mar 2029"
    m = re.search(r"(Entregue em|Entrega em) ([A-Za-zç]{3,9}[/ ]\d{4})", html)
    if m:
        r["rotulo_entrega"] = m.group(0)
        r["data_prevista"] = r.get("data_prevista") or data_iso(m.group(2))
    return r


def sinal(d: dict) -> tuple[str, str]:
    """Interpreta o que o portal diz. Portal nunca gera 'Entregue': no máximo 'portal_entregue'."""
    texto = f"{d.get('texto_entrega', '')} {d.get('rotulo_entrega', '')}".lower()
    if "foi em" in texto or "entregue em" in texto or "pronto" in texto:
        return "portal_entregue", (d.get("texto_entrega") or d.get("rotulo_entrega") or "")
    return "portal_data", (d.get("texto_entrega") or d.get("rotulo_entrega") or "")


def coletar(con, bairros: list[str], anos_alvo: set[str], gravar) -> int:
    n = 0
    for b in bairros:
        try:
            itens = listar_bairro(b)
        except http.Bloqueado as e:
            log.warning("robots.txt bloqueia %s", e)
            continue
        log.info("MySide %s: %d empreendimentos na listagem", b, len(itens))
        for it in itens:
            # Filtro barato antes de abrir a página: metragem e ano de entrega
            if it["area_max"] is not None and it["area_max"] < config.AREA_BOM_M2:
                continue
            if it["ano"] and it["ano"] not in anos_alvo:
                continue
            d = detalhe(it["url"])
            if not d:
                continue
            s, txt = sinal(d)
            chave = it["url"].rstrip("/").rsplit("/", 1)[-1]
            if d.get("data_prevista") and d["data_prevista"][:4] not in anos_alvo:
                continue
            pf = perfil.classificar(d.get("area_max"), d.get("suites"), d.get("vagas"), d.get("varanda"),
                                    d.get("social", False), area_min=d.get("area_min"))
            gravar(con, "myside", chave, url=it["url"], nome=d.get("nome"),
                   endereco=d.get("endereco"), bairro=d.get("bairro"),
                   lat=d.get("lat"), lng=d.get("lng"),
                   construtora=d.get("construtora"), area_min=d.get("area_min"), area_max=d.get("area_max"),
                   preco_min=d.get("preco_min"), preco_max=d.get("preco_max"),
                   padrao=pf.padrao, padrao_obs=pf.obs,
                   data_prevista=d.get("data_prevista"), sinal=s, detalhe=txt, dados_json=d)
            n += 1
    return n


def _f(v):
    try:
        return float(v) if v not in (None, "") else None
    except (TypeError, ValueError):
        nums = numeros(v)
        return nums[-1] if nums else None
