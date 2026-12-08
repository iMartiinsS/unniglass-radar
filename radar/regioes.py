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


def centros(con) -> dict[str, tuple[float, float]]:
    """Centro (média lat/lng) dos prédios de cada região, só dos que caíram nela pelo bairro."""
    out = {}
    for r in con.execute("SELECT regiao, AVG(lat) lat, AVG(lng) lng FROM predios WHERE lat IS NOT NULL "
                         "AND regiao IS NOT NULL AND regiao != ? AND COALESCE(regiao_auto, 0) = 0 "
                         "GROUP BY regiao", (SEM_REGIAO,)):
        out[r["regiao"]] = (r["lat"], r["lng"])
    return out


def mais_proxima(centros_: dict[str, tuple[float, float]], lat: float | None, lng: float | None) -> str | None:
    from radar.util import distancia_m
    if lat is None or lng is None or not centros_:
        return None
    return min(centros_, key=lambda k: distancia_m(lat, lng, *centros_[k]))


LONGE_M = 6000


def atribuir_automaticas(con) -> int:
    """Bairro fora de todas as regiões: vai para a região mais próxima (centro dos prédios dela)
    e fica marcado regiao_auto=1 para revisão. Nenhum prédio fica "Sem região" se tiver coordenada."""
    c = centros(con)
    n = 0
    # Portal que lista o prédio no bairro errado (MySide pôs a Rua Crasso, na Lapa, em "Vila Mariana"):
    # a mais de LONGE_M do centro da própria região, ele também vai para a mais próxima.
    from radar.util import distancia_m
    longe = [r["id"] for r in con.execute("SELECT id, lat, lng, regiao FROM predios WHERE lat IS NOT NULL "
                                          "AND regiao_auto = 0 AND regiao != ?", (SEM_REGIAO,))
             if r["regiao"] in c and distancia_m(r["lat"], r["lng"], *c[r["regiao"]]) > LONGE_M]
    for i in longe:
        con.execute("UPDATE predios SET regiao_auto=1 WHERE id=?", (i,))
    for p in con.execute("SELECT id, lat, lng FROM predios WHERE regiao = ? OR regiao_auto = 1",
                         (SEM_REGIAO,)).fetchall():
        reg = mais_proxima(c, p["lat"], p["lng"])
        if reg:
            con.execute("UPDATE predios SET regiao=?, regiao_auto=1 WHERE id=?", (reg, p["id"]))
            n += 1
    return n
