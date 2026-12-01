from pydantic import BaseModel, Field

from ..moodle.client import MoodleClient
from ..moodle.courses import Curso, get_course_fresh, update_courses
from .base import Accion


class ParamsCategoria(BaseModel):
    categoria_id: int = Field(gt=0)


class AccionMoverCategoria(Accion):
    nombre = "mover_categoria"
    descripcion = "Mover cursos a otra categoría."
    requiere_plugin = False
    Params = ParamsCategoria

    def leer_estado(self, client: MoodleClient, curso: Curso) -> dict:
        return {"categoryid": get_course_fresh(client, curso.id).categoryid}

    def calcular(self, estado: dict, params: ParamsCategoria, curso: Curso):
        return {"categoryid": params.categoria_id}, []

    def aplicar(self, client, curso, antes, despues, params):
        warns = update_courses(client, [{"id": curso.id, "categoryid": despues["categoryid"]}])
        if warns:
            raise RuntimeError(f"Moodle devolvió advertencias: {warns}")
        return None
