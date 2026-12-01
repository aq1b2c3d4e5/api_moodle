import re
from datetime import date, datetime

from pydantic import BaseModel, field_validator


class Filtro(BaseModel):
    categorias: list[int] = []
    incluir_subcategorias: bool = True
    nombre_contiene: str | None = None
    nombre_regex: str | None = None
    inicio_desde: date | None = None
    inicio_hasta: date | None = None
    fin_desde: date | None = None
    fin_hasta: date | None = None
    formatos: list[str] = []
    visible: bool | None = None
    incluir_ids: list[int] = []
    excluir_ids: list[int] = []

    @field_validator("nombre_regex")
    @classmethod
    def _regex_valida(cls, v: str | None) -> str | None:
        if v:
            try:
                re.compile(v)
            except re.error as e:
                raise ValueError(f"Expresión regular inválida: {e}")
        return v or None


class MacroIn(BaseModel):
    nombre: str
    descripcion: str = ""
    filtro: Filtro


class Macro(MacroIn):
    id: int
    creado: datetime
    actualizado: datetime
