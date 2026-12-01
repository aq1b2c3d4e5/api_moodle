"""Sesión web de Moodle para lo que la API REST no permite: guardar restricciones de acceso.

Funciona como scraping headless:

1. Inicio de sesión (única parte visible): se abre Chrome en un perfil temporal, en memoria, y la
   persona inicia sesión ella misma (usuario, contraseña y código del correo). Este módulo nunca ve
   ni guarda credenciales. Al detectar la sesión copia las cookies y cierra la ventana.
2. Trabajo (sin navegador): con esas cookies se pide el formulario de la actividad o sección, se
   leen sus campos tal como los enviaría el navegador, se cambia solo el campo de restricciones y
   se envía. Moodle lo procesa igual que si se pulsara «Guardar».
3. «Desconectar» cierra la sesión en Moodle (logout), así la cookie deja de servir.
"""
import json
import logging
import re
import threading
import time
from html import unescape
from html.parser import HTMLParser
from typing import Any
from urllib.parse import urlencode

import httpx

from ..config import get_settings
from .client import LimitadorTasa

log = logging.getLogger("api_moodle.navegador")

CAMPO = "availabilityconditionsjson"


class SesionCaducada(Exception):
    """No hay sesión web iniciada en Moodle (o caducó)."""


class ErrorFormulario(Exception):
    """Moodle no aceptó el formulario, o el formulario no es el esperado."""


def normalizar(raw: str | None) -> Any:
    """Árbol de availability comparable (ignora show/showc, que el editor de Moodle reescribe)."""
    if raw is None or str(raw).strip() in ("", "null"):
        return None
    try:
        arbol = json.loads(raw)
    except ValueError:
        return str(raw).strip()

    def limpiar(n):
        if isinstance(n, dict):
            return {k: limpiar(v) for k, v in n.items() if k not in ("show", "showc")}
        if isinstance(n, list):
            return [limpiar(x) for x in n]
        return n
    arbol = limpiar(arbol)
    if isinstance(arbol, dict) and arbol.get("c") == []:
        return None
    return arbol


def ruta_formulario(tipo: str, id_: int) -> str:
    if tipo == "module":
        return f"/course/modedit.php?update={id_}"
    return f"/course/editsection.php?id={id_}"


# ---------------------------------------------------------------- lectura de formularios HTML
class _Formulario:
    def __init__(self, attrs: dict):
        self.id = attrs.get("id") or ""
        self.dependencias: dict = {}     # reglas disabledIf de Moodle (ver aplicar_dependencias)
        self.action = attrs.get("action") or ""
        self.method = (attrs.get("method") or "get").lower()
        self.campos: list[tuple[str, str]] = []
        self.botones: list[tuple[str, str]] = []
        self.selects: set[str] = set()       # nombres de <select> (aunque no tengan opción elegida)
        self.checkboxes: set[str] = set()    # nombres de casillas (marcadas o no)
        self.radios: set[str] = set()        # nombres de grupos de opciones (radio)


