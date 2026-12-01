"""Envoltorios finos de funciones REST de Moodle usadas por las acciones masivas.

Todas son funciones estándar de Moodle (sin plugin). Las estructuras de parámetros se
verificaron contra el campus real (Moodle 4.5).
"""
import json
from typing import Any

from .client import MoodleClient


# ---------- Cursos ----------
def get_course_raw(c: MoodleClient, courseid: int) -> dict:
    r = c.call("core_course_get_courses_by_field", field="id", value=courseid)
    lista = (r or {}).get("courses", [])
    if not lista:
        raise LookupError(f"Curso {courseid} no encontrado")
    return lista[0]


def get_contents(c: MoodleClient, courseid: int) -> list[dict]:
    """Secciones y actividades del curso (sin archivos)."""
    return c.call("core_course_get_contents", courseid=courseid,
                  options=[{"name": "excludecontents", "value": 1}]) or []


def get_state(c: MoodleClient, courseid: int) -> dict:
    """Estado del curso que usa el editor de Moodle (secciones con `hasrestrictions`)."""
    r = c.call("core_courseformat_get_state", courseid=courseid)
    return json.loads(r) if isinstance(r, str) else (r or {})


def update_course_state(c: MoodleClient, courseid: int, action: str, ids: list[int], **extra) -> Any:
    """Acciones de edición del curso (cm_hide, cm_show, cm_move, section_delete...)."""
    return c.call("core_courseformat_update_course", action=action, courseid=courseid, ids=ids, **extra)


def borrar_actividades(c: MoodleClient, cmids: list[int]) -> Any:
    """Elimina actividades (van a la papelera del curso si está activada)."""
    return c.call("core_course_delete_modules", cmids=cmids)


def mover_actividad(c: MoodleClient, courseid: int, cmid: int, sectionid: int) -> Any:
    """Mueve la actividad al final de la sección indicada."""
    return update_course_state(c, courseid, "cm_move", [cmid], targetsectionid=sectionid)


def curso_por_shortname(c: MoodleClient, shortname: str) -> dict | None:
    r = c.call("core_course_get_courses_by_field", field="shortname", value=shortname)
    lista = (r or {}).get("courses", [])
    return lista[0] if lista else None


# ---------- Usuarios y matrículas ----------
def buscar_usuario(c: MoodleClient, texto: str) -> dict:
    """Busca por nombre de usuario, luego email, luego ID numérico."""
    texto = texto.strip()
    campos = ["username", "email"] + (["id"] if texto.isdigit() else [])
    for campo in campos:
        r = c.call("core_user_get_users_by_field", field=campo, values=[texto]) or []
        if r:
            return r[0]
    raise LookupError(f"No existe un usuario con nombre de usuario, email o ID «{texto}»")


def perfil_en_curso(c: MoodleClient, userid: int, courseid: int) -> tuple[bool, list[int]]:
    """(¿matriculado?, roles en el curso)."""
    r = c.call("core_user_get_course_user_profiles",
               userlist=[{"userid": userid, "courseid": courseid}]) or []
    if not r:
        return False, []
    p = r[0]
    matriculado = any(int(e.get("id", 0)) == courseid for e in p.get("enrolledcourses") or [])
    roles = sorted({int(x["roleid"]) for x in p.get("roles") or []}) if matriculado else []
    return matriculado, roles


def matricular(c: MoodleClient, userid: int, courseid: int, roleid: int) -> Any:
    return c.call("enrol_manual_enrol_users",
                  enrolments=[{"roleid": roleid, "userid": userid, "courseid": courseid}])


def desmatricular(c: MoodleClient, userid: int, courseid: int) -> Any:
    return c.call("enrol_manual_unenrol_users", enrolments=[{"userid": userid, "courseid": courseid}])


def quitar_rol(c: MoodleClient, userid: int, courseid: int, roleid: int) -> Any:
    return c.call("core_role_unassign_roles", unassignments=[
        {"roleid": roleid, "userid": userid, "contextlevel": "course", "instanceid": courseid}])


# ---------- Grupos ----------
def grupos_curso(c: MoodleClient, courseid: int) -> list[dict]:
    return c.call("core_group_get_course_groups", courseid=courseid) or []


def grupo_por_nombre(c: MoodleClient, courseid: int, nombre: str) -> dict | None:
    buscado = nombre.strip().casefold()
    return next((g for g in grupos_curso(c, courseid) if g["name"].strip().casefold() == buscado), None)


def crear_grupos(c: MoodleClient, courseid: int, nombres: list[str]) -> Any:
    return c.call("core_group_create_groups",
                  groups=[{"courseid": courseid, "name": n, "description": ""} for n in nombres])


def borrar_grupos(c: MoodleClient, ids: list[int]) -> Any:
    return c.call("core_group_delete_groups", groupids=ids)


def miembros_grupo(c: MoodleClient, groupid: int) -> list[int]:
    r = c.call("core_group_get_group_members", groupids=[groupid]) or []
    return sorted(int(u) for g in r for u in g.get("userids", []))


# ---------- Cuestionarios ----------
def cuestionarios(c: MoodleClient, courseid: int) -> list[dict]:
    return (c.call("mod_quiz_get_quizzes_by_courses", courseids=[courseid]) or {}).get("quizzes", [])


def excepciones_cuestionario(c: MoodleClient, quizid: int) -> list[dict]:
    return (c.call("mod_quiz_get_overrides", quizid=quizid) or {}).get("overrides", [])


def guardar_excepcion_cuestionario(c: MoodleClient, quizid: int, override: dict) -> Any:
    return c.call("mod_quiz_save_overrides", data={"quizid": quizid, "overrides": [override]})


