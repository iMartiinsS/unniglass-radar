"""Configuração do radar. Ajuste aqui janela de datas, perfil, regiões iniciais e construtoras."""
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
DADOS = RAIZ / "dados"
CACHE = DADOS / "cache"
BANCO = DADOS / "radar.sqlite"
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
AREA_BOM_M2 = 80         # Bom padrão: a partir de ~80 m² + suíte + varanda + vaga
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
    "Vila Mariana / Klabin": ["Vila Mariana", "Chácara Klabin", "Vila Clementino", "Paraíso", "Aclimação"],
    "Ipiranga": ["Ipiranga", "Alto do Ipiranga", "Vila Dom Pedro I", "Sacomã", "Cursino"],
    "Moema / Ibirapuera": ["Moema", "Indianópolis", "Ibirapuera"],
    "Brooklin / Campo Belo": ["Brooklin", "Campo Belo", "Vila Nova Conceição", "Vila Olímpia"],
    "Pinheiros / Vila Madalena": ["Pinheiros", "Vila Madalena", "Sumarezinho", "Perdizes"],
    "Jardins / Paulista": ["Jardim Paulista", "Cerqueira César", "Bela Vista", "Higienópolis"],
    "Mooca / Tatuapé": ["Mooca", "Tatuapé"],
    "Butantã": ["Butantã"],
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
    "Lavvi":         {"dominio": "www.lavvi.com.br",            "fonte": "apto.vc", "aprovado": False},
    "Even":          {"dominio": "www.even.com.br",             "fonte": "apto.vc", "aprovado": False},
    "EZTEC":         {"dominio": "www.eztec.com.br",            "fonte": "apto.vc", "aprovado": False},
    "Lindenberg":    {"dominio": "lindenberg.com.br",           "fonte": "apto.vc", "aprovado": False},
    "Gafisa":        {"dominio": "www.gafisa.com.br",           "fonte": "política de privacidade da Gafisa", "aprovado": False},
    "Trisul":        {"dominio": "trisul-sa.com.br",            "fonte": "Yahoo Finance / StockAnalysis", "aprovado": False},
    "Mitre":         {"dominio": "www.mitrerealty.com.br",      "fonte": "apto.vc", "aprovado": False},
    "Cyrela":        {"dominio": "www.cyrela.com.br",           "fonte": "Reclame Aqui / registro do domínio", "aprovado": False},
    "Living":        {"dominio": "www.living.com.br",           "fonte": "NÃO VERIFICADO (marca da Cyrela)", "aprovado": False},
    "Kallas":        {"dominio": "grupokallas.com.br",          "fonte": "apto.vc", "aprovado": False},
    "Helbor":        {"dominio": "www.helbor.com.br",           "fonte": "apto.vc", "aprovado": False},
    "MAC":           {"dominio": "www.mac.com.br",              "fonte": "apto.vc", "aprovado": False},
    "Idea Zarvos":   {"dominio": "www.ideazarvos.com.br",       "fonte": "ZoomInfo", "aprovado": False},
    "Fibra Experts": {"dominio": "www.fibraexperts.com.br",     "fonte": "comunicado à imprensa (PR Newswire)", "aprovado": False},
    "Setin":         {"dominio": "www.setin.com.br",            "fonte": "apto.vc", "aprovado": False},
    "SKR":           {"dominio": "skr.com.br",                  "fonte": "diretório Ampliz", "aprovado": False},
    "Yuny":          {"dominio": "www.yuny.com.br",             "fonte": "apto.vc", "aprovado": False},
    "Exto":          {"dominio": "www.exto.com.br",             "fonte": "apto.vc", "aprovado": False},
    "Tegra":         {"dominio": "www.tegraincorporadora.com.br", "fonte": "apto.vc", "aprovado": False},
    "MPD":           {"dominio": "www.mpd.com.br",              "fonte": "apto.vc", "aprovado": False},
    "Mbigucci":      {"dominio": "www.mbigucci.com.br",         "fonte": "apto.vc", "aprovado": False},
    "Diálogo":       {"dominio": "www.dialogo.com.br",          "fonte": "apto.vc", "aprovado": False},
    "Gamaro":        {"dominio": "gamaro.com.br",               "fonte": "apto.vc", "aprovado": False},
}
