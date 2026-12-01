import json
import logging
import sqlite3
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel, ValidationError, model_validator

from ..acciones.base import ResultadoPreview
from ..acciones.registro import ACCIONES, CATALOGO
from ..config import get_settings
from ..db import ahora, connect, get_db
from ..filtros.evaluador import aplicar_filtro
from ..filtros.modelos import Filtro
from ..jobs.runner import ejecutar_job
from ..moodle.client import MoodleClient, MoodleError, get_client
from ..moodle import api
from ..moodle.courses import Curso, _curso, get_site_info
from ..moodle.plugin import plugin_disponible
from .cursos import candidatos, por_ids
from .macros import obtener_macro

router = APIRouter(prefix="/api/acciones")
log = logging.getLogger("api_moodle.preview")
EXPIRA_MIN = 30


class Seleccion(BaseModel):
    macro_id: int | None = None
    filtro: Filtro | None = None
    course_ids: list[int] | None = None
    nombres_cortos: list[str] | None = None
    excluir_ids: list[int] = []

    @model_validator(mode="after")
    def _uno(self):
        n = sum(x is not None for x in (self.macro_id, self.filtro, self.course_ids, self.nombres_cortos))
        if n != 1:
            raise ValueError("La selección debe tener exactamente uno de: macro_id, filtro, course_ids, "
                             "nombres_cortos")
        return self


class PreviewIn(BaseModel):
    seleccion: Seleccion
    params: dict = {}


class EjecutarIn(BaseModel):
    preview_id: str
    confirmacion: int


def resolver_seleccion(sel: Seleccion, db: sqlite3.Connection, client: MoodleClient) -> list[Curso]:
    tz = get_settings().timezone
    if sel.macro_id is not None or sel.filtro is not None:
        filtro = obtener_macro(db, sel.macro_id).filtro if sel.macro_id is not None else sel.filtro
        cs, cats = candidatos(client, filtro)
        res = aplicar_filtro(cs, cats, filtro, tz)
    elif sel.nombres_cortos is not None:
        res, faltan = [], []
        for sn in dict.fromkeys(x.strip() for x in sel.nombres_cortos if x.strip()):
            d = api.curso_por_shortname(client, sn)
            if d:
                res.append(_curso(d))
            else:
                faltan.append(sn)
        if faltan:
            raise HTTPException(422, f"No existen cursos con estos nombres cortos: {', '.join(faltan)}")
    else:
        por_id = {c.id: c for c in por_ids(client, list(dict.fromkeys(sel.course_ids)))}
        faltan = [i for i in sel.course_ids if i not in por_id]
        if faltan:
            raise HTTPException(422, f"Cursos inexistentes: {faltan}")
        res = [por_id[i] for i in dict.fromkeys(sel.course_ids)]
    excl = set(sel.excluir_ids)
    return [c for c in res if c.id not in excl]


def parsear_params(accion, params: dict):
    try:
        return accion.Params.model_validate(params)
    except ValidationError as e:
        raise HTTPException(422, json.loads(e.json(include_url=False, include_context=False,
                                                   include_input=False)))


def chequear_plugin(accion, p, client: MoodleClient) -> None:
    # Las acciones con sesión web pueden previsualizarse sin ella; la sesión se exige al ejecutar.
    if accion.requiere_plugin_para(p):
        info = get_site_info(client)
        if not plugin_disponible(info):
            raise HTTPException(412, "Esta acción requiere el plugin local_masivo instalado en "
                                     "Moodle y asociado al token (ver README).")


def resumen(items: list[ResultadoPreview]) -> dict:
    r = {"total": len(items), "cambia": 0, "sin_cambios": 0, "error": 0, "advertencia": 0}
    for i in items:
        r[i.estado] += 1
    return r


