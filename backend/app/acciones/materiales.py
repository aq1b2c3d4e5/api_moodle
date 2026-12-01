"""Subir los materiales de estudio (SCORM + PDF) a las aulas RAP desde SharePoint.

Los archivos se leen de las carpetas de SharePoint sincronizadas con OneDrive en este PC
(sin API de Microsoft). Para cada aula (p. ej. ESP01RAP) se buscan, en cualquier subcarpeta,
`ESP01RAP.zip` (SCORM) y `ESP01RAP.pdf`.

En el mosaico «Materiales de estudio» del aula:
- SCORM: si no hay, se crea «Material de estudio» con el .zip. Si hay uno con otro paquete
  (p. ej. el ESP01RAP.zip que vino del maestro), se le reemplaza el paquete. Si ya tiene el
  suyo, no se toca (el SCORM no se actualiza).
- PDF: si no hay un recurso Archivo, se crea con el título de la primera página del PDF, oculto
  para los estudiantes. Con «actualizar PDF», si el de SharePoint cambió, se reemplaza el archivo
  y el nombre pasa a ser el título del PDF nuevo.
- Lo que se crea o cambia queda con la marca = nombre corto del aula (ESP01RAP).

Si falta un archivo en SharePoint se sube el otro y se avisa; si el aula no tiene el mosaico,
se omite y se avisa. Usa la sesión web (no hay API para crear recursos). No se revierte.
"""
import collections
import os
import pathlib
import re
import threading
import time
import unicodedata
from typing import ClassVar

from pydantic import BaseModel, Field

from ..filtros.evaluador import normalizar
from ..moodle import api
from ..moodle.navegador import get_navegador
from .base import Accion

_lock = threading.Lock()
_indices: dict[tuple, tuple[float, dict]] = {}
_titulos: dict[tuple, str] = {}


def indice(carpetas: list[str], refrescar: bool = False) -> dict[str, dict[str, list[str]]]:
    """{NOMBRECORTO: {"pdf": [rutas], "zip": [rutas]}} con los archivos <algo>RAP.pdf/.zip."""
    clave = tuple(carpetas)
    with _lock:
        t, d = _indices.get(clave, (0.0, None))
        if not refrescar and d is not None and time.monotonic() - t < 300:
            return d
    patron = re.compile(r"^(.+)\.(pdf|zip)$", re.I)
    out: dict = collections.defaultdict(lambda: {"pdf": [], "zip": []})
    for raiz in carpetas:
        for base, _dirs, archivos in os.walk(raiz):
            for nombre in archivos:
                m = patron.match(nombre)
                if m:
                    out[m.group(1).upper()][m.group(2).lower()].append(os.path.join(base, nombre))
    d = dict(out)
    with _lock:
        _indices[clave] = (time.monotonic(), d)
    return d


def titulo_pdf(ruta: str) -> str:
    """Título de la primera página: el texto con la letra más grande (en orden de lectura)."""
    st = os.stat(ruta)
    clave = (ruta, st.st_size, st.st_mtime)
    if clave in _titulos:
        return _titulos[clave]
    from pypdf import PdfReader
    lector = PdfReader(ruta)
    trozos: list[tuple[float, str]] = []

    def visitante(texto, cm, tm, _fd, tam):
        if texto and texto.strip():
            escala = abs(tm[0] or 1) * abs(cm[0] or 1)
            trozos.append((round(float(tam) * escala, 1), texto))
    lector.pages[0].extract_text(visitor_text=visitante)
    titulo = ""
    if trozos:
        mayor = max(t for t, _ in trozos)
        titulo = " ".join(x for t, x in trozos if t >= mayor - 0.5)
    if not titulo.strip():
        titulo = str((lector.metadata or {}).get("/Title") or "")
    titulo = " ".join(unicodedata.normalize("NFKC", titulo).split())
    _titulos[clave] = titulo
    return titulo


class ParamsMateriales(BaseModel):
    carpetas: list[str] = Field(min_length=1)          # carpetas de SharePoint sincronizadas
    mosaico: str = Field("Materiales de estudio", min_length=1)
    nombre_scorm: str = Field("Material de estudio", min_length=1)
    subir_scorm: bool = True
    subir_pdf: bool = True
    actualizar_pdf: bool = False
    pdf_oculto: bool = True


