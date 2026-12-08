"""Testes das regras de negócio. Rode: python -m pytest tests  (ou python tests/test_regras.py)"""
import sys
import tempfile
from datetime import date
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from radar import casamento, db, perfil, planilha, regioes  # noqa: E402
from radar.confianca import avaliar  # noqa: E402
from radar.fontes.construtora import classificar  # noqa: E402
from radar.util import data_iso, separar_endereco, similaridade_nome  # noqa: E402

HOJE = date(2026, 12, 8)


def f(tipo, sinal, data=None, detalhe="x", evento=None):
    return {"tipo": tipo, "sinal": sinal, "data_prevista": data, "detalhe": detalhe, "data_evento": evento}


# ------------------------------------------------------------------ fase e confiança
def test_portal_sozinho_nunca_vira_entregue():
    r = avaliar([f("myside", "portal_entregue", "2026-10-01"), f("aptovc", "portal_entregue", "2026-10-01")],
                hoje=HOJE)
    assert (r.fase, r.origem, r.nivel) == ("Confirmar no local", "portal", "Média")


def test_so_data_de_portal_e_baixa():
    r = avaliar([f("myside", "portal_data", "2027-01-01")], hoje=HOJE)
    assert (r.fase, r.nivel) == ("Confirmar no local", "Baixa")


def test_construtora_confirma_entregue():
    r = avaliar([f("myside", "portal_data", "2026-10-01"), f("construtora", "construtora_entregue")], hoje=HOJE)
    assert (r.fase, r.origem, r.nivel) == ("Entregue", "construtora", "Alta")


def test_equipe_confirma_entregue_e_em_obras_vence_portal():
    r = avaliar([f("myside", "portal_entregue", "2026-10-01")], fase_campo="Entregue", hoje=HOJE)
    assert (r.fase, r.origem, r.confianca) == ("Entregue", "equipe", 100)
    r = avaliar([f("myside", "portal_entregue", "2026-10-01"), f("aptovc", "portal_entregue", "2026-10-01")],
                fase_campo="Em obras", hoje=HOJE)
    assert (r.fase, r.origem) == ("Em obras", "equipe")


def test_habite_se_por_idade_do_pedido():
    recente = avaliar([f("prefeitura_ad", "prefeitura_pedido_cc", evento="2026-09-15")], hoje=HOJE)
    assert (recente.fase, recente.origem, recente.data_habitese) == ("Entregando agora", "Prefeitura", "2026-09-15")
    medio = avaliar([f("prefeitura_ad", "prefeitura_pedido_cc", evento="2026-05-10")], hoje=HOJE)
    assert medio.fase == "Confirmar no local"
    assert "habite-se pedido em 05/2026, provavelmente já entregue" in medio.motivo
    antigo = avaliar([f("prefeitura_ad", "prefeitura_pedido_cc", evento="2026-01-10")], hoje=HOJE)
    assert not antigo.na_janela


def test_habite_se_recente_mais_portal_sobe():
    r = avaliar([f("prefeitura_ad", "prefeitura_pedido_cc", evento="2026-10-01"),
                 f("myside", "portal_data", "2026-11-01")], hoje=HOJE)
    assert (r.fase, r.nivel) == ("Entregando agora", "Alta")


def test_construtora_em_obras_vence_portal():
    r = avaliar([f("myside", "portal_entregue", "2026-10-01"), f("construtora", "construtora_em_obras")],
                hoje=HOJE)
    assert (r.fase, r.origem) == ("Em obras", "construtora")


def test_conflito_habite_se_e_construtora_em_obras():
    r = avaliar([f("prefeitura_ad", "prefeitura_pedido_cc", evento="2026-10-01"),
                 f("construtora", "construtora_em_obras")], hoje=HOJE)
    assert r.fase == "Confirmar no local"


