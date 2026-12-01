from datetime import datetime

from tests.conftest import preview_y_ejecutar
from tests.fake_moodle import TZ, ts


def local(t):
    return datetime.fromtimestamp(t, TZ).strftime("%Y-%m-%d %H:%M")


def test_corre_fechas_conservando_hora(client, fake_moodle):
    pv, job = preview_y_ejecutar(client, "fechas_evaluaciones", {"dias": 7}, {"course_ids": [2]})
    item = pv["items"][0]
    assert item["estado"] == "advertencia"                    # hay una excepción de grupo
    assert "excepciones por grupo" in item["advertencias"][0]
    ev = fake_moodle.events
    assert local(ev[901]["timestart"]) == "2025-04-17 23:59"
    assert local(ev[902]["timestart"]) == "2025-04-21 08:00"
    assert local(ev[903]["timestart"]) == "2025-04-22 20:00"
    assert ev[904]["timestart"] == ts(2025, 4, 20, 20, 0)      # excepción de grupo intacta
    j = client.get(f"/api/jobs/{job}").json()
    assert j["ok"] == 1 and j["errores"] == 0
    assert fake_moodle.courses[2]["startdate"] == ts(2025, 3, 3)  # curso no se toca


def test_correr_mucho_respeta_orden_apertura_cierre(client, fake_moodle):
    # +30 días: si se moviera primero la apertura quedaría después del cierre y Moodle fallaría.
    preview_y_ejecutar(client, "fechas_evaluaciones", {"dias": 30}, {"course_ids": [2]})
    assert local(fake_moodle.events[902]["timestart"]) == "2025-05-14 08:00"
    assert local(fake_moodle.events[903]["timestart"]) == "2025-05-15 20:00"
    preview_y_ejecutar(client, "fechas_evaluaciones", {"dias": -30}, {"course_ids": [2]})
    assert fake_moodle.events[902]["timestart"] == ts(2025, 4, 14, 8, 0)


def test_solo_un_tipo_y_mover_curso(client, fake_moodle):
    preview_y_ejecutar(client, "fechas_evaluaciones",
                       {"dias": 3, "modulos": ["assign"], "mover_curso": True}, {"course_ids": [2]})
    assert local(fake_moodle.events[901]["timestart"]) == "2025-04-13 23:59"
    assert fake_moodle.events[902]["timestart"] == ts(2025, 4, 14, 8, 0)
    assert fake_moodle.courses[2]["startdate"] == ts(2025, 3, 6)


def test_revertir(client, fake_moodle):
    antes = {k: e["timestart"] for k, e in fake_moodle.events.items()}
    _, job = preview_y_ejecutar(client, "fechas_evaluaciones", {"dias": 10}, {"course_ids": [2]})
    pv = client.post(f"/api/jobs/{job}/revertir/preview").json()
    client.post("/api/acciones/ejecutar", json={"preview_id": pv["preview_id"], "confirmacion": 1})
    assert {k: e["timestart"] for k, e in fake_moodle.events.items()} == antes


def test_curso_sin_eventos_sin_cambios(client):
    r = client.post("/api/acciones/fechas_evaluaciones/preview?esperar=1",
                    json={"seleccion": {"course_ids": [3]}, "params": {"dias": 5}})
    assert r.json()["resumen"]["sin_cambios"] == 1


def test_dias_cero_invalido(client):
    r = client.post("/api/acciones/fechas_evaluaciones/preview?esperar=1",
                    json={"seleccion": {"course_ids": [2]}, "params": {"dias": 0}})
    assert r.status_code == 422
