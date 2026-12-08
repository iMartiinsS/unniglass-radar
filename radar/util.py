"""Funções pequenas: texto, datas, geometria."""
from __future__ import annotations

import math
import re
import unicodedata
from datetime import date
from difflib import SequenceMatcher

_PALAVRAS_VAZIAS = {"residencial", "edificio", "condominio", "by", "the", "de", "do", "da", "e",
                    "apartamentos", "apto", "spe", "ltda", "sa", "s", "a"}
_TIPOS_LOGRADOURO = {"r": "rua", "av": "avenida", "al": "alameda", "pca": "praca", "tv": "travessa",
                     "est": "estrada", "pq": "parque", "lgo": "largo", "prof": "professor",
                     "dr": "doutor", "eng": "engenheiro", "gal": "general", "des": "desembargador"}


def sem_acento(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))


def normalizar(s: str | None) -> str:
    if not s:
        return ""
    s = sem_acento(str(s)).lower()
    s = re.sub(r"[^a-z0-9]+", " ", s)
    return " ".join(_TIPOS_LOGRADOURO.get(p, p) for p in s.split())


def slug(s: str) -> str:
    return normalizar(s).replace(" ", "-")


def similaridade_nome(a: str | None, b: str | None) -> float:
    ta = [p for p in normalizar(a).split() if p not in _PALAVRAS_VAZIAS]
    tb = [p for p in normalizar(b).split() if p not in _PALAVRAS_VAZIAS]
    if not ta or not tb:
        return 0.0
    # "View JT" x "View JT Vila Mariana": um nome contido no outro (portais somam o bairro)
    if len(ta) >= 2 and set(ta) <= set(tb) or len(tb) >= 2 and set(tb) <= set(ta):
        return 0.9
    return SequenceMatcher(None, " ".join(ta), " ".join(tb)).ratio()


def separar_endereco(endereco: str | None) -> tuple[str, str]:
    """'Rua Ângelo Colucci, 177 - Jardim' -> ('rua angelo colucci', '177')."""
    if not endereco:
        return "", ""
    m = re.match(r"\s*([^,\d]+?)[\s,]+(\d+)", endereco)
    if m:
        return normalizar(m.group(1)), m.group(2).lstrip("0")
    return normalizar(endereco.split(",")[0]), ""


_TIPOS_VIA = {"rua", "r", "avenida", "av", "alameda", "al", "praca", "pc", "pca", "travessa", "tv",
              "largo", "lgo", "estrada", "est", "viela", "dr", "doutor", "prof", "professor",
              "de", "da", "do", "das", "dos"}


def nome_contido(a: str | None, b: str | None) -> bool:
    """Todas as palavras de um nome aparecem no outro ("Mosaico" x "Mosaico Vila Mariana")."""
    ta = {p for p in normalizar(a).split() if p not in _PALAVRAS_VAZIAS}
    tb = {p for p in normalizar(b).split() if p not in _PALAVRAS_VAZIAS}
    return bool(ta and tb) and (ta <= tb or tb <= ta)


def chave_rua(endereco: str | None) -> str:
    """'Av. Ibirapuera, 364' e 'Avenida Ibirapuera' -> 'ibirapuera' (sem tipo de via e sem número)."""
    rua, _ = separar_endereco(re.sub(r"\([^)]*\)?", " ", endereco or ""))
    return " ".join(t for t in re.split(r"[\s.]+", rua) if t and t not in _TIPOS_VIA)


def partes_bairro(bairro: str | None) -> set[str]:
    """'Vila Mariana (metrô Ana Rosa)' / 'Paraíso / Ibirapuera' -> {'vila mariana', 'paraiso', 'ibirapuera'}."""
    if not bairro:
        return set()
    sem_paren = re.sub(r"\([^)]*\)", " ", bairro)
    return {normalizar(x) for x in re.split(r"[/,;]| - ", sem_paren) if normalizar(x)}


