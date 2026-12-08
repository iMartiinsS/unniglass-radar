"""Sincronização entre o motor (SQLite) e o banco (db) da página do Claude no celular.

Quem escreve o quê:
- predios/<id>     motor (tarefa diária): só campos de coleta. A página só lê.
- campo/<id>       página (equipe na rua): status, fase vista, observação, quem e quando.
                   É a fonte única do que a equipe marcou; o motor lê antes de cada coleta e nunca escreve.
- config/regioes   página (aba Regiões) e motor: {"regioes": {nome: [bairros]}}.
- meta/coleta      motor: {"atualizado_em": ISO, "total": n}.

O motor não fala com o db diretamente: quem roda a tarefa lê o db para um arquivo (db_query com
as_file), passa para `rodar.py pagina ...`, e envia as operações geradas com db_write.
"""
from __future__ import annotations

import html
import json
import re
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from radar import casamento, db, regioes

SP = ZoneInfo("America/Sao_Paulo")
OPS_POR_ARQUIVO = 50  # limite do db_write por chamada

CAMPOS_COLETA = ("nome", "endereco", "bairro", "regiao", "regiao_auto", "lat", "lng", "construtora",
                 "area_min", "area_max", "preco_min", "unidades", "padrao", "padrao_estimado",
                 "fase", "confianca_nivel", "origem", "data_prevista",
                 "data_habitese", "data_emissao", "prioridade", "na_janela")
_ARREDONDAR = {"lat": 6, "lng": 6, "area_min": 0, "area_max": 0, "preco_min": -3}


def ler_docs(caminho: str | Path) -> dict[str, dict]:
    """Lê o arquivo salvo por db_query/db_list (um objeto JSON por linha, com id, data e version).
    Devolve {id: {"data": ..., "version": ...}}. Linhas que não são documento são ignoradas."""
    out: dict[str, dict] = {}
    texto = Path(caminho).read_text(encoding="utf-8")
    try:  # também aceita uma lista JSON ou {"documents": [...]}
        bruto = json.loads(texto)
        if isinstance(bruto, dict) and "id" in bruto and "data" in bruto:
            itens = [bruto]  # arquivo com um documento só (ex.: meta/coleta)
        else:
            itens = bruto.get("documents", bruto.get("docs", [])) if isinstance(bruto, dict) else bruto
    except ValueError:
        itens = []
        for linha in texto.splitlines():
            linha = linha.strip()
            if linha.startswith("{"):
                try:
                    itens.append(json.loads(linha))
                except ValueError:
                    pass
    for d in itens:
        if isinstance(d, dict) and "id" in d and isinstance(d.get("data"), dict):
            out[str(d["id"]).split("/")[-1]] = {"data": d["data"], "version": d.get("version")}
    return out


def _fontes(con, pid: int) -> list[dict]:
    vistas, out = set(), []
    for r in con.execute("SELECT tipo, url FROM fontes WHERE predio_id=? AND url LIKE 'https://%' ORDER BY id", (pid,)):
        if r["url"] not in vistas:
            vistas.add(r["url"])
            out.append({"tipo": r["tipo"], "url": r["url"]})
    return out[:4]


def docs_coleta(con) -> dict[str, dict]:
    """Prédios Alto/Bom com coordenada que estão na janela ou já tiveram visita: um doc por prédio."""
    out = {}
    for p in con.execute("SELECT * FROM predios WHERE padrao IN ('Alto','Bom') AND lat IS NOT NULL "
                         "AND (na_janela = 1 OR status_campo != 'A visitar' OR fase_campo IS NOT NULL)"):
        d = {k: p[k] for k in CAMPOS_COLETA}
        if not d["preco_min"] or d["preco_min"] < 50_000:   # 0 = portal sem preço
            d["preco_min"] = None
        for k, casas in _ARREDONDAR.items():
            if d[k] is not None:
                d[k] = round(d[k], casas) if casas > 0 else int(round(d[k], casas))
        for k, v in d.items():
            if isinstance(v, str):
                d[k] = " ".join(html.unescape(v).split())   # "&amp;" -> "&"; espaço inquebrável vira espaço
        d["regiao_auto"] = bool(d["regiao_auto"])
        d["padrao_estimado"] = bool(d["padrao_estimado"])
        d["na_janela"] = bool(d["na_janela"])
        if "torre mista" in (p["padrao_obs"] or ""):
            d["torre_mista"] = True
        d["fontes"] = _fontes(con, p["id"])
        out[str(p["id"])] = {k: v for k, v in d.items() if v is not None}
    return out


def _lotes(ops: list[dict], pasta: Path, prefixo: str) -> list[Path]:
    pasta.mkdir(parents=True, exist_ok=True)
    for velho in pasta.glob(f"{prefixo}_*.json"):
        velho.unlink()
    arquivos = []
    for i in range(0, len(ops), OPS_POR_ARQUIVO):
        a = pasta / f"{prefixo}_{i // OPS_POR_ARQUIVO + 1:03d}.json"
        a.write_text(json.dumps(ops[i:i + OPS_POR_ARQUIVO], ensure_ascii=False), encoding="utf-8")
        arquivos.append(a)
    return arquivos


