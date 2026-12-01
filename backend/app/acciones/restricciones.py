"""Quitar restricciones de acceso SIN plugin.

- Lectura: las restricciones de actividades vienen en la API (core_course_get_contents). Para las
  secciones la API solo indica si tienen restricciones (core_courseformat_get_state); su contenido
  se lee del formulario de la sección con el navegador.
- Escritura: no existe función de API, así que se guarda el formulario de cada actividad o sección
  en el navegador donde el usuario inició sesión (ver moodle/navegador.py).
"""
from typing import ClassVar

from pydantic import BaseModel

from ..moodle import api
from ..moodle.client import MoodleClient
from ..moodle.courses import Curso
from ..moodle.navegador import ErrorFormulario, get_navegador, normalizar
from .availability import dump_availability, parse_availability, podar_fechas
from .base import Accion


class ParamsRestricciones(BaseModel):
    incluir_modulos: bool = True
    incluir_secciones: bool = True
    nombre_contiene: str | None = None   # solo actividades/secciones cuyo nombre contenga esto
    secciones_sin_sesion: bool = False   # lo marca preparar(): no había sesión web para leerlas


def _filtra(estado: dict, tipo: str, id_: str, texto: str | None) -> bool:
    if not texto:
        return True
    nombre = estado.get("_nombres", {}).get(f"{tipo}:{id_}", "")
    return texto.casefold() in nombre.casefold()


def _aviso_secciones(estado: dict) -> list[str]:
    n = estado.get("_secciones_restringidas", 0)
    return [f"{n} sección(es) con restricciones no se revisaron: conecta la sesión web y vuelve a "
            f"generar la vista previa para incluirlas."] if n else []


def _vacio(raw) -> bool:
    return raw is None or str(raw).strip() in ("", "null")


def leer_restricciones(client: MoodleClient, courseid: int, con_secciones: bool = True) -> dict:
    """{"modules": {cmid: json}, "sections": {id: json}, "_nombres": {...}} (solo las no vacías)."""
    est: dict = {"modules": {}, "sections": {}, "_nombres": {}}
    for s in api.get_contents(client, courseid):
        for m in s.get("modules", []):
            if not _vacio(m.get("availability")):
                est["modules"][str(m["id"])] = m["availability"]
                est["_nombres"][f"module:{m['id']}"] = f"{m.get('name', '')} ({m.get('modname', '')})"
    if con_secciones:
        nav = get_navegador()
        for sec in api.get_state(client, courseid).get("section", []):
            if not sec.get("hasrestrictions"):
                continue
            raw = nav.leer_restriccion("section", int(sec["id"]))
            if not _vacio(raw):
                est["sections"][str(sec["id"])] = raw
                est["_nombres"][f"section:{sec['id']}"] = sec.get("title") or f"Sección {sec.get('number')}"
    return est


