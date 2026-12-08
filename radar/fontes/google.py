"""Avaliações do Google (Places API, opcional) que falam de obra em andamento -> alerta.

Ativa só com a variável de ambiente GOOGLE_PLACES_API_KEY e o host places.googleapis.com
liberado na rede. Sem isso, o alerta pode ser lançado à mão:
    python rodar.py campo 12 --alerta "avaliação Google 11/2026: 'ainda em obra, tapume na frente'"

AINDA NÃO TESTADO contra a API real (não há chave neste ambiente).
"""
from __future__ import annotations

import logging
import os
import re
from datetime import date, datetime

import requests

import config
from radar.util import sem_acento

log = logging.getLogger(__name__)
URL = "https://places.googleapis.com/v1/places:searchText"
_OBRA = re.compile(r"\bem obras?\b|\bainda (?:esta )?em construcao\b|\bobra (?:em andamento|nao terminou|atrasad)|"
                   r"\btapume\b|\bbarulho de obra\b|\bnao (?:foi )?entregue\b", re.I)


def ativo() -> bool:
    return bool(os.environ.get("GOOGLE_PLACES_API_KEY"))


def alerta_obra(nome: str, endereco: str | None, meses: int = 6) -> str | None:
    chave = os.environ["GOOGLE_PLACES_API_KEY"]
    r = requests.post(URL, timeout=30, json={"textQuery": f"{nome} {endereco or ''} São Paulo",
                                             "languageCode": "pt-BR", "maxResultCount": 1},
                      headers={"X-Goog-Api-Key": chave,
                               "X-Goog-FieldMask": "places.displayName,places.reviews,places.googleMapsUri",
                               "User-Agent": config.USER_AGENT})
    r.raise_for_status()
    lugares = r.json().get("places") or []
    if not lugares:
        return None
    limite = date.today().toordinal() - meses * 30
    for av in lugares[0].get("reviews") or []:
        texto = ((av.get("originalText") or av.get("text") or {}).get("text") or "")
        quando = av.get("publishTime", "")[:10]
        if quando and datetime.fromisoformat(quando).toordinal() < limite:
            continue
        m = _OBRA.search(sem_acento(texto).lower())
        if m:
            return f"avaliação Google {quando[5:7]}/{quando[:4]}: “…{texto[max(0, m.start() - 40): m.end() + 40]}…”"
    return None


def coletar(con, gravar) -> int:
    if not ativo():
        log.info("Google: GOOGLE_PLACES_API_KEY não definida, pulando avaliações")
        return 0
    n = 0
    for p in con.execute("SELECT * FROM predios WHERE na_janela=1 AND padrao IN ('Alto','Bom') "
                         "AND nome IS NOT NULL AND fase <> 'Em obras'").fetchall():
        try:
            a = alerta_obra(p["nome"], p["endereco"])
        except requests.RequestException as e:
            log.warning("Google falhou para %s: %s", p["nome"], e)
            continue
        if a:
            f = gravar(con, "google", f"predio-{p['id']}", nome=p["nome"], sinal="alerta_obra", detalhe=a)
            con.execute("UPDATE fontes SET predio_id=? WHERE id=?", (p["id"], f))
            n += 1
    return n
