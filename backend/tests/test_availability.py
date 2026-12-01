import json

from app.acciones.availability import (dump_availability, parse_availability, podar_fechas)

D = {"type": "date", "d": ">=", "t": 100}
D2 = {"type": "date", "d": "<", "t": 200}
G = {"type": "group", "id": 5}


def test_solo_date_a_none():
    r = podar_fechas({"op": "&", "c": [D], "showc": [True]})
    assert r.nuevo is None and r.quitadas == 1


def test_date_mas_grupo_showc():
    r = podar_fechas({"op": "&", "c": [D, G], "showc": [True, False]})
    assert r.nuevo == {"op": "&", "c": [G], "showc": [False]} and r.quitadas == 1


def test_rango_dos_date():
    assert podar_fechas({"op": "&", "c": [D, D2], "showc": [True, True]}).nuevo is None


def test_date_en_subarbol_and():
    arbol = {"op": "&", "c": [G, {"op": "&", "c": [D, {"type": "profile", "sf": "city"}],
                                  "showc": [True, True]}], "showc": [True, False]}
    r = podar_fechas(arbol)
    assert r.nuevo["c"][1] == {"op": "&", "c": [{"type": "profile", "sf": "city"}], "showc": [True]}
    assert r.nuevo["showc"] == [True, False] and r.quitadas == 1 and not r.advertencias


def test_subarbol_vacio_se_elimina():
    arbol = {"op": "&", "c": [G, {"op": "&", "c": [D], "showc": [True]}], "showc": [True, False]}
    r = podar_fechas(arbol)
    assert r.nuevo == {"op": "&", "c": [G], "showc": [True]}


def test_date_en_or_advierte():
    r = podar_fechas({"op": "|", "c": [D, G], "show": True})
    assert r.nuevo == {"op": "|", "c": [G], "show": True}
    assert len(r.advertencias) == 1 and "O" in r.advertencias[0] or "alternativa" in r.advertencias[0]


def test_negado_con_show():
    r = podar_fechas({"op": "!&", "c": [D, G], "show": False})
    assert r.nuevo == {"op": "!&", "c": [G], "show": False}
    assert r.advertencias and "negado" in r.advertencias[0]


def test_negado_none_showc():
    r = podar_fechas({"op": "!|", "c": [D, G], "showc": [True, True]})
    assert r.nuevo["showc"] == [True] and r.advertencias


def test_sin_date_sin_cambios():
    a = {"op": "&", "c": [G], "showc": [True]}
    r = podar_fechas(a)
    assert r.nuevo == a and r.quitadas == 0 and r.advertencias == []


def test_parse_vacios():
    assert parse_availability("") is None
    assert parse_availability("null") is None
    assert parse_availability(None) is None
    assert dump_availability(None) is None


def test_preserva_campos_desconocidos():
    otros = [{"type": "completion", "cm": 3, "e": 1}, {"type": "grouping", "id": 2},
             {"type": "profile", "sf": "city", "op": "isequalto", "v": "x"}, D]
    raw = json.dumps({"op": "&", "c": otros, "showc": [True] * 4, "extra": "k"})
    r = podar_fechas(parse_availability(raw))
    assert r.nuevo["c"] == otros[:3] and r.nuevo["extra"] == "k" and r.nuevo["showc"] == [True] * 3
    assert json.loads(dump_availability(r.nuevo)) == r.nuevo


def test_arbol_original_no_se_muta():
    a = {"op": "&", "c": [D, G], "showc": [True, False]}
    podar_fechas(a)
    assert a["c"] == [D, G]