def test_alerta_google_baixa_confianca_mas_nao_contra_equipe():
    base = avaliar([f("construtora", "construtora_entregue")], hoje=HOJE)
    com = avaliar([f("construtora", "construtora_entregue"), f("google", "alerta_obra", detalhe="tapume")],
                  hoje=HOJE)
    assert com.confianca == base.confianca - 25 and "ALERTA" in com.motivo and com.nivel == "Média"
    eq = avaliar([], fase_campo="Entregue", hoje=HOJE, alerta="avaliação fala de obra")
    assert eq.confianca == 100


def test_fora_da_janela():
    r = avaliar([f("myside", "portal_data", "2028-06-01")], hoje=HOJE)
    assert r.fase == "Em obras" and not r.na_janela


# ------------------------------------------------------------------ perfil
def test_perfil():
    assert perfil.classificar(150).padrao == "Alto"
    assert perfil.classificar(95, 1, 1, True).padrao == "Bom"
    p = perfil.classificar(95, None, 1, None)
    assert p.padrao == "Bom" and "a confirmar: suíte, varanda" in p.obs
    assert perfil.classificar(95, 0, 1, True).padrao == "Baixo"
    assert perfil.classificar(75, 1, 1, True).padrao == "Baixo"
    assert perfil.classificar(65).padrao == "Baixo"
    assert perfil.classificar(200, social=True).padrao == "Baixo"
    assert perfil.estimar_prefeitura(230).padrao == "Alto"
    assert perfil.estimar_prefeitura(160).padrao == "Bom"
    assert perfil.estimar_prefeitura(110).padrao == "Baixo"
    assert perfil.suites("1 a 3 suítes") == 3 and perfil.vagas("sem vagas") == 0
    assert perfil.eh_social("Projeto com benefícios do programa Minha Casa, Minha Vida!")


# ------------------------------------------------------------------ regiões
def test_regioes():
    con = db.conectar(":memory:")
    assert regioes.regiao_de(con, "Brooklin Novo") == "Brooklin / Campo Belo"
    assert regioes.regiao_de(con, "Vila Clementino") == "Vila Mariana / Klabin"
    assert regioes.regiao_de(con, "Alto do Ipiranga") == "Ipiranga"
    assert regioes.regiao_de(con, "Morumbi", None, "Jardim Guedala") == "Butantã"
    assert regioes.regiao_de(con, "Jardim Guedala") == regioes.SEM_REGIAO
    regioes.renomear(con, "Butantã", "Butantã / Morumbi")
    regioes.adicionar_bairros(con, "Butantã / Morumbi", ["Morumbi"])
    assert regioes.regiao_de(con, "Morumbi") == "Butantã / Morumbi"
    regioes.remover_bairros(con, "Butantã / Morumbi", ["morumbi"])
    assert regioes.regiao_de(con, "Morumbi") == regioes.SEM_REGIAO


# ------------------------------------------------------------------ construtora, datas, nomes
def test_classificar_construtora():
    assert classificar("Status da obra: Obra concluída. Agende sua visita")[0] == "construtora_entregue"
    assert classificar("Andamento geral da obra 97%")[0] == "construtora_entregando"
    assert classificar("Evolução da obra: 62% concluído")[0] == "construtora_em_obras"
    assert classificar("Conheça nossa história")[0] is None


def test_datas_e_nomes():
    assert data_iso("outubro de 2026") == "2026-10-01" and data_iso("Out/2026") == "2026-10-01"
    assert separar_endereco("Rua Ângelo Colucci, 177 - Jardim Guedala") == ("rua angelo colucci", "177")
    assert similaridade_nome("View JT", "View JT Vila Mariana") >= 0.85


