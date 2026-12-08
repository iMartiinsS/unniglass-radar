"""Cruza registros de fontes diferentes que descrevem o mesmo prédio e consolida a tabela predios."""
from __future__ import annotations

import json
import logging
from datetime import date

from radar import confianca, prioridade
from radar import db
from radar.db import agora
from radar.util import chave_rua, distancia_m, nome_contido, normalizar, partes_bairro, ponto_no_poligono, separar_endereco, similaridade_nome

log = logging.getLogger(__name__)

# Ordem de preferência para preencher cada campo do prédio
_PRIORIDADE = ["construtora", "planilha", "myside", "aptovc", "prefeitura_ad"]


def _pontuar(f: dict, p: dict, fontes_p: list[dict]) -> float:
    """0 = não é o mesmo prédio. Quanto maior, mais certeza."""
    if f.get("sql_lote") and f["sql_lote"] == p.get("sql_lote"):
        return 10
    d = distancia_m(f.get("lat"), f.get("lng"), p.get("lat"), p.get("lng"))
    nome = similaridade_nome(f.get("nome"), p.get("nome"))
    rua_f, num_f = separar_endereco(f.get("endereco"))
    mesmo_endereco = any(
        num_f and (rua_f, num_f) == separar_endereco(x.get("endereco")) for x in [p, *fontes_p])
    # Lote da Prefeitura: o ponto do portal cai dentro do polígono do lote
    for x in [f, *fontes_p]:
        if x.get("poligono_json"):
            anel = json.loads(x["poligono_json"])
            alvo = p if x is f else f
            if alvo.get("lat") and ponto_no_poligono(alvo["lng"], alvo["lat"], anel):
                return 9
    if mesmo_endereco:
        return 8
    if f.get("nome") is None or p.get("nome") is None:  # registro só da Prefeitura
        return 6 if d <= 40 else 0
    if d <= 80 and nome >= 0.55:
        return 5 + nome
    if d <= 250 and nome >= 0.85:
        return 4 + nome
    if d <= 3000:
        # Mesmo nome na mesma rua: o ponto do portal e o endereço geocodificado da planilha às vezes
        # ficam a 1-2 km um do outro ("Palatium Ipiranga", Rua Cipriano Barata).
        rua_f_ = chave_rua(f.get("endereco"))
        mesma_rua = bool(rua_f_) and any(
            similaridade_nome(rua_f_, chave_rua(x.get("endereco"))) >= 0.85 for x in [p, *fontes_p])
        if mesma_rua and (nome >= 0.85 or nome_contido(f.get("nome"), p.get("nome"))):
            return 4 + nome
    if d == float("inf"):
        # Sem coordenada (planilha): mesma rua com nome parecido, ou nome igual no mesmo bairro.
        # A planilha escreve "Paraíso / Ibirapuera" ou "Av." onde o portal escreve "Paraíso" e "Avenida".
        rua_f_ = chave_rua(f.get("endereco"))
        mesma_rua = bool(rua_f_) and any(rua_f_ == chave_rua(x.get("endereco")) for x in [p, *fontes_p])
        if mesma_rua and (nome >= 0.6 or nome_contido(f.get("nome"), p.get("nome"))):
            return 4 + nome
        bairros_p = set().union(*(partes_bairro(x.get("bairro")) for x in [p, *fontes_p]))
        if nome >= 0.85 and partes_bairro(f.get("bairro")) & bairros_p:
            return 3 + nome
    return 0


