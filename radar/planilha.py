"""Importa a planilha atual da equipe (xlsx ou csv) como base inicial.

Os nomes de coluna são reconhecidos por apelidos (ver _ALIAS). Rode com --mostrar-colunas
para ver como cada coluna foi entendida antes de gravar.
"""
from __future__ import annotations

import logging
import re
from pathlib import Path

import pandas as pd

from radar.db import STATUS_CAMPO
from radar.util import data_iso, normalizar, numeros, preco, slug

log = logging.getLogger(__name__)

_ALIAS = {
    "nome": ["nome", "empreendimento", "predio", "edificio", "condominio"],
    "endereco": ["endereco", "logradouro", "rua", "local"],
    "lat": ["lat", "latitude"],
    "lng": ["lng", "lon", "long", "longitude"],
    "bairro": ["bairro", "regiao"],
    "construtora": ["construtora", "incorporadora", "empresa"],
    "metragem": ["metragem", "area", "m2", "tamanho", "area m2", "area privativa"],
    "preco": ["preco", "valor", "preco medio", "a partir de"],
    "fase": ["fase", "etapa", "situacao", "status obra", "estagio"],
    "data_prevista": ["data prevista", "entrega", "data entrega", "previsao", "previsao entrega",
                      "data de entrega", "data"],
    "confianca": ["confianca", "nivel de confianca", "nivel confianca"],
    "fontes": ["fontes", "fonte", "links", "link", "url", "urls"],
    "status_campo": ["status de campo", "status campo", "status", "campo", "visita"],
    "obs": ["obs", "observacao", "observacoes", "notas", "comentarios", "contato"],
}
_VISITADO = {"Panfletado", "Falou com zelador", "Contato do síndico"}


def mapear_colunas(colunas) -> dict[str, str]:
    """Coluna da planilha -> campo do radar. Correspondência exata primeiro, depois parcial."""
    norm = {c: normalizar(c) for c in colunas}
    mapa: dict[str, str] = {}
    for campo, apelidos in _ALIAS.items():
        achou = next((c for c, n in norm.items() if n in apelidos and c not in mapa), None)
        if achou is None:
            achou = next((c for c, n in norm.items() if c not in mapa
                          and any(a in n for a in apelidos if len(a) > 3)), None)
        if achou is not None:
            mapa[achou] = campo
    return mapa


def _status(v) -> str | None:
    n = normalizar(v)
    for s in STATUS_CAMPO:
        if normalizar(s) == n or (n and normalizar(s).startswith(n)):
            return s
    if "sindico" in n:
        return "Contato do síndico"
    if "zelador" in n or "porteiro" in n:
        return "Falou com zelador"
    if "panflet" in n:
        return "Panfletado"
    if "sem acesso" in n or "barrad" in n:
        return "Sem acesso"
    return None


ABAS = ("Rota", "Bairros vizinhos")


def ler(caminho: str | Path) -> tuple[pd.DataFrame, dict]:
    """Lê as abas "Rota" e "Bairros vizinhos" (ou todas, se não existirem) e junta numa tabela."""
    caminho = Path(caminho)
    if caminho.suffix.lower() in (".xlsx", ".xlsm", ".xls"):
        abas = pd.read_excel(caminho, dtype=str, sheet_name=None)
        escolhidas = {n: d for n, d in abas.items() if normalizar(n) in {normalizar(a) for a in ABAS}} or abas
        partes = []
        for nome, d in escolhidas.items():
            d = d.dropna(how="all").copy()
            d["_aba"] = nome
            partes.append(d)
        df = pd.concat(partes, ignore_index=True) if partes else pd.DataFrame()
    else:
        df = pd.read_csv(caminho, sep=None, engine="python", dtype=str, encoding="utf-8-sig")
        df["_aba"] = caminho.stem
    df = df.dropna(how="all", subset=[c for c in df.columns if c != "_aba"])
    return df, mapear_colunas([c for c in df.columns if c != "_aba"])


def _cita_construtora(fontes_txt: str, urls: list[str]) -> str | None:
    """A coluna Fontes cita o site oficial da construtora?"""
    from radar.fontes.construtora import dominios
    for u in urls:
        host = re.sub(r"^https?://(www\.)?", "", u).split("/")[0].lower()
        if any(host == d or host.endswith("." + d) for d in dominios()):
            return u
    if re.search(r"site (?:oficial|da construtora|da incorporadora)", normalizar(fontes_txt)):
        return "citação do site da construtora"
    return None


def importar(con, caminho, gravar) -> list[tuple[int, dict]]:
    """Grava cada linha como fonte 'planilha'. Devolve (id_fonte, ações) para aplicar no prédio
    depois do casamento.

    Regras:
    - "Entregue" + Fontes cita o site da construtora -> Entregue, origem construtora;
    - "Entregue" + status de visita (Panfletado/Falou com zelador/Contato do síndico) -> Entregue, origem equipe;
    - "Entregue" sem isso -> Confirmar no local;
    - "Em obras" + observação "visto em campo" -> Em obras, origem equipe.
    """
    df, mapa = ler(caminho)
    pendentes = []
    for i, linha in df.iterrows():
        r = {campo: (None if pd.isna(linha[col]) else str(linha[col]).strip()) for col, campo in mapa.items()}
        if not (r.get("nome") or r.get("endereco")):
            continue
        areas = numeros(r.get("metragem"))
        areas = [a for a in areas if 15 <= a <= 2000]
        fase = normalizar(r.get("fase"))
        fontes_txt = r.get("fontes") or ""
        urls = re.findall(r"https?://[^\s,;|]+", fontes_txt)
        status = _status(r.get("status_campo"))
        obs = r.get("obs") or ""
        entregue = fase.startswith("entregue")
        site_construtora = _cita_construtora(fontes_txt, urls) if entregue else None
        fase_campo = None
        if entregue and not site_construtora and status in _VISITADO:
            fase_campo = "Entregue"
        if fase.startswith("em obra") and "visto em campo" in normalizar(obs):
            fase_campo = "Em obras"
        sinal = "planilha_entregue" if entregue and not site_construtora and not fase_campo else "planilha"
        chave = slug(f"{r.get('nome') or ''} {r.get('endereco') or ''}")[:120] or f"linha-{i}"
        comum = dict(nome=r.get("nome"), endereco=r.get("endereco"), bairro=r.get("bairro"),
                     lat=_coord(r.get("lat")), lng=_coord(r.get("lng")), construtora=r.get("construtora"))
        fid = gravar(con, "planilha", chave, url=urls[0] if urls else None, **comum,
                     area_min=min(areas) if areas else None, area_max=max(areas) if areas else None,
                     preco_min=preco(r.get("preco")), data_prevista=data_iso(r.get("data_prevista")),
                     sinal=sinal, detalhe=f"planilha ({linha.get('_aba')}): fase '{r.get('fase') or ''}'",
                     dados_json={**r, "urls": urls, "aba": linha.get("_aba")})
        fid_construtora = None
        if site_construtora:
            fid_construtora = gravar(con, "construtora", f"planilha:{chave}", **comum,
                                     url=site_construtora if site_construtora.startswith("http") else None,
                                     sinal="construtora_entregue",
                                     detalhe=f"planilha: Fontes cita o site da construtora ({site_construtora})")
        pendentes.append((fid, {"status": status, "obs": obs or None, "fase_campo": fase_campo,
                                "fonte_construtora": fid_construtora}))
    return pendentes


def _coord(v):
    if v is None:
        return None
    try:
        x = float(str(v).replace(",", "."))
    except ValueError:
        return None
    return x if x != 0 and abs(x) <= 180 else None