# ------------------------------------------------------------------ planilha
def test_planilha_regras_de_entregue(tmp_path=None):
    tmp = Path(tmp_path or tempfile.mkdtemp())
    arq = tmp / "Unniglass_teste.xlsx"
    rota = pd.DataFrame({
        "Nome": ["A", "B", "C", "D"],
        "Endereço": ["Rua A, 1", "Rua B, 2", "Rua C, 3", "Rua D, 4"],
        "Fase": ["Entregue", "Entregue", "Entregue", "Em obras"],
        "Fontes": ["https://www.lavvi.com.br/a", "https://myside.com.br/b", "https://myside.com.br/c", ""],
        "Status de campo": ["A visitar", "Panfletado", "A visitar", "A visitar"],
        "Observações": ["", "", "", "visto em campo dia 05/12"],
    })
    with pd.ExcelWriter(arq) as xl:
        rota.to_excel(xl, sheet_name="Rota", index=False)
        rota.iloc[:0].to_excel(xl, sheet_name="Bairros vizinhos", index=False)
        pd.DataFrame({"x": [1]}).to_excel(xl, sheet_name="Outra", index=False)
    con = db.conectar(":memory:")
    pend = planilha.importar(con, arq, db.gravar_fonte)
    assert len(pend) == 4
    acoes = {con.execute("SELECT nome FROM fontes WHERE id=?", (fid,)).fetchone()[0]: a for fid, a in pend}
    assert acoes["A"]["fonte_construtora"] and not acoes["A"]["fase_campo"]   # origem construtora
    assert acoes["B"]["fase_campo"] == "Entregue"                              # origem equipe
    assert not acoes["C"]["fase_campo"] and not acoes["C"]["fonte_construtora"]  # Confirmar no local
    assert acoes["D"]["fase_campo"] == "Em obras"


# ------------------------------------------------------------------ casamento + campo preservado
def test_casamento_portal_prefeitura_e_campo_preservado():
    con = db.conectar(":memory:")
    db.gravar_fonte(con, "myside", "roma", nome="Roma Jardim Guedala", endereco="Rua Ângelo Colucci, 177",
                    lat=-23.58779, lng=-46.72291, data_prevista="2026-10-31", sinal="portal_entregue",
                    bairro="Moema", padrao="Bom", padrao_obs="95 m²")
    db.gravar_fonte(con, "aptovc", "1", nome="Roma Jd. Guedala", endereco="Rua Angelo Colucci 177",
                    lat=-23.58790, lng=-46.72300, data_prevista="2026-10-01", sinal="portal_entregue",
                    padrao="Bom")
    anel = [[-46.7231, -23.5876], [-46.7227, -23.5876], [-46.7227, -23.5880], [-46.7231, -23.5880],
            [-46.7231, -23.5876]]
    db.gravar_fonte(con, "prefeitura_ad", "proc1", lat=-23.5878, lng=-46.7229, sinal="prefeitura_pedido_cc",
                    sql_lote="123.456.0001-1", poligono_json=anel, data_evento="2026-10-20",
                    padrao="Alto", padrao_estimado=True)
    db.gravar_fonte(con, "myside", "outro", nome="Outro Prédio", endereco="Rua X, 10", lat=-23.60, lng=-46.70,
                    data_prevista="2026-11-01", sinal="portal_data", padrao="Alto")
    assert casamento.casar_pendentes(con) == 2
    casamento.consolidar(con, HOJE, geocodificar=False)
    p = dict(con.execute("SELECT * FROM predios WHERE nome='Roma Jardim Guedala'").fetchone())
    assert (p["fase"], p["confianca_nivel"], p["origem"]) == ("Entregando agora", "Alta", "Prefeitura")
    assert p["padrao"] == "Bom" and not p["padrao_estimado"]          # metragem real vence estimativa
    assert p["regiao"] == "Moema / Ibirapuera" and p["data_habitese"] == "2026-10-20"
    db.registrar_campo(con, p["id"], "Panfletado", "zelador simpático", "Entregue", quem="teste")
    casamento.consolidar(con, HOJE, geocodificar=False)
    p = dict(con.execute("SELECT * FROM predios WHERE id=?", (p["id"],)).fetchone())
    assert (p["fase"], p["origem"], p["status_campo"], p["obs_campo"]) == (
        "Entregue", "equipe", "Panfletado", "zelador simpático")


if __name__ == "__main__":
    import inspect
    for nome, fn in list(globals().items()):
        if nome.startswith("test_") and inspect.isfunction(fn):
            fn()
            print("ok", nome)