def guardar_preview(db: sqlite3.Connection, accion: str, params: dict,
                    items: list[ResultadoPreview]) -> str:
    """Guarda una vista previa ya calculada (se usa para revertir)."""
    pid = str(uuid.uuid4())
    ahora_dt = datetime.now(timezone.utc)
    db.execute("INSERT INTO previews(id,accion,params_json,items_json,creado,expira,estado,total,hechos) "
               "VALUES(?,?,?,?,?,?,'listo',?,?)",
               (pid, accion, json.dumps(params, default=str),
                json.dumps([i.model_dump() for i in items], default=str),
                ahora_dt.isoformat(), (ahora_dt + timedelta(minutes=EXPIRA_MIN)).isoformat(),
                len(items), len(items)))
    db.commit()
    return pid


def _preview_curso(acc, client, curso, p) -> ResultadoPreview:
    try:
        return acc.preview(client, curso, p)
    except Exception as e:  # un curso con problemas no tumba toda la vista previa
        log.exception("preview curso %s", curso.id)
        return ResultadoPreview(courseid=curso.id, curso=curso.fullname, estado="error", antes={},
                                despues={}, advertencias=[f"{type(e).__name__}: {e}"], hash_antes="")


def calcular_preview(pid: str, accion: str, p, cursos: list[Curso]) -> None:
    """Calcula la vista previa en segundo plano: varios cursos a la vez (con rate limit)."""
    db = connect()
    try:
        acc, client = ACCIONES[accion], get_client()
        items: list[ResultadoPreview | None] = [None] * len(cursos)
        hechos = 0
        with ThreadPoolExecutor(max_workers=max(1, get_settings().concurrencia)) as ex:
            futuros = {ex.submit(_preview_curso, acc, client, c, p): i for i, c in enumerate(cursos)}
            for f in as_completed(futuros):
                items[futuros[f]] = f.result()
                hechos += 1
                if hechos % 5 == 0 or hechos == len(cursos):
                    db.execute("UPDATE previews SET hechos=? WHERE id=?", (hechos, pid))
                    db.commit()
        fin = datetime.now(timezone.utc)
        db.execute("UPDATE previews SET items_json=?, estado='listo', hechos=?, expira=? WHERE id=?",
                   (json.dumps([i.model_dump() for i in items], default=str), len(cursos),
                    (fin + timedelta(minutes=EXPIRA_MIN)).isoformat(), pid))
        db.commit()
    except Exception as e:
        log.exception("preview %s falló", pid)
        db.execute("UPDATE previews SET estado='error', error=? WHERE id=?", (str(e), pid))
        db.commit()
    finally:
        db.close()


def estado_preview(db: sqlite3.Connection, pid: str) -> dict:
    r = db.execute("SELECT * FROM previews WHERE id=?", (pid,)).fetchone()
    if not r:
        raise HTTPException(404, "Vista previa inexistente")
    out = {"preview_id": pid, "accion": r["accion"], "estado": r["estado"], "total": r["total"],
           "hechos": r["hechos"], "error": r["error"]}
    if r["estado"] == "listo":
        items = [ResultadoPreview.model_validate(i) for i in json.loads(r["items_json"])]
        out.update(items=items, resumen=resumen(items))
    return out


@router.get("")
def catalogo(client: MoodleClient = Depends(get_client)):
    return [{"nombre": n, "descripcion": ACCIONES[n].descripcion,
             "requiere_plugin": ACCIONES[n].requiere_plugin,
             "solo_lectura": ACCIONES[n].solo_lectura,
             "requiere_navegador": ACCIONES[n].requiere_navegador,
             "reversible": ACCIONES[n].reversible,
             "params_schema": ACCIONES[n].Params.model_json_schema()} for n in CATALOGO]


