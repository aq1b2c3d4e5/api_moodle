"""Poda pura del árbol de availability de Moodle (sin tocar red)."""
import json
from dataclasses import dataclass, field

ETIQUETAS = {"&": "Y", "|": "O", "!&": "NO Y", "!|": "NINGUNO"}


@dataclass
class ResultadoPoda:
    nuevo: dict | None
    quitadas: int = 0
    advertencias: list[str] = field(default_factory=list)


def parse_availability(raw: str | None) -> dict | None:
    if raw is None:
        return None
    raw = raw.strip()
    if raw in ("", "null"):
        return None
    return json.loads(raw)


def dump_availability(arbol: dict | None) -> str | None:
    if arbol is None:
        return None
    return json.dumps(arbol, separators=(",", ":"), ensure_ascii=False)


def _es_fecha(n: dict) -> bool:
    return isinstance(n, dict) and n.get("type") == "date"


def _es_arbol(n: dict) -> bool:
    return isinstance(n, dict) and "op" in n and isinstance(n.get("c"), list)


def _podar(nodo: dict, ruta: str, riesgo: str | None) -> tuple[dict | None, int, list[str]]:
    op = nodo["op"]
    if riesgo is None:
        if op == "|":
            riesgo = "dentro de un grupo O: quitarla elimina una alternativa (acceso más restrictivo)"
        elif op in ("!&", "!|"):
            riesgo = "dentro de un operador negado: quitarla cambia la semántica"
    hijos = nodo["c"]
    showc = nodo.get("showc")
    nuevos, nshow, q, adv = [], [], 0, []
    cambio = False
    for i, h in enumerate(hijos):
        if _es_fecha(h):
            q += 1
            cambio = True
            if riesgo:
                adv.append(f"{ruta}: condición de fecha {riesgo}")
            continue
        if _es_arbol(h):
            sub_ruta = f"{ruta} > grupo {i + 1} ({ETIQUETAS.get(h['op'], h['op'])})"
            sub, sq, sadv = _podar(h, sub_ruta, riesgo)
            q += sq
            adv += sadv
            if sq:
                cambio = True
            if sub is None:
                continue
            h = sub
        nuevos.append(h)
        if showc is not None and i < len(showc):
            nshow.append(showc[i])
    if not cambio:
        return nodo, 0, []
    if not nuevos:
        return None, q, adv
    res = dict(nodo)
    res["c"] = nuevos
    if showc is not None:
        res["showc"] = nshow
    return res, q, adv


def podar_fechas(arbol: dict | None, ruta: str = "raíz") -> ResultadoPoda:
    if arbol is None:
        return ResultadoPoda(None)
    if not _es_arbol(arbol):
        return ResultadoPoda(arbol)
    nuevo, q, adv = _podar(arbol, ruta, None)
    return ResultadoPoda(nuevo, q, adv)
