"""Radar Unniglass: prédios residenciais novos sendo entregues em São Paulo.

Coleta
  python rodar.py diario                                  # todas as regiões (agendador)
  python rodar.py coletar --regiao "Brooklin / Campo Belo"
  python rodar.py coletar --teste                         # 5 bairros de teste
  python rodar.py coletar --bairros "Moema,Vila Mariana" --so myside,aptovc

Consulta e exportação
  python rodar.py resumo                                  # prédios por fase e por região
  python rodar.py listar --regiao "Butantã" --fase "Entregando agora"
  python rodar.py exportar [--todos]                      # dados/predios.xlsx (abas por região) + .csv

Campo (o que a equipe marca vale mais que qualquer portal e nunca é sobrescrito)
  python rodar.py campo 12 --status Panfletado --obs "zelador: Sr. João"
  python rodar.py campo 12 --entregue                     # viu entregue na rua
  python rodar.py campo 12 --em-obras                     # viu em obras na rua
  python rodar.py campo 12 --alerta "avaliação Google 11/2026 fala de obra"

Regiões
  python rodar.py regioes                                 # lista
  python rodar.py regioes criar "Santana" --bairros "Santana,Jardim São Paulo"
  python rodar.py regioes renomear "Butantã" "Butantã / Morumbi"
  python rodar.py regioes add "Butantã / Morumbi" --bairros "Morumbi,Jardim Guedala"
  python rodar.py regioes rm "Ipiranga" --bairros "Cursino"
  python rodar.py regioes apagar "Mooca / Tatuapé"

Planilha da equipe
  python rodar.py planilha Unniglass_predios_campo_2026-12-08.xlsx --mostrar-colunas
  python rodar.py planilha Unniglass_predios_campo_2026-12-08.xlsx
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
from datetime import date

import config
from radar import casamento, db, exportar, planilha, regioes
from radar.confianca import janela
from radar.db import gravar_fonte
from radar.util import slug

log = logging.getLogger("radar")


def anos_alvo(hoje: date) -> set[str]:
    ini, fim = janela(hoje)
    return {str(a) for a in range(int(ini[:4]), int(fim[:4]) + 1)}


def _bairros(con, a) -> list[str]:
    if getattr(a, "teste", False):
        return config.BAIRROS_TESTE
    if getattr(a, "bairros", None):
        return [b.strip() for b in a.bairros.split(",") if b.strip()]
    if getattr(a, "regiao", None):
        return regioes.bairros_da_regiao(con, a.regiao)
    return sorted({b for bs in regioes.listar(con).values() for b in bs})


def cmd_coletar(a) -> None:
    from radar.fontes import aptovc, construtora, google, myside, prefeitura_ad
    hoje = date.today()
    con = db.conectar()
    slugs = sorted({slug(b) for b in _bairros(con, a)})
    fontes = set(a.so.split(",")) if a.so else {"prefeitura", "myside", "aptovc", "construtora", "google"}
    log.info("Bairros (slugs): %s", ", ".join(slugs))
    inicio, resumo = db.agora(), {}

    def etapa(nome, fn):
        if nome not in fontes:
            return
        try:
            resumo[nome] = fn()
        except Exception as e:  # noqa: BLE001 - uma fonte fora do ar não derruba as outras
            log.exception("falha na fonte %s", nome)
            resumo[nome] = f"erro: {e}"
        con.commit()

    etapa("prefeitura", lambda: prefeitura_ad.coletar(con, gravar_fonte, hoje))
    etapa("myside", lambda: myside.coletar(con, slugs, anos_alvo(hoje), gravar_fonte))
    etapa("aptovc", lambda: aptovc.coletar(con, slugs, anos_alvo(hoje), gravar_fonte))
    resumo["predios_novos"] = casamento.casar_pendentes(con)
    casamento.consolidar(con, hoje)
    con.commit()
    etapa("construtora", lambda: construtora.coletar(con, gravar_fonte))
    etapa("google", lambda: google.coletar(con, gravar_fonte))
    casamento.consolidar(con, hoje)
    csv_p, xlsx_p, n = exportar.exportar(con)
    resumo["exportados"] = n
    con.execute("INSERT INTO execucoes (inicio, fim, resumo) VALUES (?,?,?)",
                (inicio, db.agora(), json.dumps(resumo, ensure_ascii=False)))
    con.commit()
    print(json.dumps(resumo, ensure_ascii=False, indent=2))
    print(f"Excel: {xlsx_p}\nCSV:   {csv_p}")
    imprimir_resumo(con)


def imprimir_resumo(con) -> None:
    linhas = con.execute("""
        SELECT COALESCE(regiao, ?) regiao, fase, padrao, count(*) n FROM predios
        WHERE padrao IN ('Alto','Bom') AND (na_janela=1 OR status_campo <> 'A visitar' OR fase_campo IS NOT NULL)
        GROUP BY 1, 2, 3""", (regioes.SEM_REGIAO,)).fetchall()
    fases = list(db.FASES)
    tab: dict[str, dict[str, int]] = {}
    for r in linhas:
        tab.setdefault(r["regiao"], {}).setdefault(r["fase"], 0)
        tab[r["regiao"]][r["fase"]] += r["n"]
    larg = max([len(x) for x in tab] + [12])
    print("\n" + "Região".ljust(larg) + "".join(f"{f[:18]:>20}" for f in fases) + f"{'Total':>8}")
    tot = {f: 0 for f in fases}
    for reg in list(regioes.listar(con)) + [regioes.SEM_REGIAO]:
        if reg not in tab:
            continue
        vals = [tab[reg].get(f, 0) for f in fases]
        for f, v in zip(fases, vals):
            tot[f] += v
        print(reg.ljust(larg) + "".join(f"{v:>20}" for v in vals) + f"{sum(vals):>8}")
    print("TOTAL".ljust(larg) + "".join(f"{tot[f]:>20}" for f in fases) + f"{sum(tot.values()):>8}")
    pad = dict(con.execute("""SELECT padrao, count(*) FROM predios WHERE padrao IN ('Alto','Bom')
        AND (na_janela=1 OR status_campo <> 'A visitar' OR fase_campo IS NOT NULL) GROUP BY 1""").fetchall())
    exc = con.execute("SELECT count(*) FROM predios WHERE na_janela=1 AND (padrao='Baixo' OR padrao IS NULL)"
                      ).fetchone()[0]
    print(f"\nPadrão: Alto {pad.get('Alto', 0)} · Bom {pad.get('Bom', 0)} · excluídos (baixo padrão/sem metragem) {exc}")
    filtro = "padrao IN ('Alto','Bom') AND (na_janela=1 OR status_campo <> 'A visitar' OR fase_campo IS NOT NULL)"
    print("\nTop 10 por prioridade de visita:")
    for r in con.execute(f"SELECT * FROM predios WHERE {filtro} ORDER BY prioridade DESC, "
                         "CASE padrao WHEN 'Alto' THEN 0 ELSE 1 END, confianca DESC LIMIT 10"):
        print(f"  {r['prioridade']:>3}  {r['nome'] or '(sem nome, só Prefeitura)'} [{r['padrao']}] · {r['fase']} "
              f"({r['confianca_nivel']}, {r['origem']}) · {r['regiao']} · {r['endereco'] or ''}")
    auto = con.execute(f"SELECT COALESCE(nome, endereco) nome, bairro, regiao FROM predios WHERE {filtro} AND regiao_auto=1").fetchall()
    if auto:
        print("\nRegião automática (bairro fora das regiões, revisar):")
        for r in auto:
            print(f"  {r['nome']} · bairro {r['bairro']} -> {r['regiao']}")


def cmd_resumo(a) -> None:
    imprimir_resumo(db.conectar())


def cmd_planilha(a) -> None:
    df, mapa = planilha.ler(a.arquivo)
    if a.mostrar_colunas:
        print("Coluna da planilha  ->  campo do radar")
        for c in [c for c in df.columns if c != "_aba"]:
            print(f"  {c!r:40} -> {mapa.get(c, '(ignorada)')}")
        print(f"{len(df)} linhas · abas: {', '.join(df['_aba'].unique())}")
        return
    con = db.conectar()
    pend = planilha.importar(con, a.arquivo, gravar_fonte)
    casamento.casar_pendentes(con)
    for fid, acao in pend:
        pid = con.execute("SELECT predio_id FROM fontes WHERE id=?", (fid,)).fetchone()[0]
        if acao["fonte_construtora"]:
            con.execute("UPDATE fontes SET predio_id=? WHERE id=?", (pid, acao["fonte_construtora"]))
        atual = con.execute("SELECT status_campo, fase_campo FROM predios WHERE id=?", (pid,)).fetchone()
        status = acao["status"] if acao["status"] and atual["status_campo"] == "A visitar" else None
        fase_campo = acao["fase_campo"] if acao["fase_campo"] and not atual["fase_campo"] else None
        if status or fase_campo or acao["obs"]:
            db.registrar_campo(con, pid, status, acao["obs"], fase_campo, quem="planilha")
    casamento.consolidar(con)
    from radar.fontes import nominatim
    if nominatim.geocodificar_sem_coordenada(con):
        casamento.consolidar(con)
    con.commit()
    print(f"{len(pend)} linhas importadas")
    imprimir_resumo(con)


def _docs(arq):
    from radar import pagina
    return pagina.ler_docs(arq) if arq else {}


def cmd_pagina_campo(a) -> None:
    from radar import pagina
    con = db.conectar()
    n = pagina.aplicar_campo(con, _docs(a.campo))
    r = pagina.aplicar_regioes(con, _docs(a.regioes).get("regioes"))
    con.commit()
    print(f"campo: {n} prédio(s) atualizados pela equipe · regiões {'atualizadas' if r else 'sem mudança'}")


def cmd_pagina_ops(a) -> None:
    from pathlib import Path
    from radar import pagina
    con = db.conectar()
    meta = _docs(a.meta).get("coleta")
    ops = pagina.ops_coleta(con, _docs(a.predios), meta["version"] if meta else None)
    reg = pagina.op_regioes(con, _docs(a.regioes).get("regioes")) if a.regioes else None
    if reg:
        ops.insert(0, reg)
    arqs = pagina.gravar_ops(ops, Path(a.saida))
    print(f"{len(ops)} operação(ões) em {len(arqs)} arquivo(s):")
    for x in arqs:
        print(f"  {x}")


def cmd_juntar(a) -> None:
    con = db.conectar()
    db.juntar(con, a.manter, a.absorver)
    casamento.consolidar(con, ids=[a.manter])
    con.commit()
    print(f"prédio {a.absorver} juntado ao {a.manter}")


def cmd_campo(a) -> None:
    con = db.conectar()
    fase = "Entregue" if a.entregue else ("Em obras" if a.em_obras else None)
    db.registrar_campo(con, a.id, a.status, a.obs, fase, a.alerta, quem=a.quem)
    casamento.consolidar(con)
    con.commit()
    p = con.execute("SELECT nome, endereco, fase, confianca_nivel, origem, status_campo FROM predios WHERE id=?",
                    (a.id,)).fetchone()
    print(dict(p))


def cmd_exportar(a) -> None:
    csv_p, xlsx_p, n = exportar.exportar(db.conectar(), so_janela=not a.todos)
    print(f"{n} prédios -> {xlsx_p} e {csv_p}")


def cmd_listar(a) -> None:
    con = db.conectar()
    q = ("SELECT * FROM predios WHERE padrao IN ('Alto','Bom') AND (na_janela=1 OR status_campo <> 'A visitar' "
         "OR fase_campo IS NOT NULL)")
    args: list = []
    for campo, valor in (("regiao", a.regiao), ("fase", a.fase), ("padrao", a.padrao)):
        if valor:
            q += f" AND {campo}=?"
            args.append(valor)
    q += " ORDER BY CASE padrao WHEN 'Alto' THEN 0 ELSE 1 END, confianca DESC"
    for r in con.execute(q, args):
        est = " (est.)" if r["padrao_estimado"] else ""
        print(f"[{r['id']:>4}] {r['fase']:<18} {r['confianca_nivel']:<5} {r['padrao']}{est:<6} "
              f"{r['nome'] or r['endereco'] or '(sem nome)'} · {r['bairro'] or ''} · {r['regiao'] or ''}\n"
              f"        {r['endereco'] or ''} · {(r['construtora'] or '')[:40]} · origem: {r['origem']} · "
              f"{r['status_campo']}\n        {r['motivo']}")


def cmd_rota(a) -> None:
    from radar import rotas
    from radar.fontes import nominatim
    lat, lng = a.lat, a.lng
    if a.endereco:
        achou = nominatim.buscar(a.endereco)
        if not achou:
            raise SystemExit(f"endereço não encontrado: {a.endereco}")
        lat, lng = achou[0]["lat"], achou[0]["lng"]
        print(f"Partida: {achou[0]['rotulo']}")
    if lat is None or lng is None:
        raise SystemExit("informe --endereco ou --lat/--lng")
    r = rotas.montar(db.conectar(), rotas.Pedido(lat=lat, lng=lng, modo=a.modo, regiao=a.regiao, raio_km=a.raio,
                                                 fim=a.fim, so_alto=a.so_alto, autonomia_km=a.autonomia))
    print(f"\n{config.MODOS[a.modo]['nome']} · {len(r.paradas)} prédios · {r.distancia_km:.1f} km · "
          f"{r.minutos_deslocamento} min de deslocamento ({r.minutos_total} min com panfletagem) · roteador {r.roteador}")
    for i, p in enumerate(r.paradas, 1):
        print(f"  {i:>2}. [{p['prioridade']}] {p['nome'] or '(sem nome)'} [{p['padrao']}] · {p['fase']} · {p['endereco']}")
    print(f"  Fim: {r.fim.get('rotulo')}")
    for av in r.avisos:
        print(f"  ! {av}")
    for i, link in enumerate(r.links, 1):
        print(f"  Google Maps trecho {i}: {link}")


def cmd_regioes(a) -> None:
    con = db.conectar()
    bairros = [b.strip() for b in (a.bairros or "").split(",") if b.strip()]
    if a.acao == "criar":
        regioes.criar(con, a.nome, bairros)
    elif a.acao == "renomear":
        regioes.renomear(con, a.nome, a.novo)
    elif a.acao == "add":
        regioes.adicionar_bairros(con, a.nome, bairros)
    elif a.acao == "rm":
        regioes.remover_bairros(con, a.nome, bairros)
    elif a.acao == "apagar":
        regioes.apagar(con, a.nome)
    if a.acao != "listar":
        casamento.consolidar(con)   # reatribui a região dos prédios
        con.commit()
    for nome, bs in regioes.listar(con).items():
        print(f"{nome}: {', '.join(bs)}")


def main(argv=None) -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for nome in ("coletar", "diario"):
        c = sub.add_parser(nome)
        g = c.add_mutually_exclusive_group()
        g.add_argument("--regiao")
        g.add_argument("--bairros", help="nomes separados por vírgula")
        g.add_argument("--teste", action="store_true", help="5 bairros de teste")
        c.add_argument("--so", help="fontes: prefeitura,myside,aptovc,construtora,google")
        c.set_defaults(fn=cmd_coletar)
    sub.add_parser("resumo").set_defaults(fn=cmd_resumo)
    pg = sub.add_parser("pagina", help="sincroniza com o banco da página do celular")
    pgs = pg.add_subparsers(dest="acao", required=True)
    lc = pgs.add_parser("ler-campo", help="aplica no SQLite o que a equipe marcou (antes da coleta)")
    lc.add_argument("--campo", help="arquivo do db_query da coleção campo")
    lc.add_argument("--regioes", help="arquivo do db_query da coleção config")
    lc.set_defaults(fn=cmd_pagina_campo)
    po = pgs.add_parser("ops", help="gera as operações db_write com os campos de coleta (depois da coleta)")
    po.add_argument("--predios", help="arquivo do db_query da coleção predios (versões atuais)")
    po.add_argument("--meta", help="arquivo do db_query da coleção meta")
    po.add_argument("--regioes", help="arquivo do db_query da coleção config")
    po.add_argument("--saida", default=str(config.DADOS / "pagina_ops"))
    po.set_defaults(fn=cmd_pagina_ops)
    j = sub.add_parser("juntar", help="junta dois registros do mesmo prédio (o 2º some no 1º)")
    j.add_argument("manter", type=int)
    j.add_argument("absorver", type=int)
    j.set_defaults(fn=cmd_juntar)
    p = sub.add_parser("planilha")
    p.add_argument("arquivo")
    p.add_argument("--mostrar-colunas", action="store_true")
    p.set_defaults(fn=cmd_planilha)
    c = sub.add_parser("campo")
    c.add_argument("id", type=int)
    c.add_argument("--status", choices=db.STATUS_CAMPO)
    c.add_argument("--obs")
    g = c.add_mutually_exclusive_group()
    g.add_argument("--entregue", action="store_true", help="equipe viu entregue")
    g.add_argument("--em-obras", action="store_true", help="equipe viu em obras")
    c.add_argument("--alerta", help="ex.: avaliação do Google falando de obra")
    c.add_argument("--quem", default="")
    c.set_defaults(fn=cmd_campo)
    e = sub.add_parser("exportar")
    e.add_argument("--todos", action="store_true")
    e.set_defaults(fn=cmd_exportar)
    li = sub.add_parser("listar")
    li.add_argument("--regiao")
    li.add_argument("--fase", choices=db.FASES)
    li.add_argument("--padrao", choices=("Alto", "Bom"))
    li.set_defaults(fn=cmd_listar)
    sa = sub.add_parser("app", help="app web com mapa e rotas (Fase 2)")
    sa.add_argument("--host", default="127.0.0.1", help="0.0.0.0 para abrir no celular pela rede")
    sa.add_argument("--porta", type=int, default=8000)
    sa.set_defaults(fn=lambda a: __import__("radar.app", fromlist=["servir"]).servir(a.host, a.porta))
    rt = sub.add_parser("rota", help="monta uma rota pela linha de comando")
    rt.add_argument("--endereco", help="ponto de partida (ou use --lat/--lng)")
    rt.add_argument("--lat", type=float)
    rt.add_argument("--lng", type=float)
    rt.add_argument("--modo", choices=list(config.MODOS), default="a_pe")
    rt.add_argument("--regiao", default="Perto de mim")
    rt.add_argument("--raio", type=float)
    rt.add_argument("--fim", choices=["estacao", "inicio", "ultimo"])
    rt.add_argument("--so-alto", action="store_true")
    rt.add_argument("--autonomia", type=float)
    rt.set_defaults(fn=cmd_rota)
    r = sub.add_parser("regioes")
    r.add_argument("acao", nargs="?", default="listar", choices=("listar", "criar", "renomear", "add", "rm", "apagar"))
    r.add_argument("nome", nargs="?")
    r.add_argument("novo", nargs="?")
    r.add_argument("--bairros")
    r.set_defaults(fn=cmd_regioes)
    a = ap.parse_args(argv)
    a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
