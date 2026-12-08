"""Rota de panfletagem: seleção dos prédios, ordem (vizinho mais próximo + 2-opt), ponto final,
limite de bateria da motinha, distância/tempo e links do Google Maps em trechos.

As distâncias da ordenação são em linha reta × fator de desvio do modo. Com ROTEADOR=ors ou google,
a distância/tempo final e o desenho da rota vêm do serviço (ver radar/roteador.py).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from urllib.parse import urlencode

import config
from radar import estacoes, roteador
from radar.util import distancia_m


@dataclass
class Pedido:
    lat: float
    lng: float
    modo: str = "a_pe"
    regiao: str | None = None          # None ou "Perto de mim" = só o raio; "Todas" = qualquer região
    raio_km: float | None = None
    fim: str | None = None             # estacao | inicio | ultimo
    so_alto: bool = False
    autonomia_km: float | None = None  # motinha: ida e volta não podem passar disso
    max_paradas: int | None = None

    def cfg(self) -> dict:
        base = dict(config.MODOS[self.modo])
        for k in ("raio_km", "fim", "autonomia_km", "max_paradas"):
            if getattr(self, k) is not None:
                base[k] = getattr(self, k)
        return base


@dataclass
class Rota:
    modo: str
    paradas: list[dict]
    inicio: dict
    fim: dict
    distancia_km: float
    minutos_deslocamento: int
    minutos_total: int
    links: list[str]
    caminho: list[list[float]] = field(default_factory=list)   # [[lat, lng], ...] para desenhar
    avisos: list[str] = field(default_factory=list)
    candidatos: int = 0
    roteador: str = "linha"


# --------------------------------------------------------------------------- seleção

def selecionar(con, p: Pedido) -> tuple[list[dict], int]:
    """Prédios da região e dentro do raio, fase de rota, status "A visitar"; os de maior prioridade."""
    c = p.cfg()
    padroes = ("Alto",) if p.so_alto else ("Alto", "Bom")
    sql = (f"SELECT * FROM predios WHERE lat IS NOT NULL AND status_campo='A visitar' "
           f"AND fase IN ({','.join('?' * len(config.FASES_ROTA))}) "
           f"AND padrao IN ({','.join('?' * len(padroes))})")
    args: list = [*config.FASES_ROTA, *padroes]
    if p.regiao and p.regiao not in ("Todas", "Perto de mim"):
        sql += " AND regiao=?"
        args.append(p.regiao)
    raio_m = float(c["raio_km"]) * 1000
    dentro = [dict(r) for r in con.execute(sql, args)
              if distancia_m(p.lat, p.lng, r["lat"], r["lng"]) <= raio_m]
    dentro.sort(key=lambda r: (-(r["prioridade"] or 0), 0 if r["padrao"] == "Alto" else 1))
    return dentro[: int(c["max_paradas"])], len(dentro)


# --------------------------------------------------------------------------- ordem

def _d(a: dict, b: dict, fator: float) -> float:
    return distancia_m(a["lat"], a["lng"], b["lat"], b["lng"]) * fator / 1000


def vizinho_mais_proximo(inicio: dict, pontos: list[dict], fator: float) -> list[dict]:
    """Próximo = o mais perto; Bom "parece" PENALIDADE_BOM mais longe, então Alto vem antes
    quando as distâncias são parecidas."""
    resto, atual, ordem = list(pontos), inicio, []
    while resto:
        prox = min(resto, key=lambda q: _d(atual, q, fator) * (1 + (config.PENALIDADE_BOM
                                                                    if q.get("padrao") == "Bom" else 0)))
        ordem.append(prox)
        resto.remove(prox)
        atual = prox
    return ordem


def custo(inicio: dict, ordem: list[dict], fim: dict | None, fator: float) -> float:
    pts = [inicio, *ordem] + ([fim] if fim else [])
    return sum(_d(a, b, fator) for a, b in zip(pts, pts[1:]))


def dois_opt(inicio: dict, ordem: list[dict], fim: dict | None, fator: float) -> list[dict]:
    """Inverte trechos enquanto encurtar. fim=None: caminho aberto (termina no último prédio)."""
    melhor = list(ordem)
    melhorou = True
    while melhorou:
        melhorou = False
        for i in range(len(melhor) - 1):
            for j in range(i + 1, len(melhor)):
                novo = melhor[:i] + melhor[i:j + 1][::-1] + melhor[j + 1:]
                if custo(inicio, novo, fim, fator) < custo(inicio, melhor, fim, fator) - 1e-9:
                    melhor, melhorou = novo, True
    return melhor


def ordenar(inicio: dict, pontos: list[dict], fim_tipo: str, fator: float) -> tuple[list[dict], dict]:
    """Retorna (ordem, ponto final)."""
    if not pontos:
        return [], inicio
    if fim_tipo == "inicio":
        ordem = dois_opt(inicio, vizinho_mais_proximo(inicio, pontos, fator), inicio, fator)
        return ordem, {**inicio, "rotulo": "Volta ao ponto de partida"}
    ordem = dois_opt(inicio, vizinho_mais_proximo(inicio, pontos, fator), None, fator)
    ultimo = ordem[-1]
    if fim_tipo == "estacao":
        est = estacoes.mais_proxima(ultimo["lat"], ultimo["lng"])
        if est:
            return ordem, {"lat": est["lat"], "lng": est["lng"],
                           "rotulo": f"Estação {est['nome']} ({est['empresa']} · {est['linha']})",
                           "estacao": est}
    return ordem, {"lat": ultimo["lat"], "lng": ultimo["lng"], "rotulo": "Termina no último prédio"}


def cortar_por_bateria(inicio: dict, ordem: list[dict], fim_tipo: str, fator: float,
                       autonomia_km: float) -> tuple[list[dict], dict, list[dict]]:
    """Tira prédios até a rota (com a volta) caber na bateria. Sai primeiro quem economiza mais km
    por ponto de prioridade."""
    removidos = []
    ordem, fim = ordenar(inicio, ordem, fim_tipo, fator)
    while ordem and custo(inicio, ordem, fim, fator) > autonomia_km:
        total = custo(inicio, ordem, fim, fator)

        def ganho(i):
            sem = ordem[:i] + ordem[i + 1:]
            return (total - custo(inicio, sem, fim if fim_tipo == "inicio" else None, fator)) / \
                max(1, ordem[i].get("prioridade") or 1)
        i = max(range(len(ordem)), key=ganho)
        removidos.append(ordem[i])
        ordem, fim = ordenar(inicio, ordem[:i] + ordem[i + 1:], fim_tipo, fator)
    return ordem, fim, removidos


# --------------------------------------------------------------------------- links

def _ll(p: dict) -> str:
    return f"{p['lat']:.6f},{p['lng']:.6f}"


def links_google_maps(inicio: dict, ordem: list[dict], fim: dict, travelmode: str,
                      por_link: int = config.PARADAS_POR_LINK_MAPS) -> list[str]:
    """Trechos de até `por_link` paradas (waypoints + destino); cada trecho começa onde o outro acabou."""
    pts = [*ordem]
    if fim and (not ordem or (fim["lat"], fim["lng"]) != (ordem[-1]["lat"], ordem[-1]["lng"])):
        pts.append(fim)
    links, origem = [], inicio
    for k in range(0, len(pts), por_link):
        trecho = pts[k:k + por_link]
        q = {"api": "1", "origin": _ll(origem), "destination": _ll(trecho[-1]), "travelmode": travelmode}
        if len(trecho) > 1:
            q["waypoints"] = "|".join(_ll(x) for x in trecho[:-1])
        links.append("https://www.google.com/maps/dir/?" + urlencode(q, safe=",|"))
        origem = trecho[-1]
    return links


# --------------------------------------------------------------------------- tudo junto

def montar(con, p: Pedido) -> Rota:
    c = p.cfg()
    fator = float(c["fator_desvio"])
    inicio = {"lat": p.lat, "lng": p.lng, "rotulo": "Partida"}
    pontos, n_cand = selecionar(con, p)
    avisos = []
    if n_cand > len(pontos):
        avisos.append(f"{n_cand} prédios no raio; a rota ficou com os {len(pontos)} de maior prioridade.")
    if p.modo == "motinha" and c.get("autonomia_km"):
        ordem, fim, fora = cortar_por_bateria(inicio, pontos, c["fim"], fator, float(c["autonomia_km"]))
        if fora:
            avisos.append(f"Autonomia de {c['autonomia_km']} km: {len(fora)} prédio(s) ficaram de fora "
                          f"({', '.join((f.get('nome') or f.get('endereco') or '?') for f in fora[:5])}).")
    else:
        ordem, fim = ordenar(inicio, pontos, c["fim"], fator)
    if not ordem:
        avisos.append("Nenhum prédio \"A visitar\" nesse raio/região. Aumente o raio ou troque a região.")

    dist_km = custo(inicio, ordem, fim, fator)
    minutos = dist_km / float(c["vel_kmh"]) * 60
    caminho = [[x["lat"], x["lng"]] for x in [inicio, *ordem, fim]] if ordem else []
    nome_roteador = "linha"
    serv = roteador.calcular([inicio, *ordem, fim], c["travelmode"]) if ordem else None
    if serv:
        dist_km, minutos, caminho, nome_roteador = serv["km"], serv["min"], serv["caminho"], serv["nome"]
        if p.modo == "motinha" and c.get("autonomia_km") and dist_km > float(c["autonomia_km"]):
            avisos.append(f"Pelo roteador a rota dá {dist_km:.1f} km, acima da autonomia de "
                          f"{c['autonomia_km']} km. Reduza o raio ou a autonomia de segurança.")
    campos = ("id", "nome", "endereco", "lat", "lng", "padrao", "fase", "confianca_nivel", "prioridade",
              "regiao", "construtora")
    return Rota(
        modo=p.modo, paradas=[{k: x.get(k) for k in campos} for x in ordem], inicio=inicio, fim=fim,
        distancia_km=round(dist_km, 2), minutos_deslocamento=round(minutos),
        minutos_total=round(minutos + len(ordem) * config.MINUTOS_POR_PREDIO),
        links=links_google_maps(inicio, ordem, fim, c["travelmode"]) if ordem else [],
        caminho=caminho, avisos=avisos, candidatos=n_cand, roteador=nome_roteador)