def test_torre_mista():
    from radar import perfil
    pf = perfil.classificar(132, area_min=22)
    assert pf.padrao == "Alto" and "torre mista" in pf.obs
    assert "torre mista" not in perfil.classificar(180, area_min=120).obs


def test_emissao_certificado():
    from datetime import date
    from radar import confianca
    hoje = date(2026, 12, 8)
    r = confianca.avaliar([{"tipo": "prefeitura_ad", "sinal": "prefeitura_cc_emitido",
                            "data_evento": "2026-10-01"}], hoje=hoje)
    assert (r.fase, r.nivel, r.origem) == ("Entregando agora", "Alta", "Prefeitura")
    assert r.data_emissao == "2026-10-01"
    r = confianca.avaliar([{"tipo": "prefeitura_ad", "sinal": "prefeitura_cc_emitido",
                            "data_evento": "2026-05-01"}], hoje=hoje)
    assert r.fase == "Confirmar no local"   # emissão sozinha nunca vira "Entregue"


def test_prioridade():
    from datetime import date
    from radar import prioridade
    hoje = date(2026, 12, 8)
    recente = prioridade.calcular("Confirmar no local", 45, "Alto", False, 120, data_prevista="2026-10-01", hoje=hoje)
    antigo = prioridade.calcular("Confirmar no local", 45, "Alto", False, 120, data_prevista="2026-03-01", hoje=hoje)
    bom = prioridade.calcular("Confirmar no local", 45, "Bom", False, 120, data_prevista="2026-10-01", hoje=hoje)
    poucas = prioridade.calcular("Confirmar no local", 45, "Alto", False, 20, data_prevista="2026-10-01", hoje=hoje)
    assert recente > antigo and recente > bom and recente > poucas
    assert 0 <= prioridade.calcular(None, None, None, False, None, hoje=hoje) <= 100


def test_regiao_automatica():
    con = db.conectar(":memory:")
    for nome, reg, lat, lng in [("A", "Butantã", -23.570, -46.710), ("B", "Moema / Ibirapuera", -23.600, -46.665),
                                ("C", regioes.SEM_REGIAO, -23.575, -46.715)]:
        con.execute("INSERT INTO predios (nome, regiao, lat, lng) VALUES (?,?,?,?)", (nome, reg, lat, lng))
    regioes.atribuir_automaticas(con)
    r = con.execute("SELECT regiao, regiao_auto FROM predios WHERE nome='C'").fetchone()
    assert (r["regiao"], r["regiao_auto"]) == ("Butantã", 1)


def test_nome_proprio_construtora():
    from radar.fontes import construtora
    assert construtora.tokens_proprios("Mirant Ibirapuera") == {"mirant"}
    assert construtora.pagina_confere("Conheça o Mirant Ibirapuera, pronto para morar", "Mirant Ibirapuera")
    assert not construtora.pagina_confere("Omni Ibirapuera pronto para morar", "Mirant Ibirapuera")


def test_pagina_construtora_falsos_positivos():
    from radar.fontes import construtora
    assert construtora.tokens_proprios("MAC Pinheiros", "MAC") == set()
    assert construtora._NAO_EMPREENDIMENTO.search("/skr-news/post/skr-conquista-selo-aqua-hqe-para-lizz-177/")
    assert construtora._NAO_EMPREENDIMENTO.search("/icones-mac/")
    assert not construtora._NAO_EMPREENDIMENTO.search("/empreendimento/ayya-jardins/")


def _predio_rota(con, nome, lat, lng, padrao="Alto", prio=60, fase="Confirmar no local", status="A visitar",
                 regiao="Vila Mariana / Klabin"):
    con.execute("INSERT INTO predios (nome, lat, lng, padrao, prioridade, fase, status_campo, regiao) "
                "VALUES (?,?,?,?,?,?,?,?)", (nome, lat, lng, padrao, prio, fase, status, regiao))


