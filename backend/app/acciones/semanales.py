"""Subir los recursos semanales de las aulas bimestrales (maestros) desde SharePoint.

Distinta de «Subir material de estudio SharePoint (RAP)»: esta trabaja con las aulas normales
(p. ej. Maestros 2025), cuyo formato es un mosaico por semana.

Para el aula ESP07 se busca en las carpetas sincronizadas `.../ESP07/05 Recursos aula final/`
y, por cada carpeta `NN Semana N`, se crea en el mosaico «Semana N», en este orden:
1. 01 Lección semanal: el PDF como recurso «Lección semanal N».
2. 02 Aplicación interactiva: .zip → SCORM; .png/.jpg → página con la imagen; .url (Vimeo) → URL.
   Los .pptx y las carpetas (Storyline sin empaquetar) no se suben.
3. 03 Material complementario: una URL por fila de la tabla del Word (nombre, enlace, descripción).
4. 04 Evaluaciones: el Excel de preguntas se convierte a Moodle XML y se importa al banco del
   aula (ESP07.EXPL01, ESP07.Format01, ESP07.Parcial01...); luego se crea el cuestionario con
   la configuración del Word (tiempo, intentos, instrucciones) y preguntas aleatorias del banco
   («Para que se visualicen N»), con los puntajes del Word.
Cada recurso lleva como marca su código (el del nombre del archivo, p. ej. ESP07.1.711).
Lo que el aula ya tiene no se toca. Usa la sesión web; no se revierte.
"""
import os
import pathlib
import re
import tempfile
import threading
import time
from html import escape
from typing import ClassVar

from pydantic import BaseModel, Field

from ..moodle import api
from ..moodle.navegador import get_navegador
from . import xml_preguntas as xp
from .base import Accion

norm = xp.norm
_lock = threading.Lock()
_indices: dict[tuple, tuple[float, dict]] = {}
_libros: dict[tuple, list[dict]] = {}

APP_EXT = {".zip": "scorm", ".png": "pagina", ".jpg": "pagina", ".jpeg": "pagina", ".url": "url"}
HOJAS = (".xlsx", ".ods")
SUFIJO_TIPO = {"multichoice": "OM", "essay": "EN", "truefalse": "VF", "matching": "EMP", "numerical": "NUM",
               "gapselect": "LD", "shortanswer": "RC", "ddwtos": "AR", "description": "DES"}
ROMANO = {1: "i", 2: "ii", 3: "iii"}


# ---------------------------------------------------------------- SharePoint
def indice(carpetas: list[str], refrescar: bool = False) -> dict[str, list[str]]:
    """{CÓDIGO: [rutas de «05 Recursos aula final»]} en el orden de `carpetas`."""
    clave = tuple(carpetas)
    with _lock:
        t, d = _indices.get(clave, (0.0, None))
        if not refrescar and d is not None and time.monotonic() - t < 300:
            return d
    out: dict[str, list[str]] = {}
    for raiz in carpetas:
        prof0 = raiz.rstrip("\\/").count(os.sep)
        for base, dirs, _ in os.walk(raiz):
            if base.count(os.sep) - prof0 >= 5:
                dirs[:] = []
                continue
            for d in list(dirs):
                if not re.fullmatch(r"[A-Za-z]{2,6}\d{1,4}[A-Za-z]?", d):
                    continue
                try:
                    hijos = os.listdir(os.path.join(base, d))
                except OSError:
                    continue
                r05 = next((h for h in hijos if "recursos aula final" in norm(h)), None)
                if r05:
                    out.setdefault(d.upper(), []).append(os.path.join(base, d, r05))
                    dirs.remove(d)
    with _lock:
        _indices[clave] = (time.monotonic(), out)
    return out


def semanas(ruta05: str) -> dict[int, dict[str, list[str]]]:
    """{semana: {"lec"|"app"|"mc"|"ev": [archivos]}} de «05 Recursos aula final»."""
    out: dict[int, dict[str, list[str]]] = {}
    ruta05 = larga(ruta05, forzar=len(ruta05) > 150)             # las subcarpetas alargan la ruta
    for d in sorted(os.listdir(ruta05)):
        m = re.search(r"semana\s*(\d+)", norm(d))
        p = os.path.join(ruta05, d)
        if not m or not os.path.isdir(p):
            continue
        sem = out.setdefault(int(m.group(1)), {"lec": [], "app": [], "mc": [], "ev": []})
        for sub in sorted(os.listdir(p)):
            n, ps = norm(sub), os.path.join(p, sub)
            if not os.path.isdir(ps):
                continue
            clave = ("lec" if "leccion" in n else "app" if "aplicacion" in n else
                     "mc" if "complementario" in n else "ev" if "evaluacion" in n else None)
            if clave:
                sem[clave] += [os.path.join(ps, f) for f in sorted(os.listdir(ps))
                               if os.path.isfile(os.path.join(ps, f)) and not f.startswith(("~$", "."))]
    return out


