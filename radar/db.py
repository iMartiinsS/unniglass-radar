"""Banco SQLite. O esquema usa SQL comum para migrar ao Postgres/Supabase depois."""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from datetime import datetime

import config

FASES = ("Entregue", "Entregando agora", "Em obras", "Confirmar no local")
STATUS_CAMPO = ("A visitar", "Panfletado", "Falou com zelador", "Contato do síndico", "Sem acesso",
                "Já tem envidraçamento")
SEM_POTENCIAL = "Já tem envidraçamento"  # prioridade 0 e fora da rota (continua no mapa, apagado)
STATUS_VISITA = ("Panfletado", "Falou com zelador", "Contato do síndico")
FASES_CAMPO = ("Entregue", "Em obras")   # o que a equipe pode confirmar na rua
ORIGENS = ("equipe", "construtora", "Prefeitura", "portal")

ESQUEMA = """
CREATE TABLE IF NOT EXISTS regioes (
    id      INTEGER PRIMARY KEY,
    nome    TEXT UNIQUE NOT NULL,
    poligono_json TEXT              -- opcional (desenho livre no mapa, Fase 2)
);
CREATE TABLE IF NOT EXISTS regiao_bairros (
    regiao_id INTEGER REFERENCES regioes(id) ON DELETE CASCADE,
    bairro    TEXT NOT NULL,
    PRIMARY KEY (regiao_id, bairro)
);

CREATE TABLE IF NOT EXISTS predios (
    id              INTEGER PRIMARY KEY,
    nome            TEXT,
    endereco        TEXT,
    bairro          TEXT,
    distrito        TEXT,
    regiao          TEXT,
    regiao_auto     INTEGER DEFAULT 0,  -- 1 = bairro fora das regiões; pegou a região mais próxima
    lat             REAL,
    lng             REAL,
    construtora     TEXT,
    area_min        REAL,
    area_max        REAL,
    preco_min       REAL,
    preco_max       REAL,
    padrao          TEXT,          -- Alto / Bom / Baixo
    padrao_estimado INTEGER DEFAULT 0,
    padrao_obs      TEXT,
    data_prevista   TEXT,          -- AAAA-MM-DD (dia 01 quando só há mês)
    data_habitese   TEXT,          -- data do pedido de habite-se na Prefeitura
    data_emissao    TEXT,          -- data de emissão do Certificado de Conclusão (se houver fonte)
    sql_lote        TEXT,
    unidades        INTEGER,
    fase            TEXT,
    confianca       INTEGER,       -- 0 a 100 (interno)
    confianca_nivel TEXT,          -- Alta / Média / Baixa
    origem          TEXT,          -- equipe / construtora / Prefeitura / portal
    motivo          TEXT,
    na_janela       INTEGER DEFAULT 0,
    prioridade      INTEGER,       -- 0 a 100, ver radar/prioridade.py
    -- Campo (equipe na rua). O script nunca sobrescreve estes campos.
    status_campo    TEXT DEFAULT 'A visitar',
    fase_campo      TEXT,          -- Entregue / Em obras, visto pela equipe
    obs_campo       TEXT,
    alerta          TEXT,          -- ex.: avaliação no Google falando de obra
    campo_atualizado_em TEXT,
    manual_json     TEXT,          -- correções manuais: {"nome": "...", "url_construtora": "..."}
    criado_em       TEXT,
    atualizado_em   TEXT
);

CREATE TABLE IF NOT EXISTS fontes (
    id              INTEGER PRIMARY KEY,
    predio_id       INTEGER REFERENCES predios(id),
    tipo            TEXT NOT NULL,  -- myside, aptovc, prefeitura_ad, construtora, planilha, google
    chave           TEXT NOT NULL,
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
    padrao          TEXT,
    padrao_estimado INTEGER DEFAULT 0,
    padrao_obs      TEXT,
    data_prevista   TEXT,
    data_evento     TEXT,           -- ex.: data do pedido de habite-se
    sinal           TEXT,           -- ver radar/confianca.py
    detalhe         TEXT,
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
    fase_campo  TEXT,
    obs         TEXT,
    quem        TEXT,
    em          TEXT
);

CREATE TABLE IF NOT EXISTS meta (
    chave TEXT PRIMARY KEY,
    valor TEXT
);

CREATE TABLE IF NOT EXISTS execucoes (
    id      INTEGER PRIMARY KEY,
    inicio  TEXT,
    fim     TEXT,
    resumo  TEXT
);
"""

CAMPOS_FONTE = ("url", "nome", "endereco", "bairro", "lat", "lng", "construtora", "area_min",
                "area_max", "preco_min", "preco_max", "padrao", "padrao_estimado", "padrao_obs",
                "data_prevista", "data_evento", "sinal", "detalhe", "sql_lote", "unidades",
                "poligono_json", "dados_json")


def agora() -> str:
    return datetime.now().isoformat(timespec="seconds")


def conectar(caminho=None) -> sqlite3.Connection:
    caminho = caminho or config.BANCO
    if str(caminho) != ":memory:":
        Path(caminho).parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(caminho)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    con.executescript(ESQUEMA)
    _migrar(con)
    return con


