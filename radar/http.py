"""Cliente HTTP educado: respeita robots.txt, espaça requisições por site e guarda cache em disco."""
from __future__ import annotations

import hashlib
import logging
import time
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

import requests

import config

log = logging.getLogger(__name__)

_sessao = requests.Session()
_sessao.headers.update({"User-Agent": config.USER_AGENT, "Accept-Language": "pt-BR,pt;q=0.9"})
_ultimo: dict[str, float] = {}
_robots: dict[str, RobotFileParser | None] = {}


class Bloqueado(Exception):
    """URL proibida pelo robots.txt do site."""


def _permitido(url: str) -> bool:
    p = urlparse(url)
    base = f"{p.scheme}://{p.netloc}"
    if base not in _robots:
        rp = RobotFileParser()
        try:
            r = _sessao.get(base + "/robots.txt", timeout=20)
            rp.parse(r.text.splitlines() if r.ok else [])
            _robots[base] = rp
        except requests.RequestException:
            _robots[base] = None
    rp = _robots[base]
    return True if rp is None else rp.can_fetch(config.USER_AGENT, url)


def _esperar(host: str) -> None:
    falta = config.INTERVALO_POR_HOST_S - (time.monotonic() - _ultimo.get(host, 0))
    if falta > 0:
        time.sleep(falta)
    _ultimo[host] = time.monotonic()


def _arquivo_cache(url: str, params: dict | None):
    chave = url + ("?" + "&".join(f"{k}={v}" for k, v in sorted(params.items())) if params else "")
    return config.CACHE / (hashlib.sha1(chave.encode()).hexdigest() + ".bin")


def baixar(url: str, *, params: dict | None = None, cache_horas: float = 20,
           checar_robots: bool = True, timeout: int = 60) -> bytes | None:
    """Retorna o conteúdo, ou None se a página não existe (404). Usa cache em disco."""
    config.CACHE.mkdir(parents=True, exist_ok=True)
    arq = _arquivo_cache(url, params)
    if arq.exists() and time.time() - arq.stat().st_mtime < cache_horas * 3600:
        dado = arq.read_bytes()
        return None if dado == b"__404__" else dado
    if checar_robots and not _permitido(url):
        raise Bloqueado(url)
    host = urlparse(url).netloc
    for tentativa in range(4):
        _esperar(host)
        try:
            r = _sessao.get(url, params=params, timeout=timeout)
        except requests.RequestException as e:
            log.warning("falha de rede em %s (%s), tentativa %d", url, e, tentativa + 1)
            time.sleep(2 ** tentativa * 3)
            continue
        if r.status_code == 404:
            arq.write_bytes(b"__404__")
            return None
        if r.status_code in (429, 500, 502, 503, 504):
            time.sleep(2 ** tentativa * 5)
            continue
        r.raise_for_status()
        arq.write_bytes(r.content)
        return r.content
    raise RuntimeError(f"não consegui baixar {url}")


def texto(url: str, **kw) -> str | None:
    dado = baixar(url, **kw)
    return None if dado is None else dado.decode("utf-8", errors="replace")
