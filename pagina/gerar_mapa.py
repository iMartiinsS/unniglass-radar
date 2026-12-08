import json, collections, sys
S = "/tmp/claude-0/s/008039442073/scratchpad/"

def dp(pts, tol):
    if len(pts) < 3: return pts
    a, b = pts[0], pts[-1]
    dx, dy = b[0]-a[0], b[1]-a[1]; n = (dx*dx+dy*dy) ** .5 or 1e-12
    imax, dmax = 0, -1
    for i in range(1, len(pts)-1):
        p = pts[i]; d = abs(dy*(p[0]-a[0]) - dx*(p[1]-a[1])) / n
        if d > dmax: imax, dmax = i, d
    if dmax <= tol: return [a, b]
    return dp(pts[:imax+1], tol)[:-1] + dp(pts[imax:], tol)

def enc(pts):  # [lng,lat] -> flat delta ints at 1e5
    out, px, py = [], 0, 0
    for x, y in pts:
        X, Y = round(x*1e5), round(y*1e5); out += [X-px, Y-py]; px, py = X, Y
    return out

def juntar(linhas):
    """Encadeia segmentos que se tocam (mesma via) em linhas mais longas."""
    linhas = [list(map(tuple, l)) for l in linhas]
    ponta = collections.defaultdict(list)
    for i, l in enumerate(linhas):
        ponta[l[0]].append(i); ponta[l[-1]].append(i)
    usado, out = set(), []
    for i in range(len(linhas)):
        if i in usado: continue
        usado.add(i); cad = list(linhas[i])
        for lado in (1, 0):
            while True:
                fim = cad[-1] if lado else cad[0]
                prox = next((j for j in ponta[fim] if j not in usado), None)
                if prox is None: break
                usado.add(prox); l = linhas[prox]
                if l[0] != fim: l = l[::-1]
                cad = cad + l[1:] if lado else l[::-1][:-1] + cad
        out.append(cad)
    return out

base = {}
vias = json.load(open(S+"vias_art.json"))["features"]
por = collections.defaultdict(list)
for f in vias:
    g = f["geometry"]; cls = f["properties"]["dc_tipo_classificacao_viaria"]
    if not g: continue
    nome = f["properties"]["nm_logradouro_completo"] or ""
    ls = [g["coordinates"]] if g["type"] == "LineString" else g["coordinates"]
    for l in ls: por[(cls, nome)].append(l)
base["vias"] = []
for (cls, nome), ls in por.items():
    for l in juntar(ls):
        s = dp(l, 0.00012)
        if len(s) >= 2: base["vias"].append([1 if cls != "Arterial" else 0, enc(s)])
dist = json.load(open(S+"distrito.json"))["features"]
base["distritos"] = []
for f in dist:
    g = f["geometry"]; polys = [g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"]
    nome = f["properties"]["nm_distrito_municipal"].title()
    for poly in polys:
        s = dp(poly[0], 0.0004)
        cx = sum(p[0] for p in s)/len(s); cy = sum(p[1] for p in s)/len(s)
        base["distritos"].append([nome, enc(s), round(cx, 4), round(cy, 4)])
CORES = {"AZUL":"#0455a1","VERDE":"#007e5e","VERMELHA":"#ee372f","AMARELA":"#fff000","LILAS":"#9b3894","LILÁS":"#9b3894","PRATA":"#a0a5a7",
         "RUBI":"#ca016b","DIAMANTE":"#97a098","ESMERALDA":"#01a9a7","TURQUESA":"#049fc3","CORAL":"#f04e23","SAFIRA":"#133c8d","JADE":"#00b352"}
base["trilhos"] = []
for arq in ("linha_metro", "linha_trem"):
    for f in json.load(open(S+arq+".json"))["features"]:
        g = f["geometry"]
        if not g: continue
        cor = CORES.get((f["properties"].get("nm_linha_metro_trem") or "").upper(), "#555")
        ls = [g["coordinates"]] if g["type"] == "LineString" else g["coordinates"]
        for l in ls: base["trilhos"].append([cor, enc(dp(l, 0.00008))])
txt = json.dumps(base, separators=(",", ":"))
open(S+"art/basemap.json", "w").write(txt)
print(len(base["vias"]), "vias", len(base["distritos"]), "distritos", len(base["trilhos"]), "trilhos", round(len(txt)/1024), "KB")
