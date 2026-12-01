"""Regularización de actividades (tareas, cuestionarios y foros).

- Tareas: desactiva «Fecha límite» (cutoffdate) y «Recordarme calificar en» (gradingduedate).
  «Permitir entregas desde» y «Fecha de entrega» no se tocan.
- Foros: desactiva «Fecha de entrega» (duedate) y «Fecha límite» (cutoffdate).
- Cuestionarios: no se tocan sus fechas (apertura/cierre).
- En los tres: quita las restricciones de acceso POR FECHA. Las demás condiciones (finalización
  de actividad, calificación, grupo...) quedan tal cual.

No hay funciones de API para estos campos, así que se lee y guarda el formulario de cada actividad
con la sesión web (moodle/navegador.py). Las restricciones de los cuestionarios se leen por la API.
"""
from typing import ClassVar

from pydantic import BaseModel, model_validator

from ..moodle import api
from ..moodle.navegador import ErrorFormulario, actividad_igual, get_navegador
from .availability import dump_availability, parse_availability, podar_fechas
from .base import Accion

FECHAS_A_DESACTIVAR = {"assign": ["cutoffdate", "gradingduedate"], "forum": ["duedate", "cutoffdate"]}
ETIQUETAS = {"cutoffdate": "fecha límite", "gradingduedate": "recordarme calificar en",
             "duedate": "fecha de entrega"}
TIPO = {"assign": "Tarea", "quiz": "Cuestionario", "forum": "Foro"}


def _legible(fe: dict) -> str:
    try:
        return f"{fe['day']:02d}-{fe['month']:02d}-{fe['year']} {fe['hour']:02d}:{fe['minute']:02d}"
    except KeyError:
        return "activada"


class ParamsRegularizacion(BaseModel):
    tareas: bool = True
    cuestionarios: bool = True
    foros: bool = True
    nombre_contiene: str | None = None

    @model_validator(mode="after")
    def _alguno(self):
        if not (self.tareas or self.cuestionarios or self.foros):
            raise ValueError("Elige al menos tareas, cuestionarios o foros")
        return self

    def modulos(self) -> set[str]:
        return {m for m, on in (("assign", self.tareas), ("quiz", self.cuestionarios),
                                ("forum", self.foros)) if on}


class AccionRegularizacion(Accion):
    nombre = "regularizacion"
    descripcion = "Regularizar tareas, cuestionarios y foros: fechas opcionales y restricciones por fecha."
    requiere_navegador: ClassVar[bool] = True
    Params = ParamsRegularizacion

    def preparar(self, client, p: ParamsRegularizacion):
        if (p.tareas or p.foros) and not get_navegador().sesion_activa():
            raise ValueError("Conecta la sesión web («Conectar» en el panel lateral): para revisar las "
                             "fechas de tareas y foros hay que leer su formulario.")
        return p

    def leer(self, client, curso, p: ParamsRegularizacion) -> dict:
        nav, mods = get_navegador(), p.modulos()
        est: dict = {"acts": {}, "_nombres": {}, "_mods": {}}
        for s in api.get_contents(client, curso.id):
            for m in s.get("modules", []):
                mod = m.get("modname")
                if mod not in mods:
                    continue
                if p.nombre_contiene and p.nombre_contiene.casefold() not in m.get("name", "").casefold():
                    continue
                k = str(m["id"])
                if mod in FECHAS_A_DESACTIVAR:
                    est["acts"][k] = nav.leer_actividad(int(m["id"]), FECHAS_A_DESACTIVAR[mod])
                else:
                    est["acts"][k] = {"restr": m.get("availability") or None, "fechas": {}}
                est["_nombres"][k] = m.get("name", "")
                est["_mods"][k] = mod
        return est

    def leer_estado(self, client, curso):
        raise NotImplementedError("Usa leer() con los parámetros")

    def calcular(self, estado, p, curso):
        despues = {**estado, "acts": dict(estado["acts"]), "_detalle": []}
        adv: list[str] = []
        for k, a in estado["acts"].items():
            nombre, mod = estado["_nombres"][k], estado["_mods"][k]
            nuevo = {"restr": a["restr"], "fechas": dict(a["fechas"])}
            cambios = []
            try:
                res = podar_fechas(parse_availability(a["restr"]), ruta=nombre)
            except ValueError:
                res = None
                adv.append(f"«{nombre}»: la restricción de acceso no se pudo interpretar; no se toca")
            if res and res.quitadas:
                nuevo["restr"] = dump_availability(res.nuevo)
                cambios.append(f"quitar {res.quitadas} restricción(es) por fecha")
                adv += res.advertencias
            for campo, fe in a["fechas"].items():
                if fe.get("enabled"):
                    nuevo["fechas"][campo] = {"enabled": False}
                    cambios.append(f"desactivar {ETIQUETAS[campo]} ({_legible(fe)})")
            if cambios:
                despues["acts"][k] = nuevo
                despues["_detalle"].append({"texto": f"{TIPO[mod]} «{nombre}»: " + ", ".join(cambios)})
        return despues, adv

    def aplicar(self, client, curso, antes, despues, p):
        nav, fallos, hechos = get_navegador(), [], 0
        for k, nuevo in despues["acts"].items():
            viejo = antes["acts"].get(k)
            if viejo is None or actividad_igual(nuevo, viejo):
                continue
            try:
                nav.editar_actividad(int(k), viejo, nuevo)
                hechos += 1
            except ErrorFormulario as e:
                fallos.append(f"«{despues['_nombres'].get(k, k)}»: {e}")
        if fallos and not hechos:
            raise RuntimeError("No se pudo guardar ninguna: " + "; ".join(fallos[:5]))
        if fallos:
            return f"No se pudieron guardar {len(fallos)}: " + "; ".join(fallos[:10])
        return None

    def coincide(self, esperado, real):
        return all(k in real.get("acts", {}) and actividad_igual(real["acts"][k], v)
                   for k, v in esperado.get("acts", {}).items())
