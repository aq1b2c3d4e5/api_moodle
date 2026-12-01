import csv
import io
import json
import sqlite3

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response

from ..db import ahora, get_db
from ..jobs.revertir import revertir_preview

router = APIRouter(prefix="/api/jobs")


def _job(db, job_id: int) -> dict:
    r = db.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
    if not r:
        raise HTTPException(404, "Job inexistente")
    d = dict(r)
    d["params"] = json.loads(d.pop("params_json"))
    return d


@router.get("")
def listar(db: sqlite3.Connection = Depends(get_db)):
    ids = [r["id"] for r in db.execute("SELECT id FROM jobs ORDER BY id DESC LIMIT 200")]
    return [_job(db, i) for i in ids]


@router.get("/{job_id}")
def detalle(job_id: int, db: sqlite3.Connection = Depends(get_db)):
    return _job(db, job_id)


@router.post("/{job_id}/cancelar")
def cancelar(job_id: int, db: sqlite3.Connection = Depends(get_db)):
    j = _job(db, job_id)
    if j["estado"] not in ("pendiente", "ejecutando"):
        raise HTTPException(422, f"El job está '{j['estado']}', no se puede cancelar")
    db.execute("UPDATE jobs SET estado='cancelado', terminado=? WHERE id=?", (ahora(), job_id))
    db.commit()
    return _job(db, job_id)


def _filas(db, job_id: int):
    _job(db, job_id)
    return db.execute("SELECT * FROM job_log WHERE job_id=? ORDER BY id", (job_id,)).fetchall()


@router.get("/{job_id}/log")
def log(job_id: int, db: sqlite3.Connection = Depends(get_db)):
    out = []
    for f in _filas(db, job_id):
        d = dict(f)
        d["antes"] = json.loads(d.pop("antes_json")) if f["antes_json"] else None
        d["despues"] = json.loads(d.pop("despues_json")) if f["despues_json"] else None
        out.append(d)
    return out


@router.get("/{job_id}/log.csv")
def log_csv(job_id: int, db: sqlite3.Connection = Depends(get_db)):
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";")
    w.writerow(["courseid", "curso", "estado", "mensaje", "antes", "despues", "fecha"])
    for f in _filas(db, job_id):
        w.writerow([f["courseid"], f["curso_nombre"], f["estado"], f["mensaje"],
                    f["antes_json"], f["despues_json"], f["ts"]])
    return Response("﻿" + buf.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="job_{job_id}.csv"'})


@router.post("/{job_id}/revertir/preview")
def revertir(job_id: int, db: sqlite3.Connection = Depends(get_db)):
    return revertir_preview(db, job_id)


@router.get("/{job_id}/informe.csv")
def informe_csv(job_id: int, db: sqlite3.Connection = Depends(get_db)):
    """Informe por curso: lo que se hizo, lo que se omitió y los avisos (p. ej. archivos que faltaban).
    Incluye también los cursos que la vista previa dejó fuera (sin cambios o con error)."""
    j = _job(db, job_id)
    prev = db.execute("SELECT items_json FROM previews WHERE id=?", (j.get("preview_id"),)).fetchone()
    items = json.loads(prev["items_json"]) if prev else []
    log = {f["courseid"]: f for f in _filas(db, job_id)}
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";")
    w.writerow(["courseid", "curso", "resultado", "qué se hizo", "avisos", "mensaje"])
    vistos = set()
    for i in items:
        f = log.get(i["courseid"])
        vistos.add(i["courseid"])
        if f is not None:
            resultado = {"ok": "hecho", "error": "error", "omitido": "omitido"}.get(f["estado"], f["estado"])
        else:
            resultado = {"sin_cambios": "sin cambios", "error": "omitido"}.get(i["estado"], "no ejecutado")
        detalle = " ".join(d.get("texto", "") for d in (i.get("despues") or {}).get("_detalle") or [])
        w.writerow([i["courseid"], i["curso"], resultado, detalle if f is not None else "",
                    " | ".join(i.get("advertencias") or []), f["mensaje"] if f is not None else ""])
    for cid, f in log.items():
        if cid not in vistos:
            w.writerow([cid, f["curso_nombre"], f["estado"], "", "", f["mensaje"]])
    return Response("\ufeff" + buf.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="informe_job_{job_id}.csv"'})
