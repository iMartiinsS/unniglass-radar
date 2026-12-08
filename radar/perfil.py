"""Perfil do prédio: Alto padrão, Bom padrão ou excluído (Baixo).

- Alto (prioridade 1): maior planta >= ~120 m².
- Bom  (prioridade 2): maior planta >= ~80 m², com suíte, varanda e vaga.
- Torre mista (studios + plantas grandes): vale a maior planta, com "torre mista" na observação.
- Excluído: Minha Casa Minha Vida, HIS/HMP, studios/compactos, maior planta < 80 m²
  (abaixo de ~70 m² sempre; entre 70 e 80 não chega no "Bom").
Quando o portal não diz se tem suíte/varanda/vaga, o prédio fica "Bom" com a observação
"a confirmar: ..." (não excluímos por falta de dado; só por dado negativo).
"""
from __future__ import annotations

import re
from dataclasses import dataclass

import config
from radar.util import sem_acento

ALTO, BOM, BAIXO = "Alto", "Bom", "Baixo"

_SOCIAL = re.compile(r"minha casa,? minha vida|\bmcmv\b|casa verde e amarela|\bhis\b|\bhmp\b|"
                     r"habitacao de interesse social|habitacao de mercado popular", re.I)
_VARANDA = re.compile(r"varanda|terraco|sacada|balcao gourmet", re.I)


@dataclass
class Perfil:
    padrao: str | None       # Alto / Bom / Baixo / None (sem dado)
    estimado: bool
    obs: str


def _max_num(txt: str, padrao_unidade: str) -> int | None:
    """'1 a 3 suítes' -> 3 ; 'sem suítes' -> 0 ; não menciona -> None."""
    t = sem_acento(txt or "").lower()
    nums = [int(n) for n in re.findall(rf"(\d+)\s*(?:a\s*\d+\s*)?{padrao_unidade}", t)]
    nums += [int(n) for n in re.findall(rf"\d+\s*a\s*(\d+)\s*{padrao_unidade}", t)]
    if nums:  # um número positivo vence um "sem" solto (que pode ser de outro prédio citado)
        return max(nums)
    return 0 if re.search(rf"\bsem {padrao_unidade}", t) else None


def suites(txt: str) -> int | None:
    return _max_num(txt, "suite")


def vagas(txt: str) -> int | None:
    return _max_num(txt, "vaga")


def tem_varanda(txt: str) -> bool | None:
    t = sem_acento(txt or "").lower()
    if re.search(r"(?<!sem )(varanda|sacada|terraco|balcao gourmet)", t):
        return True
    return False if re.search(r"sem (varanda|sacada|terraco)", t) else None


def eh_social(txt: str) -> bool:
    return bool(_SOCIAL.search(sem_acento(txt or "")))


def classificar(area_max: float | None, n_suites: int | None = None, n_vagas: int | None = None,
                varanda: bool | None = None, social: bool = False, area_min: float | None = None) -> Perfil:
    """Classifica pela MAIOR planta. Se a menor for studio/compacto, marca "torre mista"."""
    pf = _classificar(area_max, n_suites, n_vagas, varanda, social)
    if pf.padrao in (ALTO, BOM) and area_min is not None and area_min < config.AREA_STUDIO_M2:
        pf.obs += f"; torre mista (studios/compactos de {area_min:.0f} m² + plantas grandes)"
    return pf


def _classificar(area_max, n_suites, n_vagas, varanda, social) -> Perfil:
    if social:
        return Perfil(BAIXO, False, "MCMV/HIS/HMP")
    if area_max is None:
        return Perfil(None, False, "sem metragem")
    if area_max >= config.AREA_ALTO_M2:
        return Perfil(ALTO, False, f"maior planta {area_max:.0f} m²")
    if area_max < config.AREA_BOM_M2:
        return Perfil(BAIXO, False, f"maior planta {area_max:.0f} m² (compacto)")
    faltando, negativo = [], []
    for nome, v in (("suíte", n_suites), ("vaga", n_vagas), ("varanda", varanda)):
        if v is None:
            faltando.append(nome)
        elif not v:
            negativo.append(nome)
    if negativo:
        return Perfil(BAIXO, False, f"{area_max:.0f} m² mas sem {', '.join(negativo)}")
    obs = f"maior planta {area_max:.0f} m²"
    if faltando:
        obs += f"; a confirmar: {', '.join(faltando)}"
    return Perfil(BOM, False, obs)


def estimar_prefeitura(m2_construido_por_unidade: float) -> Perfil:
    """Só Prefeitura: área construída ÷ unidades (inclui áreas comuns e garagem)."""
    m2 = m2_construido_por_unidade
    if m2 >= config.PREF_M2_UNID_ALTO:
        return Perfil(ALTO, True, f"estimativa: {m2:.0f} m² construídos/unid.")
    if m2 >= config.PREF_M2_UNID_BOM:
        return Perfil(BOM, True, f"estimativa: {m2:.0f} m² construídos/unid.")
    return Perfil(BAIXO, True, f"estimativa: {m2:.0f} m² construídos/unid. (provável compacto)")