class LectorFormularios(HTMLParser):
    """Extrae los formularios con los mismos valores que enviaría un navegador (FormData)."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.formularios: list[_Formulario] = []
        self._form: _Formulario | None = None
        self._select: dict | None = None
        self._opcion: dict | None = None
        self._textarea: dict | None = None
        self.errores: list[str] = []
        self._error_tag: str | None = None
        self._error_buf: list[str] = []

    def handle_starttag(self, tag, attrs_l):
        a = {k: (v if v is not None else "") for k, v in attrs_l}
        clases = a.get("class", "")
        if self._error_tag is None and re.search(r"\b(invalid-feedback|alert-danger)\b", clases) \
                or (self._error_tag is None and tag in ("span", "div") and re.search(r"\berror\b", clases)):
            self._error_tag, self._error_buf = tag, []
        if tag == "form":
            self._form = _Formulario(a)
            self.formularios.append(self._form)
            return
        if self._form is None or "disabled" in a:
            if tag == "option" and self._select is not None:
                self._opcion = None
            return
        nombre = a.get("name")
        if tag == "input" and nombre:
            tipo = a.get("type", "text").lower()
            if tipo in ("submit", "image"):
                self._form.botones.append((nombre, a.get("value", "")))
            elif tipo in ("checkbox", "radio"):
                if tipo == "checkbox":
                    self._form.checkboxes.add(nombre)
                else:
                    self._form.radios.add(nombre)
                if "checked" in a:
                    self._form.campos.append((nombre, a.get("value", "on")))
            elif tipo not in ("file", "reset", "button"):
                self._form.campos.append((nombre, a.get("value", "")))
        elif tag == "button" and nombre and a.get("type", "submit").lower() == "submit":
            self._form.botones.append((nombre, a.get("value", "")))
        elif tag == "select" and nombre:
            self._select = {"name": nombre, "multiple": "multiple" in a, "opciones": []}
            self._form.selects.add(nombre)
        elif tag == "option" and self._select is not None:
            self._opcion = {"value": a.get("value"), "selected": "selected" in a, "texto": []}
            self._select["opciones"].append(self._opcion)
        elif tag == "textarea" and nombre:
            self._textarea = {"name": nombre, "texto": []}

    def handle_data(self, data):
        if self._opcion is not None:
            self._opcion["texto"].append(data)
        if self._textarea is not None:
            self._textarea["texto"].append(data)
        if self._error_tag is not None:
            self._error_buf.append(data)

    def handle_endtag(self, tag):
        if self._error_tag == tag:
            t = " ".join("".join(self._error_buf).split())
            if t:
                self.errores.append(t)
            self._error_tag = None
        if tag == "option":
            self._opcion = None
        elif tag == "select" and self._select is not None and self._form is not None:
            ops = self._select["opciones"]
            elegidas = [o for o in ops if o["selected"]]
            if not elegidas and ops and not self._select["multiple"]:
                elegidas = [ops[0]]
            for o in elegidas:
                v = o["value"] if o["value"] is not None else "".join(o["texto"]).strip()
                self._form.campos.append((self._select["name"], v))
            self._select = None
        elif tag == "textarea" and self._textarea is not None and self._form is not None:
            texto = "".join(self._textarea["texto"])
            if texto.startswith("\n"):
                texto = texto[1:]            # el navegador descarta el primer salto de línea
            self._form.campos.append((self._textarea["name"], texto))
            self._textarea = None
        elif tag == "form":
            self._form = None


def leer_dependencias(html: str, form_id: str) -> dict:
    """Reglas que Moodle pasa a su JS con M.form.initFormDependencies(Y, "<id>", {...}).
    Formato: {campo_origen: {condición: {valor: {"0": [campos a deshabilitar], "1": [a ocultar]}}}}"""
    for m in re.finditer(r'M\.form\.initFormDependencies\(\s*Y\s*,\s*"([^"]*)"\s*,\s*', html):
        if form_id and m.group(1) != form_id:
            continue
        try:
            deps, _ = json.JSONDecoder().raw_decode(html, m.end())
            return deps if isinstance(deps, dict) else {}
        except ValueError:
            return {}
    return {}


def aplicar_dependencias(datos: list[tuple[str, str]], deps: dict) -> list[tuple[str, str]]:
    """Quita los campos que el navegador NO enviaría porque el JS de Moodle los deshabilita
    (disabledIf). Ocultar (hideIf) no afecta el envío, así que se ignora."""
    def valores(nombre):
        return [v for n, v in datos if n == nombre or n == nombre + "[]"]

    def cumple(cond, valor, vals):
        marcado = any(v not in ("", "0") for v in vals)
        if cond == "checked":
            return marcado
        if cond == "notchecked":
            return not marcado
        if cond == "eq":
            return str(valor) in vals if vals else str(valor) == ""
        if cond == "neq":
            return str(valor) not in vals
        if cond == "in":
            return any(v in str(valor).split("|") for v in vals)
        if cond == "noitemselected":
            return not vals
        return False                     # condición desconocida: no deshabilita nada

    deshabilitar: set[str] = set()
    for origen, condiciones in deps.items():
        vals = valores(origen)
        for cond, por_valor in (condiciones or {}).items():
            # PHP serializa arreglos con claves 0..n como listas JSON: se aceptan ambas formas.
            pares = enumerate(por_valor) if isinstance(por_valor, list) else (por_valor or {}).items()
            for valor, acciones in pares:
                if isinstance(acciones, list):          # [[deshabilitar...], [ocultar...]]
                    lista = acciones[0] if acciones and isinstance(acciones[0], list) else []
                else:
                    lista = (acciones or {}).get("0", [])
                if lista and cumple(cond, valor, vals):
                    deshabilitar.update(lista)
    if not deshabilitar:
        return datos
    return [(n, v) for n, v in datos
            if not any(n == d or n.startswith(d + "[") for d in deshabilitar)]


def leer_formulario(html: str) -> tuple[_Formulario | None, list[str]]:
    """El formulario que contiene el campo de restricciones, y los mensajes de error de la página."""
    p = LectorFormularios()
    p.feed(html)
    f = next((f for f in p.formularios if any(n == CAMPO for n, _ in f.campos)), None)
    if f is not None:
        f.dependencias = leer_dependencias(html, f.id)
    return f, p.errores


PARTES_FECHA = ("day", "month", "year", "hour", "minute")


def _datos_subida(html: str) -> dict:
    """Repositorio «Subir un archivo» y contexto, de las opciones del selector de archivos."""
    repo = None
    for m in re.finditer(r'\{[^{}]*"type":"upload"[^{}]*\}', html):
        mm = re.search(r'"id":"?(\d+)', m.group(0))
        if mm:
            repo = mm.group(1)
            break
    ctx = re.search(r'"context":\{"id":"?(\d+)', html) or re.search(r'"contextid":"?(\d+)', html)
    return {"repo_id": repo, "ctx_id": ctx.group(1) if ctx else None}


class _LectorCategorias(HTMLParser):
    """Opciones del selector `category` (bancos de preguntas), agrupadas por contexto."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.en_select = False
        self.grupo = ""
        self.opcion: dict | None = None
        self.opciones: list[dict] = []

    def handle_starttag(self, tag, attrs_l):
        a = dict(attrs_l)
        if tag == "select" and a.get("name") == "category":
            self.en_select = True
        elif self.en_select and tag == "optgroup":
            self.grupo = (a.get("label") or "").strip()
        elif self.en_select and tag == "option":
            self.opcion = {"valor": a.get("value") or "", "texto": "", "contexto": self.grupo}

    def handle_data(self, data):
        if self.opcion is not None:
            self.opcion["texto"] += data

    def handle_endtag(self, tag):
        if tag == "option" and self.opcion is not None:
            self.opciones.append(self.opcion)
            self.opcion = None
        elif tag == "select" and self.en_select:
            self.en_select = False


