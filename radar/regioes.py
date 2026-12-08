"""Regiões de trabalho: cada uma é um grupo de bairros, editável pela linha de comando."""
from __future__ import annotations

from radar.util import normalizar

SEM_REGIAO = "Sem região"


def listar(con) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for r in con.execute("SELECT r.nome, b.bairro FROM regioes r LEFT JOIN regiao_bairros b "
                         "ON b.regiao_id = r.id ORDER BY r.id, b.bairro"):
        out.setdefault(r["nome"], [])
        if r["bairro"]:
            out[r["nome"]].append(r["bairro"])
    return out


def _id(con, nome: str) -> int:
    r = con.execute("SELECT id FROM regioes WHERE nome=?", (nome,)).fetchone()
    if not r:
        raise ValueError(f"região não existe: {nome!r}. Existentes: {', '.join(listar(con))}")
    return r["id"]


def criar(con, nome: str, bairros: list[str]) -> None:
    rid = con.execute("INSERT INTO regioes (nome) VALUES (?)", (nome,)).lastrowid
    con.executemany("INSERT OR IGNORE INTO regiao_bairros VALUES (?, ?)", [(rid, b) for b in bairros])


def renomear(con, nome: str, novo: str) -> None:
    con.execute("UPDATE regioes SET nome=? WHERE id=?", (novo, _id(con, nome)))
    con.execute("UPDATE predios SET regiao=? WHERE regiao=?", (novo, nome))


def adicionar_bairros(con, nome: str, bairros: list[str]) -> None:
    rid = _id(con, nome)
    con.executemany("INSERT OR IGNORE INTO regiao_bairros VALUES (?, ?)", [(rid, b) for b in bairros])


def remover_bairros(con, nome: str, bairros: list[str]) -> None:
    rid = _id(con, nome)
    alvo = {normalizar(b) for b in bairros}
    for r in con.execute("SELECT bairro FROM regiao_bairros WHERE regiao_id=?", (rid,)).fetchall():
        if normalizar(r["bairro"]) in alvo:
            con.execute("DELETE FROM regiao_bairros WHERE regiao_id=? AND bairro=?", (rid, r["bairro"]))


def apagar(con, nome: str) -> None:
    con.execute("DELETE FROM regioes WHERE id=?", (_id(con, nome),))


def bairros_da_regiao(con, nome: str) -> list[str]:
    _id(con, nome)
    return listar(con)[nome]


def _casa(bairro_regiao: str, bairro: str) -> bool:
    """'Brooklin' casa com 'Brooklin Novo' e 'Brooklin Paulista'; 'Ipiranga' não casa com 'Alto do Ipiranga'."""
    a, b = normalizar(bairro_regiao), normalizar(bairro)
    return bool(a) and (a == b or b.startswith(a + " "))


def regiao_de(con_ou_mapa, *nomes: str | None) -> str:
    """Primeiro nome (bairro OSM, distrito OSM, bairro do portal) que pertencer a alguma região."""
    mapa = con_ou_mapa if isinstance(con_ou_mapa, dict) else listar(con_ou_mapa)
    for nome in nomes:
        if not nome:
            continue
        for regiao, bairros in mapa.items():
            if any(_casa(b, nome) for b in bairros):
                return regiao
    return SEM_REGIAO
