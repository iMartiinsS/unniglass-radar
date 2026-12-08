"""Configuração do radar. Ajuste aqui janela de datas, perfil, regiões iniciais e construtoras."""
import os
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
DADOS = RAIZ / "dados"
CACHE = DADOS / "cache"
# O banco fica em estado/ (versionado no repositório privado): a tarefa diária roda num contêiner novo
# e precisa do histórico da coleta. dados/ guarda só cache e exportações (fora do Git).
ESTADO = RAIZ / "estado"
BANCO = Path(os.environ["RADAR_BANCO"]) if os.environ.get("RADAR_BANCO") else ESTADO / "radar.sqlite"
EXPORT_CSV = DADOS / "predios.csv"
EXPORT_XLSX = DADOS / "predios.xlsx"

# ---------------------------------------------------------------- janela
MESES_ATRAS = 6          # entregas dos últimos 6 meses
MESES_FRENTE = 3         # e dos próximos 3

# Pedido de habite-se (Certificado de Conclusão) na Prefeitura
HABITESE_ENTREGANDO_MESES = 4   # pedido há até 4 meses  -> "Entregando agora"
HABITESE_JANELA_MESES = 9       # entre 4 e 9 meses       -> "Confirmar no local"; mais antigo -> fora

# ---------------------------------------------------------------- perfil
AREA_ALTO_M2 = 120       # Alto padrão: maior planta a partir de ~120 m²
AREA_BOM_M2 = 80          # Bom padrão: a partir de ~80 m² + suíte + varanda + vaga
AREA_STUDIO_M2 = 50       # menor planta abaixo disso + maior planta Alto/Bom = "torre mista"
# Só Prefeitura (sem planta): área construída total ÷ unidades. Inclui áreas comuns e garagem.
PREF_M2_UNID_ALTO = 200  # >= 200 m² construídos/unid. ≈ planta de 120 m²  -> Alto (estimativa)
PREF_M2_UNID_BOM = 140   # 140–200                                        -> Bom (estimativa); < 140 = compacto
UNIDADES_MINIMAS = 8     # ignora sobrados e prédios minúsculos

# Rótulo de confiança a partir da pontuação interna (0–100)
CONFIANCA_ALTA = 75
CONFIANCA_MEDIA = 50
PENALIDADE_ALERTA_GOOGLE = 25

# ---------------------------------------------------------------- regiões iniciais
# Só usadas para criar a tabela na primeira vez; depois edite pelo comando "regioes".
REGIOES_INICIAIS = {
    "Vila Mariana / Klabin": ["Vila Mariana", "Chácara Klabin", "Vila Clementino", "Paraíso", "Aclimação",
                              "Mirandópolis"],
    "Ipiranga": ["Ipiranga", "Alto do Ipiranga", "Vila Dom Pedro I", "Sacomã", "Cursino"],
    "Moema / Ibirapuera": ["Moema", "Indianópolis", "Ibirapuera"],
    "Brooklin / Campo Belo": ["Brooklin", "Campo Belo", "Vila Nova Conceição", "Vila Olímpia"],
    "Pinheiros / Vila Madalena": ["Pinheiros", "Vila Madalena", "Sumarezinho", "Perdizes",
                                  "Alto de Pinheiros", "Vila Ida", "Boaçava", "Pompéia"],
    "Jardins / Paulista": ["Jardim Paulista", "Cerqueira César", "Bela Vista", "Higienópolis"],
    "Mooca / Tatuapé": ["Mooca", "Tatuapé", "Vila Carrão"],
    "Butantã": ["Butantã", "Caxingui", "Morumbi"],
}
# Bairros acrescentados depois da criação do banco: aplicados uma única vez em bancos antigos
# (se você remover um deles depois, ele não volta).
REGIOES_ATUALIZACOES = {
    2: {"Vila Mariana / Klabin": ["Mirandópolis"],
        "Pinheiros / Vila Madalena": ["Alto de Pinheiros", "Vila Ida", "Boaçava", "Pompéia"],
        "Mooca / Tatuapé": ["Vila Carrão"],
        "Butantã": ["Caxingui", "Morumbi"]},
}
# Bairros do teste rápido
BAIRROS_TESTE = ["Vila Mariana", "Pinheiros", "Moema", "Ibirapuera", "Butantã"]

# ---------------------------------------------------------------- rede
USER_AGENT = "unniglass-radar/0.2 (coletor interno; python-requests)"
INTERVALO_POR_HOST_S = 2.0      # pausa mínima entre requisições ao mesmo site (Nominatim: máx. 1/s)
CACHE_HORAS_LISTAGEM = 20
CACHE_HORAS_DETALHE = 72
CACHE_HORAS_PREFEITURA = 24 * 7

CKAN_DATASET_AD = "https://dados.prefeitura.sp.gov.br/api/3/action/package_show?id=ad"
EXTRATOS_AD = 3
GEOSAMPA_WFS = "https://wfs.geosampa.prefeitura.sp.gov.br/geoserver/geoportal/wfs"

# Google Places (opcional): avaliações que mencionam obra baixam a confiança.
# Defina a variável de ambiente GOOGLE_PLACES_API_KEY para ativar.

