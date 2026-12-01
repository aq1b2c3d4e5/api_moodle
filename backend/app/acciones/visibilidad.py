from pydantic import BaseModel

from ..moodle.client import MoodleClient
from ..moodle.courses import Curso, get_course_fresh, update_courses
from .base import Accion


class ParamsVisibilidad(BaseModel):
    visible: bool


class AccionVisibilidad(Accion):
    nombre = "visibilidad"
    descripcion = "Mostrar u ocultar cursos a los estudiantes."
    requiere_plugin = False
    Params = ParamsVisibilidad

    def leer_estado(self, client: MoodleClient, curso: Curso) -> dict:
        return {"visible": get_course_fresh(client, curso.id).visible}

    def calcular(self, estado: dict, params: ParamsVisibilidad, curso: Curso):
        return {"visible": params.visible}, []

    def aplicar(self, client, curso, antes, despues, params):
        warns = update_courses(client, [{"id": curso.id, "visible": int(despues["visible"])}])
        if warns:
            raise RuntimeError(f"Moodle devolvió advertencias: {warns}")
        return None
