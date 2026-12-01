import json
import logging
import sqlite3
import time
from concurrent.futures import ThreadPoolExecutor

from ..acciones.base import ResultadoPreview, hash_estado
from ..acciones.registro import ACCIONES
from ..config import get_settings
from ..db import ahora, connect
from ..filtros.cache import cache
from ..moodle.client import MoodleError, get_client
from ..moodle.courses import Curso

log = logging.getLogger("api_moodle.jobs")


def _cancelado(db: sqlite3.Connection, job_id: int) -> bool:
    r = db.execute("SELECT estado FROM jobs WHERE id=?", (job_id,)).fetchone()
    return bool(r and r["estado"] == "cancelado")


def _log(db, job_id, item: ResultadoPreview, estado, mensaje, antes, despues):
    db.execute(
        "INSERT INTO job_log(job_id,courseid,curso_nombre,estado,mensaje,antes_json,despues_json,ts) "
        "VALUES(?,?,?,?,?,?,?,?)",
        (job_id, item.courseid, item.curso, estado, mensaje,
         json.dumps(antes, default=str) if antes is not None else None,
         json.dumps(despues, default=str) if despues is not None else None, ahora()))
    col = {"ok": "ok", "error": "errores", "omitido": "omitidos"}.get(estado)
    if col:
        db.execute(f"UPDATE jobs SET {col}={col}+1 WHERE id=?", (job_id,))
    db.commit()


def _procesar(accion, client, params, item: ResultadoPreview):
    """Aplica la acción a un curso. Corre en un hilo del pool: no toca la base de datos."""
    curso = Curso(id=item.courseid, fullname=item.curso)
    try:
        actual = accion.leer(client, curso, params)
        if hash_estado(actual) != item.hash_antes:
            return "omitido", "El curso cambió desde la vista previa; no se tocó.", actual, None
        msg = accion.aplicar(client, curso, item.antes, item.despues, params) or ""
        real = accion.leer(client, curso, params)
        if not accion.verificar(item.despues, real, params):
            msg = (msg + " " if msg else "") +                 "El estado final no coincide con lo esperado; revisar el curso."
        return "ok", msg, item.antes, real
    except MoodleError as e:
        return "error", f"[{e.errorcode}] {e.message}", item.antes, None
    except Exception as e:
        return "error", f"{type(e).__name__}: {e}", item.antes, None


def ejecutar_job(job_id: int) -> None:
    db = connect()
    try:
        _ejecutar(db, job_id)
    except Exception as e:  # error global: el job queda en 'error'
        log.exception("job %s falló", job_id)
        db.execute("UPDATE jobs SET estado='error', terminado=? WHERE id=? AND estado!='cancelado'",
                   (ahora(), job_id))
        db.commit()
    finally:
        db.close()
        cache.invalidar()


def _ejecutar(db: sqlite3.Connection, job_id: int) -> None:
    s = get_settings()
    job = db.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
    prev = db.execute("SELECT * FROM previews WHERE id=?", (job["preview_id"],)).fetchone()
    accion = ACCIONES[job["accion"]]
    params = accion.Params.model_validate_json(job["params_json"])
    items = [i for i in (ResultadoPreview.model_validate(x) for x in json.loads(prev["items_json"]))
             if i.estado in ("cambia", "advertencia")]
    client = get_client()
    db.execute("UPDATE jobs SET estado='ejecutando' WHERE id=? AND estado='pendiente'", (job_id,))
    db.commit()
    lote = max(1, s.batch_size)
    # Cada lote se procesa en paralelo (hasta `concurrencia` cursos a la vez); el limitador del
    # cliente asegura que el total de peticiones a Moodle no supere el rate limit configurado.
    hilos = max(1, s.concurrencia)
    if accion.max_concurrencia:
        hilos = min(hilos, accion.max_concurrencia)
    with ThreadPoolExecutor(max_workers=hilos) as ex:
        for i in range(0, len(items), lote):
            if i > 0:
                time.sleep(s.batch_pause_seconds)
            if _cancelado(db, job_id):
                db.execute("UPDATE jobs SET terminado=? WHERE id=?", (ahora(), job_id))
                db.commit()
                return
            grupo = items[i:i + lote]
            resultados = ex.map(lambda it: _procesar(accion, client, params, it), grupo)
            for item, (estado, msg, antes, despues) in zip(grupo, resultados):
                _log(db, job_id, item, estado, msg, antes, despues)
    db.execute("UPDATE jobs SET estado='terminado', terminado=? WHERE id=? AND estado!='cancelado'",
               (ahora(), job_id))
    db.commit()
