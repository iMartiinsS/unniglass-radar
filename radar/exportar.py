"""Exporta CSV (abre direto no Excel: separador ';' e UTF-8 com BOM)."""
from __future__ import annotations

import csv
from pathlib import Path

import config

# lat/lng ficam no banco (cruzamento entre fontes e mapa da Fase 2), mas fora do CSV
COLUNAS = ["id", "nome", "endereco", "bairro", "construtora", "area_min", "area_max",
           "preco_min", "preco_max", "fase", "data_prevista", "confianca", "motivo", "status_campo",
           "obs_campo", "sql_lote", "unidades", "fontes", "atualizado_em"]


def exportar(con, caminho: Path | None = None, so_janela: bool = True) -> tuple[Path, int]:
    caminho = Path(caminho or config.EXPORT_CSV)
    caminho.parent.mkdir(parents=True, exist_ok=True)
    filtro = "WHERE na_janela=1 OR status_campo <> 'A visitar'" if so_janela else ""
    linhas = con.execute(f"""
        SELECT p.*, (SELECT group_concat(DISTINCT url) FROM fontes f
                     WHERE f.predio_id=p.id AND f.url IS NOT NULL) AS fontes
        FROM predios p {filtro}
        ORDER BY CASE fase WHEN 'Entregue' THEN 0 WHEN 'Entregando agora' THEN 1
                 WHEN 'Confirmar no local' THEN 2 ELSE 3 END, confianca DESC, bairro, nome""").fetchall()
    with open(caminho, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh, delimiter=";")
        w.writerow(COLUNAS)
        for r in linhas:
            w.writerow([(r[c] or "").replace(",", " | ") if c == "fontes" else
                        (str(r[c]).replace(".", ",") if isinstance(r[c], float) else r[c])
                        for c in COLUNAS])
    return caminho, len(linhas)
