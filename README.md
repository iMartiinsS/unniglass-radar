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
| Torre mista | studios + plantas grandes (ex.: Green View, Lavvi): vale a maior planta, com "torre mista" na observação |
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
| Certificado de Conclusão **emitido** há até 4 meses | Entregando agora | Alta | Prefeitura |
| Habite-se pedido há até 4 meses | Entregando agora | Média–Alta | Prefeitura |
| Site da construtora: em obras | Em obras | Alta | construtora |
| Habite-se pedido há 4–9 meses | Confirmar no local ("provavelmente já entregue") | Média | Prefeitura |
| Portal diz entregue/pronto | Confirmar no local | Baixa–Média | portal |
| Só data de portal | Confirmar no local | Baixa | portal |

Avaliação do Google falando de obra em andamento: baixa 25 pontos e aparece como alerta.

**Emissão do certificado:** a regra existe (emissão sozinha nunca vira "Entregue"), mas hoje não há
fonte automática. Em 08/12/2026 a consulta por SQL no GeoSampa estava atrás de proteção anti-robô
com captcha, e as camadas públicas do WFS não trazem o Certificado de Conclusão. Não insistimos.

## Prioridade de visita (`radar/prioridade.py`)

Nota de 0 a 100 em todo prédio; listas, planilha e rotas vêm na ordem dela.

```
prioridade = fase (até 30) + confiança (até 15) + momento da entrega (até 25) + padrão (até 15) + unidades (até 15)
```

| Parte | Pontos |
|---|---|
| Fase | Entregando agora 30 · Entregue 25 · Confirmar no local 20 · Em obras 5 |
| Confiança | pontos de confiança (0–100) × 0,15 |
| Momento | data de referência = emissão do certificado; senão data prevista; senão pedido de habite-se + 2 meses. Entregue há 0–3 meses **25** · entrega nos próximos 3 meses 18 · há 3–6 meses 14 · há mais de 6 meses 5 (muita gente já fechou a sacada) · daqui a mais de 3 meses 3 · sem data 8 |
| Padrão | Alto 15 · Bom 9 (estimativa da Prefeitura: −3) |
| Unidades | unidades ÷ 10, no máximo 15 (mais unidades = mais sacadas); sem dado 5 |

## Regiões

Cada região é um grupo de bairros (tabela no banco, editável). O bairro vem do endereço real
(Nominatim/OpenStreetMap), depois do distrito, depois do bairro informado pelo portal.
Se o bairro não estiver em nenhuma região, o prédio vai para a **região mais próxima** (centro dos
prédios de cada região) com a marca "Região automática? sim" na planilha, para você revisar.
Nenhum prédio com coordenada fica "Sem região".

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

Banco: `estado/radar.sqlite` (versionado). Saída: `dados/predios.xlsx` (uma aba por região + "Todas") e `dados/predios.csv` ("Todas").
Sem latitude/longitude nas planilhas: só endereço (as coordenadas ficam no banco para o mapa).

Agendar 1x por dia no Windows: `powershell -ExecutionPolicy Bypass -File .\agendar_windows.ps1`.

## Página do celular (banco ao vivo)

Link: https://claude.ai/artifact/9JL5HDtpFB9i1VSSaVbSaY (código em `pagina/`).

- **Onde ficam os dados:** os prédios ficam no banco da página (`predios/<id>`), lidos ao abrir; a
  página mostra "Atualizado às HH:MM" (`meta/coleta`). O HTML só é republicado quando a página muda.
- **Campo é da equipe:** o que a equipe marca fica em `campo/<id>` (`status`, `fase_campo`, `obs`,
  `em`, `por`) e as regiões em `config/regioes`. É a fonte única: o motor lê antes de cada coleta e
  nunca escreve ali.
- **Já tem envidraçamento:** prioridade 0, sai das rotas e fica no mapa apagado.
- **Rotas:** links do Google Maps sem origem (o Maps usa o GPS do celular); a ordem parte do ponto
  escolhido (toque no mapa, estação ou "Estou perto deste prédio"), lembrado no aparelho.
- **Sem internet:** as marcações entram numa fila e sobem quando a conexão volta.

Sincronização (o que a tarefa diária das 06:40 faz):

```bash
# 1. db_query campo e config (as_file) ->
python rodar.py pagina ler-campo --campo campo.txt --regioes config.txt
# 2. coleta
python rodar.py diario
# 3. db_query predios, meta e config (as_file) ->
python rodar.py pagina ops --predios predios.txt --meta meta.txt --regioes config.txt --saida /tmp/ops
# 4. db_write de cada /tmp/ops/ops_NNN.json, em ordem; 5. commit de estado/
```

As operações comparam o SQLite com o banco: só vai o que mudou, com `ifVersion`. O banco de coleta
fica versionado em `estado/radar.sqlite`; o cache (`dados/`) não vai para o git.

Duplicata do mesmo prédio: `python rodar.py juntar 77 78` (o 78 é absorvido pelo 77).

## Fase 2: app de campo local (mapa e rota)

