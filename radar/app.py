"""App web (Fase 2): mapa, filtros, contadores, status de campo e rota. Só biblioteca padrão.

    python rodar.py app                 # http://localhost:8000
    python rodar.py app --host 0.0.0.0  # para abrir no celular na mesma rede Wi-Fi

Variável RADAR_SENHA (opcional): se definida, o app pede a senha uma vez e manda em cada chamada.
O GPS do celular só funciona em HTTPS (ou localhost); pela rede local use o endereço digitado.
"""
from __future__ import annotations

import hmac
import json
import logging
import mimetypes
import os
import re
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import config
from radar import db, regioes, rotas
from radar.fontes import nominatim

log = logging.getLogger(__name__)
WEB = Path(__file__).resolve().parents[1] / "web"
_NA_LISTA = ("padrao IN ('Alto','Bom') AND (na_janela=1 OR status_campo <> 'A visitar' "
             "OR fase_campo IS NOT NULL)")
_CAMPOS = ("id", "nome", "endereco", "bairro", "regiao", "regiao_auto", "lat", "lng", "construtora",
           "area_min", "area_max", "preco_min", "unidades", "padrao", "padrao_estimado", "padrao_obs", "fase",
           "confianca_nivel", "origem", "motivo", "data_prevista", "data_habitese", "data_emissao",
           "prioridade", "status_campo", "fase_campo", "obs_campo", "alerta", "campo_atualizado_em")


def predios(con, q: dict) -> list[dict]:
    sql, args = f"SELECT * FROM predios WHERE {_NA_LISTA} AND lat IS NOT NULL", []
    for campo, chave in (("regiao", "regiao"), ("fase", "fase"), ("padrao", "padrao"),
                         ("status_campo", "status")):
        v = q.get(chave)
        if v and v not in ("Todas", "Todos", "Perto de mim"):
            sql += f" AND {campo}=?"
            args.append(v)
    sql += " ORDER BY prioridade DESC"
    out = []
    for r in con.execute(sql, args):
        d = {k: r[k] for k in _CAMPOS}
        d["fontes"] = [x[0] for x in con.execute(
            "SELECT DISTINCT url FROM fontes WHERE predio_id=? AND url IS NOT NULL", (r["id"],))]
        out.append(d)
    return out


def contadores(con) -> dict:
    out = {}
    for r in con.execute(f"""SELECT regiao,
            SUM(status_campo='A visitar') a_visitar, SUM(fase='Entregando agora') entregando,
            SUM(status_campo='Panfletado') panfletado, COUNT(*) total
            FROM predios WHERE {_NA_LISTA} GROUP BY regiao"""):
        out[r["regiao"] or regioes.SEM_REGIAO] = {k: r[k] or 0 for k in ("a_visitar", "entregando",
                                                                          "panfletado", "total")}
    return out


class Handler(BaseHTTPRequestHandler):
    server_version = "RadarUnniglass/0.3"

    # ------------------------------------------------------------- respostas
    def _json(self, dado, status=200):
        corpo = json.dumps(dado, ensure_ascii=False, default=str).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(corpo)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(corpo)

    def _arquivo(self, caminho: str):
        alvo = (WEB / (caminho.lstrip("/") or "index.html")).resolve()
        if WEB.resolve() not in alvo.parents and alvo != WEB.resolve() or not alvo.is_file():
            return self._json({"erro": "não encontrado"}, 404)
        corpo = alvo.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", (mimetypes.guess_type(alvo.name)[0] or "application/octet-stream")
                         + ("; charset=utf-8" if alvo.suffix in (".html", ".js", ".css") else ""))
        self.send_header("Content-Length", str(len(corpo)))
        self.end_headers()
        self.wfile.write(corpo)

    def _autorizado(self) -> bool:
        senha = os.environ.get("RADAR_SENHA")
        return not senha or hmac.compare_digest((self.headers.get("X-Senha") or "").encode(), senha.encode())

    def _corpo(self) -> dict:
        n = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(n) or b"{}") if n else {}

    def log_message(self, fmt, *args):  # menos barulho no terminal
        log.debug(fmt, *args)

    # ------------------------------------------------------------- rotas HTTP
    def do_GET(self):
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        if not u.path.startswith("/api/"):
            return self._arquivo(u.path)
        if not self._autorizado():
            return self._json({"erro": "senha"}, 401)
        con = db.conectar()
        try:
            if u.path == "/api/config":
                return self._json({"modos": config.MODOS, "regioes": list(regioes.listar(con)),
                                   "fases": db.FASES, "status": db.STATUS_CAMPO, "fases_campo": db.FASES_CAMPO,
                                   "minutos_por_predio": config.MINUTOS_POR_PREDIO})
            if u.path == "/api/predios":
                return self._json(predios(con, q))
            if u.path == "/api/contadores":
                return self._json(contadores(con))
            if u.path == "/api/geocodificar":
                return self._json(nominatim.buscar(q.get("q", "")))
            return self._json({"erro": "não encontrado"}, 404)
        finally:
            con.close()

    def do_POST(self):
        u = urlparse(self.path)
        if not self._autorizado():
            return self._json({"erro": "senha"}, 401)
        con = db.conectar()
        try:
            corpo = self._corpo()
            m = re.fullmatch(r"/api/predios/(\d+)/campo", u.path)
            if m:
                db.registrar_campo(con, int(m.group(1)), status=corpo.get("status") or None,
                                   obs=corpo.get("obs"), fase_campo=corpo.get("fase_campo") or None,
                                   quem=corpo.get("quem") or "app")
                # A equipe decide: recalcula fase/confiança/prioridade só deste prédio
                from radar import casamento
                casamento.consolidar(con, ids=[int(m.group(1))])  # bairro vem do cache
                con.commit()
                r = con.execute("SELECT * FROM predios WHERE id=?", (int(m.group(1)),)).fetchone()
                return self._json({k: r[k] for k in _CAMPOS})
            if u.path == "/api/rota":
                modo = corpo.get("modo") or "a_pe"
                if modo not in config.MODOS:
                    return self._json({"erro": f"modo inválido: {modo}"}, 400)
                num = lambda k: float(corpo[k]) if corpo.get(k) not in (None, "") else None  # noqa: E731
                p = rotas.Pedido(lat=float(corpo["lat"]), lng=float(corpo["lng"]), modo=modo,
                                 regiao=corpo.get("regiao"), raio_km=num("raio_km"), fim=corpo.get("fim") or None,
                                 so_alto=bool(corpo.get("so_alto")), autonomia_km=num("autonomia_km"),
                                 max_paradas=int(corpo["max_paradas"]) if corpo.get("max_paradas") else None)
                return self._json(asdict(rotas.montar(con, p)))
            return self._json({"erro": "não encontrado"}, 404)
        except (ValueError, KeyError) as e:
            return self._json({"erro": str(e)}, 400)
        finally:
            con.close()


def servir(host: str = "127.0.0.1", porta: int = 8000) -> None:
    srv = ThreadingHTTPServer((host, porta), Handler)
    print(f"Radar Unniglass no ar: http://{'localhost' if host in ('127.0.0.1', '0.0.0.0') else host}:{porta}"
          + ("  (na rede: use o IP deste computador)" if host == "0.0.0.0" else ""))
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
