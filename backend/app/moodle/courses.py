from typing import Any

from pydantic import BaseModel

from .client import MoodleClient


class Categoria(BaseModel):
    id: int
    name: str
    parent: int = 0
    path: str = ""


class Curso(BaseModel):
    id: int
    fullname: str
    shortname: str = ""
    categoryid: int = 0
    startdate: int = 0
    enddate: int = 0
    format: str = ""
    visible: bool = True
    theme: str | None = None


def _curso(d: dict) -> Curso:
    return Curso(
        id=d["id"], fullname=d.get("fullname", ""), shortname=d.get("shortname", ""),
        categoryid=d.get("categoryid", 0), startdate=d.get("startdate", 0) or 0,
        enddate=d.get("enddate", 0) or 0, format=d.get("format", "") or "",
        visible=bool(d.get("visible", 1)), theme=d.get("theme") or None)


def get_site_info(c: MoodleClient) -> dict:
    return c.call("core_webservice_get_site_info")


def get_categories(c: MoodleClient) -> list[Categoria]:
    return [Categoria(id=d["id"], name=d.get("name", ""), parent=d.get("parent", 0),
                      path=d.get("path", f"/{d['id']}"))
            for d in c.call("core_course_get_categories") or []]


def get_courses(c: MoodleClient) -> list[Curso]:
    """Todos los cursos, sin el id=1 (sitio). `theme` no viene: queda None."""
    return [_curso(d) for d in c.call("core_course_get_courses", _timeout=300) or [] if d["id"] != 1]


def get_courses_por_categoria(c: MoodleClient, categoryid: int) -> list[Curso]:
    r = c.call("core_course_get_courses_by_field", _timeout=300, field="category", value=categoryid)
    return [_curso(d) for d in (r or {}).get("courses", []) if d["id"] != 1]


def get_courses_por_ids(c: MoodleClient, ids: list[int]) -> list[Curso]:
    out: list[Curso] = []
    for i in range(0, len(ids), 100):
        r = c.call("core_course_get_courses_by_field", _timeout=300, field="ids",
                   value=",".join(str(x) for x in ids[i:i + 100]))
        out += [_curso(d) for d in (r or {}).get("courses", []) if d["id"] != 1]
    return out


def get_course_fresh(c: MoodleClient, courseid: int) -> Curso:
    """Lectura fresca de un curso (incluye theme si el usuario puede verlo)."""
    r = c.call("core_course_get_courses_by_field", field="id", value=courseid)
    lista = (r or {}).get("courses", [])
    if not lista:
        raise LookupError(f"Curso {courseid} no encontrado")
    return _curso(lista[0])


def update_courses(c: MoodleClient, cursos: list[dict]) -> list[Any]:
    r = c.call("core_course_update_courses", courses=cursos)
    return (r or {}).get("warnings", []) if isinstance(r, dict) else []
