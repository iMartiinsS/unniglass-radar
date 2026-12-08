"""Regra de negócio: fase e confiança a partir das evidências.

Regra principal: "Entregue" SÓ quando a construtora (site oficial) ou a equipe na rua
confirmam. Data de portal sozinha nunca passa de "Confirmar no local".

| Evidência mais forte                               | Fase               | Confiança |
|----------------------------------------------------|--------------------|-----------|
| Equipe confirmou na rua                            | Entregue           | 100       |
| Site da construtora: entregue / concluída / pronto | Entregue           | 90        |
| Pedido de habite-se (Prefeitura) + outra evidência | Entregando agora   | 85        |
| Construtora: ≥95% de obra, entrega de chaves       | Entregando agora   | 75        |
| Pedido de habite-se na Prefeitura                  | Entregando agora   | 70        |
| Portal diz entregue/pronto, data na janela         | Confirmar no local | 45-55     |
| Só data de portal dentro da janela                 | Confirmar no local | 35-45     |
| Construtora em obras (<95%) / data futura distante | Em obras           | 20-30     |
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date

import config
from radar.util import somar_meses

_PORTAIS = ("myside", "aptovc")


@dataclass
class Resultado:
    fase: str
    confianca: int
    motivo: str
    na_janela: bool


def janela(hoje: date) -> tuple[str, str]:
    return (somar_meses(hoje, -config.MESES_ATRAS).isoformat(),
            somar_meses(hoje, config.MESES_FRENTE).isoformat())


def avaliar(fontes: list[dict], campo_confirmou: bool = False, hoje: date | None = None,
            data_prevista: str | None = None) -> Resultado:
    hoje = hoje or date.today()
    ini, fim = janela(hoje)
    sinais = {f.get("sinal") for f in fontes}
    tipos = {f.get("tipo") for f in fontes}
    datas_portal = sorted({f["data_prevista"] for f in fontes
                           if f.get("tipo") in _PORTAIS + ("planilha",) and f.get("data_prevista")})
    data = data_prevista or (datas_portal[-1] if datas_portal else None)
    dentro = bool(data and ini <= data <= fim)
    portais_na_janela = {f["tipo"] for f in fontes
                         if f.get("tipo") in _PORTAIS and f.get("data_prevista")
                         and ini <= f["data_prevista"] <= fim}
    habite = "prefeitura_pedido_cc" in sinais
    trecho = {f["sinal"]: f.get("detalhe") or "" for f in fontes if f.get("sinal")}

    if campo_confirmou:
        return Resultado("Entregue", 100, "Equipe confirmou na rua", True)
    if "construtora_entregue" in sinais:
        return Resultado("Entregue", 90, f"Site da construtora: “{trecho['construtora_entregue'][:120]}”", True)

    construtora_obras = "construtora_em_obras" in sinais
    construtora_entregando = "construtora_entregando" in sinais
    if construtora_entregando or habite:
        extras = []
        if construtora_entregando:
            extras.append("construtora indica entrega/obra quase pronta")
        if habite:
            extras.append("pedido de habite-se na Prefeitura")
        if portais_na_janela:
            extras.append("data do portal na janela")
        base = 75 if construtora_entregando else 70
        conf = 85 if len(extras) >= 2 else base
        if construtora_obras and not construtora_entregando:
            return Resultado("Confirmar no local", 50,
                             "Conflito: pedido de habite-se, mas site da construtora ainda diz em obras", True)
        return Resultado("Entregando agora", conf, "; ".join(extras), True)

    if construtora_obras:
        return Resultado("Em obras", 30, f"Site da construtora: “{trecho['construtora_em_obras'][:120]}”",
                         dentro)

    portal_diz_pronto = bool(sinais & {"portal_entregue", "planilha_entregue"})
    if dentro:
        conf = 45 if portal_diz_pronto else 35
        conf += 10 if len(portais_na_janela) >= 2 else 0
        txt = "portal diz entregue/pronto" if portal_diz_pronto else "só data de portal"
        return Resultado("Confirmar no local", conf,
                         f"{txt} ({data}); sem confirmação da construtora ou da Prefeitura", True)
    if data and data > fim:
        return Resultado("Em obras", 20, f"Entrega prevista para {data}, fora da janela", False)
    if data and data < ini:
        return Resultado("Confirmar no local", 25, f"Entrega prevista para {data}, antes da janela", False)
    if "planilha" in tipos or "planilha_entregue" in sinais:
        return Resultado("Confirmar no local", 30, "Só na planilha, sem data", True)
    return Resultado("Confirmar no local", 20, "Sem data de entrega", False)
