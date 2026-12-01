"""Calendarizar encuestas (mod_feedback, «Encuesta» en el campus).

Cambia en «Disponibilidad» los campos «Permitir respuestas a partir de» (timeopen) y
«Permitir respuestas hasta» (timeclose). No hay función de API para escribirlos, así que se lee y
guarda el formulario de configuración de cada encuesta con la sesión web (moodle/navegador.py).
Las fechas se escriben tal como se ven en el formulario (zona horaria del usuario conectado).
"""
from datetime import datetime
from typing import ClassVar, Literal

from pydantic import BaseModel, model_validator

from ..moodle import api
from ..moodle.navegador import ErrorFormulario, actividad_igual, get_navegador
from .base import Accion

ETIQUETAS = {"timeopen": "permitir respuestas a partir de", "timeclose": "permitir respuestas hasta"}

Modo = Literal["no_tocar", "fecha", "desactivar"]


def _partes(dt: datetime) -> dict:
    return {"enabled": True, "day": dt.day, "month": dt.month, "year": dt.year,
            "hour": dt.hour, "minute": dt.minute}


def _legible(fe: dict) -> str:
    if not fe.get("enabled"):
        return "desactivada"
    try:
        return f"{fe['day']:02d}-{fe['month']:02d}-{fe['year']} {fe['hour']:02d}:{fe['minute']:02d}"
    except KeyError:
        return "activada"


class ParamsEncuestas(BaseModel):
    desde_modo: Modo = "fecha"
    desde: datetime | None = None          # hora local, tal como se ve en Moodle
    hasta_modo: Modo = "fecha"
    hasta: datetime | None = None
    nombre_contiene: str | None = None

    @model_validator(mode="after")
    def _validar(self):
        if self.desde_modo == "no_tocar" and self.hasta_modo == "no_tocar":
            raise ValueError("Elige qué cambiar: la fecha de inicio, la de cierre o ambas")
        if self.desde_modo == "fecha" and not self.desde:
            raise ValueError("Falta la fecha «Permitir respuestas a partir de»")
        if self.hasta_modo == "fecha" and not self.hasta:
            raise ValueError("Falta la fecha «Permitir respuestas hasta»")
        if self.desde_modo == "fecha" and self.hasta_modo == "fecha" and self.hasta <= self.desde:
            raise ValueError("«Permitir respuestas hasta» debe ser posterior a «a partir de»")
        return self

    def objetivo(self) -> dict[str, dict]:
        out = {}
        for campo, modo, dt in (("timeopen", self.desde_modo, self.desde),
                                ("timeclose", self.hasta_modo, self.hasta)):
            if modo == "fecha":
                out[campo] = _partes(dt)
            elif modo == "desactivar":
                out[campo] = {"enabled": False}
        return out


class AccionEncuestas(Accion):
    nombre = "calendarizar_encuestas"
    descripcion = "Fijar «Permitir respuestas a partir de» y «hasta» en las encuestas de los cursos."
    requiere_navegador: ClassVar[bool] = True
    Params = ParamsEncuestas

    def preparar(self, client, p: ParamsEncuestas):
        if not get_navegador().sesion_activa():
            raise ValueError("Conecta la sesión web («Conectar» en el panel lateral): las fechas de "
                             "las encuestas se leen y guardan desde su formulario.")
        return p

    def leer(self, client, curso, p: ParamsEncuestas) -> dict:
        nav = get_navegador()
        campos = list(p.objetivo())
        est: dict = {"acts": {}, "_nombres": {}}
        for s in api.get_contents(client, curso.id):
            for m in s.get("modules", []):
                if m.get("modname") != "feedback":
                    continue
                if p.nombre_contiene and p.nombre_contiene.casefold() not in m.get("name", "").casefold():
                    continue
                k = str(m["id"])
                est["acts"][k] = nav.leer_actividad(int(m["id"]), campos)
                est["_nombres"][k] = m.get("name", "")
        return est

    def leer_estado(self, client, curso):
        raise NotImplementedError("Usa leer() con los parámetros")

    def calcular(self, estado, p: ParamsEncuestas, curso):
        obj = p.objetivo()
        despues = {**estado, "acts": dict(estado["acts"]), "_detalle": []}
        adv: list[str] = []
        if not estado["acts"]:
            adv.append("El curso no tiene encuestas" + (" con ese nombre" if p.nombre_contiene else ""))
        for k, a in estado["acts"].items():
            nuevo = {"restr": a["restr"], "fechas": dict(a["fechas"])}
            cambios = []
            for campo, fe in obj.items():
                actual = a["fechas"].get(campo, {"enabled": False})
                if fe["enabled"]:
                    igual = all(actual.get(x) == v for x, v in fe.items())
                else:
                    igual = not actual.get("enabled")
                if not igual:
                    nuevo["fechas"][campo] = fe
                    cambios.append(f"{ETIQUETAS[campo]}: {_legible(actual)} → {_legible(fe)}")
            if cambios:
                despues["acts"][k] = nuevo
                despues["_detalle"].append(
                    {"texto": f"Encuesta «{estado['_nombres'][k]}»: " + "; ".join(cambios)})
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