def casar_pendentes(con) -> int:
    """Liga cada fonte nova a um prédio existente ou cria um prédio novo."""
    predios = [dict(r) for r in con.execute("SELECT * FROM predios")]
    por_predio: dict[int, list[dict]] = {}
    for r in con.execute("SELECT * FROM fontes WHERE predio_id IS NOT NULL"):
        por_predio.setdefault(r["predio_id"], []).append(dict(r))
    novos = 0
    # Fontes com nome primeiro (portais), Prefeitura por último: ela casa com o que já existe
    pend = [dict(r) for r in con.execute(
        "SELECT * FROM fontes WHERE predio_id IS NULL ORDER BY CASE tipo "
        "WHEN 'planilha' THEN 0 WHEN 'myside' THEN 1 WHEN 'aptovc' THEN 2 ELSE 3 END, id")]
    for f in pend:
        melhor, nota = None, 0.0
        for p in predios:
            s = _pontuar(f, p, por_predio.get(p["id"], []))
            if s > nota:
                melhor, nota = p, s
        if melhor is None:
            t = agora()
            cur = con.execute(
                "INSERT INTO predios (nome, endereco, bairro, lat, lng, construtora, sql_lote, criado_em, "
                "atualizado_em) VALUES (?,?,?,?,?,?,?,?,?)",
                (f.get("nome"), f.get("endereco"), f.get("bairro"), f.get("lat"), f.get("lng"),
                 f.get("construtora"), f.get("sql_lote"), t, t))
            melhor = {"id": cur.lastrowid, "nome": f.get("nome"), "endereco": f.get("endereco"),
                      "bairro": f.get("bairro"), "lat": f.get("lat"), "lng": f.get("lng"),
                      "sql_lote": f.get("sql_lote")}
            predios.append(melhor)
            novos += 1
        con.execute("UPDATE fontes SET predio_id=? WHERE id=?", (melhor["id"], f["id"]))
        por_predio.setdefault(melhor["id"], []).append(f)
        # Mantém o prédio em memória atualizado para os próximos casamentos
        for k in ("nome", "lat", "lng", "sql_lote", "endereco", "bairro"):
            if not melhor.get(k) and f.get(k):
                melhor[k] = f[k]
    return novos


def _ponto_preciso(f: dict) -> bool:
    """Descarta coordenada arredondada (ex.: -23.58, -46.66 no MySide), que tira o pino ~1 km do lugar."""
    lat, lng = f.get("lat"), f.get("lng")
    if not lat or not lng:
        return False
    redondo = lambda x: abs(x * 100 - round(x * 100)) < 1e-4  # noqa: E731 (vem como float32: -23.5799999)
    return not (redondo(lat) and redondo(lng))


def _escolher(fontes: list[dict], campo: str):
    for tipo in _PRIORIDADE:
        for f in fontes:
            if f["tipo"] == tipo and f.get(campo) not in (None, ""):
                return f[campo]
    return None


_ORDEM_PADRAO = {"Alto": 3, "Bom": 2, "Baixo": 1}


def _padrao(fontes: list[dict]) -> tuple[str | None, bool, str]:
    """Metragem real (portal/planilha) vence a estimativa da Prefeitura."""
    casas = next((f for f in fontes if "casas em condomínio" in (f.get("padrao_obs") or "")), None)
    if casas:  # a equipe viu que são casas: fora do perfil, mesmo que o portal diga Alto
        return "Baixo", False, casas["padrao_obs"]
    reais = [f for f in fontes if f.get("padrao") and not f.get("padrao_estimado")]
    est = [f for f in fontes if f.get("padrao") and f.get("padrao_estimado")]
    for grupo, estimado in ((reais, False), (est, True)):
        if grupo:
            f = max(grupo, key=lambda x: _ORDEM_PADRAO.get(x["padrao"], 0))
            return f["padrao"], estimado, f.get("padrao_obs") or ""
    return None, False, ""


