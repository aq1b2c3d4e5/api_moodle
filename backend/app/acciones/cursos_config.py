"""Renombrar cursos y cambiar su configuración en masa (core_course_update_courses)."""
import re
from typing import Literal

from pydantic import BaseModel, Field, model_validator

from ..moodle import api
from ..moodle.courses import update_courses
from .base import Accion


# ---------------------------------------------------------------- renombrar
class ParamsRenombrar(BaseModel):
    buscar: str = Field(min_length=1)
    reemplazar: str = ""
    en_nombre: bool = True
    en_corto: bool = True
    regex: bool = False

    @model_validator(mode="after")
    def _validar(self):
        if not self.en_nombre and not self.en_corto:
            raise ValueError("Elige al menos el nombre o el nombre corto")
        if self.regex:
            try:
                re.compile(self.buscar)
            except re.error as e:
                raise ValueError(f"Expresión regular inválida: {e}")
        return self


class AccionRenombrar(Accion):
    nombre = "renombrar"
    descripcion = "Buscar y reemplazar texto en el nombre y el nombre corto de los cursos."
    Params = ParamsRenombrar

    def leer_estado(self, client, curso) -> dict:
        c = api.get_course_raw(client, curso.id)
        return {"fullname": c.get("fullname", ""), "shortname": c.get("shortname", "")}

    def _reemplazar(self, texto: str, p: ParamsRenombrar) -> str:
        if p.regex:
            return re.sub(p.buscar, p.reemplazar, texto)
        return texto.replace(p.buscar, p.reemplazar)

    def calcular(self, estado, p: ParamsRenombrar, curso):
        despues = dict(estado)
        if p.en_nombre:
            despues["fullname"] = self._reemplazar(estado["fullname"], p).strip()
        if p.en_corto:
            despues["shortname"] = self._reemplazar(estado["shortname"], p).strip()
        if not despues["fullname"] or not despues["shortname"]:
            raise ValueError("El nombre resultante quedaría vacío")
        return despues, []

    def aplicar(self, client, curso, antes, despues, params):
        data = {"id": curso.id}
        for k in ("fullname", "shortname"):
            if despues[k] != antes[k]:
                data[k] = despues[k]
        if len(data) > 1:
            warns = update_courses(client, [data])
            if warns:
                raise RuntimeError(f"Moodle devolvió advertencias: {warns}")
        return None


# ---------------------------------------------------------------- configuración
CAMPOS_CONFIG = ("enablecompletion", "groupmode", "groupmodeforce", "lang", "showgrades", "showreports")


class ParamsConfiguracion(BaseModel):
    """Cada campo en None = no tocar."""
    enablecompletion: bool | None = None
    groupmode: Literal[0, 1, 2] | None = None
    groupmodeforce: bool | None = None
    lang: str | None = None              # "" = no forzar idioma
    showgrades: bool | None = None
    showreports: bool | None = None

    @model_validator(mode="after")
    def _algo(self):
        if all(getattr(self, k) is None for k in CAMPOS_CONFIG):
            raise ValueError("Elige al menos un ajuste para cambiar")
        return self


class AccionConfiguracion(Accion):
    nombre = "configuracion_cursos"
    descripcion = "Cambiar ajustes de los cursos: finalización, modo de grupo, idioma, calificaciones."
    Params = ParamsConfiguracion

    def leer_estado(self, client, curso) -> dict:
        c = api.get_course_raw(client, curso.id)
        return {k: (c.get(k) or "") if k == "lang" else int(c.get(k) or 0) for k in CAMPOS_CONFIG}

    def calcular(self, estado, p: ParamsConfiguracion, curso):
        despues = dict(estado)
        for k in CAMPOS_CONFIG:
            v = getattr(p, k)
            if v is not None:
                despues[k] = v if k == "lang" else int(v)
        return despues, []

    def aplicar(self, client, curso, antes, despues, params):
        data = {"id": curso.id, **{k: v for k, v in despues.items()
                                   if k in CAMPOS_CONFIG and antes.get(k) != v}}
        if len(data) > 1:
            warns = update_courses(client, [data])
            if warns:
                raise RuntimeError(f"Moodle devolvió advertencias: {warns}")
        return None
