# Radar Unniglass

Acha prédios residenciais de alto padrão em São Paulo que estão sendo entregues agora
(entrega de chaves), para a equipe panfletar o envidraçamento de sacadas.

Foco: entregas dos últimos 6 meses e dos próximos 3, unidades a partir de ~100 m²
(ajuste em `config.py`).

## Como rodar

```bash
pip install -r requirements.txt
python rodar.py diario                          # coleta, cruza, calcula e gera dados/predios.csv
python rodar.py listar --fase "Entregando agora"
python rodar.py campo 12 --status Panfletado --obs "zelador: Sr. João"
python rodar.py campo 12 --entregue             # equipe confirmou a entrega na rua
python rodar.py planilha minha.xlsx --mostrar-colunas   # confere o mapeamento antes de importar
python rodar.py planilha minha.xlsx
python -m pytest tests                          # ou: python tests/test_regras.py
```

Rodar 1x por dia no Windows: `powershell -ExecutionPolicy Bypass -File .\agendar_windows.ps1`.

## Fontes

| Fonte | O que dá | Como |
|---|---|---|
| **Prefeitura: Sistema Aprova Digital (SMUL)** | Pedidos de **Certificado de Conclusão (habite-se)** com SQL, uso (R2v = residencial vertical), unidades e área construída | Extrato semestral nos dados abertos: [dados.prefeitura.sp.gov.br/dataset/ad](https://dados.prefeitura.sp.gov.br/dataset/ad) (API CKAN `package_show?id=ad`) |
| **GeoSampa (WFS)** | SQL → endereço e polígono do lote fiscal | Camada `geoportal:lote_cidadao` filtrada por setor e quadra |
| **MySide** | Nome, endereço, coordenadas, metragens, preços, construtora, data de entrega | Listagem por bairro + schema.org (JSON-LD) da página do empreendimento |
| **apto.vc** | Idem, com status (Lançamento / Em obras / Pronto) e `ready` (entrega) | Listagem por bairro + `__NEXT_DATA__` da página |
| **Site da construtora** | "Obra concluída", "entregue", % de obra | Sitemap da construtora (cadastre em `config.CONSTRUTORAS`) ou URL manual |
| **Nominatim (OSM)** | Bairro a partir da coordenada | Geocodificação reversa, 1 req/s, cache de 90 dias |

O que **não** existe hoje em formato aberto: lista de habite-ses **emitidos** com data de
emissão. O GeoSampa mostra isso por SQL na aba *Pesquisar → Licenciamento*, mas não pela WFS
pública; o Diário Oficial publica despachos sem endereço estruturado. Por isso usamos o
**pedido** de habite-se (o extrato é semestral e sai com ~2 meses de atraso).

## Regra de fase e confiança (`radar/confianca.py`)

"Entregue" só com confirmação da **construtora** (site oficial) ou da **equipe na rua**.
Data de portal sozinha nunca passa de "Confirmar no local".

| Evidência mais forte | Fase | Confiança |
|---|---|---|
| Equipe confirmou na rua | Entregue | 100 |
| Site da construtora: entregue / concluída / pronto | Entregue | 90 |
| Pedido de habite-se + outra evidência | Entregando agora | 85 |
| Construtora: ≥95% de obra ou entrega de chaves | Entregando agora | 75 |
| Pedido de habite-se na Prefeitura | Entregando agora | 70 |
| Portal diz entregue/pronto, data na janela | Confirmar no local | 45–55 |
| Só data de portal na janela | Confirmar no local | 35–45 |
| Construtora em obras ou data fora da janela | Em obras | 20–30 |

O status de campo (A visitar / Panfletado / Falou com zelador / Contato do síndico / Sem acesso)
nunca é sobrescrito pelo script.

## Estrutura

```
config.py               bairros, janela, filtros, construtoras
rodar.py                linha de comando
radar/db.py             esquema SQLite (compatível com Postgres/Supabase)
radar/casamento.py      junta registros do mesmo prédio (SQL, lote, endereço, distância + nome)
radar/confianca.py      fase e confiança
radar/fontes/*.py       um coletor por fonte
radar/planilha.py       importação da planilha da equipe
radar/exportar.py       CSV (separador ';', abre no Excel)
```

O cliente HTTP respeita o `robots.txt`, espera 2 s entre requisições ao mesmo site e guarda
cache em `dados/cache/`.
