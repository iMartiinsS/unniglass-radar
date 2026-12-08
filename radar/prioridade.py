"""Nota de PRIORIDADE DE VISITA (0 a 100): ordena listas e rotas mesmo quando tudo é "Confirmar no local".

    prioridade = fase (até 30) + confiança (até 15) + momento da entrega (até 25)
               + padrão (até 15) + unidades (até 15)

- Fase:      Entregando agora 30 · Entregue 25 · Confirmar no local 20 · Em obras 5
- Confiança: pontos de confiança (0-100) × 0,15
- Momento:   data de referência = emissão do certificado; senão data prevista de entrega;
             senão pedido de habite-se + 2 meses. Meses desde a entrega (m):
               0 ≤ m ≤ 3  → 25  (acabou de entregar: moradores chegando, sacadas abertas)
              -3 ≤ m < 0  → 18  (entrega nos próximos 3 meses)
               3 < m ≤ 6  → 14
               m > 6      → 5   (muita gente já fechou a sacada)
               m < -3     → 3   (ainda longe)
               sem data   → 8
- Padrão:    Alto 15 · Bom 9 (estimativa da Prefeitura: -3)
- Unidades:  unidades ÷ 10, até 15 (150+ unidades = 15). Sem dado: 5.
"""
from __future__ import annotations

from datetime import date

from radar.util import somar_meses

_FASE = {"Entregando agora": 30, "Entregue": 25, "Confirmar no local": 20, "Em obras": 5}


def data_referencia(data_emissao: str | None, data_prevista: str | None,
                    data_habitese: str | None) -> str | None:
    if data_emissao:
        return data_emissao[:10]
    if data_prevista:
        return data_prevista[:10]
    if data_habitese:
        return somar_meses(date.fromisoformat(data_habitese[:10]), 2).isoformat()
    return None


def pontos_momento(ref: str | None, hoje: date) -> int:
    if not ref:
        return 8
    m = (hoje - date.fromisoformat(ref)).days / 30.44
    if 0 <= m <= 3:
        return 25
    if -3 <= m < 0:
        return 18
    if 3 < m <= 6:
        return 14
    return 5 if m > 6 else 3


def calcular(fase: str | None, confianca: int | None, padrao: str | None, padrao_estimado: bool,
             unidades: int | None, data_emissao: str | None = None, data_prevista: str | None = None,
             data_habitese: str | None = None, hoje: date | None = None) -> int:
    hoje = hoje or date.today()
    p = _FASE.get(fase or "", 10)
    p += round((confianca or 0) * 0.15)
    p += pontos_momento(data_referencia(data_emissao, data_prevista, data_habitese), hoje)
    p += {"Alto": 15, "Bom": 9}.get(padrao or "", 0) - (3 if padrao_estimado and padrao else 0)
    p += min(15, round(unidades / 10)) if unidades else 5
    return max(0, min(100, int(p)))
