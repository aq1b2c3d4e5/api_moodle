"""Mueve las fechas de evaluaciones y actividades usando solo la API del calendario.

Cada fecha de actividad (entrega de tarea, apertura/cierre de cuestionario, etc.) tiene un
evento de calendario. `core_calendar_update_event_start_day` mueve el evento a otro día
conservando la hora, y Moodle actualiza la fecha real de la actividad. No requiere plugin.
"""
from datetime import datetime, time, timedelta
from typing import ClassVar
from zoneinfo import ZoneInfo

from pydantic import BaseModel, Field, model_validator

from ..config import get_settings
from ..moodle.calendar import get_course_events, update_event_start_day
from ..moodle.client import MoodleClient, MoodleError
from ..moodle.courses import Curso, get_course_fresh, update_courses
from .base import Accion

TIPOS_EVENTO = {"due": "Entrega", "gradingdue": "Calificar antes de", "open": "Apertura",
                "close": "Cierre", "expectcompletionon": "Finalización esperada"}


class ParamsFechasEvaluaciones(BaseModel):
    dias: int = Field(description="Días a correr (negativo = adelantar)")
    modulos: list[str] = []          # vacío = todos los tipos de actividad
    mover_curso: bool = False        # también correr inicio/fin del curso

    @model_validator(mode="after")
    def _validar(self):
        if not self.dias:
            raise ValueError("Indica una cantidad de días distinta de 0")
        return self


def _tz() -> ZoneInfo:
    return ZoneInfo(get_settings().timezone)


def _legible(ts: int) -> str:
    return datetime.fromtimestamp(ts, _tz()).strftime("%d-%m-%Y %H:%M") if ts else "sin fecha"


def _correr(ts: int, dias: int) -> int:
    """Corre N días conservando la hora local (respeta cambios de horario)."""
    if not ts:
        return 0
    return int((datetime.fromtimestamp(ts, _tz()) + timedelta(days=dias)).timestamp())


def _mediodia(ts: int) -> int:
    """Mediodía local del día de `ts`: Moodle solo usa la fecha de este valor."""
    tz = _tz()
    return int(datetime.combine(datetime.fromtimestamp(ts, tz).date(), time(12), tz).timestamp())


class AccionFechasEvaluaciones(Accion):
    nombre = "fechas_evaluaciones"
    descripcion = "Correr N días las fechas de evaluaciones y actividades (vía calendario)."
    requiere_plugin: ClassVar[bool] = False
    Params = ParamsFechasEvaluaciones

    def leer_estado(self, client: MoodleClient, curso: Curso) -> dict:
        c = get_course_fresh(client, curso.id)
        est: dict = {"startdate": c.startdate, "enddate": c.enddate, "eventos": {},
                     "_nombres": {}, "_modulos": {}, "_grupo": 0}
        for e in get_course_events(client, curso.id):
            if e.get("groupid"):           # excepción por grupo: no se toca
                est["_grupo"] += 1
                continue
            k = str(e["id"])
            est["eventos"][k] = int(e["timestart"])
            est["_modulos"][k] = e["modulename"]
            tipo = TIPOS_EVENTO.get(e.get("eventtype"), e.get("eventtype", ""))
            est["_nombres"][k] = f"{e.get('name', '')} ({tipo})"
        return est

    def calcular(self, estado: dict, params: ParamsFechasEvaluaciones, curso: Curso):
        despues = {**estado, "eventos": dict(estado["eventos"]), "_detalle": []}
        for k, ts in estado["eventos"].items():
            if params.modulos and estado["_modulos"].get(k) not in params.modulos:
                continue
            nuevo = _correr(ts, params.dias)
            despues["eventos"][k] = nuevo
            despues["_detalle"].append({"nombre": estado["_nombres"].get(k, k),
                                        "antes": _legible(ts), "despues": _legible(nuevo)})
        if params.mover_curso:
            despues["startdate"] = _correr(estado["startdate"], params.dias)
            despues["enddate"] = _correr(estado["enddate"], params.dias)
        adv = []
        if estado.get("_grupo"):
            adv.append(f"{estado['_grupo']} fecha(s) de excepciones por grupo no se mueven.")
        return despues, adv

    def aplicar(self, client, curso, antes, despues, params):
        cambios = [(k, antes["eventos"].get(k), v) for k, v in despues["eventos"].items()
                   if antes["eventos"].get(k) is not None and antes["eventos"][k] != v]
        # Al atrasar se mueven primero las fechas más tardías (y al revés), para que
        # apertura/cierre de un mismo cuestionario nunca queden invertidos a mitad de camino.
        adelante = sorted([c for c in cambios if c[2] > c[1]], key=lambda c: -c[1])
        atras = sorted([c for c in cambios if c[2] < c[1]], key=lambda c: c[1])
        fallos = []
        for k, _, nuevo in adelante + atras:
            try:
                update_event_start_day(client, int(k), _mediodia(nuevo))
            except MoodleError as e:
                fallos.append(f"{despues.get('_nombres', {}).get(k, k)}: {e.message}")
        if (antes["startdate"], antes["enddate"]) != (despues["startdate"], despues["enddate"]):
            warns = update_courses(client, [{"id": curso.id, "startdate": despues["startdate"],
                                             "enddate": despues["enddate"]}])
            if warns:
                fallos.append(f"Fechas del curso: {warns}")
        if fallos and len(fallos) >= len(cambios) and cambios:
            raise RuntimeError("No se pudo mover ninguna fecha: " + "; ".join(fallos[:5]))
        if fallos:
            return f"No se pudieron mover {len(fallos)} fecha(s): " + "; ".join(fallos[:10])
        return None
