from datetime import date, datetime, time, timedelta
from typing import ClassVar, Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, model_validator

from ..config import get_settings
from ..moodle import plugin
from ..moodle.client import MoodleClient
from ..moodle.courses import Curso, get_course_fresh, update_courses
from .base import Accion


class ParamsFechas(BaseModel):
    modo: Literal["absoluto", "desplazar"]
    inicio: date | None = None
    fin: date | None = None
    quitar_fin: bool = False
    dias: int | None = None
    mover_actividades: bool = False

    @model_validator(mode="after")
    def _validar(self):
        if self.modo == "absoluto" and self.inicio is None and self.fin is None \
                and not self.quitar_fin:
            raise ValueError("Modo absoluto: indicá inicio y/o fin (o quitar_fin)")
        if self.modo == "desplazar" and not self.dias:
            raise ValueError("Modo desplazar: 'dias' debe ser distinto de 0")
        return self


def _legible(epoch: int, tz: ZoneInfo) -> str:
    if not epoch:
        return "sin fecha"
    return datetime.fromtimestamp(epoch, tz).strftime("%Y-%m-%d %H:%M")


class AccionFechas(Accion):
    nombre = "fechas"
    descripcion = "Cambiar fecha de inicio/fin del curso (y opcionalmente de las actividades)."
    requiere_plugin: ClassVar[bool] = False
    Params = ParamsFechas

    def requiere_plugin_para(self, params) -> bool:
        return bool(getattr(params, "mover_actividades", False))

    def _tz(self) -> ZoneInfo:
        return ZoneInfo(get_settings().timezone)

    def _con_legible(self, d: dict) -> dict:
        tz = self._tz()
        d["_inicio"] = _legible(d["startdate"], tz)
        d["_fin"] = _legible(d["enddate"], tz)
        return d

    def leer_estado(self, client: MoodleClient, curso: Curso) -> dict:
        c = get_course_fresh(client, curso.id)
        return self._con_legible({"startdate": c.startdate, "enddate": c.enddate})

    def calcular(self, estado: dict, params: ParamsFechas, curso: Curso):
        tz = self._tz()
        ini, fin = estado["startdate"], estado["enddate"]
        if params.modo == "desplazar":
            delta = timedelta(days=params.dias)
            nuevo_ini = int((datetime.fromtimestamp(ini, tz) + delta).timestamp()) if ini else 0
            nuevo_fin = int((datetime.fromtimestamp(fin, tz) + delta).timestamp()) if fin else 0
        else:
            nuevo_ini, nuevo_fin = ini, fin
            if params.inicio:
                nuevo_ini = int(datetime.combine(params.inicio, time.min, tz).timestamp())
            if params.quitar_fin:
                nuevo_fin = 0
            elif params.fin:
                dia_sig = datetime.combine(params.fin + timedelta(days=1), time.min, tz)
                nuevo_fin = int(dia_sig.timestamp()) - 1
        if nuevo_fin and nuevo_fin <= nuevo_ini:
            raise ValueError("La fecha de fin resultante es anterior o igual al inicio")
        despues = self._con_legible({"startdate": nuevo_ini, "enddate": nuevo_fin})
        despues["timeshift"] = nuevo_ini - ini
        adv = []
        if params.mover_actividades and despues["timeshift"] == 0:
            adv = []  # sin cambio de inicio no se mueven actividades
        return despues, adv

    def aplicar(self, client, curso, antes, despues, params: ParamsFechas):
        shift = despues["startdate"] - antes["startdate"]
        if params.mover_actividades and shift != 0:
            r = plugin.shift_course_dates(client, curso.id, despues["startdate"],
                                          despues["enddate"])
            errores = [s for s in r.get("status", []) if s.get("error")]
            if errores:
                return "Plugin informó errores: " + "; ".join(
                    f"{s.get('component')}/{s.get('item')}: {s.get('error')}" for s in errores)
            return None
        warns = update_courses(client, [{"id": curso.id, "startdate": despues["startdate"],
                                         "enddate": despues["enddate"]}])
        if warns:
            raise RuntimeError(f"Moodle devolvió advertencias: {warns}")
        return None
