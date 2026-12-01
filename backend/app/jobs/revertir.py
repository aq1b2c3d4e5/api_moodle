import json
import sqlite3

from fastapi import HTTPException

from ..acciones.base import ResultadoPreview, hash_estado
from ..routers.acciones import guardar_preview, resumen


def revertir_preview(db: sqlite3.Connection, job_id: int) -> dict:
    job = db.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
    if not job:
        raise HTTPException(404, "Job inexistente")
    if job["accion"] == "revertir":
        raise HTTPException(422, "No se puede revertir un job de reversión")
    from ..acciones.registro import ACCIONES
    if job["accion"] in ACCIONES and not ACCIONES[job["accion"]].reversible:
        raise HTTPException(422, "Esta acción no se puede revertir desde el historial")
    if job["estado"] == "ejecutando":
        raise HTTPException(422, "El job sigue ejecutándose")
    filas = db.execute("SELECT * FROM job_log WHERE job_id=? AND estado='ok' ORDER BY id",
                       (job_id,)).fetchall()
    items = []
    for f in filas:
        actual = json.loads(f["despues_json"])   # estado en que quedó el curso
        destino = json.loads(f["antes_json"])    # estado al que se vuelve
        items.append(ResultadoPreview(
            courseid=f["courseid"], curso=f["curso_nombre"] or str(f["courseid"]),
            estado="cambia", antes=actual, despues=destino, hash_antes=hash_estado(actual)))
    if not items:
        raise HTTPException(422, "El job no tiene cursos modificados para revertir")
    params = {"accion": job["accion"], "params": json.loads(job["params_json"]), "job_id": job_id}
    pid = guardar_preview(db, "revertir", params, items)
    return {"preview_id": pid, "items": items, "resumen": resumen(items)}