def consolidar(con, hoje: date | None = None, geocodificar: bool = True, ids: list[int] | None = None) -> None:
    """Recalcula os campos de cada prédio a partir das fontes. Não toca nos campos de campo."""
    from radar import regioes
    from radar.fontes import nominatim
    mapa_regioes = regioes.listar(con)
    sql = "SELECT * FROM predios" + (f" WHERE id IN ({','.join('?' * len(ids))})" if ids else "")
    for p in [dict(r) for r in con.execute(sql, ids or [])]:
        fontes = [dict(r) for r in con.execute("SELECT * FROM fontes WHERE predio_id=?", (p["id"],))]
        if not fontes:
            continue
        manual = json.loads(p["manual_json"] or "{}")
        v = {c: _escolher(fontes, c) for c in ("nome", "endereco", "construtora", "sql_lote",
                                               "unidades", "data_prevista")}
        # Coordenadas: portal/planilha (ponto do prédio) antes do centro do lote
        v["lat"], v["lng"] = next(((f["lat"], f["lng"]) for t in _PRIORIDADE for f in fontes
                                   if f["tipo"] == t and _ponto_preciso(f)), (None, None))
        areas = [a for f in fontes if not f.get("padrao_estimado")
                 for a in (f.get("area_min"), f.get("area_max")) if a]
        precos = [a for f in fontes for a in (f.get("preco_min"), f.get("preco_max")) if a]
        v.update(area_min=min(areas) if areas else None, area_max=max(areas) if areas else None,
                 preco_min=min(precos) if precos else None, preco_max=max(precos) if precos else None)
        v["padrao"], v["padrao_estimado"], v["padrao_obs"] = _padrao(fontes)
        # Bairro e distrito pelo endereço real (Nominatim); bairro do portal como reserva
        bairro_portal = _escolher(fontes, "bairro")
        if geocodificar:
            osm = nominatim._reverso(v["lat"], v["lng"])
            v["bairro"] = (osm.get("suburb") or osm.get("neighbourhood") or osm.get("quarter")
                           or bairro_portal)
            v["distrito"] = osm.get("city_district")
        elif p["bairro"] and (p["lat"], p["lng"]) == (v["lat"], v["lng"]):
            # Sem consultar o Nominatim: mantém o bairro já apurado para o mesmo ponto
            v["bairro"], v["distrito"] = p["bairro"], p["distrito"]
        else:
            v["bairro"], v["distrito"] = bairro_portal, None
        v.update({k: val for k, val in manual.items() if k in v})
        v["regiao"] = manual.get("regiao") or regioes.regiao_de(mapa_regioes, v["bairro"], v["distrito"],
                                                                bairro_portal)
        r = confianca.avaliar(fontes, p["fase_campo"], hoje, v["data_prevista"], p["alerta"])
        na_janela = r.na_janela or p["status_campo"] != "A visitar" or bool(p["fase_campo"])
        prio = prioridade.calcular(r.fase, r.confianca, v["padrao"], bool(v["padrao_estimado"]), v["unidades"],
                                   r.data_emissao, v["data_prevista"], r.data_habitese, hoje)
        if p["status_campo"] == db.SEM_POTENCIAL:
            prio = 0
        con.execute(
            "UPDATE predios SET nome=?, endereco=?, bairro=?, distrito=?, regiao=?, regiao_auto=0, construtora=?, "
            "sql_lote=?, unidades=?, data_prevista=?, data_habitese=?, data_emissao=?, lat=?, lng=?, area_min=?, "
            "area_max=?, preco_min=?, preco_max=?, padrao=?, padrao_estimado=?, padrao_obs=?, fase=?, "
            "confianca=?, confianca_nivel=?, origem=?, motivo=?, na_janela=?, prioridade=?, atualizado_em=? "
            "WHERE id=?",
            (v["nome"], v["endereco"], v["bairro"], v["distrito"], v["regiao"], v["construtora"], v["sql_lote"],
             v["unidades"], v["data_prevista"], r.data_habitese, r.data_emissao, v["lat"], v["lng"],
             v["area_min"], v["area_max"], v["preco_min"], v["preco_max"], v["padrao"],
             int(v["padrao_estimado"]), v["padrao_obs"], r.fase, r.confianca, r.nivel, r.origem, r.motivo,
             int(na_janela), prio, agora(), p["id"]))
    regioes.atribuir_automaticas(con)
