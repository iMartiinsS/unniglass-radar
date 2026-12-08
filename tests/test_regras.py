"""Testes das regras de negócio. Rode: python -m pytest tests  (ou python tests/test_regras.py)"""
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from radar import casamento, db  # noqa: E402
from radar.confianca import avaliar  # noqa: E402
from radar.fontes.construtora import classificar  # noqa: E402
from radar.planilha import mapear_colunas  # noqa: E402
from radar.util import data_iso, separar_endereco, similaridade_nome  # noqa: E402

HOJE = date(2026, 12, 8)


def f(tipo, sinal, data=None, detalhe="x"):
    return {"tipo": tipo, "sinal": sinal, "data_prevista": data, "detalhe": detalhe}


def test_portal_sozinho_nunca_vira_entregue():
    r = avaliar([f("myside", "portal_entregue", "2026-10-01"), f("aptovc", "portal_entregue", "2026-10-01")],
                hoje=HOJE)
    assert r.fase == "Confirmar no local" and r.confianca == 55 and r.na_janela


def test_so_data_de_portal():
    r = avaliar([f("myside", "portal_data", "2027-01-01")], hoje=HOJE)
    assert r.fase == "Confirmar no local" and r.confianca == 35


def test_construtora_confirma_entregue():
    r = avaliar([f("myside", "portal_data", "2026-10-01"), f("construtora", "construtora_entregue")], hoje=HOJE)
    assert r.fase == "Entregue" and r.confianca == 90


def test_campo_confirma_entregue():
    r = avaliar([f("myside", "portal_data", "2027-08-01")], campo_confirmou=True, hoje=HOJE)
    assert (r.fase, r.confianca) == ("Entregue", 100)


def test_habite_se_e_entregando_nao_entregue():
    r = avaliar([f("prefeitura_ad", "prefeitura_pedido_cc")], hoje=HOJE)
    assert (r.fase, r.confianca) == ("Entregando agora", 70)
    r = avaliar([f("prefeitura_ad", "prefeitura_pedido_cc"), f("myside", "portal_data", "2026-11-01")], hoje=HOJE)
    assert (r.fase, r.confianca) == ("Entregando agora", 85)


def test_construtora_em_obras_vence_portal():
    r = avaliar([f("myside", "portal_entregue", "2026-10-01"), f("construtora", "construtora_em_obras")],
                hoje=HOJE)
    assert r.fase == "Em obras"


def test_conflito_habite_se_e_construtora_em_obras():
    r = avaliar([f("prefeitura_ad", "prefeitura_pedido_cc"), f("construtora", "construtora_em_obras")],
                hoje=HOJE)
    assert r.fase == "Confirmar no local"


def test_fora_da_janela():
    r = avaliar([f("myside", "portal_data", "2028-06-01")], hoje=HOJE)
    assert r.fase == "Em obras" and not r.na_janela


def test_classificar_construtora():
    assert classificar("Status da obra: Obra concluída. Agende sua visita")[0] == "construtora_entregue"
    assert classificar("Andamento geral da obra 97%")[0] == "construtora_entregando"
    assert classificar("Evolução da obra: 62% concluído")[0] == "construtora_em_obras"
    assert classificar("Assembleia de instalação do condomínio marcada")[0] == "construtora_entregando"
    assert classificar("Conheça nossa história")[0] is None


def test_datas():
    assert data_iso("outubro de 2026") == "2026-10-01"
    assert data_iso("Out/2026") == "2026-10-01"
    assert data_iso("2026-10-31") == "2026-10-31"
    assert data_iso("10/2026") == "2026-10-01"
    assert data_iso(2026) is None


def test_nome_contido():
    assert similaridade_nome("View JT", "View JT Vila Mariana") >= 0.85
    assert similaridade_nome("Moema", "Lis Moema") < 0.85  # uma palavra só não basta


def test_endereco():
    assert separar_endereco("Rua Ângelo Colucci, 177 - Jardim Guedala") == ("rua angelo colucci", "177")
    assert separar_endereco("R. Angelo Colucci 177") == ("rua angelo colucci", "177")


def test_mapear_colunas_planilha():
    m = mapear_colunas(["Empreendimento", "Endereço", "Construtora", "Metragem", "Entrega",
                        "Status de campo", "Links", "Observações"])
    assert m["Empreendimento"] == "nome" and m["Entrega"] == "data_prevista"
    assert m["Status de campo"] == "status_campo" and m["Links"] == "fontes"


def test_casamento_portal_prefeitura_e_campo_preservado():
    con = db.conectar(":memory:")
    db.gravar_fonte(con, "myside", "roma", nome="Roma Jardim Guedala", endereco="Rua Ângelo Colucci, 177",
                    lat=-23.58779, lng=-46.72291, data_prevista="2026-10-31", sinal="portal_entregue")
    db.gravar_fonte(con, "aptovc", "1", nome="Roma Jd. Guedala", endereco="Rua Angelo Colucci 177",
                    lat=-23.58790, lng=-46.72300, data_prevista="2026-10-01", sinal="portal_entregue")
    anel = [[-46.7231, -23.5876], [-46.7227, -23.5876], [-46.7227, -23.5880], [-46.7231, -23.5880],
            [-46.7231, -23.5876]]
    db.gravar_fonte(con, "prefeitura_ad", "proc1", lat=-23.5878, lng=-46.7229, sinal="prefeitura_pedido_cc",
                    sql_lote="123.456.0001-1", poligono_json=anel)
    db.gravar_fonte(con, "myside", "outro", nome="Outro Prédio", endereco="Rua X, 10", lat=-23.60, lng=-46.70,
                    data_prevista="2026-11-01", sinal="portal_data")
    assert casamento.casar_pendentes(con) == 2
    casamento.consolidar(con, HOJE)
    p = dict(con.execute("SELECT * FROM predios WHERE nome='Roma Jardim Guedala'").fetchone())
    assert p["fase"] == "Entregando agora" and p["confianca"] == 85 and p["sql_lote"] == "123.456.0001-1"
    db.registrar_campo(con, p["id"], "Panfletado", "zelador simpático", True, quem="teste")
    casamento.consolidar(con, HOJE)
    p = dict(con.execute("SELECT * FROM predios WHERE id=?", (p["id"],)).fetchone())
    assert (p["fase"], p["status_campo"], p["obs_campo"]) == ("Entregue", "Panfletado", "zelador simpático")


if __name__ == "__main__":
    import inspect
    for nome, fn in list(globals().items()):
        if nome.startswith("test_") and inspect.isfunction(fn):
            fn()
            print("ok", nome)
