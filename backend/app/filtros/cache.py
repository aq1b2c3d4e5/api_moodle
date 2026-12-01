import threading
import time

from ..config import get_settings
from ..moodle.client import MoodleClient
from ..moodle.courses import (Categoria, Curso, get_categories, get_courses, get_courses_por_categoria,
                              get_courses_por_ids)
from .modelos import Filtro


def categorias_incluidas(categorias: list[Categoria], filtro: Filtro) -> set[int]:
    sel = set(filtro.categorias)
    if not filtro.incluir_subcategorias:
        return sel
    out = set(sel)
    for c in categorias:
        if {int(p) for p in c.path.split("/") if p.isdigit()} & sel:
            out.add(c.id)
    return out


class CacheCursos:
    """Caché de cursos y categorías.

    La lista completa de cursos (core_course_get_courses) puede tardar minutos en este campus, así
    que cuando el filtro es por categoría o por IDs se piden solo esos cursos, y la lista completa
    se descarga únicamente si hace falta (filtros sin categoría)."""

    def __init__(self) -> None:
        self._lock_cursos = threading.Lock()
        self._lock_cats = threading.Lock()
        self._lock_parcial = threading.Lock()
        self._t_cursos = 0.0
        self._t_cats = 0.0
        self._cursos: list[Curso] = []
        self._cats: list[Categoria] = []
        self._por_cat: dict[int, tuple[float, list[Curso]]] = {}
        self._por_id: dict[int, tuple[float, Curso]] = {}

    def _vencido(self, t: float) -> bool:
        return not t or time.monotonic() - t > get_settings().course_cache_ttl

    def categorias(self, client: MoodleClient, refrescar: bool = False) -> list[Categoria]:
        with self._lock_cats:
            if refrescar or self._vencido(self._t_cats):
                self._cats = get_categories(client)
                self._t_cats = time.monotonic()
            return list(self._cats)

    def cursos(self, client: MoodleClient, refrescar: bool = False) -> list[Curso]:
        with self._lock_cursos:
            if refrescar or self._vencido(self._t_cursos):
                self._cursos = get_courses(client)
                self._t_cursos = time.monotonic()
            return list(self._cursos)

    def _completa_fresca(self) -> bool:
        return not self._vencido(self._t_cursos)

    def cursos_de_categorias(self, client: MoodleClient, cats: set[int]) -> list[Curso]:
        if self._completa_fresca():
            return [c for c in self._cursos if c.categoryid in cats]
        out: list[Curso] = []
        with self._lock_parcial:
            for cat in sorted(cats):
                t, lista = self._por_cat.get(cat, (0.0, []))
                if self._vencido(t):
                    lista = get_courses_por_categoria(client, cat)
                    self._por_cat[cat] = (time.monotonic(), lista)
                out += lista
        return out

    def cursos_por_ids(self, client: MoodleClient, ids: list[int]) -> list[Curso]:
        if self._completa_fresca():
            por = {c.id: c for c in self._cursos}
            return [por[i] for i in ids if i in por]
        with self._lock_parcial:
            faltan = [i for i in ids if self._vencido(self._por_id.get(i, (0.0, None))[0])]
            if faltan:
                ahora = time.monotonic()
                for c in get_courses_por_ids(client, faltan):
                    self._por_id[c.id] = (ahora, c)
            return [self._por_id[i][1] for i in ids if i in self._por_id]

    def para_filtro(self, client: MoodleClient, filtro: Filtro) -> tuple[list[Curso], list[Categoria]]:
        """Cursos candidatos para un filtro (sin aplicarlo) y las categorías."""
        cats = self.categorias(client)
        if not filtro.categorias:
            return self.cursos(client), cats
        cs = self.cursos_de_categorias(client, categorias_incluidas(cats, filtro))
        extra = [i for i in filtro.incluir_ids if i not in {c.id for c in cs}]
        if extra:
            cs += self.cursos_por_ids(client, extra)
        return cs, cats

    def obtener(self, client: MoodleClient, refrescar: bool = False
                ) -> tuple[list[Curso], list[Categoria]]:
        return self.cursos(client, refrescar), self.categorias(client, refrescar)

    def invalidar(self) -> None:
        with self._lock_cursos, self._lock_cats, self._lock_parcial:
            self._t_cursos = self._t_cats = 0.0
            self._por_cat.clear()
            self._por_id.clear()


cache = CacheCursos()