def leer_categorias(html: str) -> list[dict]:
    """[{id, contextid, nombre, nivel, preguntas, contexto}] del selector de categorías de preguntas."""
    p = _LectorCategorias()
    p.feed(html)
    out = []
    for o in p.opciones:
        m = re.match(r"^(\d+),(\d+)$", o["valor"])
        if not m:
            continue
        crudo = o["texto"].replace("\xa0", " ")
        nivel = (len(crudo) - len(crudo.lstrip(" "))) // 3
        texto = " ".join(crudo.split())
        n = re.search(r"\s*\((\d+)\)$", texto)
        out.append({"id": int(m.group(1)), "contextid": int(m.group(2)),
                    "nombre": texto[:n.start()] if n else texto, "nivel": nivel,
                    "preguntas": int(n.group(1)) if n else None, "contexto": o["contexto"]})
    return out


def fecha_de(f: _Formulario, campo: str) -> dict:
    """Fecha opcional del formulario (date_time_selector): {"enabled": bool, day, month, ...}.
    Si está desactivada solo se informa {"enabled": False}."""
    valores = dict(f.campos)
    activa = any(n == f"{campo}[enabled]" and v == "1" for n, v in f.campos)
    if not activa:
        return {"enabled": False}
    return {"enabled": True, **{k: int(valores[f"{campo}[{k}]"]) for k in PARTES_FECHA
                                if f"{campo}[{k}]" in valores and str(valores[f"{campo}[{k}]"]).isdigit()}}


def actividad_igual(a: dict, b: dict) -> bool:
    return normalizar(a.get("restr")) == normalizar(b.get("restr")) and         {k: v for k, v in (a.get("fechas") or {}).items() if k in (b.get("fechas") or {})} == (b.get("fechas") or {})


def valor_campo(f: _Formulario) -> str | None:
    v = next((v for n, v in f.campos if n == CAMPO), None)
    return v if v not in (None, "") else None


