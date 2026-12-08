# Radar Unniglass

Acha prédios residenciais **novos** em São Paulo que estão sendo entregues agora (entrega de
chaves), para a equipe panfletar o envidraçamento de sacadas. Foco: entregas dos últimos 6 meses
e dos próximos 3.

## Perfil

| Padrão | Regra |
|---|---|
| **Alto** (prioridade 1) | maior planta ≥ ~120 m² |
| **Bom** (prioridade 2) | maior planta ≥ ~80 m², com suíte, varanda e vaga (se o portal não disser, fica "a confirmar") |
| Excluído | Minha Casa Minha Vida, HIS/HMP, compactos, maior planta < 80 m², ou sem suíte/vaga/varanda |
| Só Prefeitura | estimativa por área construída ÷ unidades: ≥ 200 Alto, 140–200 Bom, < 140 compacto (marcado "estimativa") |

## Fase, confiança e origem (`radar/confianca.py`)

"Entregue" só com confirmação da **construtora** (site oficial) ou da **equipe** na rua. Data de
portal sozinha nunca passa de "Confirmar no local". "Em obras" visto pela equipe vale mais que
qualquer portal. Cada prédio guarda a **origem** da confirmação (equipe / construtora / Prefeitura / portal).

| Evidência mais forte | Fase | Confiança | Origem |
|---|---|---|---|
| Equipe viu entregue | Entregue | Alta | equipe |
| Equipe viu em obras | Em obras | Alta | equipe |
| Site da construtora: entregue/concluída | Entregue | Alta | construtora |
| Construtora: ≥95% de obra / entrega de chaves | Entregando agora | Alta | construtora |
| Habite-se pedido há até 4 meses | Entregando agora | Média–Alta | Prefeitura |
| Site da construtora: em obras | Em obras | Alta | construtora |
| Habite-se pedido há 4–9 meses | Confirmar no local ("provavelmente já entregue") | Média | Prefeitura |
| Portal diz entregue/pronto | Confirmar no local | Baixa–Média | portal |
| Só data de portal | Confirmar no local | Baixa | portal |

Avaliação do Google falando de obra em andamento: baixa 25 pontos e aparece como alerta.

## Regiões

Cada região é um grupo de bairros (tabela no banco, editável). O bairro vem do endereço real
(Nominatim/OpenStreetMap), depois do distrito, depois do bairro informado pelo portal.

```bash
python rodar.py regioes
python rodar.py regioes add "Butantã" --bairros "Morumbi,Jardim Guedala"
python rodar.py regioes renomear "Butantã" "Butantã / Morumbi"
```

## Como rodar

```bash
pip install -r requirements.txt
python rodar.py coletar --teste                         # 5 bairros de teste
python rodar.py coletar --regiao "Brooklin / Campo Belo"
python rodar.py diario                                  # todas as regiões (agendador)
python rodar.py resumo                                  # prédios por fase e por região
python rodar.py listar --regiao "Butantã" --fase "Entregando agora"
python rodar.py campo 12 --status Panfletado --obs "zelador: Sr. João"
python rodar.py campo 12 --entregue | --em-obras | --alerta "texto"
python rodar.py planilha Unniglass_predios_campo_2026-12-08.xlsx --mostrar-colunas
python tests/test_regras.py
```

Saída: `dados/predios.xlsx` (uma aba por região + "Todas") e `dados/predios.csv` ("Todas").
Sem latitude/longitude nas planilhas: só endereço (as coordenadas ficam no banco para o mapa).

Agendar 1x por dia no Windows: `powershell -ExecutionPolicy Bypass -File .\agendar_windows.ps1`.

## Fontes

| Fonte | O que dá |
|---|---|
| Prefeitura: extrato do Sistema Aprova Digital (dados abertos SMUL) | pedidos de habite-se com SQL, uso, unidades e área; semestral e com atraso |
| GeoSampa (WFS `lote_cidadao`) | SQL → endereço e polígono do lote |
| MySide e apto.vc | nome, endereço, metragem, suítes/vagas/varanda, preço, construtora, data de entrega |
| Sites das construtoras (`config.CONSTRUTORAS`) | entregue / % de obra; só os domínios com `"aprovado": True` |
| Nominatim (OpenStreetMap) | bairro e distrito; 1 req/s no máximo, User-Agent identificado, cache de 90 dias |
| Google Places (opcional, `GOOGLE_PLACES_API_KEY`) | avaliações que falam de obra |

O cliente HTTP respeita o `robots.txt`, espera 2 s entre requisições ao mesmo site e guarda cache
em `dados/cache/`.
