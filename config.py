"""Configuração do radar. Ajuste aqui bairros, janela de datas e limites."""
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
DADOS = RAIZ / "dados"
CACHE = DADOS / "cache"
BANCO = DADOS / "radar.sqlite"
EXPORT_CSV = DADOS / "predios.csv"

# Janela de interesse, em meses, em relação a hoje
MESES_ATRAS = 6
MESES_FRENTE = 3

# Metragem mínima da maior planta do prédio (m² privativos)
AREA_MINIMA_M2 = 100
# Para registros só da Prefeitura (sem metragem de planta): área construída total / unidades.
# A área construída inclui áreas comuns e garagem (~1,5 a 2x a privativa), então 150 ≈ 100 m² privativos.
AREA_CONSTRUIDA_POR_UNIDADE_MIN = 150
# Ignora prédios pequenos (sobrados, R2h)
UNIDADES_MINIMAS = 8

# Bairros de alto padrão (slug igual ao usado em apto.vc e MySide)
BAIRROS = [
    "jardim-paulista", "jardim-europa", "jardim-america", "cerqueira-cesar", "itaim-bibi",
    "vila-nova-conceicao", "vila-olimpia", "moema", "ibirapuera", "paraiso", "vila-mariana",
    "chacara-klabin", "aclimacao", "pinheiros", "alto-de-pinheiros", "vila-madalena",
    "perdizes", "pompeia", "higienopolis", "brooklin", "campo-belo", "chacara-santo-antonio",
    "santo-amaro", "morumbi", "panamby", "real-parque", "vila-leopoldina", "tatuape",
    "jardim-analia-franco", "santana", "butanta", "cidade-jardim",
]

# Rede
USER_AGENT = "Mozilla/5.0 (compatible; unniglass-radar/0.1; uso interno)"
INTERVALO_POR_HOST_S = 2.0      # pausa mínima entre requisições ao mesmo site
CACHE_HORAS_LISTAGEM = 20        # listagens: recoleta 1x por dia
CACHE_HORAS_DETALHE = 72         # página do empreendimento muda devagar
CACHE_HORAS_PREFEITURA = 24 * 7  # extratos semestrais mudam pouco

# Prefeitura: dataset CKAN do Sistema Aprova Digital (SMUL)
CKAN_DATASET_AD = "https://dados.prefeitura.sp.gov.br/api/3/action/package_show?id=ad"
# Quantos extratos semestrais mais recentes ler
EXTRATOS_AD = 3
GEOSAMPA_WFS = "https://wfs.geosampa.prefeitura.sp.gov.br/geoserver/geoportal/wfs"

# Sites de construtoras: domínio -> sitemap. O coletor procura a página do empreendimento
# pelo nome. Adicione conforme for vendo quem aparece. (Cada domínio precisa estar liberado
# na rede do ambiente onde o script roda.)
CONSTRUTORAS = {
    # "Cyrela": {"dominio": "www.cyrela.com.br", "sitemap": "https://www.cyrela.com.br/sitemap.xml"},
    # "EZTEC": {"dominio": "www.eztec.com.br", "sitemap": "https://www.eztec.com.br/sitemap.xml"},
}