def borrar_excepcion_cuestionario(c: MoodleClient, quizid: int, ids: list[int]) -> Any:
    return c.call("mod_quiz_delete_overrides", data={"quizid": quizid, "ids": ids})


# ---------- Tareas ----------
def prorrogas_tarea(c: MoodleClient, assignid: int) -> dict[int, int]:
    """{userid: fecha de prórroga (0 = sin prórroga)}."""
    r = c.call("mod_assign_get_user_flags", assignmentids=[assignid]) or {}
    return {int(f["userid"]): int(f.get("extensionduedate") or 0)
            for a in r.get("assignments", []) for f in a.get("userflags", [])}


def guardar_prorrogas(c: MoodleClient, assignid: int, userids: list[int], fechas: list[int]) -> Any:
    return c.call("mod_assign_save_user_extensions", assignmentid=assignid,
                  userids=userids, dates=fechas)


# ---------- SCORM y recursos ----------
def scorms(c: MoodleClient, courseid: int) -> list[dict]:
    """SCORM del curso (coursemodule, name, reference = nombre del paquete)."""
    return (c.call("mod_scorm_get_scorms_by_courses", courseids=[courseid]) or {}).get("scorms", [])


def recursos(c: MoodleClient, courseid: int) -> list[dict]:
    """Recursos Archivo del curso (coursemodule, name, contentfiles con filename/filesize)."""
    return (c.call("mod_resource_get_resources_by_courses", courseids=[courseid]) or {}).get("resources", [])


def urls(c: MoodleClient, courseid: int) -> list[dict]:
    """Recursos URL del curso (coursemodule, name, externalurl)."""
    return (c.call("mod_url_get_urls_by_courses", courseids=[courseid]) or {}).get("urls", [])


def agregar_aleatorias(c: MoodleClient, cmid: int, cantidad: int, categoria: int, contexto: int) -> Any:
    """Agrega al cuestionario `cantidad` preguntas aleatorias del banco (categoría) indicado."""
    filtro = {"filter": {"category": {"jointype": 1, "values": [categoria],
                                      "filteroptions": {"includesubcategories": False}},
                         "hidden": {"jointype": 1, "values": [0]}},
              "jointype": 2, "cat": f"{categoria},{contexto}", "qpage": 0, "qperpage": 100,
              "tabname": "questions", "sortdata": []}
    return c.call("mod_quiz_add_random_questions", cmid=cmid, addonpage=0, randomcount=cantidad,
                  filtercondition=json.dumps(filtro), newcategory="", parentcategory="")


def ranuras_cuestionario(c: MoodleClient, quizid: int) -> list[dict]:
    """[{id, maxmark}] de las preguntas (ranuras) del cuestionario, en orden."""
    r = c.call("mod_quiz_get_edit_grading_page_data", quizid=quizid)
    d = json.loads(r) if isinstance(r, str) else (r or {})
    return [{"id": int(s["id"]), "maxmark": float(str(s.get("maxmark", "0")).replace(",", "."))}
            for sec in d.get("sections", []) for s in sec.get("slots", [])]


def puntajes_cuestionario(c: MoodleClient, quizid: int, puntajes: dict[int, float]) -> Any:
    """Cambia el puntaje máximo de las ranuras {slotid: puntaje}."""
    return c.call("mod_quiz_update_slots", quizid=quizid,
                  slots=[{"id": i, "maxmark": m} for i, m in puntajes.items()])


# ---------- Competencias ----------
def competencias_curso(c: MoodleClient, courseid: int) -> list[dict]:
    """[{competencyid, shortname, coursecompetencyid, ruleoutcome}] del curso."""
    return [{"competencyid": int(x["competency"]["id"]), "shortname": x["competency"]["shortname"],
             "coursecompetencyid": int(x["coursecompetency"]["id"]),
             "ruleoutcome": int(x["coursecompetency"].get("ruleoutcome") or 0)}
            for x in c.call("core_competency_list_course_competencies", id=courseid) or []]


def competencias_actividad(c: MoodleClient, cmid: int) -> list[dict]:
    """[{competencyid, shortname, ruleoutcome}] vinculadas a la actividad."""
    return [{"competencyid": int(x["competency"]["id"]), "shortname": x["competency"]["shortname"],
             "ruleoutcome": int(x["coursemodulecompetency"].get("ruleoutcome") or 0)}
            for x in c.call("core_competency_list_course_module_competencies", cmid=cmid) or []]


def agregar_competencia_curso(c: MoodleClient, courseid: int, competencyid: int) -> Any:
    return c.call("core_competency_add_competency_to_course", courseid=courseid, competencyid=competencyid)


def regla_competencia_curso(c: MoodleClient, coursecompetencyid: int, ruleoutcome: int) -> Any:
    return c.call("core_competency_set_course_competency_ruleoutcome",
                  coursecompetencyid=coursecompetencyid, ruleoutcome=ruleoutcome)


def importar_curso(c: MoodleClient, origen: int, destino: int, borrar: bool,
                   bloques: bool = True, filtros: bool = True) -> None:
    """«Importar» de Moodle: copia secciones y actividades de `origen` en `destino`.
    Con borrar=True primero vacía el destino (conserva matrículas y grupos)."""
    c.call("core_course_import_course", _timeout=900, importfrom=origen, importto=destino,
           deletecontent=1 if borrar else 0,
           options=[{"name": "activities", "value": 1}, {"name": "blocks", "value": int(bloques)},
                    {"name": "filters", "value": int(filtros)}])
