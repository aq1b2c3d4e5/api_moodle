import sqlite3
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException

from ..config import get_settings
from ..db import ahora, get_db
from ..filtros.evaluador import aplicar_filtro
from ..filtros.modelos import Filtro, Macro, MacroIn
from ..moodle.client import MoodleClient, get_client
from .cursos import candidatos

router = APIRouter(prefix="/api/macros")


def _a_macro(r: sqlite3.Row) -> Macro:
    return Macro(id=r["id"], nombre=r["nombre"], descripcion=r["descripcion"] or "",
                 filtro=Filtro.model_validate_json(r["filtro_json"]),
                 creado=datetime.fromisoformat(r["creado"]),
                 actualizado=datetime.fromisoformat(r["actualizado"]))


def obtener_macro(db: sqlite3.Connection, macro_id: int) -> Macro:
    r = db.execute("SELECT * FROM macros WHERE id=?", (macro_id,)).fetchone()
    if not r:
        raise HTTPException(404, "Macro no encontrada")
    return _a_macro(r)


@router.get("")
def listar(db: sqlite3.Connection = Depends(get_db)):
    return [_a_macro(r) for r in db.execute("SELECT * FROM macros ORDER BY nombre")]


@router.post("", status_code=201)
def crear(m: MacroIn, db: sqlite3.Connection = Depends(get_db)):
    t = ahora()
    try:
        cur = db.execute(
            "INSERT INTO macros(nombre,descripcion,filtro_json,creado,actualizado) VALUES(?,?,?,?,?)",
            (m.nombre, m.descripcion, m.filtro.model_dump_json(), t, t))
        db.commit()
    except sqlite3.IntegrityError:
        raise HTTPException(409, f"Ya existe una macro llamada '{m.nombre}'")
    return obtener_macro(db, cur.lastrowid)


@router.get("/{macro_id}")
def ver(macro_id: int, db: sqlite3.Connection = Depends(get_db)):
    return obtener_macro(db, macro_id)


@router.put("/{macro_id}")
def editar(macro_id: int, m: MacroIn, db: sqlite3.Connection = Depends(get_db)):
    obtener_macro(db, macro_id)
    try:
        db.execute("UPDATE macros SET nombre=?,descripcion=?,filtro_json=?,actualizado=? WHERE id=?",
                   (m.nombre, m.descripcion, m.filtro.model_dump_json(), ahora(), macro_id))
        db.commit()
    except sqlite3.IntegrityError:
        raise HTTPException(409, f"Ya existe una macro llamada '{m.nombre}'")
    return obtener_macro(db, macro_id)


@router.delete("/{macro_id}", status_code=204)
def borrar(macro_id: int, db: sqlite3.Connection = Depends(get_db)):
    obtener_macro(db, macro_id)
    db.execute("DELETE FROM macros WHERE id=?", (macro_id,))
    db.commit()


@router.post("/{macro_id}/aplicar")
def aplicar(macro_id: int, db: sqlite3.Connection = Depends(get_db),
            client: MoodleClient = Depends(get_client)):
    macro = obtener_macro(db, macro_id)
    cs, cats = candidatos(client, macro.filtro)
    return aplicar_filtro(cs, cats, macro.filtro, get_settings().timezone)
