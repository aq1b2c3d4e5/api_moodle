from fastapi import APIRouter, Depends, HTTPException

from ..moodle.client import MoodleClient, MoodleError, get_client
from ..moodle.courses import get_site_info
from ..moodle.plugin import plugin_disponible

router = APIRouter(prefix="/api")


@router.get("/salud")
def salud(client: MoodleClient = Depends(get_client)):
    try:
        info = get_site_info(client)
    except MoodleError as e:
        raise HTTPException(502, f"Moodle respondió con error: [{e.errorcode}] {e.message}")
    return {
        "ok": True,
        "sitio": info.get("sitename"),
        "usuario": info.get("fullname") or info.get("username"),
        "release": info.get("release"),
        "plugin_disponible": plugin_disponible(info),
        "allowcoursethemes": "desconocido",
    }
