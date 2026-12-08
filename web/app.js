/* Radar Unniglass – app de campo (mapa, lista, status e rota). Sem build: JS puro + Leaflet. */
"use strict";

const CORES = { "Entregue": "#1e8e3e", "Entregando agora": "#1a73e8", "Confirmar no local": "#e8710a", "Em obras": "#7a8691" };
const SP = [-23.5733, -46.6417];
const $ = (s) => document.querySelector(s);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const km = (m) => (m / 1000).toFixed(1).replace(".", ",");

const estado = { cfg: null, predios: [], gps: null, partida: null, camadas: null, rota: null, marcadores: {} };

// ------------------------------------------------------------------ API
async function api(caminho, corpo) {
  const op = { headers: { "Content-Type": "application/json", "X-Senha": localStorage.getItem("senha") || "" } };
  if (corpo !== undefined) { op.method = "POST"; op.body = JSON.stringify(corpo); }
  const r = await fetch(caminho, op);
  if (r.status === 401) {
    const dlg = $("#dlg-senha");
    dlg.showModal();
    await new Promise((ok) => dlg.addEventListener("close", ok, { once: true }));
    localStorage.setItem("senha", $("#senha").value);
    return api(caminho, corpo);
  }
  const j = await r.json();
  if (!r.ok) throw new Error(j.erro || r.statusText);
  return j;
}

// ------------------------------------------------------------------ distância
function distM(a, b) {
  const R = 6371000, rad = Math.PI / 180;
  const dLat = (b.lat - a.lat) * rad, dLng = (b.lng - a.lng) * rad;
  const h = Math.sin(dLat / 2) ** 2 + Math.cos(a.lat * rad) * Math.cos(b.lat * rad) * Math.sin(dLng / 2) ** 2;
  return 2 * R * Math.asin(Math.sqrt(h));
}

// ------------------------------------------------------------------ mapa
const mapa = L.map("mapa", { zoomControl: false }).setView(SP, 12);
L.control.zoom({ position: "topright" }).addTo(mapa);
L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
  maxZoom: 19, attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
}).addTo(mapa);
estado.camadas = L.layerGroup().addTo(mapa);
const camadaRota = L.layerGroup().addTo(mapa);
const legenda = L.control({ position: "topleft" });
legenda.onAdd = () => {
  const d = L.DomUtil.create("div", "legenda");
  d.innerHTML = Object.entries(CORES).map(([f, c]) => `<div><i style="background:${c}"></i>${f}</div>`).join("") +
    "<div>grande = Alto · pequeno = Bom</div>";
  return d;
};
legenda.addTo(mapa);

// ------------------------------------------------------------------ cartão do prédio
function cartao(p) {
  const fase = p.fase || "";
  const tags = [
    `<span class="tag prio" title="Prioridade de visita">★ ${p.prioridade ?? "–"}</span>`,
    `<span class="tag ${p.padrao === "Alto" ? "alto" : ""}">${esc(p.padrao)}${p.padrao_estimado ? " (estim.)" : ""}</span>`,
    `<span class="tag fase-${esc(fase.split(" ")[0])}">${esc(fase)}</span>`,
    `<span class="tag">Confiança ${esc(p.confianca_nivel)} · ${esc(p.origem)}</span>`,
  ].join("");
  const metragem = p.area_max ? (p.area_min && p.area_min !== p.area_max ? `${Math.round(p.area_min)}–${Math.round(p.area_max)} m²` : `${Math.round(p.area_max)} m²`) : "";
  const datas = [
    p.data_prevista && `entrega ${p.data_prevista.slice(5, 7)}/${p.data_prevista.slice(0, 4)}`,
    p.data_habitese && `habite-se pedido ${p.data_habitese.slice(5, 7)}/${p.data_habitese.slice(0, 4)}`,
    p.data_emissao && `certificado emitido ${p.data_emissao.slice(5, 7)}/${p.data_emissao.slice(0, 4)}`,
  ].filter(Boolean).join(" · ");
  const botoes = estado.cfg.status.map((s) =>
    `<button data-id="${p.id}" data-status="${esc(s)}" class="${s === p.status_campo ? "atual" : ""}">${esc(s)}</button>`).join("");
  const fasesCampo = estado.cfg.fases_campo.map((f) =>
    `<button data-id="${p.id}" data-fase="${esc(f)}" class="fase-campo ${f === p.fase_campo ? "atual" : ""}">Vi ${f === "Entregue" ? "entregue" : "em obras"}</button>`).join("");
  return `<div class="cartao">
    <h3>${esc(p.nome || "(sem nome – só Prefeitura)")}</h3>
    <div class="meta">${esc(p.endereco)} · ${esc(p.bairro)} · ${esc(p.regiao)}${p.regiao_auto ? " (região automática)" : ""}</div>
    <div class="etiquetas">${tags}</div>
    <div class="meta">${esc([p.construtora, metragem, p.unidades && p.unidades + " unid.", datas].filter(Boolean).join(" · "))}</div>
    <div class="meta">${esc(p.motivo)}</div>
    ${p.alerta ? `<div class="alerta">⚠ ${esc(p.alerta)}</div>` : ""}
    ${p.padrao_obs && p.padrao_obs.includes("torre mista") ? `<div class="meta">Torre mista</div>` : ""}
    <div class="botoes-status">${botoes}${fasesCampo}</div>
    <input class="obs" data-id="${p.id}" placeholder="Obs. (zelador, síndico…)" value="${esc(p.obs_campo || "")}">
    <div class="meta"><a href="https://www.google.com/maps/dir/?api=1&destination=${p.lat},${p.lng}" target="_blank" rel="noopener">Abrir no Google Maps</a>
    ${p.campo_atualizado_em ? ` · campo atualizado ${esc(p.campo_atualizado_em.slice(0, 16).replace("T", " "))}` : ""}</div>
  </div>`;
}