@router.post("/ejecutar", status_code=202)
def ejecutar(body: EjecutarIn, bg: BackgroundTasks, db: sqlite3.Connection = Depends(get_db)):
    r = db.execute("SELECT * FROM previews WHERE id=?", (body.preview_id,)).fetchone()
    if not r:
        raise HTTPException(404, "Vista previa inexistente")
    if r["usado"]:
        raise HTTPException(422, "Esta vista previa ya fue ejecutada")
    if r["estado"] != "listo":
        raise HTTPException(422, "La vista previa todavía no termina de calcularse")
    if datetime.fromisoformat(r["expira"]) < datetime.now(timezone.utc):
        raise HTTPException(422, "La vista previa expiró; generala de nuevo")
    params_prev = json.loads(r["params_json"])
    nombre_acc = params_prev.get("accion") if r["accion"] == "revertir" else r["accion"]
    if nombre_acc in ACCIONES and ACCIONES[nombre_acc].requiere_navegador:
        from ..moodle.navegador import get_navegador
        if not get_navegador().sesion_activa():
            raise HTTPException(412, "La sesión del navegador no está activa: vuelve a iniciar sesión "
                                     "con «Conectar» (panel «Sesión web») y ejecuta de nuevo.")
    if r["accion"] in ACCIONES and ACCIONES[r["accion"]].solo_lectura:
        raise HTTPException(422, "Esta acción es solo un informe: no modifica cursos")
    items = [ResultadoPreview.model_validate(i) for i in json.loads(r["items_json"])]
    n = sum(i.estado in ("cambia", "advertencia") for i in items)
    if n == 0:
        raise HTTPException(422, "No hay cursos con cambios para ejecutar")
    if body.confirmacion != n:
        raise HTTPException(422, f"Confirmación inválida: debés tipear {n} (cantidad de cursos a modificar)")
    revierte = None
    if r["accion"] == "revertir":
        revierte = json.loads(r["params_json"]).get("job_id")
    db.execute("UPDATE previews SET usado=1 WHERE id=?", (body.preview_id,))
    cur = db.execute(
        "INSERT INTO jobs(preview_id,accion,params_json,estado,total,revierte_job_id,creado) "
        "VALUES(?,?,?,?,?,?,?)",
        (r["id"], r["accion"], r["params_json"], "pendiente", n, revierte, ahora()))
    db.commit()
    bg.add_task(ejecutar_job, cur.lastrowid)
    return {"job_id": cur.lastrowid}


@router.get("/preview/{pid}")
def ver_preview(pid: str, db: sqlite3.Connection = Depends(get_db)):
    return estado_preview(db, pid)


@router.post("/{accion}/preview")
def preview(accion: str, body: PreviewIn, esperar: bool = False,
            db: sqlite3.Connection = Depends(get_db), client: MoodleClient = Depends(get_client)):
    """Valida y arranca la vista previa. Responde al instante; el avance se consulta con
    GET /api/acciones/preview/{id}. Con ?esperar=true responde cuando termina."""
    if accion not in CATALOGO:
        raise HTTPException(404, f"Acción desconocida: {accion}")
    acc = ACCIONES[accion]
    p = parsear_params(acc, body.params)
    try:
        chequear_plugin(acc, p, client)
        p = acc.preparar(client, p)
        cursos = resolver_seleccion(body.seleccion, db, client)
    except (ValueError, LookupError) as e:
        raise HTTPException(422, str(e))
    except MoodleError as e:
        raise HTTPException(502, f"Moodle respondió con error: [{e.errorcode}] {e.message}")
    if not cursos:
        raise HTTPException(422, "La selección no contiene cursos")
    maximo = get_settings().max_cursos_por_job
    if len(cursos) > maximo:
        raise HTTPException(422, f"La selección tiene {len(cursos)} cursos; el máximo por job es {maximo}")
    pid = str(uuid.uuid4())
    ahora_dt = datetime.now(timezone.utc)
    db.execute("INSERT INTO previews(id,accion,params_json,items_json,creado,expira,estado,total,hechos) "
               "VALUES(?,?,?,'[]',?,?,'procesando',?,0)",
               (pid, accion, json.dumps(p.model_dump(mode="json"), default=str), ahora_dt.isoformat(),
                (ahora_dt + timedelta(minutes=EXPIRA_MIN)).isoformat(), len(cursos)))
    db.commit()
    if esperar:
        calcular_preview(pid, accion, p, cursos)
    else:
        threading.Thread(target=calcular_preview, args=(pid, accion, p, cursos), daemon=True,
                         name=f"preview-{pid[:8]}").start()
    return estado_preview(db, pid)