_COLUNAS_NOVAS = {"predios": {"regiao_auto": "INTEGER DEFAULT 0", "data_emissao": "TEXT",
                              "prioridade": "INTEGER"}}


def _migrar(con: sqlite3.Connection) -> None:
    """Bancos criados por versões anteriores ganham as colunas e os bairros novos."""
    for tabela, cols in _COLUNAS_NOVAS.items():
        existentes = {r["name"] for r in con.execute(f"PRAGMA table_info({tabela})")}
        for c, tipo in cols.items():
            if c not in existentes:
                con.execute(f"ALTER TABLE {tabela} ADD COLUMN {c} {tipo}")
    versao_final = max(config.REGIOES_ATUALIZACOES, default=1)
    if not con.execute("SELECT 1 FROM regioes LIMIT 1").fetchone():
        for nome, bairros in config.REGIOES_INICIAIS.items():
            rid = con.execute("INSERT INTO regioes (nome) VALUES (?)", (nome,)).lastrowid
            con.executemany("INSERT INTO regiao_bairros VALUES (?, ?)", [(rid, b) for b in bairros])
        versao = versao_final
    else:
        r = con.execute("SELECT valor FROM meta WHERE chave='regioes_versao'").fetchone()
        versao = int(r["valor"]) if r else 1
        for v in sorted(k for k in config.REGIOES_ATUALIZACOES if k > versao):
            for nome, bairros in config.REGIOES_ATUALIZACOES[v].items():
                rid = con.execute("SELECT id FROM regioes WHERE nome=?", (nome,)).fetchone()
                if rid:  # região renomeada/apagada pelo usuário: não recria
                    con.executemany("INSERT OR IGNORE INTO regiao_bairros VALUES (?, ?)",
                                    [(rid["id"], b) for b in bairros])
        versao = max(versao, versao_final)
    con.execute("INSERT OR REPLACE INTO meta VALUES ('regioes_versao', ?)", (str(versao),))
    con.commit()


def gravar_fonte(con: sqlite3.Connection, tipo: str, chave: str, **dados) -> int:
    """Insere ou atualiza um registro de fonte. Mantém o vínculo com o prédio já casado."""
    for k in ("poligono_json", "dados_json"):
        if isinstance(dados.get(k), (list, dict)):
            dados[k] = json.dumps(dados[k], ensure_ascii=False, default=str)
    valores = {c: dados.get(c) for c in CAMPOS_FONTE}
    if isinstance(valores["padrao_estimado"], bool):
        valores["padrao_estimado"] = int(valores["padrao_estimado"])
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
                    fase_campo: str | None = None, alerta: str | None = None, quem: str = "") -> None:
    """Atualização vinda da rua (linha de comando hoje; app na Fase 2). Vale mais que qualquer portal."""
    if status and status not in STATUS_CAMPO:
        raise ValueError(f"status inválido: {status}. Use um de {STATUS_CAMPO}")
    if fase_campo and fase_campo not in FASES_CAMPO:
        raise ValueError(f"fase de campo inválida: {fase_campo}. Use {FASES_CAMPO}")
    p = con.execute("SELECT * FROM predios WHERE id=?", (predio_id,)).fetchone()
    if not p:
        raise ValueError(f"prédio {predio_id} não existe")
    t = agora()
    con.execute(
        "UPDATE predios SET status_campo=?, obs_campo=?, fase_campo=?, alerta=?, campo_atualizado_em=? "
        "WHERE id=?",
        (status or p["status_campo"], obs if obs is not None else p["obs_campo"],
         fase_campo or p["fase_campo"], alerta if alerta is not None else p["alerta"], t, predio_id))
    con.execute("INSERT INTO historico_campo (predio_id, status, fase_campo, obs, quem, em) "
                "VALUES (?,?,?,?,?,?)", (predio_id, status, fase_campo, obs or alerta, quem, t))


def juntar(con, manter: int, absorver: int) -> None:
    """Junta dois registros do mesmo prédio: as fontes e o histórico de campo do segundo passam
    para o primeiro. O status de campo mais recente vence; nada da equipe se perde."""
    a = con.execute("SELECT * FROM predios WHERE id=?", (manter,)).fetchone()
    b = con.execute("SELECT * FROM predios WHERE id=?", (absorver,)).fetchone()
    if not a or not b or manter == absorver:
        raise ValueError("ids inválidos")
    con.execute("UPDATE fontes SET predio_id=? WHERE predio_id=?", (manter, absorver))
    con.execute("UPDATE historico_campo SET predio_id=? WHERE predio_id=?", (manter, absorver))
    if (b["campo_atualizado_em"] or "") > (a["campo_atualizado_em"] or ""):
        con.execute("UPDATE predios SET status_campo=?, fase_campo=?, obs_campo=?, alerta=COALESCE(alerta, ?), "
                    "campo_atualizado_em=? WHERE id=?",
                    (b["status_campo"], b["fase_campo"], b["obs_campo"], b["alerta"], b["campo_atualizado_em"], manter))
    for k in ("lat", "lng", "endereco", "sql_lote"):
        if a[k] in (None, "") and b[k] not in (None, ""):
            con.execute(f"UPDATE predios SET {k}=? WHERE id=?", (b[k], manter))
    con.execute("DELETE FROM predios WHERE id=?", (absorver,))