def codigo(ruta: str, short: str) -> tuple[str, int | None]:
    """(marca, número de 3 dígitos) a partir del nombre del archivo, corrigiendo errores comunes:
    ESPE07.1.711 → ESP07.1.711, «ESP07,1.602» → ESP07.1.602, U2.ESP07.2.102 → ESP07.2.102."""
    s = pathlib.Path(ruta).stem.upper().replace(",", ".").replace(" ", ".")
    m = re.search(r"(?:\.(\d))?\.(\d{3})(?:[._][A-Z]+)?$", s)
    if not m:
        return pathlib.Path(ruta).stem, None
    return (f"{short}.{m.group(1)}.{m.group(2)}" if m.group(1) else f"{short}.{m.group(2)}"), int(m.group(2))


def preguntas(ruta: str) -> list[dict]:
    st = os.stat(ruta)
    k = (ruta, st.st_size, st.st_mtime)
    if k not in _libros:
        _libros[k] = xp.preguntas_de_libro(ruta)
    return _libros[k]


_titulos_img: dict[tuple, str] = {}
OCR_PS1 = pathlib.Path(__file__).with_name("ocr_windows.ps1")
LOGO = re.compile(r"^(ecs|escuela de|comercio|y servicios|escuela de comercio( y servicios)?)$", re.I)


def larga(ruta: str, forzar: bool = False) -> str:
    """Ruta usable aunque pase el límite de 260 caracteres de Windows (carpetas de OneDrive)."""
    if os.name == "nt" and (forzar or len(ruta) > 240) and not ruta.startswith("\\\\?\\"):
        return "\\\\?\\" + os.path.abspath(ruta).replace("/", "\\")
    return ruta


def lineas_ocr(ruta: str) -> list[dict]:
    """Líneas de texto de la imagen con el OCR de Windows (local, sin internet). Se lee una copia
    en una carpeta temporal (rutas cortas, sin caracteres raros)."""
    import json
    import shutil
    import subprocess
    with tempfile.TemporaryDirectory() as d:
        copia = os.path.join(d, "img" + pathlib.Path(ruta).suffix.lower())
        shutil.copyfile(larga(ruta), copia)
        r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(OCR_PS1),
                            "-Ruta", copia], capture_output=True, timeout=120,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if r.returncode != 0:
        raise RuntimeError(r.stderr.decode("utf-8", "ignore").strip()[:200] or "OCR de Windows falló")
    return json.loads(r.stdout.decode("utf-8-sig")).get("lineas") or []


def titulo_de_lineas(lineas: list[dict]) -> str:
    """El título: el primer bloque de texto grande de la parte de arriba, sin el logo ECS.
    Se juntan las líneas seguidas del mismo tamaño (títulos en dos renglones)."""
    def es_texto(t):                      # descarta logos y ruido del OCR («IUL-:»)
        letras = sum(c.isalpha() for c in t)
        return letras >= 4 and letras >= len(t.replace(" ", "")) * 0.6
    ls = sorted((l for l in lineas if l.get("texto", "").strip() and not LOGO.match(l["texto"].strip())
                 and es_texto(l["texto"].strip()) and 0.05 <= l["y"] < 0.45),
                key=lambda l: (round(l["y"], 3), l["x"]))
    if not ls:
        return ""
    arriba = [l for l in ls if l["y"] < ls[0]["y"] + 0.12]
    grande = max(l["alto"] for l in arriba)
    ini = next(i for i, l in enumerate(ls) if l["alto"] >= grande * 0.7)
    partes, ultimo = [" ".join(ls[ini]["texto"].split())], ls[ini]
    for l in ls[ini + 1:]:
        t = " ".join(l["texto"].split())
        if any(o is not l and abs(o["y"] - l["y"]) < l["alto"] * 0.5 for o in ls):
            break                         # renglón con varias columnas: ya no es el título
        if abs(l["alto"] - ultimo["alto"]) <= min(l["alto"], ultimo["alto"]) * 0.4 and l["y"] - ultimo["y"] <= ultimo["alto"] * 2.2 \
                and len(partes) < 3 and len("".join(partes)) + len(t) <= 140:
            # renglón que sigue la frase → espacio; subtítulo que empieza con mayúscula → «: »
            sigue = re.search(r"\b(en|de|del|la|las|el|los|y|e|o|a|al|con|para|por|un|una|the|of|and|to|in|for)$",
                              partes[-1], re.I)        # el renglón anterior queda a mitad de frase
            sep = ": " if t[:1].isupper() and not sigue and not partes[-1].endswith((":", ",", ";", "-", "–")) else " "
            partes.append(sep + t)
            ultimo = l
        else:
            break
    titulo = "".join(partes).strip(" :-–.")
    return re.sub(r"\bEI(?= [a-záéíóúñ])", "El", titulo)       # el OCR confunde «El» con «EI»


def titulo_imagen(ruta: str) -> str:
    st = os.stat(larga(ruta))
    k = (ruta, st.st_size, st.st_mtime)
    if k not in _titulos_img:
        _titulos_img[k] = titulo_de_lineas(lineas_ocr(ruta))
    return _titulos_img[k]


def url_de_acceso(ruta: str) -> str | None:
    try:
        texto = pathlib.Path(ruta).read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return None
    m = re.search(r"^URL=(\S+)", texto, re.M)
    return m.group(1) if m else None


