"""Site oficial da construtora: única fonte automática que pode marcar um prédio como "Entregue".

Como achar a página do empreendimento:
  1. URL informada à mão (predios.manual_json -> {"url_construtora": "https://..."}), ou
  2. busca no sitemap da construtora cadastrada em config.CONSTRUTORAS, pelo nome do prédio.

A página é lida sem menu/rodapé (onde costuma haver filtros "Pronto para morar" que dariam
falso positivo) e classificada pelas palavras-chave abaixo. O trecho encontrado fica salvo
em fontes.detalhe para conferência.
"""
from __future__ import annotations

import json
import logging
import re

from bs4 import BeautifulSoup

import config
from radar import http
from radar.util import normalizar, sem_acento, similaridade_nome, slug

log = logging.getLogger(__name__)

_ENTREGUE = [r"\bobra (?:foi )?(?:concluida|finalizada|entregue)\b", r"\bchaves (?:ja )?entregues\b",
             r"\b(?:empreendimento|predio|obra) entregue\b", r"\bentregue em \w+", r"\bpronto para morar\b",
             r"\bpronto pra morar\b", r"\b100 ?% (?:concluid|entregue|da obra|executad)"]
_ENTREGANDO = [r"\bentrega das? chaves\b", r"\bem (?:fase de )?entrega\b", r"\bassembleia de instalacao\b",
               r"\bvistoria (?:das unidades|de entrega)\b", r"\bhabite-?se\b"]
_EM_OBRAS = [r"\bem obras?\b", r"\bem construcao\b", r"\bbreve lancamento\b", r"\blancamento\b",
             r"\bna planta\b"]
_PCT = re.compile(r"(?:geral|total|andamento|evolucao|status|obra)[^%\d]{0,40}(\d{1,3})\s?%")


def texto_principal(html: str) -> str:
    s = BeautifulSoup(html, "lxml")
    for tag in s(["script", "style", "noscript", "nav", "header", "footer", "form", "svg"]):
        tag.decompose()
    for tag in s.select('[class*="menu"], [id*="menu"], [class*="filtro"], [class*="filter"], [class*="cookie"]'):
        tag.decompose()
    return " ".join(s.get_text(" ").split())


def classificar(texto: str) -> tuple[str | None, str]:
    """Retorna (sinal, trecho). sinal ∈ construtora_entregue | construtora_entregando | construtora_em_obras."""
    t = sem_acento(texto).lower()

    def achar(padroes):
        for p in padroes:
            m = re.search(p, t)
            if m:
                return t[max(0, m.start() - 60): m.end() + 60]
        return None

    pct = [int(m.group(1)) for m in _PCT.finditer(t) if int(m.group(1)) <= 100]
    if (tr := achar(_ENTREGUE)):
        return "construtora_entregue", tr
    if pct and max(pct) >= 95:
        return "construtora_entregando", f"obra em {max(pct)}%"
    if (tr := achar(_ENTREGANDO)):
        return "construtora_entregando", tr
    if pct:
        return "construtora_em_obras", f"obra em {max(pct)}%"
    if (tr := achar(_EM_OBRAS)):
        return "construtora_em_obras", tr
    return None, ""


def _urls_sitemap(url: str, profundidade: int = 0) -> list[str]:
    xml = http.texto(url, cache_horas=24 * 7)
    if not xml:
        return []
    locs = re.findall(r"<loc>\s*([^<\s]+)\s*</loc>", xml)
    if "<sitemapindex" in xml and profundidade < 2:
        return [u for sub in locs for u in _urls_sitemap(sub, profundidade + 1)]
    return locs


def config_da_construtora(nome: str | None, so_aprovadas: bool = True) -> dict | None:
    """'Adolpho Lindenberg Construtora' -> config de 'Lindenberg' (todas as palavras da chave no nome)."""
    tokens = set(normalizar(nome).split())
    for chave, cfg in config.CONSTRUTORAS.items():
        if set(normalizar(chave).split()) <= tokens and (cfg.get("aprovado") or not so_aprovadas):
            return {"nome": chave, **cfg}
    return None


def dominios(so_aprovadas: bool = False) -> set[str]:
    return {c["dominio"].removeprefix("www.") for c in config.CONSTRUTORAS.values()
            if c.get("aprovado") or not so_aprovadas}


def achar_pagina(construtora: str, nome: str) -> str | None:
    cfg = config_da_construtora(construtora)
    if not cfg or not nome:
        return None
    sitemap = cfg.get("sitemap") or f"https://{cfg['dominio']}/sitemap.xml"
    alvo = slug(nome)
    melhor, nota = None, 0.0
    for u in _urls_sitemap(sitemap):
        ultimo = u.rstrip("/").rsplit("/", 1)[-1]
        s = similaridade_nome(ultimo.replace("-", " "), nome)
        if alvo and alvo in u:
            s = max(s, 0.95)
        if s > nota:
            melhor, nota = u, s
    return melhor if nota >= 0.75 else None


def coletar(con, gravar) -> int:
    n = 0
    for p in con.execute("SELECT * FROM predios WHERE na_janela=1 AND construtora IS NOT NULL"):
        manual = json.loads(p["manual_json"] or "{}")
        try:
            url = manual.get("url_construtora") or achar_pagina(p["construtora"], p["nome"])
            if not url:
                continue
            html = http.texto(url, cache_horas=config.CACHE_HORAS_DETALHE)
        except Exception as e:  # noqa: BLE001
            log.warning("construtora %s: %s", p["construtora"], e)
            continue
        if not html:
            continue
        s, trecho = classificar(texto_principal(html))
        if not s:
            continue
        f = gravar(con, "construtora", url, url=url, nome=p["nome"], construtora=p["construtora"],
                   lat=p["lat"], lng=p["lng"], endereco=p["endereco"], sinal=s, detalhe=trecho)
        con.execute("UPDATE fontes SET predio_id=? WHERE id=?", (p["id"], f))
        n += 1
    return n
