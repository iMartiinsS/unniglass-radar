"""Banco SQLite. O esquema usa SQL comum para migrar ao Postgres/Supabase na Fase 2."""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime

import config

FASES = ("Entregue", "Entregando agora", "Em obras", "Confirmar no local")
STATUS_CAMPO = ("A visitar", "Panfletado", "Falou com zelador", "Contato do síndico", "Sem acesso")

ESQUEMA = """
CREATE TABLE IF NOT EXISTS predios (
    id              INTEGER PRIMARY KEY,
    nome            TEXT,
    endereco        TEXT,
    bairro          TEXT,
    lat             REAL,
    lng             REAL,
    construtora     TEXT,
    area_min        REAL,
    area_max        REAL,
    preco_min       REAL,
    preco_max       REAL,
    data_prevista   TEXT,          -- AAAA-MM-DD (dia 01 quando só há mês)
    sql_lote        TEXT,          -- número do contribuinte (SQL/IPTU) quando conhecido
    unidades        INTEGER,
    fase            TEXT,
    confianca       INTEGER,       -- 0 a 100
    motivo          TEXT,          -- por que essa fase/confiança
    na_janela       INTEGER DEFAULT 0,
    -- Campo (equipe na rua). O script nunca sobrescreve estes campos.
    status_campo    TEXT DEFAULT 'A visitar',
    obs_campo       TEXT,
    campo_confirmou_entrega INTEGER DEFAULT 0,
    campo_atualizado_em TEXT,
    -- Correções manuais que o script deve respeitar (JSON: {"nome": "...", "data_prevista": "..."})
    manual_json     TEXT,
    criado_em       TEXT,
    atualizado_em   TEXT
);

CREATE TABLE IF NOT EXISTS fontes (
    id              INTEGER PRIMARY KEY,
    predio_id       INTEGER REFERENCES predios(id),
    tipo            TEXT NOT NULL,  -- myside, aptovc, prefeitura_ad, construtora, planilha
    chave           TEXT NOT NULL,  -- id estável dentro da fonte
    url             TEXT,
    nome            TEXT,
    endereco        TEXT,
    bairro          TEXT,
    lat             REAL,
    lng             REAL,
    construtora     TEXT,
    area_min        REAL,
    area_max        REAL,
    preco_min       REAL,
    preco_max       REAL,
    data_prevista   TEXT,
    sinal           TEXT,           -- ver radar/confianca.py
    detalhe         TEXT,           -- trecho/explicação da evidência
    sql_lote        TEXT,
    unidades        INTEGER,
    poligono_json   TEXT,
    dados_json      TEXT,
    primeira_vez_em TEXT,
    coletado_em     TEXT,
    UNIQUE (tipo, chave)
);
CREATE INDEX IF NOT EXISTS ix_fontes_predio ON fontes(predio_id);

CREATE TABLE IF NOT EXISTS historico_campo (
    id          INTEGER PRIMARY KEY,
    predio_id   INTEGER REFERENCES predios(id),
    status      TEXT,
    obs         TEXT,
    confirmou_entrega INTEGER,
    quem        TEXT,
    em          TEXT
);

CREATE TABLE IF NOT EXISTS execucoes (
    id      INTEGER PRIMARY KEY,
    inicio  TEXT,
    fim     TEXT,
    resumo  TEXT
);
"""

CAMPOS_FONTE = ("url", "nome", "endereco", "bairro", "lat", "lng", "construtora", "area_min",
                "area_max", "preco_min", "preco_max", "data_prevista", "sinal", "detalhe",
                "sql_lote", "unidades", "poligono_json", "dados_json")


def agora() -> str:
    return datetime.now().isoformat(timespec="seconds")


def conectar(caminho=None) -> sqlite3.Connection:
    caminho = caminho or config.BANCO
    if str(caminho) != ":memory:":
        config.DADOS.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(caminho)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    con.executescript(ESQUEMA)
    return con


def gravar_fonte(con: sqlite3.Connection, tipo: str, chave: str, **dados) -> int:
    """Insere ou atualiza um registro de fonte. Mantém o vínculo com o prédio já casado."""
    if isinstance(dados.get("poligono_json"), (list, dict)):
        dados["poligono_json"] = json.dumps(dados["poligono_json"])
    if isinstance(dados.get("dados_json"), (list, dict)):
        dados["dados_json"] = json.dumps(dados["dados_json"], ensure_ascii=False, default=str)
    valores = {c: dados.get(c) for c in CAMPOS_FONTE}
    t = agora()
    row = con.execute("SELECT id FROM fontes WHERE tipo=? AND chave=?", (tipo, chave)).fetchone()
    if row:
        sets = ", ".join(f"{c}=?" for c in valores)
        con.execute(f"UPDATE fontes SET {sets}, coletado_em=? WHERE id=?",
                    (*valores.values(), t, row["id"]))
        return row["id"]
    cols = ", ".join(valores)
    cur = con.execute(
        f"INSERT INTO fontes (tipo, chave, {cols}, primeira_vez_em, coletado_em) "
        f"VALUES (?, ?, {', '.join('?' * len(valores))}, ?, ?)",
        (tipo, chave, *valores.values(), t, t))
    return cur.lastrowid


def registrar_campo(con, predio_id: int, status: str | None = None, obs: str | None = None,
                    confirmou_entrega: bool | None = None, quem: str = "") -> None:
    """Atualização vinda da rua (hoje pela linha de comando; na Fase 2, pelo app)."""
    if status and status not in STATUS_CAMPO:
        raise ValueError(f"status inválido: {status}. Use um de {STATUS_CAMPO}")
    t = agora()
    p = con.execute("SELECT * FROM predios WHERE id=?", (predio_id,)).fetchone()
    if not p:
        raise ValueError(f"prédio {predio_id} não existe")
    con.execute(
        "UPDATE predios SET status_campo=?, obs_campo=?, campo_confirmou_entrega=?, "
        "campo_atualizado_em=? WHERE id=?",
        (status or p["status_campo"], obs if obs is not None else p["obs_campo"],
         int(confirmou_entrega) if confirmou_entrega is not None else p["campo_confirmou_entrega"],
         t, predio_id))
    con.execute("INSERT INTO historico_campo (predio_id, status, obs, confirmou_entrega, quem, em) "
                "VALUES (?,?,?,?,?,?)",
                (predio_id, status, obs, None if confirmou_entrega is None else int(confirmou_entrega),
                 quem, t))