def filas_material(ruta: str) -> list[dict]:
    """[{nombre, enlace, descripcion, codigo}] de la tabla del Word de material complementario."""
    out = []
    for tabla in xp.docx_tablas(ruta):
        cols = None
        for fila in tabla:
            textos = [norm(c["texto"]) for c in fila]
            if cols is None:
                if any(t == "nombre" for t in textos) and any("enlace" in t for t in textos):
                    cols = {"nombre": textos.index("nombre"),
                            "enlace": next(i for i, t in enumerate(textos) if "enlace" in t),
                            "desc": next((i for i, t in enumerate(textos) if "descripcion" in t), None)}
                continue
            g = lambda i: fila[i] if i is not None and i < len(fila) else {"texto": "", "enlaces": []}  # noqa: E731
            enlace = (g(cols["enlace"])["enlaces"] or [""])[0]
            nombre = g(cols["nombre"])["texto"].split("\n")[0].strip()
            if not enlace or not nombre:
                continue
            cod = next((c["texto"].strip() for c in reversed(fila)
                        if re.fullmatch(r"[A-Za-z]+\d+(\.[A-Za-z0-9]+)*\.\d{3}", c["texto"].strip())), "")
            out.append({"nombre": nombre, "enlace": enlace, "descripcion": g(cols["desc"])["texto"].strip(),
                        "codigo": cod})
    return out


