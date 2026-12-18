import json
import os
import urllib.error
import urllib.parse
import urllib.request

from fastapi import FastAPI
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel

API_URL = os.environ.get("API_URL", "http://127.0.0.1:8000")

app = FastAPI(title="Project Insight - Interfaz Web")


class PeticionChat(BaseModel):
    proyecto_id: str
    conversacion_id: str
    pregunta: str


def _llamar_api(ruta: str, metodo: str = "GET", cuerpo: dict | None = None):
    datos = json.dumps(cuerpo).encode("utf-8") if cuerpo is not None else None
    cabeceras = {"Content-Type": "application/json"} if datos is not None else {}
    peticion = urllib.request.Request(
        API_URL + ruta,
        data=datos,
        headers=cabeceras,
        method=metodo,
    )
    try:
        with urllib.request.urlopen(peticion, timeout=60) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        contenido = e.read().decode("utf-8")
        try:
            detalle = json.loads(contenido)
        except ValueError:
            detalle = {"codigo": "error_api", "mensaje": contenido}
        return JSONResponse(detalle, status_code=e.code)
    except OSError:
        return JSONResponse(
            {"codigo": "api_no_disponible", "mensaje": "No se pudo conectar con la API en " + API_URL},
            status_code=502,
        )


PAGINA = """<!doctype html>
<html lang="es">
<head>
  <meta charset="utf-8">
  <title>Project Insight</title>
  <style>
    body { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; margin: 0; background: #f4f6f8; color: #1f2937; }
    header { background: #1e293b; color: white; padding: 14px 20px; display: flex; justify-content: space-between; align-items: center; }
    header h1 { margin: 0; font-size: 18px; }
    .contenedor { display: grid; grid-template-columns: 320px 1fr; gap: 16px; padding: 16px; max-width: 1200px; margin: 0 auto; }
    .panel { background: white; border: 1px solid #dce1e7; border-radius: 8px; padding: 14px; }
    label { display: block; font-size: 13px; font-weight: 600; margin-bottom: 4px; margin-top: 10px; }
    select, input[type="text"] { width: 100%; padding: 8px; border: 1px solid #cbd5e1; border-radius: 6px; box-sizing: border-box; font-size: 14px; }
    button { background: #2563eb; color: white; border: none; padding: 8px 14px; border-radius: 6px; cursor: pointer; font-size: 14px; }
    button:hover { background: #1d4ed8; }
    button.secundario { background: #475569; margin-top: 8px; width: 100%; }
    .desc-proyecto { font-size: 12px; color: #475569; margin-top: 6px; line-height: 1.4; }
    .acuerdos-lista { font-size: 12px; padding-left: 16px; margin-top: 8px; max-height: 260px; overflow-y: auto; }
    .acuerdos-lista li { margin-bottom: 8px; line-height: 1.35; }
    .chat-caja { height: 430px; overflow-y: auto; border: 1px solid #e2e8f0; border-radius: 6px; padding: 12px; background: #f8fafc; margin-bottom: 10px; }
    .msg { margin-bottom: 12px; padding: 10px 12px; border-radius: 8px; max-width: 85%; line-height: 1.45; font-size: 14px; white-space: pre-wrap; }
    .msg.human { background: #dbeafe; margin-left: auto; }
    .msg.ai { background: #ffffff; border: 1px solid #e2e8f0; }
    .msg.error { background: #fee2e2; border: 1px solid #ef4444; color: #991b1b; }
    .meta { font-size: 11px; color: #64748b; margin-top: 5px; }
    .fila-envio { display: flex; gap: 8px; }
    .fila-envio input { flex: 1; }
  </style>
</head>
<body>
  <header>
    <h1>Project Insight</h1>
    <span style="font-size:12px;">RAG + Agente + Memoria aislada por proyecto</span>
  </header>

  <div class="contenedor">
    <div class="panel">
      <label for="selProyecto">Proyecto activo</label>
      <select id="selProyecto" onchange="cambiarProyecto()"></select>
      <div id="descProyecto" class="desc-proyecto"></div>

      <label for="selConversacion">Conversaciones del proyecto</label>
      <select id="selConversacion" onchange="cargarConversacion()"></select>
      <button class="secundario" onclick="nuevaConversacion()">+ Nueva conversación</button>

      <hr style="border:0; border-top:1px solid #e2e8f0; margin:14px 0;">
      <strong style="font-size:13px;">Acuerdos aprobados vigentes</strong>
      <ul id="listaAcuerdos" class="acuerdos-lista"></ul>
    </div>

    <div class="panel">
      <div id="chat" class="chat-caja"></div>
      <div class="fila-envio">
        <input id="txtPregunta" type="text" placeholder="Pregunta por desviaciones, alertas, presupuesto o comenta un cambio en el equipo..." onkeydown="if(event.key==='Enter') enviar()">
        <button id="btnEnviar" onclick="enviar()">Enviar</button>
      </div>
    </div>
  </div>

<script>
let catalogoProyectos = [];

async function iniciar() {
  const r = await fetch("/api/proyectos");
  const data = await r.json();
  catalogoProyectos = data.proyectos || [];
  const sel = document.getElementById("selProyecto");
  sel.innerHTML = "";
  catalogoProyectos.forEach(p => {
    const opt = document.createElement("option");
    opt.value = p.id;
    opt.textContent = p.nombre;
    sel.appendChild(opt);
  });
  await cambiarProyecto();
}

async function cambiarProyecto() {
  const proyId = document.getElementById("selProyecto").value;
  const info = catalogoProyectos.find(p => p.id === proyId);
  document.getElementById("descProyecto").textContent = info ? info.descripcion : "";

  const r = await fetch("/api/estado?proyecto_id=" + encodeURIComponent(proyId));
  const data = await r.json();
  renderAcuerdos(data.acuerdos || []);

  const selConv = document.getElementById("selConversacion");
  const conversaciones = data.conversaciones || [];
  selConv.innerHTML = "";

  if (conversaciones.length === 0) {
    const opt = document.createElement("option");
    opt.value = "conv_1";
    opt.textContent = "conv_1 (nueva)";
    selConv.appendChild(opt);
  } else {
    conversaciones.forEach(c => {
      const opt = document.createElement("option");
      opt.value = c.conversacion_id;
      opt.textContent = c.conversacion_id + " - " + c.titulo;
      selConv.appendChild(opt);
    });
  }
  await cargarConversacion();
}

function renderAcuerdos(acuerdos) {
  const ul = document.getElementById("listaAcuerdos");
  ul.innerHTML = "";
  if (!acuerdos.length) {
    ul.innerHTML = "<li>Sin acuerdos registrados.</li>";
    return;
  }
  acuerdos.forEach(a => {
    const li = document.createElement("li");
    li.textContent = "[" + a.id + "] (" + a.categoria + " - " + a.fecha + "): " + a.descripcion;
    ul.appendChild(li);
  });
}

async function cargarConversacion() {
  const proyId = document.getElementById("selProyecto").value;
  const convId = document.getElementById("selConversacion").value;
  const chat = document.getElementById("chat");
  chat.innerHTML = "";

  const r = await fetch("/api/conversacion?proyecto_id=" + encodeURIComponent(proyId) + "&conversacion_id=" + encodeURIComponent(convId));
  const data = await r.json();
  const mensajes = data.mensajes || [];

  if (mensajes.length === 0) {
    agregarBurbuja("ai", "Conversación lista para el proyecto seleccionado. Puedes consultar estado al mes 2, desviaciones, alertas tempranas, mitigaciones o informar cambios en el proyecto.");
    return;
  }
  mensajes.forEach(m => agregarBurbuja(m.rol, m.contenido));
}

function nuevaConversacion() {
  const selConv = document.getElementById("selConversacion");
  const sugerido = "conv_" + (selConv.options.length + 1);
  const nombre = prompt("Identificador para la nueva conversación de este proyecto:", sugerido);
  if (!nombre) return;
  const limpio = nombre.trim().replace(/\s+/g, "_");
  const opt = document.createElement("option");
  opt.value = limpio;
  opt.textContent = limpio + " (nueva)";
  selConv.appendChild(opt);
  selConv.value = limpio;
  document.getElementById("chat").innerHTML = "";
  agregarBurbuja("ai", "Nueva conversación iniciada en este proyecto. Conserva el contexto de las demás conversaciones de este mismo proyecto, sin mezclar otros proyectos.");
}

function formatearMarkdown(t) {
  return String(t)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/^### (.+)$/gm, "<strong>$1</strong>")
    .replace(/^## (.+)$/gm, "<strong>$1</strong>")
    .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
    .replace(/\*(.+?)\*/g, "<em>$1</em>")
    .replace(/^\* /gm, "• ");
}

function agregarBurbuja(clase, texto, metaTexto) {
  const chat = document.getElementById("chat");
  const div = document.createElement("div");
  div.className = "msg " + clase;
  if (clase === "ai") {
    div.innerHTML = formatearMarkdown(texto);
  } else {
    div.textContent = texto;
  }
  if (metaTexto) {
    const meta = document.createElement("div");
    meta.className = "meta";
    meta.textContent = metaTexto;
    div.appendChild(meta);
  }
  chat.appendChild(div);
  chat.scrollTop = chat.scrollHeight;
}

async function enviar() {
  const input = document.getElementById("txtPregunta");
  const boton = document.getElementById("btnEnviar");
  const texto = input.value.trim();
  if (!texto) return;

  const proyId = document.getElementById("selProyecto").value;
  const convId = document.getElementById("selConversacion").value;

  agregarBurbuja("human", texto);
  input.value = "";
  boton.disabled = true;
  boton.textContent = "Consultando...";

  try {
    const r = await fetch("/api/consultar", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({proyecto_id: proyId, conversacion_id: convId, pregunta: texto})
    });
    const data = await r.json();

    if (!r.ok) {
      agregarBurbuja("error", "[" + (data.codigo || "error") + "] " + (data.mensaje || JSON.stringify(data)));
    } else {
      const herramientas = (data.herramientas_usadas || []).join(", ") || "ninguna";
      const fuentes = (data.fuentes || []).join(", ") || "sin citas TXT";
      const ms = data.metricas ? data.metricas.tiempo_total_ms : "-";
      agregarBurbuja("ai", data.respuesta, "Herramientas: " + herramientas + " | Fuentes: " + fuentes + " | Tiempo: " + ms + " ms");
      if (data.acuerdos_actuales) {
        renderAcuerdos(data.acuerdos_actuales);
      }
    }
  } catch (err) {
    agregarBurbuja("error", "Error de conexión con el servidor: " + err);
  } finally {
    boton.disabled = false;
    boton.textContent = "Enviar";
  }
}

iniciar();
</script>
</body>
</html>
"""


@app.get("/", response_class=HTMLResponse)
def inicio():
    return PAGINA


@app.get("/salud")
def salud():
    return {"estado": "ok", "api": API_URL}


@app.get("/api/proyectos")
def proxy_proyectos():
    return _llamar_api("/proyectos")


@app.get("/api/estado")
def proxy_estado(proyecto_id: str):
    proy_q = urllib.parse.quote(proyecto_id)
    return _llamar_api(f"/proyectos/{proy_q}/estado")


@app.get("/api/conversacion")
def proxy_conversacion(proyecto_id: str, conversacion_id: str):
    proy_q = urllib.parse.quote(proyecto_id)
    conv_q = urllib.parse.quote(conversacion_id)
    return _llamar_api(f"/proyectos/{proy_q}/conversaciones/{conv_q}")


@app.post("/api/consultar")
def proxy_consultar(datos: PeticionChat):
    return _llamar_api(
        "/consulta",
        metodo="POST",
        cuerpo={
            "proyecto_id": datos.proyecto_id,
            "conversacion_id": datos.conversacion_id,
            "pregunta": datos.pregunta,
            "modo": "agente",
        },
    )