# ---------------------------------------------------------------- sesión web (headless)
class SesionWeb:
    def __init__(self, base_url: str, cookies: list[dict], user_agent: str):
        self.base = base_url.rstrip("/")
        jar = httpx.Cookies()
        for c in cookies:
            jar.set(c["name"], c["value"], domain=c.get("domain", ""), path=c.get("path", "/"))
        s = get_settings()
        self._http = httpx.Client(cookies=jar, timeout=s.http_timeout, follow_redirects=True,
                                  headers={"User-Agent": user_agent})
        self._limitador = LimitadorTasa(s.rate_limit_por_segundo)
        self._ok_hasta = 0.0
        self.ultima_url = ""

    def _get(self, ruta: str, **kw) -> httpx.Response:
        self._limitador.esperar()
        return self._http.get(self.base + ruta, **kw)

    def activa(self) -> bool:
        if time.monotonic() < self._ok_hasta:
            return True
        try:
            r = self._get("/my/", follow_redirects=False)
        except httpx.HTTPError:
            return False
        ok = r.status_code == 200
        self._ok_hasta = time.monotonic() + 30 if ok else 0
        return ok

    def _pagina(self, ruta: str) -> tuple[str, _Formulario]:
        """HTML y formulario (el que tiene el campo de restricciones) de una página de edición."""
        r = self._get(ruta)
        if "/login/" in str(r.url) or "/admin/tool/mfa/" in str(r.url):
            self._ok_hasta = 0
            raise SesionCaducada("La sesión de Moodle caducó. Vuelve a conectar el navegador.")
        if r.status_code != 200:
            raise ErrorFormulario(f"Moodle respondió HTTP {r.status_code} al abrir el formulario")
        f, errores = leer_formulario(r.text)
        if f is None:
            raise ErrorFormulario(errores[0] if errores else
                                  "El formulario no tiene el campo de restricciones de acceso")
        return r.text, f

    def _formulario(self, tipo: str, id_: int) -> _Formulario:
        return self._pagina(ruta_formulario(tipo, id_))[1]

    def leer_restriccion(self, tipo: str, id_: int) -> str | None:
        return valor_campo(self._formulario(tipo, id_))

    def guardar_restriccion(self, tipo: str, id_: int, esperado: str | None, nuevo: str | None) -> None:
        f = self._formulario(tipo, id_)
        if normalizar(valor_campo(f)) != normalizar(esperado):
            raise ErrorFormulario("La restricción cambió desde la vista previa; no se tocó")
        self._enviar(tipo, id_, f, [(n, (nuevo or "") if n == CAMPO else v) for n, v in f.campos])

    # ---------- actividad completa: restricción + fechas opcionales del formulario ----------
    def leer_actividad(self, cmid: int, campos_fecha: list[str]) -> dict:
        """{"restr": json|None, "fechas": {campo: {"enabled": bool, day, month, year, hour, minute}}}"""
        f = self._formulario("module", cmid)
        return {"restr": valor_campo(f), "fechas": {c: fecha_de(f, c) for c in campos_fecha}}

    def editar_actividad(self, cmid: int, esperado: dict, nuevo: dict) -> None:
        """Guarda restricción y fechas de `nuevo` solo si el formulario coincide con `esperado`."""
        f = self._formulario("module", cmid)
        actual = {"restr": valor_campo(f), "fechas": {c: fecha_de(f, c) for c in nuevo["fechas"]}}
        if not actividad_igual(actual, esperado):
            raise ErrorFormulario("La actividad cambió desde la vista previa; no se tocó")
        campos = list(nuevo["fechas"])
        datos = [(n, (nuevo["restr"] or "") if n == CAMPO else v) for n, v in f.campos
                 if not any(n.startswith(c + "[") for c in campos)]
        for c, fe in nuevo["fechas"].items():
            originales = [(n, v) for n, v in f.campos if n.startswith(c + "[") and n != f"{c}[enabled]"]
            if fe.get("enabled"):
                datos.append((f"{c}[enabled]", "1"))
                datos += [(f"{c}[{k}]", str(fe[k])) for k in PARTES_FECHA if k in fe] or originales
            else:
                datos += originales          # sin [enabled] = fecha desactivada
        self._enviar("module", cmid, f, datos)

    # ---------- campos sueltos del formulario de configuración (nombre, descripción...) ----------
    def leer_campos(self, cmid: int, nombres: list[str]) -> dict[str, str | None]:
        """Valor de cada campo; para nombres «x[]» la lista de valores ([] si el select está vacío).
        None si el formulario no tiene el campo."""
        f = self._formulario("module", cmid)
        valores = dict(f.campos)
        out: dict = {}
        for n in nombres:
            if n.endswith("[]"):
                lista = [v for k, v in f.campos if k == n]
                out[n] = lista if (lista or n in f.selects) else None
            else:
                out[n] = valores.get(n)
        return out

    def editar_campos(self, cmid: int, cambios: dict[str, str | list[str]],
                      archivos: dict[str, str] | None = None) -> None:
        """Cambia campos del formulario de la actividad (p. ej. name, introeditor[text]) y guarda.
        Un valor lista reemplaza todas las opciones de un <select multiple> (p. ej. competencies[]).
        `archivos` {campo: ruta local}: reemplaza el archivo de un selector de archivos (p. ej. el
        paquete de un SCORM o el archivo de un recurso) subiéndolo a un borrador nuevo."""
        ruta = ruta_formulario("module", cmid)
        html, f = self._pagina(ruta)
        cambios = dict(cambios)
        for campo, local in (archivos or {}).items():
            cambios[campo] = self._subir_borrador(html, f, local, self._borrador_nuevo())
        self._enviar("module", cmid, f, self._mezclar(f, cambios))

    def campos_formulario(self, ruta: str) -> dict:
        """Diagnóstico (solo lectura): nombres de campos, selects, casillas y datos de subida."""
        html, f = self._pagina(ruta)
        ocultar = {"sesskey"}
        return {"campos": [[n, "…" if n in ocultar else (v[:80] if isinstance(v, str) else v)]
                           for n, v in f.campos],
                "selects": sorted(f.selects), "checkboxes": sorted(f.checkboxes),
                "botones": f.botones, "subida": _datos_subida(html)}

    def bancos_preguntas(self, courseid: int) -> list[dict]:
        """Solo lectura: categorías (bancos) de preguntas que ve el curso, desde el selector de la
        página «Importar preguntas» (no hay función REST para listarlas)."""
        r = self._get(f"/question/bank/importquestions/import.php?courseid={int(courseid)}")
        if "/login/" in str(r.url) or "/admin/tool/mfa/" in str(r.url):
            self._ok_hasta = 0
            raise SesionCaducada("La sesión de Moodle caducó. Vuelve a conectar el navegador.")
        if r.status_code != 200:
            raise ErrorFormulario(f"Moodle respondió HTTP {r.status_code} al abrir el banco de preguntas")
        cats = leer_categorias(r.text)
        if not cats:
            raise ErrorFormulario("No se encontró el selector de categorías del banco de preguntas")
        return cats

    def crear_actividad(self, courseid: int, seccion: int, modname: str,
                        cambios: dict[str, str | list[str]], archivos: dict[str, str] | None = None) -> None:
        """«Añadir una actividad o un recurso» en la sección número `seccion`, con los valores por
        defecto de Moodle salvo `cambios`; `archivos` {campo: ruta local} se suben al borrador del
        formulario (p. ej. files de un recurso, packagefile de un SCORM)."""
        ruta = f"/course/modedit.php?add={modname}&type=&course={courseid}&section={seccion}&return=0&sr=0"
        html, f = self._pagina(ruta)
        cambios = dict(cambios)
        valores = dict(f.campos)
        for campo, local in (archivos or {}).items():
            itemid = valores.get(campo) or self._borrador_nuevo()
            cambios[campo] = self._subir_borrador(html, f, local, itemid)
        self._enviar("module", 0, f, self._mezclar(f, cambios), ruta=ruta)

    def crear_pagina_imagen(self, courseid: int, seccion: int, cambios: dict[str, str | list[str]],
                            imagen: str) -> None:
        """Página cuyo contenido es la imagen `imagen` (se sube al área de archivos de la página)."""
        from html import escape
        ruta = f"/course/modedit.php?add=page&type=&course={courseid}&section={seccion}&return=0&sr=0"
        html, f = self._pagina(ruta)
        valores = dict(f.campos)
        itemid = self._subir_borrador(html, f, imagen, valores.get("page[itemid]") or self._borrador_nuevo())
        if not self.ultima_url:
            raise ErrorFormulario("Moodle no devolvió la dirección de la imagen subida")
        cambios = {**cambios, "page[itemid]": itemid, "page[format]": "1",
                   "page[text]": f'<p><img src="{escape(self.ultima_url)}" alt="{escape(str(cambios.get("name", "")))}" '
                                 f'class="img-fluid"></p>'}
        self._enviar("module", 0, f, self._mezclar(f, cambios), ruta=ruta)

    def importar_preguntas(self, courseid: int, xml_local: str) -> str:
        """«Banco de preguntas → Importar» en formato Moodle XML, tomando la categoría (banco) y el
        contexto desde el archivo (se crean si no existen). Devuelve el texto de la página final."""
        ruta = f"/question/bank/importquestions/import.php?courseid={int(courseid)}"
        r = self._get(ruta)
        if "/login/" in str(r.url) or "/admin/tool/mfa/" in str(r.url):
            self._ok_hasta = 0
            raise SesionCaducada("La sesión de Moodle caducó. Vuelve a conectar el navegador.")
        p = LectorFormularios()
        p.feed(r.text)
        f = next((x for x in p.formularios if any(n == "newfile" for n, _ in x.campos)), None)
        if f is None:
            raise ErrorFormulario("No se encontró el formulario «Importar preguntas»")
        itemid = self._subir_borrador(r.text, f, xml_local, dict(f.campos)["newfile"])
        cambios = {"format": "xml", "newfile": itemid, "catfromfile": "1", "contextfromfile": "1",
                   "matchgrades": "error", "stoponerror": "1"}
        datos = self._mezclar(f, {k: v for k, v in cambios.items()
                                  if k in {n for n, _ in f.campos} | f.selects | f.checkboxes | f.radios})
        boton = next((b for b in f.botones if b[0] == "submitbutton"), None)
        if boton:
            datos.append(boton)
        self._limitador.esperar()
        r = self._http.post(httpx.URL(self.base + ruta).join(unescape(f.action or ruta)), content=urlencode(datos),
                            timeout=900, headers={"Content-Type": "application/x-www-form-urlencoded"})
        if "/login/" in str(r.url):
            raise SesionCaducada("La sesión de Moodle caducó. Vuelve a conectar el navegador.")
        p = LectorFormularios()
        p.feed(r.text)
        texto = re.sub(r"<[^>]+>", " ", r.text)
        if r.status_code != 200 or p.errores or any(n == "newfile" for x in p.formularios for n, _ in x.campos):
            raise ErrorFormulario("Importación de preguntas: " +
                                  ("; ".join(p.errores)[:300] if p.errores else f"HTTP {r.status_code}"))
        return " ".join(texto.split())

    @staticmethod
    def _borrador_nuevo() -> str:
        import random
        return str(random.randint(100000000, 999999999))

    def _subir_borrador(self, html: str, f: _Formulario, local: str, itemid: str) -> str:
        """Sube un archivo al área de borrador `itemid` (como el selector de archivos de Moodle)."""
        import mimetypes
        import pathlib
        d = _datos_subida(html)
        if not d["repo_id"] or not d["ctx_id"]:
            raise ErrorFormulario("No se encontró el repositorio «Subir un archivo» en el formulario")
        sesskey = dict(f.campos).get("sesskey", "")
        ruta = pathlib.Path(local)
        tipo = mimetypes.guess_type(ruta.name)[0] or "application/octet-stream"
        self._limitador.esperar()
        with ruta.open("rb") as fh:
            r = self._http.post(self.base + "/repository/repository_ajax.php?action=upload", timeout=900,
                                data={"sesskey": sesskey, "repo_id": d["repo_id"], "itemid": str(itemid),
                                      "ctx_id": d["ctx_id"], "savepath": "/", "title": ruta.name,
                                      "overwrite": "1"},
                                files={"repo_upload_file": (ruta.name, fh, tipo)})
        if "/login/" in str(r.url):
            raise SesionCaducada("La sesión de Moodle caducó. Vuelve a conectar el navegador.")
        try:
            j = r.json()
        except ValueError:
            raise ErrorFormulario(f"Subida de {ruta.name}: Moodle respondió HTTP {r.status_code} sin JSON")
        if isinstance(j, dict) and j.get("error"):
            raise ErrorFormulario(f"Subida de {ruta.name}: {j['error']}")
        self.ultima_url = (j.get("url") if isinstance(j, dict) else None) or ""
        return str(itemid)

    @staticmethod
    def _mezclar(f: _Formulario, cambios: dict) -> list[tuple[str, str]]:
        presentes = {n for n, _ in f.campos} | f.selects | f.checkboxes | f.radios
        faltan = [n for n in cambios if n not in presentes]
        if faltan:
            raise ErrorFormulario(f"El formulario no tiene los campos {faltan}")
        datos: list[tuple[str, str]] = []
        puestos: set[str] = set()
        for n, v in f.campos:
            nuevo = cambios.get(n, v)
            if isinstance(nuevo, list):
                if n not in puestos:
                    datos += [(n, str(x)) for x in nuevo]
                    puestos.add(n)
            else:
                datos.append((n, nuevo))
        en_form = {n for n, _ in f.campos}
        for n, v in cambios.items():          # selects múltiples sin nada elegido, casillas sin marcar
            if isinstance(v, list) and n not in puestos:
                datos += [(n, str(x)) for x in v]
            elif not isinstance(v, list) and n not in en_form:
                datos.append((n, v))
        return datos

    # ---------- asistente «Reutilizar curso → Importar» ----------
    def importar_actividades(self, destino: int, origen: int, cmids: list[int] | None,
                             secciones: list[int] | None, casillas: dict[str, bool] | None = None) -> str:
        """Recorre el asistente de importación de Moodle (backup/import.php) del curso `origen` al
        `destino`.
        - `casillas`: {setting_root_x: marcada} de «Importar configuraciones» (etapa 1). Las que no
          vengan se dejan como las trae Moodle. Por defecto, lo mínimo para una actividad.
        - `cmids`/`secciones`: si se indican, en el esquema solo quedan marcadas esas actividades y
          secciones (la actividad llega a la sección con el mismo número). None = todo el curso.
        Devuelve el texto de la página final."""
        if casillas is None:
            casillas = {n: False for n in (
                "setting_root_blocks", "setting_root_filters", "setting_root_calendarevents",
                "setting_root_groups", "setting_root_customfield", "setting_root_contentbankcontent",
                "setting_root_legacyfiles", "setting_root_badges")}
        acts = {str(c) for c in cmids} if cmids is not None else None
        secs = {str(x) for x in secciones} if secciones is not None else None
        url = f"{self.base}/backup/import.php?id={destino}&importid={origen}"
        self._limitador.esperar()
        r = self._http.get(url)
        etapas_vistas: list[str] = []
        for _ in range(8):
            if "/login/" in str(r.url):
                raise SesionCaducada("La sesión de Moodle caducó. Vuelve a conectar el navegador.")
            p = LectorFormularios()
            p.feed(r.text)
            f = next((x for x in p.formularios if any(n == "stage" for n, _ in x.campos)), None)
            if f is None:                         # sin formulario de etapa: terminó
                if p.errores:
                    raise ErrorFormulario("Importación: " + "; ".join(p.errores)[:300])
                return r.text
            etapa = dict(f.campos).get("stage", "")
            if etapas_vistas.count(etapa) >= 2:
                raise ErrorFormulario("Importación: Moodle repitió la etapa " + etapa +
                                      (": " + "; ".join(p.errores)[:300] if p.errores else ""))
            etapas_vistas.append(etapa)
            datos = []
            for n, v in f.campos:
                if n in casillas and n in f.checkboxes:
                    continue                      # se pone abajo según lo elegido
                if acts is not None:
                    m = re.fullmatch(r"setting_activity_\w+?_(\d+)_included", n)
                    if m and m.group(1) not in acts:
                        continue
                    m = re.fullmatch(r"setting_section_section_(\d+)_included", n)
                    if m and m.group(1) not in secs:
                        continue
                if re.fullmatch(r"setting_activity_\w+?_\d+_userinfo|setting_section_section_\d+_userinfo", n):
                    continue
                datos.append((n, v))
            # casillas de «Importar configuraciones»: solo las que existen y no están bloqueadas
            datos += [(n, "1") for n, marcar in casillas.items() if marcar and n in f.checkboxes]
            if acts is not None and any(n.startswith("setting_activity_") for n, _ in f.campos) and \
                    not any(n.startswith("setting_activity_") and n.endswith("_included") and v == "1"
                            for n, v in datos):
                raise ErrorFormulario("Importación: la actividad no aparece en la lista del curso origen")
            boton = next((b for b in f.botones if b[0] == "submitbutton"), None)
            if boton:
                datos.append(boton)
            destino_url = httpx.URL(url).join(unescape(f.action or url))
            self._limitador.esperar()
            r = self._http.post(destino_url, content=urlencode(datos), timeout=900,
                                headers={"Content-Type": "application/x-www-form-urlencoded"})
            if r.status_code != 200:
                raise ErrorFormulario(f"Importación: Moodle respondió HTTP {r.status_code}")
        raise ErrorFormulario("Importación: el asistente no terminó")

    def _enviar(self, tipo: str, id_: int, f: _Formulario, datos: list[tuple[str, str]],
                ruta: str | None = None) -> None:
        datos = aplicar_dependencias(datos, f.dependencias)      # igual que haría el navegador
        boton = next((b for b in f.botones if b[0] == "submitbutton2"), None) or \
            next((b for b in f.botones if b[0] == "submitbutton"), None)
        if boton:
            datos.append(boton)
        destino = httpx.URL(self.base + (ruta or ruta_formulario(tipo, id_))).join(unescape(f.action))
        self._limitador.esperar()
        r = self._http.post(destino, content=urlencode(datos),        # conserva orden y repetidos
                            headers={"Content-Type": "application/x-www-form-urlencoded"})
        final = str(r.url)
        if "/login/" in final:
            raise SesionCaducada("La sesión de Moodle caducó. Vuelve a conectar el navegador.")
        if "modedit.php" in final or "editsection.php" in final:
            _, errores = leer_formulario(r.text)
            raise ErrorFormulario("; ".join(errores)[:300] if errores else
                                  "Moodle volvió a mostrar el formulario sin guardar")

    def cerrar_sesion(self) -> None:
        """Logout en Moodle: invalida la cookie."""
        try:
            r = self._get("/my/")
            m = re.search(r'"sesskey":"([^"]+)"', r.text)
            if m:
                self._get(f"/login/logout.php?sesskey={m.group(1)}")
        except httpx.HTTPError:
            pass
        finally:
            self._http.close()


