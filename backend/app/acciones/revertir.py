from pydantic import BaseModel

from .base import Accion


class ParamsRevertir(BaseModel):
    accion: str
    params: dict = {}
    job_id: int


class AccionRevertir(Accion):
    """Delega en la acción original con destino = el 'antes' registrado del job."""
    nombre = "revertir"
    descripcion = "Revertir un job anterior."
    requiere_plugin = False
    Params = ParamsRevertir

    def _orig(self, params: ParamsRevertir):
        from .registro import ACCIONES
        o = ACCIONES[params.accion]
        return o, o.Params.model_validate(params.params)

    def requiere_plugin_para(self, params) -> bool:
        o, p = self._orig(params)
        return o.requiere_plugin_para(p)

    def leer_estado(self, client, curso):
        raise NotImplementedError

    def calcular(self, estado, params, curso):
        raise NotImplementedError("La reversión se arma desde el log del job")

    def aplicar(self, client, curso, antes, despues, params):
        o, p = self._orig(params)
        return o.aplicar(client, curso, antes, despues, p)

    def leer(self, client, curso, params: ParamsRevertir) -> dict:
        o, p = self._orig(params)
        return o.leer(client, curso, p)

    def verificar(self, esperado, real, params: ParamsRevertir) -> bool:
        o, _ = self._orig(params)
        return o.coincide(esperado, real)