def distancia_m(lat1, lng1, lat2, lng2) -> float:
    if None in (lat1, lng1, lat2, lng2):
        return float("inf")
    r = 6371000
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def ponto_no_poligono(lng: float, lat: float, anel: list[list[float]]) -> bool:
    dentro = False
    j = len(anel) - 1
    for i in range(len(anel)):
        xi, yi = anel[i][0], anel[i][1]
        xj, yj = anel[j][0], anel[j][1]
        if (yi > lat) != (yj > lat) and lng < (xj - xi) * (lat - yi) / (yj - yi + 1e-15) + xi:
            dentro = not dentro
        j = i
    return dentro


def centroide(anel: list[list[float]]) -> tuple[float, float]:
    """Média dos vértices (suficiente para lotes). Retorna (lat, lng)."""
    pts = anel[:-1] if len(anel) > 1 and anel[0] == anel[-1] else anel
    return sum(p[1] for p in pts) / len(pts), sum(p[0] for p in pts) / len(pts)


def numeros(s) -> list[float]:
    """'58,22 a 120 m²' -> [58.22, 120.0]"""
    if s is None:
        return []
    return [float(x.replace(".", "").replace(",", ".")) if "," in x else float(x)
            for x in re.findall(r"\d+(?:[.,]\d+)?", str(s))]


def preco(s) -> float | None:
    """'R$ 1.804.510,81' -> 1804510.81"""
    if s is None or s == "":
        return None
    if isinstance(s, (int, float)):
        return float(s)
    m = re.search(r"(\d[\d.]*(?:,\d+)?)\s*(mil|mi|milh[õo]es|milh[ãa]o)?\b", str(s), re.I)
    if not m:
        return None
    v = float(m.group(1).replace(".", "").replace(",", "."))
    unidade = (m.group(2) or "").lower()
    # "R$ 4 a 10,7 mi": a unidade vem só no fim
    if not unidade:
        fim = re.search(r"\b(mil|mi|milh[õo]es)\b", str(s), re.I)
        unidade = fim.group(1).lower() if fim and v < 1000 else ""
    if unidade == "mil":
        v *= 1_000
    elif unidade.startswith("mi"):
        v *= 1_000_000
    return v


_MESES = {"janeiro": 1, "fevereiro": 2, "marco": 3, "abril": 4, "maio": 5, "junho": 6, "julho": 7,
          "agosto": 8, "setembro": 9, "outubro": 10, "novembro": 11, "dezembro": 12,
          "jan": 1, "fev": 2, "mar": 3, "abr": 4, "mai": 5, "jun": 6, "jul": 7, "ago": 8,
          "set": 9, "out": 10, "nov": 11, "dez": 12}


def data_iso(s) -> str | None:
    """Aceita '2026-10-31', '2026-10', 'outubro de 2026', 'Out/2026', '10/2026', 2026. Retorna AAAA-MM-DD."""
    if s is None or s == "":
        return None
    if isinstance(s, date):
        return s.isoformat()[:10]
    t = sem_acento(str(s)).lower().strip()
    m = re.match(r"(\d{4})-(\d{2})(?:-(\d{2}))?", t)
    if m:
        return f"{m.group(1)}-{m.group(2)}-{m.group(3) or '01'}"
    m = re.match(r"(\d{1,2})/(\d{1,2})/(\d{4})", t)
    if m:
        return f"{m.group(3)}-{int(m.group(2)):02d}-{int(m.group(1)):02d}"
    m = re.match(r"(\d{1,2})/(\d{4})", t)
    if m:
        return f"{m.group(2)}-{int(m.group(1)):02d}-01"
    m = re.search(r"([a-z]+)\.?\s*(?:de\s*|/\s*)?(\d{4})", t)
    if m and m.group(1) in _MESES:
        return f"{m.group(2)}-{_MESES[m.group(1)]:02d}-01"
    m = re.fullmatch(r"(\d{4})(?:\.0)?", t)
    if m:
        return None  # só o ano não serve para a janela de 9 meses
    return None


def somar_meses(d: date, meses: int) -> date:
    ano, mes = divmod(d.month - 1 + meses, 12)
    return date(d.year + ano, mes + 1, min(d.day, 28))
