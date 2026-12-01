import hashlib
import json
from abc import ABC, abstractmethod
from typing import ClassVar, Literal

from pydantic import BaseModel

from ..moodle.client import MoodleClient, MoodleError
from ..moodle.courses import Curso


class ResultadoPreview(BaseModel):
    courseid: int
    curso: str
    estado: Literal["cambia", "sin_cambios", "error", "advertencia"]
    antes: dict
    despues: dict
    advertencias: list[str] = []
    hash_antes: str


class ResultadoCurso(BaseModel):
    estado: Literal["ok", "error", "omitido", "sin_cambios"]
    mensaje: str = ""
    antes: dict | None = None
    despues: dict | None = None


def sin_privados(d: dict) -> dict:
    """Las claves que empiezan con '_' son informativas (nombres, fechas legibles)."""
    return {k: v for k, v in d.items() if not k.startswith("_")}


def hash_estado(estado: dict) -> str:
    canon = json.loads(json.dumps(sin_privados(estado), default=str))
    return hashlib.sha256(json.dumps(canon, sort_keys=True).encode()).hexdigest()


class Accion(ABC):
    nombre: ClassVar[str]
    descripcion: ClassVar[str]
    requiere_plugin: ClassVar[bool] = False
    solo_lectura: ClassVar[bool] = False
    requiere_navegador: ClassVar[bool] = False   # necesita la sesión del navegador (sin API)
    reversible: ClassVar[bool] = True             # se puede revertir desde el historial
    max_concurrencia: ClassVar[int] = 0           # 0 = la de la configuración
    Params: ClassVar[type[BaseModel]]

    def preparar(self, client: MoodleClient, params):
        """Se llama una vez antes de la vista previa (p. ej. para buscar un usuario).
        Puede devolver params completados; lanza ValueError/LookupError si algo no cuadra."""
        return params

    def requiere_plugin_para(self, params) -> bool:
        return self.requiere_plugin

    @abstractmethod
    def leer_estado(self, client: MoodleClient, curso: Curso) -> dict: ...

    @abstractmethod
    def calcular(self, estado: dict, params, curso: Curso) -> tuple[dict, list[str]]: ...

    @abstractmethod
    def aplicar(self, client: MoodleClient, curso: Curso, antes: dict, despues: dict,
                params) -> str | None:
        """Aplica el cambio. Puede devolver un mensaje informativo."""

    def coincide(self, esperado: dict, real: dict) -> bool:
        a, b = json.loads(json.dumps(sin_privados(esperado), default=str)), \
            json.loads(json.dumps(sin_privados(real), default=str))
        return all(b[k] == v for k, v in a.items() if k in b)

    def leer(self, client: MoodleClient, curso: Curso, params) -> dict:
        return self.leer_estado(client, curso)

    def verificar(self, esperado: dict, real: dict, params) -> bool:
        return self.coincide(esperado, real)

    def preview(self, client: MoodleClient, curso: Curso, params) -> ResultadoPreview:
        antes: dict = {}
        try:
            antes = self.leer(client, curso, params)
            despues, adv = self.calcular(antes, params, curso)
        except ValueError as e:
            return ResultadoPreview(courseid=curso.id, curso=curso.fullname, estado="error",
                                    antes=antes, despues={}, advertencias=[str(e)],
                                    hash_antes=hash_estado(antes))
        except (MoodleError, LookupError) as e:
            return ResultadoPreview(courseid=curso.id, curso=curso.fullname, estado="error",
                                    antes=antes, despues={}, advertencias=[str(e)],
                                    hash_antes=hash_estado(antes))
        if sin_privados(despues) == sin_privados(antes):
            estado = "sin_cambios"
        else:
            estado = "advertencia" if adv else "cambia"
        return ResultadoPreview(courseid=curso.id, curso=curso.fullname, estado=estado,
                                antes=antes, despues=despues, advertencias=adv,
                                hash_antes=hash_estado(antes))
