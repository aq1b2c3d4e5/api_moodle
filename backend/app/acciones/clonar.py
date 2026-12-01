"""Clonar un curso maestro (plantilla) en varias aulas con el asistente «Reutilizar curso →
Importar» de Moodle, respetando las opciones de «Importar configuraciones» elegidas (la API
core_course_import_course solo deja elegir actividades, bloques y filtros).

Modos:
- solo_vacias (recomendado): solo aulas sin actividades. Antes de importar se borran sus secciones
  vacías, así quedan con los mismos mosaicos del maestro.
- reemplazar: borra las actividades y secciones del aula y deja las del maestro (matrículas y
  grupos se conservan; lo borrado va a la papelera del curso si está activada).
- agregar: añade el contenido del maestro a lo que ya tiene el aula.

Usa la sesión web. No se puede revertir desde el historial.
"""
import threading
import time
from typing import ClassVar, Literal

from pydantic import BaseModel, Field

from ..moodle import api
from ..moodle.navegador import get_navegador
from .base import Accion
from .opciones_importar import OpcionesImportar

_cache_maestro: dict[int, tuple[float, dict]] = {}
_lock = threading.Lock()


def estructura(client, courseid: int) -> dict:
    secs = api.get_contents(client, courseid)
    return {"secciones": len(secs), "actividades": sum(len(s.get("modules", [])) for s in secs)}


def maestro(client, courseid: int, refrescar: bool = False) -> dict:
    """Estructura del maestro, en caché unos minutos (se usa para cada aula destino)."""
    with _lock:
        t, d = _cache_maestro.get(courseid, (0.0, None))
        if refrescar or d is None or time.monotonic() - t > 600:
            d = {**estructura(client, courseid),
                 "nombre": api.get_course_raw(client, courseid).get("fullname", "")}
            _cache_maestro[courseid] = (time.monotonic(), d)
        return d


class ParamsClonar(BaseModel):
    origen_id: int = Field(gt=1)
    modo: Literal["solo_vacias", "reemplazar", "agregar"] = "solo_vacias"
    importar: OpcionesImportar = Field(default_factory=OpcionesImportar)


class AccionClonar(Accion):
    nombre = "clonar_maestro"
    descripcion = "Importar el contenido de un curso maestro en las aulas seleccionadas."
    requiere_navegador: ClassVar[bool] = True
    reversible: ClassVar[bool] = False
    max_concurrencia: ClassVar[int] = 2     # cada importación es pesada para el servidor
    Params = ParamsClonar
    espera_maxima: ClassVar[float] = 900    # segundos esperando que termine la importación
    pausa: ClassVar[float] = 5

    def preparar(self, client, p: ParamsClonar):
        if not p.importar.actividades:
            raise ValueError("Marca «Incluir actividades y recursos»: sin eso no se clona nada")
        if not get_navegador().sesion_activa():
            raise ValueError("Conecta la sesión web («Conectar» en el panel lateral): la importación "
                             "se hace con el asistente de Moodle para respetar las opciones elegidas.")
        try:
            m = maestro(client, p.origen_id, refrescar=True)
        except Exception as e:
            raise LookupError(f"No se encontró el curso maestro {p.origen_id}: {e}")
        if not m["actividades"]:
            raise ValueError(f"El maestro «{m['nombre']}» no tiene actividades")
        return p

    def leer(self, client, curso, p: ParamsClonar) -> dict:
        return {**estructura(client, curso.id), "_maestro": maestro(client, p.origen_id)}

    def leer_estado(self, client, curso):
        return estructura(client, curso.id)

    def calcular(self, estado, p: ParamsClonar, curso):
        if curso.id == p.origen_id:
            raise ValueError("Este curso es el maestro; no se clona sobre sí mismo")
        m = estado["_maestro"]
        if p.modo == "solo_vacias" and estado["actividades"]:
            return dict(estado), [f"Ya tiene {estado['actividades']} actividad(es); se omite "
                                  "(usa el modo «reemplazar» para sobrescribirla)"]
        adv = []
        if p.modo == "agregar":
            despues = {"secciones": None, "actividades": estado["actividades"] + m["actividades"]}
            texto = (f"agregar {m['actividades']} actividad(es) del maestro a las "
                     f"{estado['actividades']} que tiene")
        else:
            despues = {"secciones": m["secciones"], "actividades": m["actividades"]}
            texto = (f"dejar la estructura del maestro: {m['secciones'] - 1} mosaico(s) y "
                     f"{m['actividades']} actividad(es)")
            if estado["actividades"]:
                adv.append(f"Se borrarán sus {estado['actividades']} actividad(es) actuales")
        despues["_maestro"] = m
        despues["_detalle"] = [{"texto": f"Clonar «{m['nombre']}»: {texto} (importar: {p.importar.resumen()})"}]
        return despues, adv

    def aplicar(self, client, curso, antes, despues, p: ParamsClonar):
        if p.modo != "agregar":
            self._vaciar(client, curso.id)
        get_navegador().importar_actividades(curso.id, p.origen_id, None, None, p.importar.casillas())
        self._esperar(client, curso.id, despues["actividades"])
        return None

    @staticmethod
    def _vaciar(client, courseid: int) -> None:
        """Borra actividades y secciones (menos la general), como «borrar contenido» al importar."""
        secs = api.get_contents(client, courseid)
        cmids = [int(m["id"]) for s in secs for m in s.get("modules", [])]
        for i in range(0, len(cmids), 50):
            api.borrar_actividades(client, cmids[i:i + 50])
        ids = [int(s["id"]) for s in secs if s.get("section")]
        if ids:
            api.update_course_state(client, courseid, "section_delete", ids)

    def _esperar(self, client, courseid: int, actividades: int) -> None:
        """La importación puede terminar en segundo plano: esperar a que lleguen las actividades."""
        fin = time.monotonic() + self.espera_maxima
        while estructura(client, courseid)["actividades"] < actividades:
            if time.monotonic() > fin:
                raise RuntimeError("La importación no terminó a tiempo; revisa el aula en Moodle")
            time.sleep(self.pausa)

    def coincide(self, esperado, real):
        if esperado.get("secciones") is None:
            return real.get("actividades", 0) >= esperado.get("actividades", 0)
        return (real.get("actividades"), real.get("secciones")) == \
            (esperado.get("actividades"), esperado.get("secciones"))