class AccionQuitarRestriccionesFecha(Accion):
    nombre = "restricciones_fecha"
    descripcion = "Quitar las restricciones de acceso por fecha de actividades y secciones."
    requiere_plugin: ClassVar[bool] = False
    requiere_navegador: ClassVar[bool] = True
    Params = ParamsRestricciones

    def leer_estado(self, client: MoodleClient, curso: Curso) -> dict:
        return leer_restricciones(client, curso.id)

    def preparar(self, client, p: ParamsRestricciones):
        # Las restricciones de actividades se leen por la API; las de secciones necesitan la
        # sesión web. Sin sesión, la vista previa sigue funcionando solo con actividades.
        if p.incluir_secciones and not get_navegador().sesion_activa():
            return p.model_copy(update={"incluir_secciones": False, "secciones_sin_sesion": True})
        return p

    def leer(self, client, curso, params: ParamsRestricciones) -> dict:
        est = leer_restricciones(client, curso.id, con_secciones=params.incluir_secciones)
        if params.secciones_sin_sesion:
            est["_secciones_restringidas"] = sum(
                1 for s in api.get_state(client, curso.id).get("section", []) if s.get("hasrestrictions"))
        return est

    def calcular(self, estado: dict, params: ParamsRestricciones, curso: Curso):
        despues = {"modules": dict(estado["modules"]), "sections": dict(estado["sections"]),
                   "_nombres": estado.get("_nombres", {}), "_detalle": []}
        adv: list[str] = []
        for clave, tipo, activo in (("modules", "module", params.incluir_modulos),
                                    ("sections", "section", params.incluir_secciones)):
            if not activo:
                continue
            for id_, raw in estado[clave].items():
                if not _filtra(estado, tipo, id_, params.nombre_contiene):
                    continue
                nombre = estado.get("_nombres", {}).get(f"{tipo}:{id_}", id_)
                res = podar_fechas(parse_availability(raw), ruta=f"{nombre}")
                if res.quitadas == 0:
                    continue
                nuevo = dump_availability(res.nuevo)
                if nuevo is None:
                    despues[clave].pop(id_)
                else:
                    despues[clave][id_] = nuevo
                despues["_detalle"].append({"tipo": tipo, "id": id_, "nombre": nombre,
                                            "quitadas": res.quitadas})
                adv += res.advertencias
        return despues, adv + _aviso_secciones(estado)

    def aplicar(self, client, curso, antes, despues, params):
        nav, fallos, hechos = get_navegador(), [], 0
        for clave, tipo in (("modules", "module"), ("sections", "section")):
            a, d = antes.get(clave, {}), despues.get(clave, {})
            for id_ in sorted(set(a) | set(d), key=int):
                if normalizar(a.get(id_)) == normalizar(d.get(id_)):
                    continue
                nombre = (antes.get("_nombres") or despues.get("_nombres") or {}).get(f"{tipo}:{id_}", id_)
                try:
                    nav.guardar_restriccion(tipo, int(id_), a.get(id_), d.get(id_))
                    hechos += 1
                except ErrorFormulario as e:
                    fallos.append(f"«{nombre}»: {e}")
        if fallos and not hechos:
            raise RuntimeError("No se pudo guardar ninguna: " + "; ".join(fallos[:5]))
        if fallos:
            return f"No se pudieron guardar {len(fallos)}: " + "; ".join(fallos[:10])
        return None

    def coincide(self, esperado: dict, real: dict) -> bool:
        for clave in ("modules", "sections"):
            e, r = esperado.get(clave, {}), real.get(clave, {})
            if {k: normalizar(v) for k, v in e.items()} != {k: normalizar(v) for k, v in r.items()}:
                return False
        return True


def _contar_condiciones(arbol) -> int:
    if not isinstance(arbol, dict):
        return 0
    if isinstance(arbol.get("c"), list):
        return sum(_contar_condiciones(h) for h in arbol["c"])
    return 1


class AccionQuitarTodasRestricciones(AccionQuitarRestriccionesFecha):
    """Quita cualquier restricción de acceso (fecha, grupo, calificación, finalización, perfil...)."""
    nombre = "restricciones_todas"
    descripcion = "Quitar TODAS las restricciones de acceso (cualquier tipo) de módulos y secciones."

    def calcular(self, estado: dict, params: ParamsRestricciones, curso: Curso):
        despues = {"modules": dict(estado["modules"]), "sections": dict(estado["sections"]),
                   "_nombres": estado.get("_nombres", {}), "_detalle": []}
        for clave, tipo, activo in (("modules", "module", params.incluir_modulos),
                                    ("sections", "section", params.incluir_secciones)):
            if not activo:
                continue
            for id_, raw in estado[clave].items():
                if not _filtra(estado, tipo, id_, params.nombre_contiene):
                    continue
                try:
                    n = _contar_condiciones(parse_availability(raw)) or 1
                except ValueError:
                    n = 1
                despues[clave].pop(id_)
                despues["_detalle"].append({
                    "tipo": tipo, "id": id_, "quitadas": n,
                    "nombre": estado.get("_nombres", {}).get(f"{tipo}:{id_}", id_)})
        return despues, _aviso_secciones(estado)
