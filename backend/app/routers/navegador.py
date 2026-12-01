from fastapi import APIRouter, HTTPException
from fastapi.concurrency import run_in_threadpool

from ..moodle.navegador import get_navegador

router = APIRouter(prefix="/api/navegador")


@router.get("/estado")
async def estado():
    nav = get_navegador()
    sesion = await run_in_threadpool(nav.sesion_activa)
    return {"abierto": nav.abierto(), "ventana": getattr(nav, "ventana_abierta", lambda: False)(),
            "sesion": sesion, "error": getattr(nav, "error", None)}


@router.post("/abrir")
async def abrir():
    try:
        await run_in_threadpool(get_navegador().abrir)
    except Exception as e:
        raise HTTPException(500, f"No se pudo abrir Chrome: {e}")
    return {"abierto": True}


@router.post("/cerrar")
async def cerrar():
    await run_in_threadpool(get_navegador().cerrar)
    return {"abierto": False}


@router.get("/bancos")
async def bancos(courseid: int):
    """Solo lectura: bancos (categorías) de preguntas que ve el curso, con su número de preguntas."""
    try:
        return await run_in_threadpool(get_navegador().bancos_preguntas, courseid)
    except Exception as e:
        raise HTTPException(422, f"{type(e).__name__}: {e}")


@router.get("/formulario")
async def formulario(ruta: str):
    """Diagnóstico de solo lectura: campos de un formulario de edición de actividad (sin sesskey)."""
    if not ruta.startswith("/course/modedit.php?"):
        raise HTTPException(422, "Solo formularios /course/modedit.php")
    try:
        return await run_in_threadpool(get_navegador().campos_formulario, ruta)
    except Exception as e:
        raise HTTPException(422, f"{type(e).__name__}: {e}")
