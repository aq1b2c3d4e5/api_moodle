from pydantic import BaseModel

from ..moodle.client import MoodleClient
from ..moodle.courses import Curso, get_course_fresh, update_courses
from .base import Accion


class ParamsFormato(BaseModel):
    formato: str = "tiles"
    cambiar_formato: bool = True
    tema: str | None = "boost_union"   # None = no tocar; "" = quitar tema forzado
    opciones_formato: dict[str, str] = {}


class AccionFormatoTema(Accion):
    nombre = "formato_tema"
    descripcion = "Pasar cursos a formato Mosaicos (tiles) y forzar el tema Boost Union."
    requiere_plugin = False
    Params = ParamsFormato

    def leer_estado(self, client: MoodleClient, curso: Curso) -> dict:
        c = get_course_fresh(client, curso.id)
        # theme "" = sin tema forzado (o no legible para el usuario del token)
        return {"format": c.format, "theme": c.theme or ""}

    def calcular(self, estado: dict, params: ParamsFormato, curso: Curso):
        despues = dict(estado)
        if params.cambiar_formato:
            despues["format"] = params.formato
        if params.tema is not None:
            despues["theme"] = params.tema
        return despues, []

    def aplicar(self, client, curso, antes, despues, params: ParamsFormato):
        data: dict = {"id": curso.id}
        if despues["format"] != antes["format"]:
            data["format"] = despues["format"]
            if params.opciones_formato and despues["format"] == params.formato:
                data["courseformatoptions"] = [
                    {"name": k, "value": v} for k, v in params.opciones_formato.items()]
        if despues["theme"] != antes["theme"]:
            data["forcetheme"] = despues["theme"]
        if len(data) == 1:
            return None
        warns = update_courses(client, [data])
        if warns:
            raise RuntimeError("Moodle devolvió advertencias: " + "; ".join(
                str(w.get("message", w)) if isinstance(w, dict) else str(w) for w in warns))
        if "forcetheme" in data:
            real = get_course_fresh(client, curso.id)
            if (real.theme or "") != despues["theme"]:
                return "Moodle ignoró el tema: revisar allowcoursethemes"
        return None
