"""Prefeitura de SP: pedidos de Certificado de Conclusão (Habite-se) no Sistema Aprova Digital.

Fonte: dados abertos da SMUL, conjunto "Sistema Aprova Digital (AD)", extrato semestral
(https://dados.prefeitura.sp.gov.br/dataset/ad). Cada linha é um processo autuado, com SQL,
assunto, subcategoria de uso, unidades residenciais e área a construir.

O extrato registra o PEDIDO (data de autuação), não a emissão do certificado. Construtoras
só pedem o habite-se com a obra pronta, por isso é um sinal forte de "Entregando agora".
Limite: é semestral e sai com atraso (o 1º sem./2026 foi publicado em ago/2026).
"""
from __future__ import annotations

import io
import json
import logging
from datetime import date

import pandas as pd

import config
from radar import http
from radar import perfil
from radar.fontes import geosampa, nominatim
from radar.util import normalizar, somar_meses

log = logging.getLogger(__name__)

# Os extratos mudam o nome das colunas entre semestres; normalizamos para estes
_ALIAS = {
    "data_autuacao": "data_autuacao", "data_autuacao_": "data_autuacao",
    "subcategoria": "subcategoria", "subcategoria_concatenado": "subcategoria",
    "endereco": "endereco", "enderecos_concatenados": "endereco",
    "nomeinteressado": "interessado", "nome_interessado": "interessado",
}


def _col(c: str) -> str:
    c = normalizar(c).replace(" ", "_").strip("_")
    return _ALIAS.get(c, c)


def recursos_recentes() -> list[dict]:
    pacote = json.loads(http.baixar(config.CKAN_DATASET_AD, cache_horas=24, checar_robots=False))
    rec = [r for r in pacote["result"]["resources"]
           if "extrato" in (r.get("name") or "").lower()]
    rec.sort(key=lambda r: r.get("created") or "", reverse=True)
    return rec[:config.EXTRATOS_AD]


def ler_extrato(recurso: dict) -> pd.DataFrame:
    dado = http.baixar(recurso["url"], cache_horas=config.CACHE_HORAS_PREFEITURA,
                       checar_robots=False, timeout=300)
    if dado[:2] == b"PK":  # xlsx (mesmo quando o portal diz CSV)
        df = pd.read_excel(io.BytesIO(dado), dtype=str)
    else:
        for enc in ("utf-8-sig", "latin-1"):
            try:
                df = pd.read_csv(io.BytesIO(dado), sep=None, engine="python", dtype=str, encoding=enc)
                break
            except UnicodeDecodeError:
                continue
    df.columns = [_col(c) for c in df.columns]
    df["_fonte"] = recurso.get("name")
    return df


def _num(v) -> float | None:
    try:
        return float(str(v).replace(",", "."))
    except (TypeError, ValueError):
        return None


def pedidos_residenciais(hoje: date | None = None) -> pd.DataFrame:
    """Pedidos de habite-se de prédios residenciais verticais nos últimos 9 meses.
    Guarda também os de padrão estimado baixo: se um portal casar com o mesmo lote, a metragem
    real do portal decide; sozinhos eles ficam fora das listas."""
    hoje = hoje or date.today()
    desde = somar_meses(hoje, -config.HABITESE_JANELA_MESES)
    tabelas = []
    for r in recursos_recentes():
        try:
            tabelas.append(ler_extrato(r))
        except Exception as e:  # noqa: BLE001
            log.warning("não consegui ler %s: %s", r.get("name"), e)
    if not tabelas:
        return pd.DataFrame()
    df = pd.concat(tabelas, ignore_index=True)
    df = df[df["assunto"].str.contains("conclus", case=False, na=False)].copy()
    df["data"] = pd.to_datetime(df["data_autuacao"], errors="coerce").dt.date
    df = df[df["data"] >= desde]
    sub = df["subcategoria"].fillna("").str.upper()
    # R2v = residencial vertical; HMP/HIS ficam de fora (não é o público de alto padrão)
    df = df[sub.str.startswith("R2V")]
    df["unid"] = df["unidades_residenciais"].map(_num)
    df["area_c"] = df["area_construir"].map(_num)
    df = df[(df["unid"] >= config.UNIDADES_MINIMAS)]
    df["m2_por_unidade"] = df["area_c"] / df["unid"]
    return df[df["m2_por_unidade"].notna()].drop_duplicates("processo")


def coletar(con, gravar, hoje: date | None = None) -> int:
    df = pedidos_residenciais(hoje)
    log.info("Prefeitura: %d pedidos de habite-se residenciais (R2v) nos últimos %d meses",
             len(df), config.HABITESE_JANELA_MESES)
    n = 0
    for _, r in df.iterrows():
        lt = geosampa.lote(r["sql"]) or {}
        interessado = r.get("interessado") if isinstance(r.get("interessado"), str) else None
        m2 = round(r["m2_por_unidade"])
        pf = perfil.estimar_prefeitura(r["m2_por_unidade"])
        gravar(con, "prefeitura_ad", r["processo"],
               url="https://dados.prefeitura.sp.gov.br/dataset/ad",
               nome=None, endereco=lt.get("endereco") or (r.get("endereco") if isinstance(r.get("endereco"), str) else None)
               or nominatim.endereco(lt.get("lat"), lt.get("lng")),
               bairro=nominatim.bairro(lt.get("lat"), lt.get("lng"))
               or next((r.get(c) for c in ("distrito", "subprefeitura") if isinstance(r.get(c), str)), None),
               lat=lt.get("lat"), lng=lt.get("lng"), construtora=interessado,
               sinal="prefeitura_pedido_cc",
               detalhe=(f"Pedido de habite-se em {r['data'].strftime('%d/%m/%Y')} "
                        f"(processo {r['processo']}, {int(r['unid'])} unid., "
                        f"{int(r['area_c'])} m² construídos ≈ {m2} m²/unid.)"
                        + ("" if lt.get("preciso", True) else " · localização aproximada (quadra)")),
               sql_lote=r["sql"], unidades=int(r["unid"]), poligono_json=lt.get("poligono"),
               padrao=pf.padrao, padrao_estimado=True, padrao_obs=pf.obs, data_evento=str(r["data"]),
               dados_json={"processo": r["processo"], "data_autuacao": str(r["data"]),
                           "subprefeitura": r.get("subprefeitura"), "subcategoria": r.get("subcategoria"),
                           "pavimentos": r.get("pavimentos"), "extrato": r.get("_fonte"),
                           "m2_construido_por_unidade": m2})
        n += 1
    return n
