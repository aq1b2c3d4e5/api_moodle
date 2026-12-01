"""Matrículas, grupos, excepciones de cuestionario y prórrogas de tareas (solo API estándar)."""
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from ..moodle import api
from ..moodle.client import MoodleError
from .base import Accion
from .fechas_evaluaciones import _correr, _legible

ROLES = {1: "Gestor", 3: "Profesor", 4: "Profesor sin edición", 5: "Estudiante"}


# ---------------------------------------------------------------- matricular / desmatricular
class ParamsMatricula(BaseModel):
    operacion: Literal["matricular", "desmatricular"]
    usuario: str = Field(min_length=1)
    roleid: int = 5
    userid: int | None = None          # se completa en preparar()
    usuario_nombre: str = ""


class AccionMatricula(Accion):
    nombre = "matricula"
    descripcion = "Matricular o desmatricular a una persona en muchos cursos."
    Params = ParamsMatricula

    def preparar(self, client, p: ParamsMatricula):
        u = api.buscar_usuario(client, p.usuario)
        return p.model_copy(update={"userid": int(u["id"]),
                                    "usuario_nombre": u.get("fullname") or u.get("username", "")})

    def leer(self, client, curso, p: ParamsMatricula) -> dict:
        matriculado, roles = api.perfil_en_curso(client, p.userid, curso.id)
        return {"matriculado": matriculado, "roles": roles, "_persona": p.usuario_nombre}

    def leer_estado(self, client, curso):
        raise NotImplementedError("Usa leer() con los parámetros")

    def calcular(self, estado, p: ParamsMatricula, curso):
        if p.operacion == "matricular":
            return {**estado, "matriculado": True, "roles": sorted(set(estado["roles"]) | {p.roleid})}, []
        return {**estado, "matriculado": False, "roles": []}, []

    def aplicar(self, client, curso, antes, despues, p: ParamsMatricula):
        roles_antes = set(antes["roles"]) if antes["matriculado"] else set()
        if despues["matriculado"]:
            nuevos = set(despues["roles"]) - roles_antes
            if not antes["matriculado"] and not nuevos:
                nuevos = {p.roleid}
            for rid in sorted(nuevos):
                api.matricular(client, p.userid, curso.id, rid)
            for rid in sorted(roles_antes - set(despues["roles"])):
                api.quitar_rol(client, p.userid, curso.id, rid)
        elif antes["matriculado"]:
            api.desmatricular(client, p.userid, curso.id)
        return None


# ---------------------------------------------------------------- crear grupos
class ParamsGrupos(BaseModel):
    nombres: list[str]

    @field_validator("nombres")
    @classmethod
    def _limpiar(cls, v):
        limpio = list(dict.fromkeys(n.strip() for n in v if n.strip()))
        if not limpio:
            raise ValueError("Escribe al menos un nombre de grupo")
        return limpio


class AccionCrearGrupos(Accion):
    nombre = "crear_grupos"
    descripcion = "Crear los mismos grupos en muchos cursos (los que ya existen se omiten)."
    Params = ParamsGrupos

    def leer_estado(self, client, curso) -> dict:
        gs = api.grupos_curso(client, curso.id)
        return {"grupos": sorted(g["name"] for g in gs), "_ids": {g["name"]: g["id"] for g in gs}}

    def calcular(self, estado, p: ParamsGrupos, curso):
        existentes = {n.casefold() for n in estado["grupos"]}
        nuevos = [n for n in p.nombres if n.casefold() not in existentes]
        despues = {**estado, "grupos": sorted(estado["grupos"] + nuevos),
                   "_detalle": [{"texto": f"Crear grupo «{n}»"} for n in nuevos]}
        return despues, []

    def aplicar(self, client, curso, antes, despues, params):
        crear = [n for n in despues["grupos"] if n not in antes["grupos"]]
        borrar = [antes["_ids"][n] for n in antes["grupos"] if n not in despues["grupos"]]
        if crear:
            api.crear_grupos(client, curso.id, crear)
        if borrar:                       # solo ocurre al revertir
            api.borrar_grupos(client, borrar)
        return None

    def coincide(self, esperado, real):
        return sorted(esperado["grupos"]) == sorted(real["grupos"])


# ---------------------------------------------------------------- excepción de cuestionario por grupo
CAMPOS_OVERRIDE = ("timeopen", "timeclose", "timelimit", "attempts", "password")


class ParamsExcepcionCuestionario(BaseModel):
    grupo: str = Field(min_length=1)
    dias_extra: int = Field(gt=0, description="Días extra sobre el cierre general")
    nombre_contiene: str | None = None