def test_rota_selecao_e_ordem():
    from radar import rotas
    con = db.conectar(":memory:")
    base = (-23.5890, -46.6340)
    for i in range(6):
        _predio_rota(con, f"P{i}", base[0] + 0.002 * i, base[1])
    _predio_rota(con, "longe", -23.70, -46.80)                       # fora do raio
    _predio_rota(con, "panfletado", base[0], base[1] + .001, status="Panfletado")
    _predio_rota(con, "em obras", base[0], base[1] + .002, fase="Em obras")
    _predio_rota(con, "outra região", base[0], base[1] + .003, regiao="Butantã")
    p = rotas.Pedido(lat=base[0], lng=base[1], modo="carro", regiao="Vila Mariana / Klabin", fim="inicio")
    sel, n = rotas.selecionar(con, p)
    assert {x["nome"] for x in sel} == {f"P{i}" for i in range(6)} and n == 6
    r = rotas.montar(con, p)
    assert [x["nome"] for x in r.paradas] in ([f"P{i}" for i in range(6)], [f"P{i}" for i in range(5, -1, -1)])
    assert r.fim["rotulo"] == "Volta ao ponto de partida" and r.links


def test_rota_links_em_trechos():
    from radar import rotas
    inicio = {"lat": -23.5, "lng": -46.6}
    ordem = [{"lat": -23.5 - i / 1000, "lng": -46.6} for i in range(1, 21)]
    links = rotas.links_google_maps(inicio, ordem, inicio, "walking", 9)
    assert len(links) == 3                                  # 20 prédios + volta = 21 paradas
    assert all("api=1" in l and "travelmode=walking" in l for l in links)
    assert all(l.count("|") <= 7 for l in links)            # até 9 paradas: 8 waypoints + destino


def test_rota_bateria():
    from radar import rotas
    inicio = {"lat": -23.5890, "lng": -46.6340}
    pontos = [{"nome": f"P{i}", "lat": -23.5890 + 0.01 * i, "lng": -46.6340, "prioridade": 50} for i in range(1, 6)]
    ordem, fim, fora = rotas.cortar_por_bateria(inicio, pontos, "inicio", 1.35, 6.0)
    assert fora and rotas.custo(inicio, ordem, fim, 1.35) <= 6.0


def test_dois_opt_desfaz_cruzamento():
    from radar import rotas
    a = {"lat": 0.0, "lng": 0.0}
    pts = [{"lat": 0.0, "lng": 0.01}, {"lat": 0.01, "lng": 0.0}, {"lat": 0.01, "lng": 0.01}]
    ruim = [pts[0], pts[1], pts[2]]
    bom = rotas.dois_opt(a, ruim, a, 1.0)
    assert rotas.custo(a, bom, a, 1.0) <= rotas.custo(a, ruim, a, 1.0)


def test_planilha_casa_sem_coordenada():
    from radar.util import chave_rua, nome_contido, partes_bairro
    assert chave_rua("Av. Ibirapuera, 364") == chave_rua("Avenida Ibirapuera")
    assert chave_rua("Rua Embuaçu (nº 425 ou 347, anúncios divergem)") == chave_rua("Rua Embuaçu, 347")
    assert nome_contido("Edifício Mosaico", "Mosaico Vila Mariana")
    assert "paraiso" in partes_bairro("Paraíso / Ibirapuera")
    assert partes_bairro("Vila Mariana (metrô Ana Rosa)") == {"vila mariana"}


def test_planilha_perfil_e_casas():
    from radar.planilha import _perfil
    assert _perfil("Casas de 134 a 311 m²", "", [134, 311]).padrao == "Baixo"
    assert _perfil("301 m² (3 e 4 suítes)", "", [301]).padrao == "Alto"
    assert _perfil("52 a 71 m²", "", [52, 71]).padrao == "Baixo"
    assert _perfil("80 a 108 m²", "", [80, 108]).padrao == "Bom"