# ---------------------------------------------------------------- evaluaciones
def tipo_eval(texto: str, num: int | None) -> str | None:
    """Tipo de evaluación: por el código del archivo (601, 102, 201...) y, si el código no es de
    evaluación (p. ej. ESPE07.1.711), por el texto (título del Word o «Tipo Evaluación» del Excel)."""
    por_num = {6: "expl", 1: "form", 2: "parcial", 4: "parcial", 3: "integ", 5: "integ", 9: "recu"}.get((num or 0) // 100)
    if por_num:
        return por_num
    t = norm(texto)
    for clave, palabra in (("expl", "explorando"), ("recu", "recuperativ"), ("integ", "integrador"),
                           ("parcial", "parcial"), ("form", "formativ"), ("form", "glosario")):
        if palabra in t:
            return clave
    return None


def ordinal(tipo: str, num: int | None, texto: str, semana: int) -> int:
    if tipo == "expl":
        return semana
    if tipo in ("parcial", "integ"):
        if num and num // 100 in (2, 3, 4, 5):
            return {2: 1, 3: 1, 4: 2, 5: 2}[num // 100]
        return 2 if re.search(r"(parcial|integradora)\s*(ii|2)\b", norm(texto)) else 1
    if tipo == "form":
        return num % 100 if num and num // 100 == 1 and num % 100 else semana
    return 1


def nombre_banco(short: str, tipo: str, k: int) -> str:
    return {"expl": f"{short}.EXPL{k:02d}", "form": f"{short}.Format{k:02d}", "parcial": f"{short}.Parcial{k:02d}",
            "integ": f"{short}.Integradora{k:02d}", "recu": f"{short}.Recuperativa"}[tipo]


def patron_banco(short: str, tipo: str, k: int) -> re.Pattern:
    s = re.escape(short.lower())
    cola = {"expl": rf"expl0*{k}", "form": rf"format0*{k}", "parcial": rf"parcial0*{k}",
            "integ": rf"integradora0*{k}", "recu": r"recuperativa\d*"}[tipo]
    return re.compile(rf"^{s}\.{cola}$", re.I)


def nombre_cuestionario(tipo: str, k: int, semana: int) -> str:
    return {"expl": f"Cuestionario: Explorando lo aprendido – Semana {semana}",
            "form": f"Cuestionario Formativo - Semana {semana}",
            "parcial": f"Evaluación Parcial {k}", "integ": f"Evaluación Integradora {k}",
            "recu": "Evaluación Recuperativa"}[tipo]


def cuestionario_existe(nombres: list[tuple[str, int]], tipo: str, k: int, semana: int, seccion: int) -> str | None:
    """Nombre del cuestionario del aula que ya corresponde a esta evaluación (o None)."""
    for nombre, sec in nombres:
        n = norm(re.sub(r"[^\w\s]", " ", nombre))
        if tipo == "expl" and "explorando" in n and re.search(rf"\bsemana 0?{semana}\b", n):
            return nombre
        if tipo == "form" and "formativ" in n and (sec == seccion or re.search(rf"\b(unidad|semana) 0?{k}\b", n)):
            return nombre
        if tipo in ("parcial", "integ"):
            palabra = "parcial" if tipo == "parcial" else "integradora"
            if re.search(rf"\b{palabra} (0?{k}|{ROMANO[k]})\b", n):
                return nombre
        if tipo == "recu" and "recuperativ" in n:
            return nombre
    return None


NUMEROS = {"un": 1, "una": 1, "uno": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5, "seis": 6, "siete": 7,
           "ocho": 8, "nueve": 9, "diez": 10, "once": 11, "doce": 12, "quince": 15, "veinte": 20,
           "veinticinco": 25, "treinta": 30}
TIPO_PALABRAS = [(r"seleccion multiple|opcion multiple|alternativa", "multichoice"), (r"ensayo|desarrollo", "essay"),
                 (r"verdadero|falso", "truefalse"), (r"pareado|emparejamiento|relacion", "matching"),
                 (r"numeric", "numerical"), (r"desplegable|palabra perdida", "gapselect")]


def _numero(s: str) -> int | None:
    s = s.strip()
    return int(s) if s.isdigit() else NUMEROS.get(s)


def config_word(parrafos: list[str]) -> dict:
    """Tiempo (min), intentos (0 = ilimitados), instrucciones y por tipo de pregunta: cuántas se
    muestran y cuánto vale cada una, según el Word de la evaluación."""
    cfg: dict = {"tiempo": None, "intentos": None, "grupos": {}, "intro": ""}
    actual = None
    for p in parrafos:
        n = norm(p)
        if cfg["tiempo"] is None and (m := re.search(r"tiempo[^:]*:\s*(\d+)\s*(hora|h\b)?", n)):
            cfg["tiempo"] = int(m.group(1)) * (60 if m.group(2) else 1)
        if cfg["intentos"] is None and (m := re.search(r"intentos[^:]*:\s*(ilimitad\w*|\d+)", n)):
            cfg["intentos"] = 0 if m.group(1).startswith("ilimitad") else int(m.group(1))
        tipo = next((t for rx, t in TIPO_PALABRAS if re.search(rx, n)), None)
        if tipo and re.search(r"pregunta", n):
            actual = tipo
        m = re.search(r"visualic\w*\s+(?:las\s+|los\s+)?(\w+)", n)
        vale = re.search(r"vale\w*\s+(\d+(?:[.,]\d+)?)\s*punto|(\d+(?:[.,]\d+)?)\s*pts?\b", n)
        g = cfg["grupos"].setdefault(actual, {}) if (m or vale) else None
        if m and _numero(m.group(1)):
            g["mostrar"] = _numero(m.group(1))
        if vale:
            g["puntaje"] = float((vale.group(1) or vale.group(2)).replace(",", "."))
    # instrucciones: desde después del título hasta «Instrucciones específicas»
    ini = next((i + 1 for i, p in enumerate(parrafos) if re.match(r"cuestionario|evaluacion", norm(p))), 0)
    fin = next((i for i, p in enumerate(parrafos) if norm(p).startswith("instrucciones especificas")), len(parrafos))
    cfg["intro"] = "".join(f"<p>{escape(p)}</p>" for p in parrafos[ini:fin])
    return cfg


def grupos_preguntas(qs: list[dict], cfg: dict) -> tuple[list[dict], list[str]]:
    """[{tipo, preguntas, mostrar, puntaje}] por tipo de pregunta, con lo pedido en el Word."""
    avisos = []
    por_tipo: dict[str, list[dict]] = {}
    for q in qs:
        por_tipo.setdefault(q["type"], []).append(q)
    sueltos = cfg["grupos"].get(None, {})
    out = []
    for tipo, lista in por_tipo.items():
        g = cfg["grupos"].get(tipo) or (sueltos if len(por_tipo) == 1 or not cfg["grupos"].keys() - {None} else {})
        mostrar = g.get("mostrar") or len(lista)
        if mostrar > len(lista):
            avisos.append(f"el Word pide mostrar {mostrar} preguntas de {tipo} pero el Excel trae {len(lista)}")
            mostrar = len(lista)
        out.append({"tipo": tipo, "preguntas": lista, "mostrar": mostrar, "puntaje": g.get("puntaje")})
    return out, avisos


# ---------------------------------------------------------------- acción
class ParamsSemanales(BaseModel):
    carpetas: list[str] = Field(min_length=1)
    leccion: bool = True
    aplicacion: bool = True
    material: bool = True
    evaluaciones: bool = True
    semanas: list[int] = Field(default_factory=list)          # vacío = todas
    nombre_scorm: str = Field("Aplicación interactiva", min_length=1)
    nombre_pagina: str = Field("Infografía", min_length=1)
    nombre_video: str = Field("Video", min_length=1)


class AccionSemanales(Accion):
    nombre = "subir_semanales"
    descripcion = "Subir los recursos semanales de SharePoint (lección, aplicación, material y evaluaciones)."
    requiere_navegador: ClassVar[bool] = True
    reversible: ClassVar[bool] = False
    max_concurrencia: ClassVar[int] = 1
    Params = ParamsSemanales

    def preparar(self, client, p: ParamsSemanales):
        faltan = [c for c in p.carpetas if not pathlib.Path(c).is_dir()]
        if faltan:
            raise ValueError("No existen estas carpetas en el PC (¿OneDrive sincronizado?): " + "; ".join(faltan))
        if not get_navegador().sesion_activa():
            raise ValueError("Conecta la sesión web («Conectar» en el panel lateral): los recursos se "
                             "crean desde Moodle con tu sesión.")
        if not (p.leccion or p.aplicacion or p.material or p.evaluaciones):
            raise ValueError("Elige al menos un tipo de recurso para subir.")
        indice(p.carpetas, refrescar=True)
        return p

    def leer_estado(self, client, curso):
        raise NotImplementedError("Usa leer() con los parámetros")

    # ------------------------------------------------------------------ lectura y plan
    def leer(self, client, curso, p: ParamsSemanales) -> dict:
        raw = api.get_course_raw(client, curso.id)
        corto, completo = (raw.get("shortname") or "").strip(), (raw.get("fullname") or "").strip()
        corto = re.sub(r"\s*\([^)]*\)\s*$", "", corto)        # «ESP130(NEW)» → ESP130
        # En algunos maestros el código de la asignatura está en el nombre completo (ESP130) y el
        # nombre corto es otro (ESP152): manda el nombre completo si es un código.
        es_codigo = lambda s: bool(re.fullmatch(r"[A-Za-z]{2,6}\d{1,4}[A-Za-z]?", s))  # noqa: E731
        candidatos = list(dict.fromkeys(x for x in ((completo if es_codigo(completo) else ""), corto) if x))
        idx = indice(p.carpetas)
        short = next((c for c in candidatos if idx.get(c.upper())), None)
        if short is None:
            raise LookupError(f"No hay carpeta {' ni '.join(candidatos)} con «05 Recursos aula final» en "
                              "SharePoint: se omite")
        rutas = idx[short.upper()]
        avisos = []
        if short != corto:
            avisos.append(f"Se usa la carpeta {short} (nombre del aula); el nombre corto es {corto}")
        if len(rutas) > 1:
            avisos.append(f"Hay {len(rutas)} carpetas {short} en SharePoint; se usa {rutas[0]}")
        secs = api.get_contents(client, curso.id)
        por_semana = {}
        for s in secs:
            m = re.fullmatch(r"semana\s*0?(\d+)", norm(s.get("name") or ""))
            if m:
                por_semana[int(m.group(1))] = s
        mods = [(m, s) for s in secs for m in s.get("modules", [])]
        urls_aula = {self._url(u.get("externalurl")) for u in api.urls(client, curso.id)} if \
            any(m["modname"] == "url" for m, _ in mods) else set()
        quizzes = [(m["name"], s["section"]) for m, s in mods if m["modname"] == "quiz"]
        plan: list[dict] = []
        evals: list[dict] = []

        for w, carp in sorted(semanas(rutas[0]).items()):
            if p.semanas and w not in p.semanas:
                continue
            sec = por_semana.get(w)
            if sec is None:
                if any(carp.values()):
                    avisos.append(f"Semana {w}: el aula no tiene el mosaico «Semana {w}»; se omite")
                continue
            en_sec = [m for m in sec.get("modules", [])]
            nombres_sec = {norm(m["name"]) for m in en_sec}
            base = {"semana": w, "seccion": sec["section"]}

            def item(tipo, nombre, existe, **kw):
                plan.append({**base, "tipo": tipo, "nombre": nombre, "existe": bool(existe), **kw})

            # 1. lección semanal
            if p.leccion:
                pdfs = [f for f in carp["lec"] if f.lower().endswith(".pdf")]
                otros = [os.path.basename(f) for f in carp["lec"] if not f.lower().endswith(".pdf")]
                if not pdfs:
                    avisos.append(f"Semana {w}: falta el PDF de la lección" + (f" (hay {', '.join(otros)})" if otros else ""))
                else:
                    if len(pdfs) > 1:
                        avisos.append(f"Semana {w}: hay {len(pdfs)} PDF de lección; se usa {os.path.basename(pdfs[0])}")
                    nombre = f"Lección semanal {w}"
                    item("leccion", nombre, norm(nombre) in nombres_sec, archivo=pdfs[0],
                         marca=codigo(pdfs[0], short)[0])
            # 2. aplicación interactiva
            if p.aplicacion:
                apps = [f for f in carp["app"] if pathlib.Path(f).suffix.lower() in APP_EXT]
                cuenta: dict[str, int] = {}
                for f in apps:
                    t = APP_EXT[pathlib.Path(f).suffix.lower()]
                    cuenta[t] = cuenta.get(t, 0) + 1
                vistos: dict[str, int] = {}
                for f in apps:
                    t = APP_EXT[pathlib.Path(f).suffix.lower()]
                    vistos[t] = vistos.get(t, 0) + 1
                    base_n = {"scorm": p.nombre_scorm, "pagina": p.nombre_pagina, "url": p.nombre_video}[t]
                    nombre = base_n + (f" {vistos[t]}" if cuenta[t] > 1 else "")
                    marca = codigo(f, short)[0]
                    if t == "scorm":
                        item("scorm", nombre, any(m["modname"] == "scorm" for m in en_sec), archivo=f, marca=marca)
                    elif t == "pagina":
                        # la infografía se llama como su título (texto grande de arriba de la imagen)
                        try:
                            titulo = titulo_imagen(f)
                        except Exception as e:
                            titulo = ""
                            avisos.append(f"Semana {w}: no se pudo leer el título de {os.path.basename(f)} "
                                          f"({str(e)[:80]}); se llama «{nombre}»")
                        if titulo:
                            nombre = titulo[:250]
                        elif not any(f"«{nombre}»" in a for a in avisos):
                            avisos.append(f"Semana {w}: {os.path.basename(f)} no tiene un título legible; "
                                          f"se llama «{nombre}»")
                        item("pagina", nombre, norm(nombre) in nombres_sec, archivo=f, marca=marca)
                    else:
                        u = url_de_acceso(f)
                        if not u:
                            avisos.append(f"Semana {w}: {os.path.basename(f)} no tiene enlace")
                            continue
                        item("url", nombre, self._url(u) in urls_aula, url=u, marca=None, descripcion="")
            # 3. material complementario
            if p.material:
                for f in carp["mc"]:
                    if not f.lower().endswith(".docx"):
                        continue
                    filas = filas_material(f)
                    if not filas:
                        avisos.append(f"Semana {w}: {os.path.basename(f)} no tiene filas con enlace")
                    for r in filas:
                        item("url", r["nombre"], self._url(r["enlace"]) in urls_aula, url=r["enlace"],
                             descripcion=r["descripcion"], marca=r["codigo"] or codigo(f, short)[0])
            # 4. evaluaciones
            if p.evaluaciones:
                ev = self._evaluaciones(carp["ev"], short, w, avisos)
                for e in ev:
                    existe = cuestionario_existe(quizzes, e["tipo"], e["k"], w, sec["section"])
                    e.update(base, existe=bool(existe), tipo_item="cuestionario")
                    if existe and norm(existe) != norm(e["nombre"]):
                        e["ya_como"] = existe
                    evals.append(e)
                    plan.append({**base, "tipo": "cuestionario", "nombre": e["nombre"], "existe": bool(existe),
                                 "eval": len(evals) - 1})

        # bancos: solo si hay cuestionarios por crear
        bancos = []
        if any(not e["existe"] for e in evals):
            bancos = get_navegador().bancos_preguntas(curso.id)
            for e in evals:
                if not e["existe"]:
                    e["banco"] = self._banco(bancos, short, e, avisos)
        # el mismo enlace en dos semanas suele ser un error de copia en el Word
        vistos: dict[str, int] = {}
        for it in plan:
            if it["tipo"] == "url" and not it["existe"]:
                u = self._url(it["url"])
                if u in vistos and vistos[u] != it["semana"]:
                    avisos.append(f"Semana {it['semana']}: «{it['nombre']}» tiene el mismo enlace que un recurso "
                                  f"de la semana {vistos[u]}")
                vistos.setdefault(u, it["semana"])
        clave = lambda it: f"S{it['semana']} {it['tipo']} {it['nombre']}"  # noqa: E731
        return {"presentes": sorted(clave(it) for it in plan if it["existe"]),
                "_todos": sorted(clave(it) for it in plan), "_curso": short, "_plan": plan, "_evals": evals,
                "_avisos": avisos}

    @staticmethod
    def _url(u: str | None) -> str:
        return (u or "").strip().rstrip("/").replace("http://", "https://").lower()

    def _evaluaciones(self, archivos: list[str], short: str, w: int, avisos: list[str]) -> list[dict]:
        """Empareja Word (configuración) y Excel (preguntas) por tipo de evaluación."""
        words, libros = [], []
        for f in archivos:
            marca, num = codigo(f, short)
            if f.lower().endswith(".docx"):
                ps = xp.docx_parrafos(f)
                cabecera = " ".join(ps[:8])
                t = tipo_eval(cabecera, num)
                words.append({"ruta": f, "tipo": t, "k": ordinal(t, num, cabecera, w) if t else 0, "marca": marca,
                              "glosario": "plantilla glosario" in norm(cabecera), "parrafos": ps})
            elif f.lower().endswith(HOJAS):
                try:
                    qs = preguntas(f)
                except Exception as e:      # archivo dañado o con otra estructura
                    avisos.append(f"Semana {w}: no se pudo leer {os.path.basename(f)} ({type(e).__name__})")
                    continue
                if not qs:
                    avisos.append(f"Semana {w}: {os.path.basename(f)} no tiene preguntas con la plantilla")
                    continue
                texto = qs[0].get("tipo_eval", "")
                t = tipo_eval(texto, num)
                libros.append({"ruta": f, "tipo": t, "k": ordinal(t, num, texto, w) if t else 0, "marca": marca,
                               "preguntas": qs})
        out = []
        usados = set()
        for lb in libros:
            if not lb["tipo"]:
                avisos.append(f"Semana {w}: no se reconoce qué evaluación es {os.path.basename(lb['ruta'])}")
                continue
            wd = next((x for x in words if id(x) not in usados and x["tipo"] == lb["tipo"] and x["k"] == lb["k"]), None) \
                or next((x for x in words if id(x) not in usados and x["tipo"] == lb["tipo"]), None)
            if wd:
                usados.add(id(wd))
            else:
                avisos.append(f"Semana {w}: falta el Word de {os.path.basename(lb['ruta'])}; se crea con la "
                              "configuración por defecto")
            cfg = config_word(wd["parrafos"]) if wd else {"tiempo": None, "intentos": None, "grupos": {}, "intro": ""}
            grupos, av = grupos_preguntas(lb["preguntas"], cfg)
            avisos += [f"Semana {w}: {a}" for a in av]
            marca = (wd or lb)["marca"]
            if lb["marca"] != (wd or lb)["marca"]:
                avisos.append(f"Semana {w}: el Word y el Excel tienen códigos distintos "
                              f"({os.path.basename(wd['ruta'])} / {os.path.basename(lb['ruta'])})")
            out.append({"tipo": lb["tipo"], "k": lb["k"], "nombre": nombre_cuestionario(lb["tipo"], lb["k"], w),
                        "marca": marca, "excel": lb["ruta"], "word": wd["ruta"] if wd else None, "config": cfg,
                        "grupos": grupos,
                        "n_preguntas": len(lb["preguntas"])})
        for wd in words:
            if id(wd) in usados:
                continue
            nombre = os.path.basename(wd["ruta"])
            if wd["glosario"]:
                avisos.append(f"Semana {w}: {nombre} es un glosario (formativa); los glosarios aún no se crean")
            else:
                avisos.append(f"Semana {w}: {nombre} no tiene su Excel de preguntas; no se crea el cuestionario")
        return out

    @staticmethod
    def _ruta_banco(bancos: list[dict], i: int) -> list[str]:
        """Nombres desde la raíz del contexto hasta el banco i (según el nivel en la lista)."""
        cadena = [bancos[i]["nombre"]]
        nivel = bancos[i]["nivel"]
        for j in range(i - 1, -1, -1):
            if bancos[j]["contexto"] != bancos[i]["contexto"]:
                break
            if bancos[j]["nivel"] < nivel:
                cadena.insert(0, bancos[j]["nombre"])
                nivel = bancos[j]["nivel"]
                if nivel == 0:
                    break
        return cadena

    def _banco(self, bancos: list[dict], short: str, e: dict, avisos: list[str]) -> dict:
        """Banco donde van las preguntas: el que ya existe (aunque se escriba distinto) o uno nuevo
        dentro de la categoría principal del aula."""
        del_curso = [(i, b) for i, b in enumerate(bancos) if b["contexto"].lower().startswith("curso")]
        rx = patron_banco(short, e["tipo"], e["k"])
        hallados = [(i, b) for i, b in del_curso if rx.match(b["nombre"].strip())]
        hijos = lambda i: [b for j, b in del_curso if j > i and self._ruta_banco(bancos, j)[:-1] == self._ruta_banco(bancos, i)]  # noqa: E731
        total = lambda i, b: (b["preguntas"] or 0) + sum(h["preguntas"] or 0 for h in hijos(i))  # noqa: E731
        if hallados:
            if len(hallados) > 1:
                avisos.append(f"El aula tiene {len(hallados)} bancos «{hallados[0][1]['nombre']}»; se usa el que "
                              "tiene más preguntas")
            i, b = max(hallados, key=lambda x: total(*x))
            return {"ruta": self._ruta_banco(bancos, i), "preguntas": total(i, b),
                    "hijos": [h["nombre"] for h in hijos(i)], "nuevo": False}
        raiz = next((b for _, b in del_curso if b["nivel"] == 0 and b["nombre"].strip().lower() == short.lower()), None) \
            or next((b for _, b in del_curso if b["nivel"] == 0 and norm(b["nombre"]) == norm(f"por defecto en {short}")), None) \
            or next((b for _, b in del_curso if b["nivel"] == 0), None)
        if raiz is None:
            raise LookupError("No se encontró la categoría principal del banco de preguntas del aula")
        return {"ruta": [raiz["nombre"], nombre_banco(short, e["tipo"], e["k"])], "preguntas": 0, "hijos": [],
                "nuevo": True}

    def calcular(self, estado, p: ParamsSemanales, curso):
        adv = list(estado["_avisos"])
        pasos = []
        evals = estado["_evals"]
        for it in estado["_plan"]:
            if it["existe"]:
                continue
            s = f"Semana {it['semana']}: "
            if it["tipo"] == "leccion":
                pasos.append(s + f"subir «{it['nombre']}» ({os.path.basename(it['archivo'])}), marca {it['marca']}")
            elif it["tipo"] == "scorm":
                pasos.append(s + f"subir el SCORM «{it['nombre']}» ({os.path.basename(it['archivo'])}), marca {it['marca']}")
            elif it["tipo"] == "pagina":
                pasos.append(s + f"crear la página «{it['nombre']}» con {os.path.basename(it['archivo'])}, marca {it['marca']}")
            elif it["tipo"] == "url":
                pasos.append(s + f"crear la URL «{it['nombre']}» ({it['url']})" + (f", marca {it['marca']}" if it['marca'] else ""))
            elif it["tipo"] == "cuestionario":
                e = evals[it["eval"]]
                b = e["banco"]
                banco = " / ".join(b["ruta"][1:]) or b["ruta"][0]
                if b["preguntas"]:
                    origen = f"usa el banco {banco} ({b['preguntas']} preguntas, no se importa)"
                else:
                    origen = f"importa {e['n_preguntas']} preguntas de {os.path.basename(e['excel'])} al banco {banco}" + \
                        (" (nuevo)" if b["nuevo"] else "")
                muestra = ", ".join(f"{g['mostrar']} de {g['tipo']}" + (f" × {g['puntaje']:g} pts" if g["puntaje"] else "")
                                    for g in e["grupos"])
                c = e["config"]
                conf = ", ".join(x for x in (f"{c['tiempo']} min" if c["tiempo"] else "",
                                             ("intentos ilimitados" if c["intentos"] == 0 else f"{c['intentos']} intentos")
                                             if c["intentos"] is not None else "") if x)
                pasos.append(s + f"crear el cuestionario «{e['nombre']}»: {origen}; muestra {muestra}"
                             + (f"; {conf}" if conf else "") + f"; marca {e['marca']}")
        if not pasos:
            if not adv:
                adv.append("Ya tiene sus recursos")
            return dict(estado), adv
        despues = dict(estado)
        despues["presentes"] = estado["_todos"]
        despues["_detalle"] = [{"texto": x} for x in pasos]
        return despues, adv

    # ------------------------------------------------------------------ aplicar
    def aplicar(self, client, curso, antes, despues, p: ParamsSemanales):
        nav = get_navegador()
        notas = []
        for it in antes["_plan"]:
            if it["existe"]:
                continue
            sec, marca = it["seccion"], [it["marca"]] if it.get("marca") else []
            if it["tipo"] == "leccion":
                nav.crear_actividad(curso.id, sec, "resource", {"name": it["nombre"], "tags[]": marca},
                                    {"files": it["archivo"]})
            elif it["tipo"] == "scorm":
                nav.crear_actividad(curso.id, sec, "scorm", {"name": it["nombre"], "tags[]": marca},
                                    {"packagefile": it["archivo"]})
            elif it["tipo"] == "pagina":
                nav.crear_pagina_imagen(curso.id, sec, {"name": it["nombre"], "tags[]": marca}, it["archivo"])
            elif it["tipo"] == "url":
                cambios = {"name": it["nombre"], "externalurl": it["url"], "tags[]": marca}
                if it.get("descripcion"):
                    cambios["introeditor[text]"] = "".join(f"<p>{escape(x)}</p>" for x in it["descripcion"].split("\n"))
                nav.crear_actividad(curso.id, sec, "url", cambios)
            elif it["tipo"] == "cuestionario":
                notas += self._cuestionario(client, nav, curso, antes["_evals"][it["eval"]], antes["_curso"])
        return "; ".join(notas) or None

    def _cuestionario(self, client, nav, curso, e: dict, short: str) -> list[str]:
        notas = []
        b = e["banco"]
        varios = len(e["grupos"]) > 1
        destinos = {g["tipo"]: b["ruta"] + ([f"{b['ruta'][-1]}.{SUFIJO_TIPO.get(g['tipo'], g['tipo'])}"] if varios else [])
                    for g in e["grupos"]}
        if not b["preguntas"]:
            xml = xp.generar_xml_bancos([("$course$/top/" + "/".join(destinos[g["tipo"]]), g["preguntas"])
                                         for g in e["grupos"]])
            with tempfile.TemporaryDirectory() as d:
                ruta = os.path.join(d, f"{e['marca']}.xml")
                pathlib.Path(ruta).write_text(xml, encoding="utf-8")
                nav.importar_preguntas(curso.id, ruta)
        elif varios:
            hijos = {h.lower() for h in b["hijos"]}
            if not all(destinos[g["tipo"]][-1].lower() in hijos for g in e["grupos"]):
                # banco ya armado de otra forma: se toma todo el banco (sin separar por tipo)
                destinos = {g["tipo"]: b["ruta"] for g in e["grupos"]}
                notas.append(f"«{e['nombre']}»: el banco ya tenía preguntas; se usan sin separar por tipo")
        bancos = nav.bancos_preguntas(curso.id)
        ids = {}
        for tipo, ruta_b in destinos.items():
            i = next((i for i in range(len(bancos)) if bancos[i]["contexto"].lower().startswith("curso")
                      and [x.lower() for x in self._ruta_banco(bancos, i)] == [x.lower() for x in ruta_b]), None)
            if i is None:
                raise LookupError(f"No se encontró el banco {' / '.join(ruta_b)} después de importar")
            ids[tipo] = bancos[i]
        c = e["config"]
        cambios = {"name": e["nombre"], "grade": "100", "tags[]": [e["marca"]]}
        if c["intro"]:
            cambios["introeditor[text]"] = c["intro"]
        if c["tiempo"]:
            cambios.update({"timelimit[enabled]": "1", "timelimit[number]": str(c["tiempo"]),
                            "timelimit[timeunit]": "60"})
        if c["intentos"] is not None:
            cambios["attempts"] = str(c["intentos"])
        nav.crear_actividad(curso.id, e["seccion"], "quiz", cambios)
        cm = next((m for s in api.get_contents(client, curso.id) if s["section"] == e["seccion"]
                   for m in s.get("modules", []) if m["modname"] == "quiz" and m["name"] == e["nombre"]), None)
        if cm is None:
            raise LookupError(f"No se encontró el cuestionario «{e['nombre']}» recién creado")
        for g in e["grupos"]:
            bk = ids[g["tipo"]]
            api.agregar_aleatorias(client, int(cm["id"]), g["mostrar"], bk["id"], bk["contextid"])
        if any(g["puntaje"] for g in e["grupos"]):
            quiz = next(q for q in api.cuestionarios(client, curso.id) if int(q["coursemodule"]) == int(cm["id"]))
            ranuras = api.ranuras_cuestionario(client, int(quiz["id"]))
            puntajes, i = {}, 0
            for g in e["grupos"]:
                for r in ranuras[i:i + g["mostrar"]]:
                    if g["puntaje"]:
                        puntajes[r["id"]] = g["puntaje"]
                i += g["mostrar"]
            if puntajes:
                api.puntajes_cuestionario(client, int(quiz["id"]), puntajes)
        return notas
