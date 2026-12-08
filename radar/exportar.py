"""Exporta Excel (uma aba por região + "Todas") e CSV ("Todas"; separador ';' para o Excel BR).
Só entram prédios Alto/Bom dentro da janela (ou já tocados pela equipe). Sem lat/lng: só endereço."""
from __future__ import annotations

import csv
import re
from pathlib import Path

import pandas as pd

import config
from radar import regioes

COLUNAS = {  # coluna do banco -> título na planilha
    "id": "id", "regiao": "Região", "bairro": "Bairro", "nome": "Nome", "endereco": "Endereço",
    "construtora": "Construtora", "padrao_txt": "Padrão", "fase": "Fase", "confianca_nivel": "Confiança",
    "origem": "Origem da confirmação", "data_prevista": "Data prevista", "data_habitese": "Pedido de habite-se",
    "area_txt": "Metragem (m²)", "preco_txt": "Preço a partir de", "status_campo": "Status de campo",
    "obs_campo": "Obs. de campo", "motivo": "Motivo", "alerta": "Alerta", "padrao_obs": "Obs. do padrão",
    "unidades": "Unidades", "sql_lote": "SQL (IPTU)", "fontes": "Fontes", "atualizado_em": "Atualizado em",
}
_ORDEM_FASE = {"Entregue": 0, "Entregando agora": 1, "Confirmar no local": 2, "Em obras": 3}


def _data_br(iso):
    return f"{iso[8:10]}/{iso[5:7]}/{iso[:4]}" if isinstance(iso, str) and len(iso) >= 10 else ""


def tabela(con, so_janela: bool = True) -> pd.DataFrame:
    filtro = ("WHERE padrao IN ('Alto','Bom') AND (na_janela=1 OR status_campo <> 'A visitar' "
              "OR fase_campo IS NOT NULL)") if so_janela else ""
    df = pd.read_sql_query(f"""
        SELECT p.*, (SELECT group_concat(DISTINCT url) FROM fontes f
                     WHERE f.predio_id=p.id AND f.url IS NOT NULL) AS fontes
        FROM predios p {filtro}""", con)
    if df.empty:
        return pd.DataFrame(columns=list(COLUNAS.values()))
    df["padrao_txt"] = df["padrao"].fillna("") + df["padrao_estimado"].map(lambda e: " (estimativa)" if e else "")
    df["area_txt"] = df.apply(lambda r: "" if pd.isna(r["area_max"]) else (
        f"{r['area_min']:.0f}–{r['area_max']:.0f}" if r["area_min"] and r["area_min"] != r["area_max"]
        else f"{r['area_max']:.0f}"), axis=1)
    df["preco_txt"] = df["preco_min"].map(lambda v: "" if pd.isna(v) else f"R$ {v:,.0f}".replace(",", "."))
    df["data_prevista"] = df["data_prevista"].map(lambda d: f"{d[5:7]}/{d[:4]}" if isinstance(d, str) and d else "")
    df["data_habitese"] = df["data_habitese"].map(_data_br)
    df["fontes"] = df["fontes"].fillna("").str.replace(",", " | ")
    df["regiao"] = df["regiao"].fillna(regioes.SEM_REGIAO)
    df["_o"] = list(zip(df["padrao"].map({"Alto": 0, "Bom": 1}), df["fase"].map(_ORDEM_FASE).fillna(9),
                        -df["confianca"].fillna(0)))
    df = df.sort_values(["_o", "regiao", "bairro"])
    return df[list(COLUNAS)].rename(columns=COLUNAS)


def _nome_aba(nome: str) -> str:
    return re.sub(r"[\\/*?:\[\]]", "-", nome)[:31]   # Excel não aceita / em nome de aba


def exportar(con, so_janela: bool = True, csv_path: Path | None = None,
             xlsx_path: Path | None = None) -> tuple[Path, Path, int]:
    csv_path, xlsx_path = Path(csv_path or config.EXPORT_CSV), Path(xlsx_path or config.EXPORT_XLSX)
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    df = tabela(con, so_janela)
    df.to_csv(csv_path, sep=";", index=False, encoding="utf-8-sig", quoting=csv.QUOTE_MINIMAL)
    ordem = list(regioes.listar(con)) + [regioes.SEM_REGIAO]
    with pd.ExcelWriter(xlsx_path, engine="openpyxl") as xl:
        df.to_excel(xl, sheet_name="Todas", index=False)
        for reg in ordem:
            parte = df[df["Região"] == reg]
            if len(parte) or reg != regioes.SEM_REGIAO:
                parte.to_excel(xl, sheet_name=_nome_aba(reg), index=False)
        for ws in xl.book.worksheets:
            ws.freeze_panes = "A2"
            for col in ws.columns:
                larg = max((len(str(c.value or "")) for c in col[:200]), default=8)
                ws.column_dimensions[col[0].column_letter].width = min(max(10, larg + 2), 60)
    return csv_path, xlsx_path, len(df)