```bash
python rodar.py app                      # abre em http://localhost:8000 no computador
python rodar.py app --host 0.0.0.0       # celulares na mesma rede Wi-Fi: http://IP-DO-PC:8000
set RADAR_SENHA=uma-senha                # (Windows; opcional) o app pede a senha uma vez
python rodar.py rota --endereco "Rua Domingos de Morais, 2000" --modo a_pe --regiao Todas
```

- **Topo:** região ("Todas", "Perto de mim" pelo GPS, ou qualquer região) e contadores (a visitar,
  entregando agora, panfletados).
- **Mapa:** cor = fase (verde Entregue, azul Entregando agora, laranja Confirmar no local, cinza Em obras);
  círculo grande = Alto, pequeno = Bom; borda escura = já visitado. Filtros de fase, padrão e status.
- **Ficha do prédio:** botões de status (A visitar, Panfletado, Falou com zelador, Contato do síndico,
  Sem acesso), "Vi entregue" / "Vi em obras" (confirmação da equipe, vale mais que tudo) e observação.
  Grava no banco na hora e recalcula fase, confiança e prioridade.
- **Lista:** os mesmos prédios em ordem de prioridade.
- **Rota:** partida pelo GPS ou endereço digitado (Nominatim); entram prédios "A visitar" com fase
  Entregue, Entregando agora ou Confirmar no local, da região do topo e dentro do raio; filtro Só Alto.
  Se houver prédios demais, ficam os de maior prioridade. Ordem: vizinho mais próximo (Bom "parece" 15%
  mais longe, então Alto vem antes quando a distância é parecida) + melhoria 2-opt. Links do Google Maps
  (`api=1`, com `travelmode`) em trechos de até 9 paradas, desenho no mapa, distância e tempo.

| Modo | Raio | Google Maps | Termina | Velocidade |
|---|---|---|---|---|
| A pé | 2 km | walking | estação de metrô/CPTM mais próxima do último prédio | ~4,5 km/h |
| Motinha | 6 km | bicycling (prioriza ciclovia) | ponto de partida; autonomia da bateria limita ida e volta | ~20 km/h |
| Carro | 10 km | driving | ponto de partida (minimiza km) | ~20 km/h |

Raio e ponto final são editáveis na tela (padrões em `config.MODOS`). Tempo total = deslocamento +
5 min por prédio. Estações: camadas `estacao_metro` e `estacao_trem` do GeoSampa (212 estações em operação),
guardadas em `dados/estacoes.json`.

**Distâncias:** por padrão, linha reta × fator de desvio do modo (sem chave; o Google Maps do link
mostra a exata). Para distância/tempo reais e desenho pelas ruas, defina `ROTEADOR=ors` com
`ORS_API_KEY` (OpenRouteService, grátis com cadastro) ou `ROTEADOR=google` com `GOOGLE_ROUTES_API_KEY`.

**No celular, na rua (4G):** no computador que fica em casa, rode
`powershell -ExecutionPolicy Bypass -File .\celular_windows.ps1`. Ele instala as dependências, pede uma
senha (fica em `dados\senha.txt`), baixa o `cloudflared` oficial da Cloudflare e abre um túnel gratuito:
aparece um link `https://....trycloudflare.com` que abre de qualquer lugar, com HTTPS (o GPS funciona).
O computador precisa ficar ligado com a janela aberta, e o link muda cada vez que o script é aberto.
Para um link fixo: conta gratuita na Cloudflare + túnel com nome (ou hospedar o app num servidor junto
com o Supabase).

**GPS:** o navegador do celular só libera a localização em HTTPS (ou em localhost). Pelo IP da rede
local (sem túnel), use o endereço digitado.

O app usa só a biblioteca padrão do Python; o Leaflet (mapa) vem junto em `web/vendor/leaflet`
(licença BSD-2) e o fundo do mapa é do OpenStreetMap.

## Fontes

| Fonte | O que dá |
|---|---|
| Prefeitura: extrato do Sistema Aprova Digital (dados abertos SMUL) | pedidos de habite-se com SQL, uso, unidades e área; semestral e com atraso |
| GeoSampa (WFS `lote_cidadao`) | SQL → endereço e polígono do lote |
| MySide e apto.vc | nome, endereço, metragem, suítes/vagas/varanda, preço, construtora, data de entrega |
| Sites das construtoras (`config.CONSTRUTORAS`) | entregue / % de obra; só os domínios com `"aprovado": True`. A página só vale se a URL e o texto citarem o nome próprio do prédio (o bairro sozinho não basta: "Omni Ibirapuera" não é "Mirant Ibirapuera"). Página certa à mão: `manual_json {"url_construtora": ...}` |
| Nominatim (OpenStreetMap) | bairro e distrito; 1 req/s no máximo, User-Agent identificado, cache de 90 dias |
| Google Places (opcional, `GOOGLE_PLACES_API_KEY`) | avaliações que falam de obra |

O cliente HTTP respeita o `robots.txt`, espera 2 s entre requisições ao mesmo site e guarda cache
em `dados/cache/`.