// Ficha do prédio: sobe de baixo (no celular um popup cobriria o mapa todo)
function abrirFicha(id) {
  const p = estado.predios.find((x) => x.id === id);
  if (!p) return;
  estado.fichaId = id;
  $("#ficha-conteudo").innerHTML = cartao(p);
  $("#ficha").hidden = false;
  $("#ficha").scrollTop = 0;
}
function fecharFicha() { $("#ficha").hidden = true; estado.fichaId = null; }
$("#ficha .fechar").addEventListener("click", fecharFicha);
mapa.on("click", fecharFicha);

// Cliques nos botões de status (popup do mapa e lista usam o mesmo cartão)
document.addEventListener("click", async (ev) => {
  const b = ev.target.closest("button[data-id]");
  if (!b) return;
  const id = Number(b.dataset.id);
  const obs = document.querySelector(`.obs[data-id="${id}"]`)?.value;
  const corpo = { obs, quem: "app" };
  if (b.dataset.status) corpo.status = b.dataset.status;
  if (b.dataset.fase) {
    if (!confirm(`Confirmar: a equipe viu este prédio ${b.dataset.fase === "Entregue" ? "ENTREGUE" : "EM OBRAS"}?`)) return;
    corpo.fase_campo = b.dataset.fase;
  }
  b.disabled = true;
  try {
    const novo = await api(`/api/predios/${id}/campo`, corpo);
    const i = estado.predios.findIndex((x) => x.id === id);
    if (i >= 0) estado.predios[i] = { ...estado.predios[i], ...novo };
    desenhar();
    if (estado.fichaId === id) abrirFicha(id);
    carregarContadores();
  } catch (e) { alert("Não salvou: " + e.message); } finally { b.disabled = false; }
});

// ------------------------------------------------------------------ dados e filtros
function filtros() {
  const regiao = $("#regiao").value;
  return { regiao, fase: $("#f-fase").value, padrao: $("#f-padrao").value, status: $("#f-status").value };
}

async function carregar() {
  const f = filtros();
  const q = new URLSearchParams(Object.entries(f).filter(([, v]) => v));
  estado.predios = await api("/api/predios?" + q);
  desenhar(true);
}

function visiveis() {
  let ps = estado.predios;
  if ($("#regiao").value === "Perto de mim" && estado.gps) {
    const raio = Number($("#raio").value || estado.cfg.modos[modo()].raio_km) * 1000;
    ps = ps.filter((p) => distM(estado.gps, p) <= raio);
  }
  return ps;
}

function desenhar(enquadrar = false) {
  const ps = visiveis();
  estado.camadas.clearLayers();
  estado.marcadores = {};
  for (const p of ps) {
    const m = L.circleMarker([p.lat, p.lng], {
      bubblingMouseEvents: false, radius: p.padrao === "Alto" ? 9 : 6, color: p.status_campo === "A visitar" ? "#fff" : "#222",
      weight: p.status_campo === "A visitar" ? 2 : 3, fillColor: CORES[p.fase] || "#999", fillOpacity: .9,
    }).on("click", () => abrirFicha(p.id));
    m.addTo(estado.camadas);
    estado.marcadores[p.id] = m;
  }
  if (estado.gps) L.circleMarker([estado.gps.lat, estado.gps.lng], { radius: 7, color: "#fff", weight: 3, fillColor: "#d93025", fillOpacity: 1 }).bindTooltip("Você").addTo(estado.camadas);
  if (enquadrar && ps.length) mapa.fitBounds(L.latLngBounds(ps.map((p) => [p.lat, p.lng])).pad(0.15));
  $("#lista").innerHTML = ps.length
    ? ps.map(cartao).join("")
    : `<div class="cartao">Nenhum prédio com esses filtros.</div>`;
}