# ---------------------------------------------------------------- construtoras
# Domínios oficiais. "aprovado": False até o Luigi conferir; só os aprovados são consultados
# (e cada domínio precisa estar liberado na rede do ambiente onde o script roda).
# "fonte" diz de onde veio o domínio.
CONSTRUTORAS = {
    "Lavvi":         {"dominio": "www.lavvi.com.br",            "fonte": "apto.vc", "aprovado": True},
    "Even":          {"dominio": "www.even.com.br",             "fonte": "apto.vc", "aprovado": True, "listagens": ["https://www.even.com.br/"]},
    "EZTEC":         {"dominio": "www.eztec.com.br",            "fonte": "apto.vc", "aprovado": True},
    "Lindenberg":    {"dominio": "lindenberg.com.br",           "fonte": "apto.vc", "aprovado": True},
    "Gafisa":        {"dominio": "www.gafisa.com.br", "fonte": "checagem 08/12: lista Vinci Moema, Invert Campo Belo", "aprovado": True, "listagens": ["https://www.gafisa.com.br/imoveis/todos"]},
    "Trisul":        {"dominio": "www.trisul-sa.com.br", "fonte": "checagem 08/12: lista Mirant Ibirapuera", "aprovado": True},
    "Mitre":         {"dominio": "www.mitrerealty.com.br",      "fonte": "apto.vc", "aprovado": True},
    "Cyrela":        {"dominio": "www.cyrela.com.br", "fonte": "checagem 08/12: lista LIS Moema", "aprovado": True},
    "Living":        {"dominio": "www.living.com.br",           "fonte": "REPROVADO 08/12: site não mostra Living Only Ipiranga nem The Edition", "aprovado": False},
    "Kallas":        {"dominio": "grupokallas.com.br",          "fonte": "REPROVADO 08/12: site não lista Now Residence", "aprovado": False},
    "Helbor":        {"dominio": "helbor.com.br",           "fonte": "apto.vc", "aprovado": True},
    "MAC":           {"dominio": "mac.com.br",              "fonte": "apto.vc", "aprovado": True},
    "Idea Zarvos":   {"dominio": "www.ideazarvos.com.br", "fonte": "checagem 08/12: lista Iperó 111", "aprovado": True},
    "Fibra Experts": {"dominio": "www.fibraexperts.com.br", "fonte": "checagem 08/12: lista Gaia Ibirapuera e Voga Paulista", "aprovado": True, "listagens": ["https://www.fibraexperts.com.br/portfolio", "https://www.fibraexperts.com.br/"]},
    "Setin":         {"dominio": "www.setin.com.br",            "fonte": "apto.vc", "aprovado": True},
    "SKR":           {"dominio": "skr.com.br", "fonte": "checagem 08/12: lista Ayya Jardins e Casa Ibirapuera", "aprovado": True},
    "Yuny":          {"dominio": "www.yuny.com.br",             "fonte": "apto.vc", "aprovado": True},
    "Exto":          {"dominio": "www.exto.com.br",             "fonte": "apto.vc", "aprovado": True},
    "Tegra":         {"dominio": "www.tegraincorporadora.com.br", "fonte": "apto.vc", "aprovado": True},
    "MPD":           {"dominio": "www.mpd.com.br",              "fonte": "apto.vc", "aprovado": True},
    "Mbigucci":      {"dominio": "mbigucci.com.br",         "fonte": "apto.vc", "aprovado": True},
    "Diálogo":       {"dominio": "www.dialogo.com.br",          "fonte": "apto.vc", "aprovado": True},
    "Gamaro":        {"dominio": "gamaro.com.br",               "fonte": "apto.vc", "aprovado": True},
}

# ---------------------------------------------------------------- Fase 2: app e rotas
# Raio, velocidade e ponto final são só o padrão; a tela deixa editar.
#   fim: "estacao" (metrô/CPTM mais próxima do último prédio) | "inicio" (volta ao ponto de partida)
#        | "ultimo" (termina no último prédio)
MODOS = {
    "a_pe":    {"nome": "A pé", "raio_km": 2, "travelmode": "walking", "vel_kmh": 4.5, "fim": "estacao",
                "max_paradas": 15, "fator_desvio": 1.3},
    "motinha": {"nome": "Motinha elétrica", "raio_km": 6, "travelmode": "bicycling", "vel_kmh": 20,
                "fim": "inicio", "max_paradas": 20, "fator_desvio": 1.35, "autonomia_km": 30},
    "carro":   {"nome": "Carro", "raio_km": 10, "travelmode": "driving", "vel_kmh": 20, "fim": "inicio",
                "max_paradas": 25, "fator_desvio": 1.4},
}
MINUTOS_POR_PREDIO = 5          # tempo de panfletagem somado ao deslocamento na estimativa
PARADAS_POR_LINK_MAPS = 9       # o Google Maps aceita poucas paradas por link
PENALIDADE_BOM = 0.15           # na escolha do próximo prédio, Bom "parece" 15% mais longe que Alto
FASES_ROTA = ("Entregue", "Entregando agora", "Confirmar no local")
# Roteador: "linha" (linha reta × fator de desvio, sem chave), "ors" (OpenRouteService, ORS_API_KEY)
# ou "google" (Google Routes API, GOOGLE_ROUTES_API_KEY). Escolha com a variável de ambiente ROTEADOR.
ROTEADOR_PADRAO = "linha"
ESTACOES_JSON = ESTADO / "estacoes.json"