class AccionMateriales(Accion):
    nombre = "subir_materiales"
    descripcion = "Subir el SCORM y el PDF de estudio desde SharePoint al mosaico «Materiales de estudio»."
    requiere_navegador: ClassVar[bool] = True
    reversible: ClassVar[bool] = False
    max_concurrencia: ClassVar[int] = 1
    Params = ParamsMateriales

    def preparar(self, client, p: ParamsMateriales):
        faltan = [c for c in p.carpetas if not pathlib.Path(c).is_dir()]
        if faltan:
            raise ValueError("No existen estas carpetas en el PC (¿OneDrive sincronizado?): " + "; ".join(faltan))
        if not get_navegador().sesion_activa():
            raise ValueError("Conecta la sesión web («Conectar» en el panel lateral): los recursos se "
                             "crean desde Moodle con tu sesión.")
        indice(p.carpetas, refrescar=True)
        return p

    def leer_estado(self, client, curso):
        raise NotImplementedError("Usa leer() con los parámetros")

    # ------------------------------------------------------------------ lectura
    def leer(self, client, curso, p: ParamsMateriales) -> dict:
        short = curso.shortname or api.get_course_raw(client, curso.id).get("shortname", "")
        secs = api.get_contents(client, curso.id)
        buscado = normalizar(p.mosaico).strip()
        sec = next((s for s in secs if normalizar(s.get("name") or "").strip() == buscado), None)
        if sec is None:
            raise LookupError(f"No tiene el mosaico «{p.mosaico}»: se omite")
        mods = sec.get("modules", [])
        sc = next((m for m in mods if m.get("modname") == "scorm"), None)
        rs = next((m for m in mods if m.get("modname") == "resource"), None)
        scorm = pdf = None
        if sc:
            info = next((x for x in api.scorms(client, curso.id) if int(x["coursemodule"]) == int(sc["id"])), {})
            scorm = {"nombre": sc["name"], "paquete": info.get("reference")}
        pdf_mtime = 0
        if rs:
            info = next((x for x in api.recursos(client, curso.id) if int(x["coursemodule"]) == int(rs["id"])), {})
            f = (info.get("contentfiles") or [{}])[0]
            pdf = {"nombre": rs["name"], "archivo": f.get("filename"), "tamano": f.get("filesize")}
            pdf_mtime = int(f.get("timemodified") or 0)
        loc = indice(p.carpetas).get(short.upper(), {"pdf": [], "zip": []})
        local = {}
        for ext in ("zip", "pdf"):
            rutas = loc.get(ext) or []
            if rutas:
                st = os.stat(rutas[0])
                local[ext] = {"ruta": rutas[0], "nombre": os.path.basename(rutas[0]), "tamano": st.st_size,
                              "mtime": int(st.st_mtime), "copias": len(rutas)}
        if "pdf" in local and p.subir_pdf and (pdf is None or p.actualizar_pdf):
            local["pdf"]["titulo"] = titulo_pdf(local["pdf"]["ruta"])
        return {"scorm": scorm, "pdf": pdf, "_curso": short,
                "_seccion": {"id": sec["id"], "num": sec.get("section"), "nombre": sec.get("name")},
                "_scorm_cmid": sc["id"] if sc else None, "_pdf_cmid": rs["id"] if rs else None,
                "_pdf_mtime": pdf_mtime, "_local": local}

    # ------------------------------------------------------------------ plan
    def calcular(self, estado, p: ParamsMateriales, curso):
        short, loc = estado["_curso"], estado["_local"]
        adv, pasos = [], []
        despues = dict(estado)
        for ext, nombre in (("zip", "SCORM"), ("pdf", "PDF")):
            if ext not in loc:
                adv.append(f"Falta en SharePoint: {nombre} ({short}.{ext})")
            elif loc[ext]["copias"] > 1:
                adv.append(f"Hay {loc[ext]['copias']} archivos {loc[ext]['nombre']} en SharePoint; "
                           f"se usa {loc[ext]['ruta']}")
        accion = {"scorm": None, "pdf": None}
        sc = estado["scorm"]
        if p.subir_scorm and "zip" in loc:
            z = loc["zip"]["nombre"]
            if sc is None:
                accion["scorm"] = "crear"
                despues["scorm"] = {"nombre": p.nombre_scorm, "paquete": z}
                pasos.append(f"subir el SCORM «{p.nombre_scorm}» ({z})")
            elif (sc.get("paquete") or "").casefold() != z.casefold():
                accion["scorm"] = "reemplazar"
                despues["scorm"] = {**sc, "paquete": z}
                pasos.append(f"reemplazar el paquete del SCORM «{sc['nombre']}» ({sc.get('paquete')} → {z})")
        pd = estado["pdf"]
        if p.subir_pdf and "pdf" in loc:
            lp = loc["pdf"]
            if pd is None or p.actualizar_pdf:
                if not lp.get("titulo"):
                    raise ValueError(f"No se pudo leer el título de la primera página de {lp['nombre']}")
            nuevo = {"nombre": lp.get("titulo"), "archivo": lp["nombre"], "tamano": lp["tamano"]}
            if pd is None:
                accion["pdf"] = "crear"
                despues["pdf"] = nuevo
                pasos.append(f"subir el PDF «{lp['titulo']}» ({lp['nombre']})" +
                             (" oculto para estudiantes" if p.pdf_oculto else ""))
            elif p.actualizar_pdf and (pd.get("tamano") != lp["tamano"] or lp["mtime"] > estado["_pdf_mtime"]
                                       or (pd.get("archivo") or "").casefold() != lp["nombre"].casefold()):
                accion["pdf"] = "actualizar"
                despues["pdf"] = nuevo
                cambio = f"«{pd['nombre']}» → «{lp['titulo']}»" if pd["nombre"] != lp["titulo"] else f"«{pd['nombre']}»"
                pasos.append(f"actualizar el PDF {cambio} con el archivo nuevo de SharePoint")
        if not pasos:
            if not adv:
                adv.append("Ya tiene sus recursos")
            return dict(estado), adv
        despues["_accion"] = accion
        despues["_detalle"] = [{"texto": ", ".join(pasos) + f"; con la marca {short}"}]
        return despues, adv

    # ------------------------------------------------------------------ aplicar
    def aplicar(self, client, curso, antes, despues, p: ParamsMateriales):
        nav, short, loc = get_navegador(), antes["_curso"], antes["_local"]
        accion, num = despues["_accion"], antes["_seccion"]["num"]
        if accion["scorm"] == "crear":
            nav.crear_actividad(curso.id, num, "scorm", {"name": p.nombre_scorm, "tags[]": [short]},
                                {"packagefile": loc["zip"]["ruta"]})
        elif accion["scorm"] == "reemplazar":
            cmid = int(antes["_scorm_cmid"])
            nav.editar_campos(cmid, {"tags[]": self._marcas(nav, cmid, short)},
                              {"packagefile": loc["zip"]["ruta"]})
        if accion["pdf"] == "crear":
            cambios = {"name": despues["pdf"]["nombre"], "tags[]": [short]}
            if p.pdf_oculto:
                cambios["visible"] = "0"
            nav.crear_actividad(curso.id, num, "resource", cambios, {"files": loc["pdf"]["ruta"]})
        elif accion["pdf"] == "actualizar":
            cmid = int(antes["_pdf_cmid"])
            nav.editar_campos(cmid, {"name": despues["pdf"]["nombre"], "tags[]": self._marcas(nav, cmid, short)},
                              {"files": loc["pdf"]["ruta"]})
        return None

    @staticmethod
    def _marcas(nav, cmid: int, short: str) -> list[str]:
        """Marcas actuales de la actividad + el nombre corto del aula."""
        actuales = nav.leer_campos(cmid, ["tags[]"]).get("tags[]") or []
        return list(dict.fromkeys([*actuales, short]))

    def coincide(self, esperado, real):
        for k in ("scorm", "pdf"):
            e, r = esperado.get(k), real.get(k)
            if e and (not r or any(r.get(c) != v for c, v in e.items())):
                return False
        return True
