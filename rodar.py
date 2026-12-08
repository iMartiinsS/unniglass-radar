"""Radar Unniglass: prédios de alto padrão sendo entregues em São Paulo.

Uso:
  python rodar.py diario                       # coleta tudo, cruza, calcula e exporta CSV
  python rodar.py diario --so prefeitura       # só uma fonte (prefeitura, myside, aptovc, construtora)
  python rodar.py diario --bairros moema,itaim-bibi
  python rodar.py planilha minha.xlsx --mostrar-colunas   # confere o mapeamento antes
  python rodar.py planilha minha.xlsx
  python rodar.py campo 12 --status Panfletado --obs "zelador: Sr. João"
  python rodar.py campo 12 --entregue          # equipe confirmou entrega na rua
  python rodar.py exportar [--todos]
  python rodar.py listar [--fase "Entregando agora"]
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
from datetime import date

import config
from radar import casamento, db, exportar, planilha
from radar.confianca import janela
from radar.db import gravar_fonte

log = logging.getLogger("radar")


def anos_alvo(hoje: date) -> set[str]:
    ini, fim = janela(hoje)
    return {str(a) for a in range(int(ini[:4]), int(fim[:4]) + 1)}


def cmd_diario(a) -> None:
    from radar.fontes import aptovc, construtora, myside, prefeitura_ad
    hoje = date.today()
    bairros = a.bairros.split(",") if a.bairros else config.BAIRROS
    fontes = set(a.so.split(",")) if a.so else {"prefeitura", "myside", "aptovc", "construtora"}
    con = db.conectar()
    inicio, resumo = db.agora(), {}
    etapas = [("prefeitura", lambda: prefeitura_ad.coletar(con, gravar_fonte, hoje)),
              ("myside", lambda: myside.coletar(con, bairros, anos_alvo(hoje), gravar_fonte)),
              ("aptovc", lambda: aptovc.coletar(con, bairros, anos_alvo(hoje), gravar_fonte))]
    for nome, fn in etapas:
        if nome not in fontes:
            continue
        try:
            resumo[nome] = fn()
        except Exception as e:  # noqa: BLE001 - uma fonte fora do ar não derruba as outras
            log.exception("falha na fonte %s", nome)
            resumo[nome] = f"erro: {e}"
        con.commit()
    resumo["predios_novos"] = casamento.casar_pendentes(con)
    casamento.consolidar(con, hoje)
    if "construtora" in fontes:  # depende dos prédios já consolidados
        try:
            resumo["construtora"] = construtora.coletar(con, gravar_fonte)
        except Exception as e:  # noqa: BLE001
            log.exception("falha na fonte construtora")
            resumo["construtora"] = f"erro: {e}"
        casamento.consolidar(con, hoje)
    caminho, n = exportar.exportar(con)
    resumo["exportados"] = n
    con.execute("INSERT INTO execucoes (inicio, fim, resumo) VALUES (?,?,?)",
                (inicio, db.agora(), json.dumps(resumo, ensure_ascii=False)))
    con.commit()
    print(json.dumps(resumo, ensure_ascii=False, indent=2))
    print(f"CSV: {caminho}")


def cmd_planilha(a) -> None:
    df, mapa = planilha.ler(a.arquivo)
    if a.mostrar_colunas:
        print("Coluna da planilha  ->  campo do radar")
        for c in df.columns:
            print(f"  {c!r:40} -> {mapa.get(c, '(ignorada)')}")
        print(f"{len(df)} linhas")
        return
    con = db.conectar()
    pend = planilha.importar(con, a.arquivo, gravar_fonte)
    casamento.casar_pendentes(con)
    for fid, campo in pend:
        pid = con.execute("SELECT predio_id FROM fontes WHERE id=?", (fid,)).fetchone()[0]
        atual = con.execute("SELECT status_campo FROM predios WHERE id=?", (pid,)).fetchone()[0]
        if (campo["status"] and atual == "A visitar") or campo["obs"] or campo["confirmou_entrega"]:
            db.registrar_campo(con, pid, campo["status"], campo["obs"], campo["confirmou_entrega"],
                               quem="planilha")
    casamento.consolidar(con)
    con.commit()
    print(f"{len(pend)} linhas importadas")


def cmd_campo(a) -> None:
    con = db.conectar()
    db.registrar_campo(con, a.id, a.status, a.obs, True if a.entregue else None, quem=a.quem)
    casamento.consolidar(con)
    con.commit()
    p = con.execute("SELECT nome, fase, confianca, status_campo FROM predios WHERE id=?", (a.id,)).fetchone()
    print(dict(p))


def cmd_exportar(a) -> None:
    con = db.conectar()
    caminho, n = exportar.exportar(con, so_janela=not a.todos)
    print(f"{n} prédios -> {caminho}")


def cmd_listar(a) -> None:
    con = db.conectar()
    q = "SELECT id, fase, confianca, nome, endereco, construtora, bairro, data_prevista, status_campo, motivo FROM predios WHERE na_janela=1"
    args = ()
    if a.fase:
        q, args = q + " AND fase=?", (a.fase,)
    for r in con.execute(q + " ORDER BY confianca DESC", args):
        print(f"[{r['id']:>4}] {r['fase']:<18} {r['confianca']:>3}  {r['nome'] or r['endereco'] or '(sem nome)'} "
              f"· {r['bairro'] or ''} · {r['data_prevista'] or ''} · {r['status_campo']}\n"
              f"        {(r['construtora'] or '')[:50]} · {r['motivo']}")


def main(argv=None) -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("diario")
    d.add_argument("--so", help="fontes separadas por vírgula")
    d.add_argument("--bairros", help="slugs separados por vírgula")
    d.set_defaults(fn=cmd_diario)
    p = sub.add_parser("planilha")
    p.add_argument("arquivo")
    p.add_argument("--mostrar-colunas", action="store_true")
    p.set_defaults(fn=cmd_planilha)
    c = sub.add_parser("campo")
    c.add_argument("id", type=int)
    c.add_argument("--status", choices=db.STATUS_CAMPO)
    c.add_argument("--obs")
    c.add_argument("--entregue", action="store_true", help="equipe confirmou entrega na rua")
    c.add_argument("--quem", default="")
    c.set_defaults(fn=cmd_campo)
    e = sub.add_parser("exportar")
    e.add_argument("--todos", action="store_true")
    e.set_defaults(fn=cmd_exportar)
    li = sub.add_parser("listar")
    li.add_argument("--fase", choices=db.FASES)
    li.set_defaults(fn=cmd_listar)
    a = ap.parse_args(argv)
    a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
