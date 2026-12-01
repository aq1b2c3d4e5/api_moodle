import re
import unicodedata
from datetime import datetime
from zoneinfo import ZoneInfo

from ..moodle.courses import Categoria, Curso
from .modelos import Filtro


def normalizar(s: str) -> str:
    s = unicodedata.normalize("NFD", s)
    return "".join(ch for ch in s if not unicodedata.combining(ch)).casefold()


def _fecha_local(epoch: int, tz: ZoneInfo):
    return datetime.fromtimestamp(epoch, tz).date()


def _en_rango(epoch: int, desde, hasta, tz: ZoneInfo) -> bool:
    if desde is None and hasta is None:
        return True
    if not epoch:  # 0 = sin fecha
        return False
    d = _fecha_local(epoch, tz)
    return (desde is None or d >= desde) and (hasta is None or d <= hasta)


def aplicar_filtro(cursos: list[Curso], categorias: list[Categoria],
                   filtro: Filtro, tz: str | ZoneInfo = "America/Santiago") -> list[Curso]:
    zona = tz if isinstance(tz, ZoneInfo) else ZoneInfo(tz)
    cats_ok: set[int] | None = None
    if filtro.categorias:
        sel = set(filtro.categorias)
        if filtro.incluir_subcategorias:
            cats_ok = set(sel)
            for c in categorias:
                partes = {int(p) for p in c.path.split("/") if p.isdigit()}
                if partes & sel:
                    cats_ok.add(c.id)
        else:
            cats_ok = sel
    texto = normalizar(filtro.nombre_contiene) if filtro.nombre_contiene else None
    rx = re.compile(filtro.nombre_regex, re.IGNORECASE) if filtro.nombre_regex else None
    formatos = set(filtro.formatos)
    incluir = set(filtro.incluir_ids)
    excluir = set(filtro.excluir_ids)

    def cumple(c: Curso) -> bool:
        if cats_ok is not None and c.categoryid not in cats_ok:
            return False
        if texto and texto not in normalizar(c.fullname) and texto not in normalizar(c.shortname):
            return False
        if rx and not (rx.search(c.fullname) or rx.search(c.shortname)):
            return False
        if not _en_rango(c.startdate, filtro.inicio_desde, filtro.inicio_hasta, zona):
            return False
        if not _en_rango(c.enddate, filtro.fin_desde, filtro.fin_hasta, zona):
            return False
        if formatos and c.format not in formatos:
            return False
        if filtro.visible is not None and c.visible != filtro.visible:
            return False
        return True

    res = [c for c in cursos if c.id not in excluir and (c.id in incluir or cumple(c))]
    return sorted(res, key=lambda c: normalizar(c.fullname))