# ---------------------------------------------------------------- inicio de sesión + fachada
class Navegador:
    """Ventana visible solo para iniciar sesión; el trabajo lo hace SesionWeb sin navegador."""

    def __init__(self):
        self._sesion: SesionWeb | None = None
        self._hilo: threading.Thread | None = None
        self._cerrar = threading.Event()
        self._lock = threading.Lock()
        self.error: str | None = None

    def _login(self):
        from playwright.sync_api import sync_playwright
        base = get_settings().base_url
        try:
            with sync_playwright() as pw:
                nav = pw.chromium.launch(channel="chrome", headless=False,
                                         args=["--no-first-run", "--no-default-browser-check"])
                ctx = nav.new_context(viewport=None)          # perfil temporal, en memoria
                pagina = ctx.new_page()
                # Moodle a veces tarda en cargar: no se espera el evento "load" ni se corta por
                # tiempo; la ventana queda abierta y el usuario entra cuando la página aparezca.
                try:
                    pagina.goto(base + "/login/index.php", wait_until="commit", timeout=120000)
                except Exception as e:
                    log.warning("la página de login tardó en responder: %s", type(e).__name__)
                while not self._cerrar.is_set() and nav.is_connected() and ctx.pages:
                    try:
                        r = ctx.request.get(base + "/my/", max_redirects=0, timeout=15000)
                        if r.status == 200:
                            ua = pagina.evaluate("navigator.userAgent")
                            self._sesion = SesionWeb(base, ctx.cookies(base), ua)
                            log.info("sesión web capturada; se cierra la ventana")
                            break
                    except Exception:
                        pass
                    self._cerrar.wait(2)
                try:
                    nav.close()
                except Exception:
                    pass
        except Exception as e:
            log.exception("no se pudo abrir Chrome")
            self.error = str(e)

    def ventana_abierta(self) -> bool:
        return bool(self._hilo and self._hilo.is_alive())

    def abierto(self) -> bool:
        return self.ventana_abierta() or self._sesion is not None

    def abrir(self) -> None:
        with self._lock:
            if self.ventana_abierta():
                return
            self.error = None
            self._cerrar.clear()
            self._hilo = threading.Thread(target=self._login, name="login-moodle", daemon=True)
            self._hilo.start()

    def cerrar(self) -> None:
        self._cerrar.set()
        s, self._sesion = self._sesion, None
        if s:
            s.cerrar_sesion()

    def sesion_activa(self) -> bool:
        return bool(self._sesion and self._sesion.activa())

    def _s(self) -> SesionWeb:
        if not self._sesion:
            raise SesionCaducada("No hay sesión web. Conecta el navegador desde el dashboard.")
        return self._sesion

    def leer_restriccion(self, tipo: str, id_: int) -> str | None:
        return self._s().leer_restriccion(tipo, id_)

    def guardar_restriccion(self, tipo: str, id_: int, esperado: str | None, nuevo: str | None) -> None:
        self._s().guardar_restriccion(tipo, id_, esperado, nuevo)

    def leer_actividad(self, cmid: int, campos_fecha: list[str]) -> dict:
        return self._s().leer_actividad(cmid, campos_fecha)

    def editar_actividad(self, cmid: int, esperado: dict, nuevo: dict) -> None:
        self._s().editar_actividad(cmid, esperado, nuevo)

    def leer_campos(self, cmid: int, nombres: list[str]) -> dict:
        return self._s().leer_campos(cmid, nombres)

    def editar_campos(self, cmid: int, cambios: dict, archivos: dict[str, str] | None = None) -> None:
        self._s().editar_campos(cmid, cambios, archivos)

    def crear_actividad(self, courseid: int, seccion: int, modname: str, cambios: dict,
                        archivos: dict[str, str] | None = None) -> None:
        self._s().crear_actividad(courseid, seccion, modname, cambios, archivos)

    def campos_formulario(self, ruta: str) -> dict:
        return self._s().campos_formulario(ruta)

    def bancos_preguntas(self, courseid: int) -> list[dict]:
        return self._s().bancos_preguntas(courseid)

    def crear_pagina_imagen(self, courseid: int, seccion: int, cambios: dict, imagen: str) -> None:
        self._s().crear_pagina_imagen(courseid, seccion, cambios, imagen)

    def importar_preguntas(self, courseid: int, xml_local: str) -> str:
        return self._s().importar_preguntas(courseid, xml_local)

    def importar_actividades(self, destino: int, origen: int, cmids: list[int] | None,
                             secciones: list[int] | None, casillas: dict[str, bool] | None = None) -> str:
        return self._s().importar_actividades(destino, origen, cmids, secciones, casillas)


_navegador: Navegador | None = None


def get_navegador() -> Navegador:
    global _navegador
    if _navegador is None:
        _navegador = Navegador()
    return _navegador


def set_navegador(n) -> None:
    """Para pruebas: reemplaza el navegador por uno falso."""
    global _navegador
    _navegador = n
