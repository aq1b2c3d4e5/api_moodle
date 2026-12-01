from fastapi import APIRouter, Depends, HTTPException

from ..config import get_settings
from ..filtros.cache import cache
from ..filtros.evaluador import aplicar_filtro
from ..filtros.modelos import Filtro
from ..moodle.client import MoodleClient, MoodleError, get_client

router = APIRouter(prefix="/api")


def cargar(client: MoodleClient, refrescar: bool = False, que: str = "todo"):
    try:
        if que == "categorias":
            return cache.categorias(client, refrescar)
        if que == "cursos":
            return cache.cursos(client, refrescar)
        return cache.obtener(client, refrescar)
    except MoodleError as e:
        raise HTTPException(502, f"Moodle respondió con error: [{e.errorcode}] {e.message}")


def candidatos(client: MoodleClient, filtro: Filtro):
    """Cursos candidatos para un filtro: si es por categoría, solo los de esas categorías."""
    try:
        return cache.para_filtro(client, filtro)
    except MoodleError as e:
        raise HTTPException(502, f"Moodle respondió con error: [{e.errorcode}] {e.message}")


def por_ids(client: MoodleClient, ids: list[int]):
    try:
        return cache.cursos_por_ids(client, ids)
    except MoodleError as e:
        raise HTTPException(502, f"Moodle respondió con error: [{e.errorcode}] {e.message}")


@router.get("/categorias")
def categorias(refrescar: bool = False, client: MoodleClient = Depends(get_client)):
    return cargar(client, refrescar, "categorias")


@router.get("/cursos")
def cursos(refrescar: bool = False, client: MoodleClient = Depends(get_client)):
    return cargar(client, refrescar, "cursos")


@router.post("/cursos/filtrar")
def filtrar(filtro: Filtro, client: MoodleClient = Depends(get_client)):
    cs, cats = candidatos(client, filtro)
    return aplicar_filtro(cs, cats, filtro, get_settings().timezone)
