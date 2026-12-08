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


_URLS: dict[str, list[str]] = {}


def urls_da_construtora(cfg: dict) -> list[str]:
    """Páginas do site: sitemap configurado, /sitemap.xml ou /sitemap_index.xml (WordPress/Yoast)."""
    d = cfg["dominio"]
    if d not in _URLS:
        urls: list[str] = []
        for sm in [cfg.get("sitemap"), f"https://{d}/sitemap.xml", f"https://{d}/sitemap_index.xml"]:
            if not sm:
                continue
            try:
                urls = _urls_sitemap(sm)
            except Exception as e:  # noqa: BLE001  (403/500 do site: tenta o próximo)
                log.info("sitemap %s: %s", sm, e)
            if urls:
                break
        if len(urls) < 5:  # sem sitemap útil: links das páginas de listagem do próprio site
            for lst in cfg.get("listagens") or [f"https://{d}/"]:
                try:
                    html = http.texto(lst, cache_horas=24)
                except Exception as e:  # noqa: BLE001
                    log.info("listagem %s: %s", lst, e)
                    continue
                for href in re.findall(r'href="([^"#?]+)"', html or ""):
                    u = href if href.startswith("http") else f"https://{d}/{href.lstrip('/')}"
                    if d.removeprefix("www.") in u and u not in urls:
                        urls.append(u)
        _URLS[d] = urls
    return _URLS[d]


def config_da_construtora(nome: str | None, so_aprovadas: bool = True) -> dict | None:
    """'Adolpho Lindenberg Construtora' -> config de 'Lindenberg' (todas as palavras da chave no nome)."""
    tokens = set(normalizar(nome).split())
    for chave, cfg in config.CONSTRUTORAS.items():
        if set(normalizar(chave).split()) <= tokens and (cfg.get("aprovado") or not so_aprovadas):
            return {"nome": chave, **cfg}
    return None


def aprovadas() -> list[str]:
    """Nomes das construtoras com domínio aprovado."""
    return [n for n, c in config.CONSTRUTORAS.items() if c.get("aprovado")]


def dominios(so_aprovadas: bool = False) -> set[str]:
    return {c["dominio"].removeprefix("www.") for c in config.CONSTRUTORAS.values()
            if c.get("aprovado") or not so_aprovadas}


_GENERICAS = {"residence", "residences", "residencial", "edificio", "condominio", "home", "homes",
              "park", "parque", "jardim", "jardins", "vila", "by", "the", "de", "do", "da", "dos", "das",
              "e", "studio", "studios", "apartments", "apartamentos", "sao", "paulo", "sp", "alto", "novo",
              "torre", "tower", "living", "life", "design", "club", "house", "houses", "garden", "towers"}


def _tokens_bairro() -> set[str]:
    b = {t for bs in config.REGIOES_INICIAIS.values() for x in bs for t in normalizar(x).split() if len(t) >= 4}
    return (b | {"ibirapuera", "paulista", "klabin", "clementino", "madalena", "pinheiros", "moema"}) - {"vila", "alto", "jardim"}


_NAO_EMPREENDIMENTO = re.compile(r"/(?:blog|news|noticias?|post|posts|magazine|imprensa|sobre|tag|category|"
                                 r"categoria|icones?-[\w-]+|institucional|ri|trabalhe)(?:/|-|$)", re.I)


def tokens_proprios(nome: str, construtora: str | None = None) -> set[str]:
    """Parte do nome que identifica o prédio: sem bairros (Ibirapuera, Moema...) e palavras genéricas.
    'Mirant Ibirapuera' -> {'mirant'}; 'LIS Moema' -> {'lis'}."""
    bairros = {t for bs in config.REGIOES_INICIAIS.values() for b in bs for t in normalizar(b).split()}
    bairros |= {"ibirapuera", "paulista", "klabin", "clementino", "madalena", "pinheiros", "moema"}
    marca = set(normalizar(construtora).split()) if construtora else set()
    return {t for t in normalizar(nome).split()
            if len(t) >= 3 and t not in bairros and t not in _GENERICAS and t not in marca}


def achar_pagina(construtora: str, nome: str) -> str | None:
    """Página do empreendimento no site oficial (tenta cada construtora da lista "A, B").
    A URL precisa conter a parte própria do nome: o bairro sozinho não basta ('Omni Ibirapuera'
    não é 'Mirant Ibirapuera') e a marca da própria construtora também não ('MAC Pinheiros' no
    site da MAC). Já 'Lindenberg Ibirapuera' no site da EZTEC vale."""
    for parte in (construtora or "").split(","):
        cfg = config_da_construtora(parte.strip())
        if cfg and nome:
            proprios = tokens_proprios(nome, cfg["nome"]) - set(normalizar(parte).split())
            if proprios:
                u = _melhor_pagina(cfg, nome, proprios)
                if u:
                    return u
    return None


def _melhor_pagina(cfg: dict, nome: str, proprios: set[str]) -> str | None:
    alvo = slug(nome)
    melhor, nota = None, 0.0
    for u in urls_da_construtora(cfg):
        if _NAO_EMPREENDIMENTO.search("/" + u.split("://", 1)[-1].split("/", 1)[-1]):
            continue
        caminho = normalizar(u.split("://", 1)[-1].split("/", 1)[-1].replace("-", " ").replace("/", " ")
                             .replace("_", " "))
        if not all(t in caminho.split() for t in proprios):
            continue
        ultimo = u.rstrip("/").rsplit("/", 1)[-1]
        # 'mirant-vila-madalena' não é 'Mirant Ibirapuera': outro bairro no slug e sem o do nome
        tb = _tokens_bairro()
        do_nome = set(normalizar(nome).split()) & tb
        do_slug = set(normalizar(ultimo.replace("-", " ")).split()) & tb
        if do_nome and do_slug and not (do_slug & do_nome):
            continue
        s = similaridade_nome(ultimo.replace("-", " "), nome)
        if alvo and alvo in u:
            s = max(s, 0.95)
        s = max(s, 0.8)  # todos os tokens próprios estão na URL
        if "studio" in caminho and "studio" not in normalizar(nome):
            s -= 0.3  # torre de studios irmã (ex.: LIS Moema Studios) não é o prédio
        if s > nota or (s == nota and melhor and len(u) < len(melhor)):
            melhor, nota = u, s
    return melhor


def pagina_confere(texto: str, nome: str, construtora: str | None = None) -> bool:
    """O texto da página precisa citar a parte própria do nome do prédio."""
    t = set(normalizar(texto).split())
    proprios = tokens_proprios(nome)
    return bool(proprios) and all(tok in t for tok in proprios)


def coletar(con, gravar) -> int:
    # Refaz a checagem do zero: páginas erradas de rodadas anteriores não podem ficar valendo
    # (a fonte "planilha:..." vem da sua planilha e é mantida).
    con.execute("DELETE FROM fontes WHERE tipo='construtora' AND chave NOT LIKE 'planilha:%'")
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
        texto = texto_principal(html)
        if not manual.get("url_construtora") and not pagina_confere(texto, p["nome"], p["construtora"]):
            log.info("construtora: %s não cita %r, ignorado", url, p["nome"])
            continue
        s, trecho = classificar(texto)
        if not s:
            continue
        f = gravar(con, "construtora", url, url=url, nome=p["nome"], construtora=p["construtora"],
                   lat=p["lat"], lng=p["lng"], endereco=p["endereco"], sinal=s, detalhe=trecho)
        con.execute("UPDATE fontes SET predio_id=? WHERE id=?", (p["id"], f))
        n += 1
    return n