async function carregarContadores() {
  const c = await api("/api/contadores");
  const reg = $("#regiao").value;
  let t = { a_visitar: 0, entregando: 0, panfletado: 0, total: 0 };
  if (reg && c[reg]) t = c[reg];
  else for (const v of Object.values(c)) for (const k in t) t[k] += v[k];
  const onde = reg && c[reg] ? reg : "Todas as regiões";
  $("#contadores").innerHTML = `<span>${esc(onde)}</span><span><b>${t.a_visitar}</b> a visitar</span>` +
    `<span><b>${t.entregando}</b> entregando agora</span><span><b>${t.panfletado}</b> panfletados</span><span>${t.total} no total</span>`;
}

// ------------------------------------------------------------------ GPS e endereço
function pegarGPS() {
  return new Promise((ok, erro) => {
    if (!navigator.geolocation) return erro(new Error("Este navegador não tem GPS."));
    navigator.geolocation.getCurrentPosition(
      (pos) => ok({ lat: pos.coords.latitude, lng: pos.coords.longitude }),
      (e) => erro(new Error(location.protocol !== "https:" && location.hostname !== "localhost"
        ? "O GPS só funciona com https. Digite o endereço de partida." : e.message)),
      { enableHighAccuracy: true, timeout: 15000, maximumAge: 60000 });
  });
}

function definirPartida(p, rotulo) {
  estado.partida = p;
  $("#partida").textContent = "Partida: " + rotulo;
  $("#sugestoes").innerHTML = "";
}

let esperaBusca;
$("#endereco").addEventListener("input", (ev) => {
  clearTimeout(esperaBusca);
  const q = ev.target.value.trim();
  if (q.length < 5) return;
  esperaBusca = setTimeout(async () => {   // pausa: Nominatim aceita no máx. 1 busca/s
    const rs = await api("/api/geocodificar?q=" + encodeURIComponent(q));
    $("#sugestoes").innerHTML = rs.length
      ? rs.map((r, i) => `<button type="button" data-i="${i}">${esc(r.rotulo)}</button>`).join("")
      : `<p class="dica">Nenhum endereço encontrado em São Paulo.</p>`;
    $("#sugestoes").querySelectorAll("button").forEach((b) =>
      b.addEventListener("click", () => definirPartida(rs[b.dataset.i], rs[b.dataset.i].rotulo)));
  }, 900);
});

$("#btn-gps").addEventListener("click", async () => {
  try {
    estado.gps = await pegarGPS();
    definirPartida(estado.gps, "minha localização (GPS)");
    desenhar();
  } catch (e) { alert(e.message); }
});

// ------------------------------------------------------------------ rota
const modo = () => document.querySelector('input[name="modo"]:checked').value;

function aplicarModo() {
  const m = estado.cfg.modos[modo()];
  $("#raio").value = m.raio_km;
  $("#fim").value = m.fim;
  $("#lbl-autonomia").hidden = modo() !== "motinha";
  if (m.autonomia_km && !$("#autonomia").value) $("#autonomia").value = m.autonomia_km;
  if ($("#regiao").value === "Perto de mim") desenhar();
}
document.querySelectorAll('input[name="modo"]').forEach((r) => r.addEventListener("change", aplicarModo));

$("#form-rota").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  if (!estado.partida) {
    try { estado.gps = await pegarGPS(); definirPartida(estado.gps, "minha localização (GPS)"); }
    catch (e) { alert(e.message); return; }
  }
  const corpo = {
    ...estado.partida, modo: modo(), regiao: $("#regiao").value, raio_km: $("#raio").value, fim: $("#fim").value,
    so_alto: $("#so-alto").value === "1", autonomia_km: modo() === "motinha" ? $("#autonomia").value : null,
  };
  $("#resultado-rota").innerHTML = `<div class="cartao">Montando a rota…</div>`;
  try {
    const r = await api("/api/rota", corpo);
    estado.rota = r;
    mostrarRota(r);
  } catch (e) { $("#resultado-rota").innerHTML = `<div class="cartao alerta">${esc(e.message)}</div>`; }
});

