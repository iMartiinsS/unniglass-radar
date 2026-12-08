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


def ler(caminho: str | Path) -> tuple[pd.DataFrame, dict]:
    caminho = Path(caminho)
    if caminho.suffix.lower() in (".xlsx", ".xlsm", ".xls"):
        df = pd.read_excel(caminho, dtype=str)
    else:
        df = pd.read_csv(caminho, sep=None, engine="python", dtype=str, encoding="utf-8-sig")
    df = df.dropna(how="all")
    return df, mapear_colunas(df.columns)


def importar(con, caminho, gravar) -> list[tuple[int, dict]]:
    """Grava cada linha como fonte 'planilha'. Devolve (id_fonte, campos de campo) para aplicar
    no prédio depois do casamento."""
    df, mapa = ler(caminho)
    pendentes = []
    for i, linha in df.iterrows():
        r = {campo: (None if pd.isna(linha[col]) else str(linha[col]).strip()) for col, campo in mapa.items()}
        if not (r.get("nome") or r.get("endereco")):
            continue
        areas = numeros(r.get("metragem"))
        fase = r.get("fase") or ""
        urls = re.findall(r"https?://\S+", r.get("fontes") or "")
        status = _status(r.get("status_campo"))
        entregue_planilha = normalizar(fase).startswith("entregue")
        sinal = "planilha_entregue" if entregue_planilha else "planilha"
        chave = slug(f"{r.get('nome') or ''} {r.get('endereco') or ''}")[:120] or f"linha-{i}"
        fid = gravar(con, "planilha", chave, url=urls[0] if urls else None, nome=r.get("nome"),
                     endereco=r.get("endereco"), bairro=r.get("bairro"),
                     lat=_coord(r.get("lat")), lng=_coord(r.get("lng")), construtora=r.get("construtora"),
                     area_min=min(areas) if areas else None, area_max=max(areas) if areas else None,
                     preco_min=preco(r.get("preco")), data_prevista=data_iso(r.get("data_prevista")),
                     sinal=sinal, detalhe=f"planilha: fase '{fase}'" if fase else "planilha",
                     dados_json={**r, "urls": urls})
        pendentes.append((fid, {
            "status": status, "obs": r.get("obs"),
            # Só conta como confirmação de rua se a planilha diz Entregue E a equipe esteve lá
            "confirmou_entrega": True if entregue_planilha and status in _VISITADO else None,
        }))
    return pendentes


def _coord(v):
    if v is None:
        return None
    try:
        x = float(str(v).replace(",", "."))
    except ValueError:
        return None
    return x if x != 0 and abs(x) <= 180 else None
