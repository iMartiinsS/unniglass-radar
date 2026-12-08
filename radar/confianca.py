"""Regra de negócio: fase, confiança e ORIGEM da confirmação.

Ordem de força (a primeira que valer decide):

| Evidência                                              | Fase               | Pontos | Origem      |
|--------------------------------------------------------|--------------------|--------|-------------|
| Equipe viu entregue na rua                             | Entregue           | 100    | equipe      |
| Equipe viu em obras na rua (vale mais que portal)      | Em obras           | 95     | equipe      |
| Site da construtora: entregue / concluída / pronto     | Entregue           | 90     | construtora |
| Certificado de Conclusão EMITIDO há até 4 meses        | Entregando agora   | 85     | Prefeitura  |
| Construtora: ≥95% de obra, entrega de chaves           | Entregando agora   | 75-85  | construtora |
| Habite-se pedido há até 4 meses                        | Entregando agora   | 70-85  | Prefeitura  |
| Site da construtora: em obras                          | Em obras           | 80     | construtora |
| Certificado emitido há 4-9 meses                       | Confirmar no local | 65     | Prefeitura  |
| Habite-se pedido há 4-9 meses                          | Confirmar no local | 60     | Prefeitura  |
| Portal diz entregue/pronto, data na janela             | Confirmar no local | 45-55  | portal      |
| Só data de portal na janela                            | Confirmar no local | 35-45  | portal      |
| Data de portal no futuro, fora da janela               | Em obras           | 30     | portal      |

Avaliação no Google falando de obra em andamento: -25 pontos e aviso (não vale contra a equipe).
Rótulo: Alta (>= 75), Média (50-74), Baixa (< 50).
Emissão do certificado sozinha NUNCA vira "Entregue" (sinal "prefeitura_cc_emitido"; hoje não há
fonte automática: a consulta de emissão no GeoSampa fica atrás de captcha/anti-robô).
"Entregue" só sai de equipe ou construtora. Portal sozinho nunca passa de "Confirmar no local".
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date

import config
from radar.util import somar_meses

_PORTAIS = ("myside", "aptovc", "planilha")


@dataclass
class Resultado:
    fase: str
    confianca: int
    nivel: str
    origem: str
    motivo: str
    na_janela: bool
    data_habitese: str | None = None
    data_emissao: str | None = None


def janela(hoje: date) -> tuple[str, str]:
    return (somar_meses(hoje, -config.MESES_ATRAS).isoformat(),
            somar_meses(hoje, config.MESES_FRENTE).isoformat())


def nivel(pontos: int) -> str:
    if pontos >= config.CONFIANCA_ALTA:
        return "Alta"
    return "Média" if pontos >= config.CONFIANCA_MEDIA else "Baixa"


def _meses_desde(iso: str, hoje: date) -> float:
    return (hoje - date.fromisoformat(iso[:10])).days / 30.44


def _mes_ano(iso: str) -> str:
    return f"{iso[5:7]}/{iso[:4]}"


def avaliar(fontes: list[dict], fase_campo: str | None = None, hoje: date | None = None,
            data_prevista: str | None = None, alerta: str | None = None) -> Resultado:
    hoje = hoje or date.today()
    ini, fim = janela(hoje)
    sinais = {f.get("sinal") for f in fontes}
    trecho = {f["sinal"]: (f.get("detalhe") or "")[:120] for f in fontes if f.get("sinal")}

    datas_portal = sorted({f["data_prevista"] for f in fontes
                           if f.get("tipo") in _PORTAIS and f.get("data_prevista")})
    data = data_prevista or (datas_portal[-1] if datas_portal else None)
    dentro = bool(data and ini <= data <= fim)
    portais_na_janela = {f["tipo"] for f in fontes if f.get("tipo") in ("myside", "aptovc")
                         and f.get("data_prevista") and ini <= f["data_prevista"] <= fim}

    pedidos = sorted(f["data_evento"] for f in fontes
                     if f.get("sinal") == "prefeitura_pedido_cc" and f.get("data_evento"))
    pedido = pedidos[-1] if pedidos else None
    idade = _meses_desde(pedido, hoje) if pedido else None
    habite_recente = idade is not None and idade <= config.HABITESE_ENTREGANDO_MESES
    habite_janela = idade is not None and config.HABITESE_ENTREGANDO_MESES < idade <= config.HABITESE_JANELA_MESES
    nota_habite = f"habite-se pedido em {_mes_ano(pedido)}" if pedido else ""

    emissoes = sorted(f["data_evento"] for f in fontes
                      if f.get("sinal") == "prefeitura_cc_emitido" and f.get("data_evento"))
    emissao = emissoes[-1] if emissoes else None
    idade_em = _meses_desde(emissao, hoje) if emissao else None

    alertas = [a for a in [alerta, trecho.get("alerta_obra")] if a]

    def r(fase, pts, origem, motivo, na_janela=True):
        if alertas and origem != "equipe":
            pts = max(0, pts - config.PENALIDADE_ALERTA_GOOGLE)
            motivo += f" · ALERTA: {alertas[0][:100]}"
        return Resultado(fase, pts, nivel(pts), origem, motivo, na_janela, pedido, emissao)

    # 1. Equipe na rua
    if fase_campo == "Entregue":
        return r("Entregue", 100, "equipe", "Equipe confirmou entrega na rua")
    if fase_campo == "Em obras":
        return r("Em obras", 95, "equipe", "Equipe viu em obras na rua")

    # 2. Construtora confirma entrega
    if "construtora_entregue" in sinais:
        return r("Entregue", 90, "construtora", f"Site da construtora: “{trecho['construtora_entregue']}”")

    # 2b. Certificado de Conclusão emitido (Prefeitura). Nunca vira "Entregue" sozinho.
    if idade_em is not None and idade_em <= config.HABITESE_ENTREGANDO_MESES:
        return r("Entregando agora", 85, "Prefeitura", f"Certificado de Conclusão emitido em {_mes_ano(emissao)}")

    construtora_obras = "construtora_em_obras" in sinais
    construtora_entregando = "construtora_entregando" in sinais

    # 3. Entregando agora: construtora ou habite-se recente
    if construtora_entregando or habite_recente:
        if construtora_obras and not construtora_entregando:
            return r("Confirmar no local", 50, "Prefeitura",
                     f"Conflito: {nota_habite}, mas o site da construtora ainda diz em obras")
        extras = []
        if construtora_entregando:
            extras.append(f"construtora: “{trecho['construtora_entregando']}”")
        if habite_recente:
            extras.append(nota_habite)
        if portais_na_janela:
            extras.append("data do portal na janela")
        pts = (75 if construtora_entregando else 70) + (10 if len(extras) >= 2 else 0)
        return r("Entregando agora", pts, "construtora" if construtora_entregando else "Prefeitura",
                 "; ".join(extras))

    # 4. Construtora diz em obras
    if construtora_obras:
        if habite_janela:
            return r("Confirmar no local", 45, "Prefeitura",
                     f"Conflito: {nota_habite}, mas o site da construtora ainda diz em obras")
        return r("Em obras", 80, "construtora", f"Site da construtora: “{trecho['construtora_em_obras']}”",
                 dentro)

    # 5. Certificado emitido ou pedido de 4 a 9 meses atrás
    if idade_em is not None and idade_em <= config.HABITESE_JANELA_MESES:
        return r("Confirmar no local", 65, "Prefeitura",
                 f"Certificado de Conclusão emitido em {_mes_ano(emissao)}, provavelmente já entregue")
    if habite_janela:
        return r("Confirmar no local", 60, "Prefeitura", f"{nota_habite}, provavelmente já entregue")

    # 6. Só portal
    portal_diz_pronto = bool(sinais & {"portal_entregue", "planilha_entregue"})
    if dentro:
        pts = (45 if portal_diz_pronto else 35) + (10 if len(portais_na_janela) >= 2 else 0)
        txt = "portal diz entregue/pronto" if portal_diz_pronto else "só data de portal"
        return r("Confirmar no local", pts, "portal",
                 f"{txt} ({_mes_ano(data)}); sem confirmação da construtora, Prefeitura ou equipe")
    if data and data > fim:
        return r("Em obras", 30, "portal", f"Entrega prevista para {_mes_ano(data)}, fora da janela", False)
    if data and data < ini:
        return r("Confirmar no local", 25, "portal", f"Entrega prevista para {_mes_ano(data)}, antes da janela",
                 False)
    if any(f.get("tipo") == "planilha" for f in fontes):
        return r("Confirmar no local", 30, "portal", "Só na planilha, sem data")
    return r("Confirmar no local", 20, "portal", "Sem data de entrega", False)