def ops_coleta(con, existentes: dict[str, dict], meta_versao: int | None = None,
               agora: datetime | None = None) -> list[dict]:
    """Operações db_write para predios/<id> (merge só dos campos de coleta) e meta/coleta.
    Só envia o que mudou. Prédio que saiu da janela fica com na_janela=false (a página esconde)."""
    novos = docs_coleta(con)
    ops = []
    for pid, d in novos.items():
        atual = existentes.get(pid)
        if atual and all(atual["data"].get(k) == v for k, v in d.items()):
            continue
        op = {"op": "merge", "path": f"predios/{pid}", "data": d}
        if atual:
            op["ifVersion"] = atual["version"]
            # campos que sumiram da coleta (ex.: data apagada) saem do doc
            for k in set(atual["data"]) - set(d):
                if k in CAMPOS_COLETA:
                    d[k] = {"__delete__": True}
        ops.append(op)
    for pid, atual in existentes.items():
        if pid not in novos and atual["data"].get("na_janela") is not False:
            ops.append({"op": "merge", "path": f"predios/{pid}", "ifVersion": atual["version"],
                        "data": {"na_janela": False}})
    agora = agora or datetime.now(SP)
    meta = {"op": "merge", "path": "meta/coleta",
            "data": {"atualizado_em": agora.isoformat(timespec="minutes"), "total": len(novos)}}
    if meta_versao:
        meta["ifVersion"] = meta_versao
    ops.append(meta)
    return ops


_STATUS = set(db.STATUS_CAMPO)


def aplicar_campo(con, docs: dict[str, dict]) -> int:
    """Copia para o SQLite o que a equipe marcou na página (campo/<id>), quando for mais novo que o
    que o SQLite tem. Nunca escreve no db. Devolve quantos prédios mudaram."""
    n = 0
    for pid, doc in docs.items():
        d = doc["data"]
        if not pid.isdigit():
            continue
        p = con.execute("SELECT id, status_campo, fase_campo, obs_campo, campo_atualizado_em FROM predios "
                        "WHERE id=?", (int(pid),)).fetchone()
        em = str(d.get("em") or "")
        if not p or not em or em <= (p["campo_atualizado_em"] or ""):
            continue
        status = d.get("status") if d.get("status") in _STATUS else p["status_campo"]
        fase = d.get("fase_campo") if d.get("fase_campo") in db.FASES_CAMPO else None
        obs = d.get("obs") if isinstance(d.get("obs"), str) else p["obs_campo"]
        quem = str(d.get("por_nome") or d.get("por") or "página")[:60]
        con.execute("UPDATE predios SET status_campo=?, fase_campo=?, obs_campo=?, campo_atualizado_em=? "
                    "WHERE id=?", (status, fase, obs, em, p["id"]))
        con.execute("INSERT INTO historico_campo (predio_id, status, fase_campo, obs, quem, em) "
                    "VALUES (?,?,?,?,?,?)", (p["id"], status, fase, obs, quem, em))
        if status == db.SEM_POTENCIAL:
            con.execute("UPDATE predios SET prioridade=0 WHERE id=?", (p["id"],))
        n += 1
    if n:
        casamento.consolidar(con, geocodificar=False)
    return n


def aplicar_regioes(con, doc: dict | None) -> bool:
    """config/regioes editado na página -> tabela de regiões do SQLite. Devolve True se mudou."""
    if not doc or not isinstance(doc.get("data", {}).get("regioes"), dict):
        return False
    novo = {str(k): [str(b) for b in v if str(b).strip()] for k, v in doc["data"]["regioes"].items()
            if isinstance(v, list)}
    atual = regioes.listar(con)
    if novo == atual or not novo:
        return False
    for nome in set(atual) - set(novo):
        regioes.apagar(con, nome)
    for nome, bairros in novo.items():
        if nome not in atual:
            regioes.criar(con, nome, bairros)
            continue
        tirar = [b for b in atual[nome] if b not in bairros]
        por = [b for b in bairros if b not in atual[nome]]
        if tirar:
            regioes.remover_bairros(con, nome, tirar)
        if por:
            regioes.adicionar_bairros(con, nome, por)
    casamento.consolidar(con, geocodificar=False)
    return True


def op_regioes(con, doc: dict | None) -> dict | None:
    """Garante que config/regioes exista no db (a primeira vez, com a tabela do SQLite)."""
    if doc:
        return None
    return {"op": "set", "path": "config/regioes", "data": {"regioes": regioes.listar(con)}}


def gravar_ops(ops: list[dict], pasta: Path) -> list[Path]:
    return _lotes(ops, pasta, "ops")


def numero_versao(texto: str | None) -> int | None:
    m = re.search(r"\d+", texto or "")
    return int(m.group()) if m else None


def config_estatica() -> dict:
    """pagina/config.json: o que muda só quando a página muda (estações, modos, listas)."""
    import config
    from radar import estacoes
    return {"estacoes": estacoes.todas(), "modos": config.MODOS, "minutos_por_predio": config.MINUTOS_POR_PREDIO,
            "penalidade_bom": config.PENALIDADE_BOM, "paradas_por_link": config.PARADAS_POR_LINK_MAPS,
            "fases": list(db.FASES), "fases_rota": list(config.FASES_ROTA), "status": list(db.STATUS_CAMPO)}