function mostrarRota(r) {
  const h = Math.floor(r.minutos_total / 60), mi = r.minutos_total % 60;
  const nomeModo = estado.cfg.modos[r.modo].nome;
  $("#resultado-rota").innerHTML = `<div class="cartao">
    <div class="resumo-rota"><b>${r.paradas.length}</b> prédios · <b>${r.distancia_km.toFixed(1).replace(".", ",")} km</b> ·
      ${nomeModo}: ~${r.minutos_deslocamento} min andando/rodando, ~${h ? h + " h " : ""}${mi} min com ${estado.cfg.minutos_por_predio} min por prédio</div>
    <div class="dica">${r.roteador === "linha" ? "Distância estimada (linha reta × desvio). O Google Maps mostra a exata." : "Distância e tempo do roteador " + esc(r.roteador) + "."}
      ${r.candidatos > r.paradas.length ? ` ${r.candidatos} prédios no raio.` : ""}</div>
    ${r.avisos.map((a) => `<div class="aviso">${esc(a)}</div>`).join("")}
    <div class="links">${r.links.map((l, i) => `<a href="${esc(l)}" target="_blank" rel="noopener">Abrir no Google Maps${r.links.length > 1 ? ` – trecho ${i + 1} de ${r.links.length}` : ""}</a>`).join("")}</div>
    <button type="button" id="ver-no-mapa">Ver rota no mapa</button>
    <ol class="paradas">${r.paradas.map((p) => `<li><b>${esc(p.nome || p.endereco)}</b> <span class="tag ${p.padrao === "Alto" ? "alto" : ""}">${esc(p.padrao)}</span>
      <span class="tag prio">★ ${p.prioridade}</span><div class="meta">${esc(p.fase)} · ${esc(p.endereco)}</div></li>`).join("")}
      <li class="meta">Fim: ${esc(r.fim.rotulo)}</li></ol>
  </div>`;
  $("#ver-no-mapa").addEventListener("click", () => { fecharFicha(); trocarAba("mapa"); desenharRota(r); });
  desenharRota(r);
}

function desenharRota(r) {
  camadaRota.clearLayers();
  if (!r.paradas.length) return;
  const linha = L.polyline(r.caminho, { color: "#0f3d5e", weight: 4, opacity: .8, dashArray: r.roteador === "linha" ? "6 6" : null }).addTo(camadaRota);
  r.paradas.forEach((p, i) => L.marker([p.lat, p.lng], { icon: L.divIcon({ className: "", html: `<div class="num">${i + 1}</div>`, iconSize: [24, 24] }) })
    .on("click", () => abrirFicha(p.id)).addTo(camadaRota));
  L.marker([r.inicio.lat, r.inicio.lng], { icon: L.divIcon({ className: "", html: `<div class="num" style="background:#d93025">P</div>`, iconSize: [24, 24] }) }).bindTooltip("Partida").addTo(camadaRota);
  if (r.fim.rotulo !== "Volta ao ponto de partida")
    L.marker([r.fim.lat, r.fim.lng], { icon: L.divIcon({ className: "", html: `<div class="num" style="background:#1e8e3e">F</div>`, iconSize: [24, 24] }) }).bindTooltip(r.fim.rotulo).addTo(camadaRota);
  mapa.fitBounds(linha.getBounds().pad(0.15));
}

// ------------------------------------------------------------------ abas
function trocarAba(nome) {
  document.querySelectorAll(".abas button").forEach((b) => b.classList.toggle("ativa", b.dataset.aba === nome));
  document.querySelectorAll(".painel").forEach((p) => p.classList.toggle("ativo", p.id === nome));
  $("#filtros").hidden = nome === "rota";
  if (nome !== "mapa") fecharFicha();
  if (nome === "mapa") setTimeout(() => mapa.invalidateSize(), 50);
}
document.querySelectorAll(".abas button").forEach((b) => b.addEventListener("click", () => trocarAba(b.dataset.aba)));

// ------------------------------------------------------------------ início
(async function iniciar() {
  estado.cfg = await api("/api/config");
  const sel = $("#regiao");
  sel.innerHTML = ["Todas", "Perto de mim", ...estado.cfg.regioes].map((r) => `<option>${esc(r)}</option>`).join("");
  sel.value = localStorage.getItem("regiao") || "Todas";
  $("#f-fase").innerHTML += estado.cfg.fases.map((f) => `<option>${esc(f)}</option>`).join("");
  $("#f-status").innerHTML += estado.cfg.status.map((s) => `<option>${esc(s)}</option>`).join("");
  aplicarModo();
  sel.addEventListener("change", async () => {
    localStorage.setItem("regiao", sel.value);
    if (sel.value === "Perto de mim" && !estado.gps) {
      try { estado.gps = await pegarGPS(); definirPartida(estado.gps, "minha localização (GPS)"); }
      catch (e) { alert(e.message); }
    }
    carregar(); carregarContadores();
  });
  ["#f-fase", "#f-padrao", "#f-status"].forEach((s) => $(s).addEventListener("change", carregar));
  await Promise.all([carregar(), carregarContadores()]);
})().catch((e) => alert("Erro ao abrir o radar: " + e.message));