# ------------------------------------------------------------------ página do celular (db)
def test_pagina_ops_so_o_que_mudou_e_campo_mais_novo():
    import json
    from datetime import datetime
    from radar import pagina
    con = db.conectar(":memory:")
    _predio_rota(con, "A", -23.59, -46.63)
    _predio_rota(con, "B", -23.60, -46.63)
    con.execute("UPDATE predios SET na_janela=1")
    ops = pagina.ops_coleta(con, {}, None, datetime(2026, 12, 8, 6, 40))
    assert [o["path"] for o in ops] == ["predios/1", "predios/2", "meta/coleta"]
    assert all("status_campo" not in o["data"] for o in ops)          # nunca envia campos de campo
    existentes = {"1": {"data": ops[0]["data"], "version": 3},
                  "9": {"data": {"nome": "saiu"}, "version": 1}}
    ops2 = pagina.ops_coleta(con, existentes, 5, datetime(2026, 12, 9, 6, 40))
    caminhos = {o["path"]: o for o in ops2}
    assert "predios/1" not in caminhos                                  # igual: não reenvia
    assert caminhos["predios/9"]["data"] == {"na_janela": False} and caminhos["predios/9"]["ifVersion"] == 1
    assert caminhos["meta/coleta"]["ifVersion"] == 5
    # arquivo no formato do db_query (um JSON por linha)
    arq = Path(tempfile.mkdtemp()) / "campo.jsonl"
    arq.write_text("\n".join([
        '{"count": 2}',
        json.dumps({"id": "1", "version": 2, "data": {"status": "Panfletado", "em": "2026-12-08T10:42:00-03:00", "por_nome": "Luigi"}}),
        json.dumps({"id": "2", "version": 1, "data": {"status": "Já tem envidraçamento", "em": "2026-12-08T11:00:00-03:00"}}),
    ]))
    assert pagina.aplicar_campo(con, pagina.ler_docs(arq)) == 2
    assert con.execute("SELECT status_campo FROM predios WHERE id=1").fetchone()[0] == "Panfletado"
    assert con.execute("SELECT prioridade FROM predios WHERE id=2").fetchone()[0] == 0
    assert pagina.aplicar_campo(con, pagina.ler_docs(arq)) == 0          # já aplicado: não repete


def test_preco_com_mil_e_mi():
    from radar.util import preco
    assert preco("R$ 850 mil a 1,1 mi") == 850_000
    assert preco("A partir de R$ 6,5 mi") == 6_500_000
    assert preco("R$ 4 a 10,7 mi") == 4_000_000
    assert preco("R$ 1.804.510,81") == 1804510.81


def test_pagina_arquivo_com_um_documento_e_bairro_mantido_sem_geocodificar():
    import json
    from radar import pagina
    arq = Path(tempfile.mkdtemp()) / "meta.txt"
    arq.write_text(json.dumps({"notice": "x", "id": "coleta", "version": 4, "data": {"total": 1}}))
    assert pagina.ler_docs(arq) == {"coleta": {"data": {"total": 1}, "version": 4}}
    con = db.conectar(":memory:")
    _predio_rota(con, "A", -23.59, -46.63)
    con.execute("UPDATE predios SET bairro='Caxingui', distrito='Butantã'")   # bairro vindo do OSM
    casamento.consolidar(con, HOJE, geocodificar=False)
    assert con.execute("SELECT bairro FROM predios").fetchone()[0] == "Caxingui"


def test_ponto_arredondado_e_mesma_rua_longe():
    assert not casamento._ponto_preciso({"lat": -23.579999923706, "lng": -46.659999847412})
    assert casamento._ponto_preciso({"lat": -23.574495, "lng": -46.654471})
    f = {"nome": "Palatium Ipiranga", "endereco": "Rua Cipriano Barata", "lat": -23.5752695, "lng": -46.6065522}
    p = {"nome": "Palatium Ipiranga", "endereco": "Rua Cipriano Barata, 662", "lat": -23.5927778, "lng": -46.6047859}
    assert casamento._pontuar(f, p, []) >= 4
