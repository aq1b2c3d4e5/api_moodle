"""Acciones sobre actividades y secciones del curso (solo API estándar)."""
import json
from datetime import datetime

from typing import Literal

from pydantic import BaseModel, model_validator

from ..moodle import api
from ..moodle.client import MoodleClient
from ..moodle.courses import Curso
from .base import Accion
from .fechas_evaluaciones import _tz


def _coincide(nombre: str, modname: str, modulos: list[str], texto: str | None) -> bool:
    if modulos and modname not in modulos:
        return False
    return not texto or texto.casefold() in nombre.casefold()


# ---------------------------------------------------------------- ocultar / mostrar actividades
class ParamsVisibilidadActividades(BaseModel):
    visible: bool
    modulos: list[str] = []
    nombre_contiene: str | None = None
    # "" = no filtrar; "fecha" = solo con restricción por fecha; "cualquiera" = con alguna restricción;
    # "ninguna" = solo las que no tienen restricciones
    con_restriccion: Literal["", "fecha", "cualquiera", "ninguna"] = ""

    @model_validator(mode="after")
    def _algun_criterio(self):
        if not self.modulos and not (self.nombre_contiene or "").strip() and not self.con_restriccion:
            raise ValueError("Indica un texto del nombre, un tipo de actividad o un filtro de restricción")
        return self


class AccionVisibilidadActividades(Accion):
    nombre = "visibilidad_actividades"
    descripcion = "Ocultar o mostrar actividades por nombre o tipo."
    Params = ParamsVisibilidadActividades

    def leer_estado(self, client: MoodleClient, curso: Curso) -> dict:
        est: dict = {"cms": {}, "_nombres": {}, "_mods": {}, "_restr": {}}
        for s in api.get_contents(client, curso.id):
            for m in s.get("modules", []):
                k = str(m["id"])
                est["cms"][k] = bool(m.get("visible", 1))
                est["_nombres"][k] = m.get("name", "")
                est["_mods"][k] = m.get("modname", "")
                texto, fecha = describir_restriccion(m.get("availability"))
                est["_restr"][k] = "fecha" if fecha else ("otra" if texto else "")
        return est

    def calcular(self, estado, params: ParamsVisibilidadActividades, curso):
        despues = {**estado, "cms": dict(estado["cms"]), "_detalle": []}
        for k, vis in estado["cms"].items():
            r = estado.get("_restr", {}).get(k, "")
            if params.con_restriccion == "fecha" and r != "fecha":
                continue
            if params.con_restriccion == "cualquiera" and not r:
                continue
            if params.con_restriccion == "ninguna" and r:
                continue
            if _coincide(estado["_nombres"][k], estado["_mods"][k], params.modulos, params.nombre_contiene):
                if vis != params.visible:
                    despues["cms"][k] = params.visible
                    despues["_detalle"].append({"texto": f"{'Mostrar' if params.visible else 'Ocultar'} "
                                                         f"«{estado['_nombres'][k]}» ({estado['_mods'][k]})"})
        return despues, []

    def aplicar(self, client, curso, antes, despues, params):
        ocultar = [int(k) for k, v in despues["cms"].items() if not v and antes["cms"].get(k)]
        mostrar = [int(k) for k, v in despues["cms"].items() if v and antes["cms"].get(k) is False]
        if ocultar:
            api.update_course_state(client, curso.id, "cm_hide", ocultar)
        if mostrar:
            api.update_course_state(client, curso.id, "cm_show", mostrar)
        return None


# ---------------------------------------------------------------- informe de restricciones
def _fecha(ts) -> str:
    return datetime.fromtimestamp(int(ts), _tz()).strftime("%d-%m-%Y %H:%M") if ts else "?"


NOMBRES_COND = {"date": "fecha", "group": "grupo", "grouping": "agrupamiento", "grade": "calificación",
                "completion": "finalización", "profile": "perfil"}


def describir_restriccion(raw: str | None) -> tuple[str, bool]:
    """Texto legible de un árbol de availability y si incluye condiciones de fecha."""
    if not raw or str(raw).strip() in ("", "null"):
        return "", False
    try:
        arbol = json.loads(raw)
    except ValueError:
        return "restricción ilegible", False
    partes, hay_fecha = [], False

    def rec(n):
        nonlocal hay_fecha
        if isinstance(n, dict) and isinstance(n.get("c"), list):
            for h in n["c"]:
                rec(h)
        elif isinstance(n, dict):
            t = n.get("type", "?")
            if t == "date":
                hay_fecha = True
                partes.append(("desde el " if n.get("d") == ">=" else "hasta el ") + _fecha(n.get("t")))
            else:
                partes.append(NOMBRES_COND.get(t, t))
    rec(arbol)
    op = arbol.get("op", "&") if isinstance(arbol, dict) else "&"
    union = " o " if op in ("|", "!|") else " y "
    prefijo = "NO: " if op in ("!&", "!|") else ""
    return prefijo + union.join(partes), hay_fecha


class ParamsInforme(BaseModel):
    solo_fecha: bool = True
    nombre_contiene: str | None = None


class AccionInformeRestricciones(Accion):
    nombre = "informe_restricciones"
    descripcion = "Informe de actividades y secciones con restricciones de acceso (solo lectura)."
    solo_lectura = True
    Params = ParamsInforme

    def leer(self, client, curso, params: ParamsInforme) -> dict:
        from ..moodle.navegador import get_navegador
        filas = []

        def agregar(tipo, nombre, raw):
            if params.nombre_contiene and params.nombre_contiene.casefold() not in nombre.casefold():
                return
            texto, fecha = describir_restriccion(raw)
            if texto and (fecha or not params.solo_fecha):
                filas.append({"texto": f"{tipo} «{nombre}»: {texto}"})

        for s in api.get_contents(client, curso.id):
            for m in s.get("modules", []):
                agregar(m.get("modname", ""), m.get("name", ""), m.get("availability"))
        # Secciones: la API solo dice si tienen restricciones; el detalle se lee con el navegador.
        nav = get_navegador()
        con_sesion = nav.sesion_activa()
        for sec in api.get_state(client, curso.id).get("section", []):
            if not sec.get("hasrestrictions"):
                continue
            nombre = sec.get("title") or f"Sección {sec.get('number')}"
            if con_sesion:
                agregar("Sección", nombre, nav.leer_restriccion("section", int(sec["id"])))
            elif not params.nombre_contiene or params.nombre_contiene.casefold() in nombre.casefold():
                filas.append({"texto": f"Sección «{nombre}»: tiene restricciones (conecta el navegador "
                                       f"para ver el detalle)"})
        return {"restricciones": len(filas), "_detalle": filas}

    def leer_estado(self, client, curso):
        return self.leer(client, curso, ParamsInforme())

    def calcular(self, estado, params, curso):
        return dict(estado), []

    def aplicar(self, *a, **k):
        raise RuntimeError("El informe no modifica cursos")