class AccionExcepcionCuestionario(Accion):
    nombre = "excepcion_cuestionario"
    descripcion = "Dar a un grupo N días más para cerrar los cuestionarios (excepción por grupo)."
    Params = ParamsExcepcionCuestionario

    def leer(self, client, curso, p: ParamsExcepcionCuestionario) -> dict:
        g = api.grupo_por_nombre(client, curso.id, p.grupo)
        est: dict = {"grupo": g["id"] if g else None, "excepciones": {}, "_ids": {},
                     "_cierre": {}, "_nombres": {}}
        if not g:
            return est
        for q in api.cuestionarios(client, curso.id):
            if not q.get("timeclose"):
                continue
            if p.nombre_contiene and p.nombre_contiene.casefold() not in q["name"].casefold():
                continue
            k = str(q["id"])
            ov = next((o for o in api.excepciones_cuestionario(client, q["id"])
                       if int(o.get("groupid") or 0) == g["id"]), None)
            est["excepciones"][k] = {c: ov.get(c) for c in CAMPOS_OVERRIDE} if ov else None
            est["_ids"][k] = ov["id"] if ov else None
            est["_cierre"][k] = int(q["timeclose"])
            est["_nombres"][k] = q["name"]
        return est

    def leer_estado(self, client, curso):
        raise NotImplementedError("Usa leer() con los parámetros")

    def calcular(self, estado, p: ParamsExcepcionCuestionario, curso):
        if estado["grupo"] is None:
            raise ValueError(f"El curso no tiene un grupo llamado «{p.grupo}»")
        despues = {**estado, "excepciones": dict(estado["excepciones"]), "_detalle": []}
        for k, ov in estado["excepciones"].items():
            nuevo = _correr(estado["_cierre"][k], p.dias_extra)
            base = ov or {c: None for c in CAMPOS_OVERRIDE}
            if base.get("timeclose") != nuevo:
                despues["excepciones"][k] = {**base, "timeclose": nuevo}
                despues["_detalle"].append({"texto": f"«{estado['_nombres'][k]}»: cierre para «{p.grupo}» "
                                                     f"el {_legible(nuevo)} (general: {_legible(estado['_cierre'][k])})"})
        return despues, []

    def aplicar(self, client, curso, antes, despues, p):
        fallos = []
        for k, ov in despues["excepciones"].items():
            if ov == antes["excepciones"].get(k):
                continue
            try:
                if ov is None:
                    api.borrar_excepcion_cuestionario(client, int(k), [antes["_ids"][k]])
                else:
                    data = {"groupid": despues["grupo"], **{c: v for c, v in ov.items() if v is not None}}
                    if antes["_ids"].get(k):
                        data["id"] = antes["_ids"][k]
                    api.guardar_excepcion_cuestionario(client, int(k), data)
            except MoodleError as e:
                fallos.append(f"{despues['_nombres'].get(k, k)}: {e.message}")
        if fallos:
            return "No se pudieron guardar: " + "; ".join(fallos)
        return None


# ---------------------------------------------------------------- prórroga de tareas por grupo
class ParamsProrroga(BaseModel):
    grupo: str = Field(min_length=1)
    dias_extra: int = Field(gt=0, description="Días extra sobre la fecha de entrega")
    nombre_contiene: str | None = None


class AccionProrrogaTareas(Accion):
    nombre = "prorroga_tareas"
    descripcion = "Dar a los integrantes de un grupo N días más en las tareas (prórroga)."
    Params = ParamsProrroga

    def leer(self, client, curso, p: ParamsProrroga) -> dict:
        g = api.grupo_por_nombre(client, curso.id, p.grupo)
        est: dict = {"grupo": g["id"] if g else None, "prorrogas": {}, "_vence": {}, "_nombres": {},
                     "_miembros": 0}
        if not g:
            return est
        miembros = api.miembros_grupo(client, g["id"])
        est["_miembros"] = len(miembros)
        for s in api.get_contents(client, curso.id):
            for m in s.get("modules", []):
                if m.get("modname") != "assign":
                    continue
                if p.nombre_contiene and p.nombre_contiene.casefold() not in m.get("name", "").casefold():
                    continue
                vence = next((int(d["timestamp"]) for d in m.get("dates") or []
                              if d.get("dataid") == "duedate"), 0)
                if not vence:
                    continue
                aid = int(m["instance"])
                actuales = api.prorrogas_tarea(client, aid)
                est["_vence"][str(aid)] = vence
                est["_nombres"][str(aid)] = m.get("name", "")
                for uid in miembros:
                    est["prorrogas"][f"{aid}:{uid}"] = actuales.get(uid, 0)
        return est

    def leer_estado(self, client, curso):
        raise NotImplementedError("Usa leer() con los parámetros")

    def calcular(self, estado, p: ParamsProrroga, curso):
        if estado["grupo"] is None:
            raise ValueError(f"El curso no tiene un grupo llamado «{p.grupo}»")
        despues = {**estado, "prorrogas": dict(estado["prorrogas"]), "_detalle": []}
        por_tarea: dict[str, int] = {}
        for clave, actual in estado["prorrogas"].items():
            aid = clave.split(":")[0]
            nuevo = _correr(estado["_vence"][aid], p.dias_extra)
            if nuevo > actual:                      # nunca acorta una prórroga mayor
                despues["prorrogas"][clave] = nuevo
                por_tarea[aid] = por_tarea.get(aid, 0) + 1
        for aid, n in por_tarea.items():
            despues["_detalle"].append({"texto": f"«{estado['_nombres'][aid]}»: prórroga hasta el "
                                                 f"{_legible(_correr(estado['_vence'][aid], p.dias_extra))} "
                                                 f"para {n} persona(s)"})
        adv = [] if estado["_miembros"] else [f"El grupo «{p.grupo}» no tiene integrantes"]
        return despues, adv

    def aplicar(self, client, curso, antes, despues, p):
        por_tarea: dict[int, list[tuple[int, int]]] = {}
        for clave, fecha in despues["prorrogas"].items():
            if antes["prorrogas"].get(clave) != fecha:
                aid, uid = (int(x) for x in clave.split(":"))
                por_tarea.setdefault(aid, []).append((uid, fecha))
        fallos = []
        for aid, pares in por_tarea.items():
            r = api.guardar_prorrogas(client, aid, [u for u, _ in pares], [f for _, f in pares])
            for st in r if isinstance(r, list) else []:
                if not st.get("success", True):
                    fallos.append(f"{despues['_nombres'].get(str(aid), aid)} (usuario {st.get('userid')})")
        if fallos:
            return "Moodle rechazó algunas prórrogas: " + "; ".join(fallos[:10])
        return None
