import json

from tests.conftest import preview_y_ejecutar
from tests.test_accion_restricciones import disp

C2 = {"course_ids": [2]}


def test_regulariza_tareas_foros_y_cuestionarios(client, fake_moodle):
    # curso 2: tarea 21 (restricción fecha + fecha límite + recordatorio), foro 22 (fecha + grupo,
    # fecha de entrega), cuestionario 24 sin restricciones.
    fake_moodle.availability[2]["modules"][3]["availability"] = json.dumps(
        {"op": "&", "c": [{"type": "date", "d": ">=", "t": 1}, {"type": "completion", "cm": 21, "e": 1}],
         "showc": [True, True]})
    pv, job = preview_y_ejecutar(client, "regularizacion", {}, C2)
    textos = " | ".join(d["texto"] for d in pv["items"][0]["despues"]["_detalle"])
    assert "Tarea «Tarea 1»: quitar 1 restricción(es) por fecha, desactivar fecha límite (30-04-2025 23:59), " \
           "desactivar recordarme calificar en (07-05-2025 00:00)" in textos
    assert "Foro «Foro»: quitar 1 restricción(es) por fecha, desactivar fecha de entrega" in textos
    assert "Cuestionario «Quiz 1»: quitar 1 restricción(es) por fecha" in textos

    mods, _ = disp(fake_moodle, 2)
    assert mods[21] is None
    assert json.loads(mods[22])["c"] == [{"type": "group", "id": 7}]             # el grupo se conserva
    assert json.loads(mods[24])["c"] == [{"type": "completion", "cm": 21, "e": 1}]  # finalización se conserva
    f = fake_moodle.fechas_form
    assert f[21] == {"cutoffdate": {"enabled": False}, "gradingduedate": {"enabled": False}}
    assert f[22]["duedate"] == {"enabled": False}
    assert client.get(f"/api/jobs/{job}").json()["ok"] == 1


def test_regularizacion_se_revierte(client, fake_moodle):
    antes_f = json.loads(json.dumps(fake_moodle.fechas_form))
    antes_m = disp(fake_moodle, 2)
    _, job = preview_y_ejecutar(client, "regularizacion", {}, C2)
    pv = client.post(f"/api/jobs/{job}/revertir/preview").json()
    client.post("/api/acciones/ejecutar", json={"preview_id": pv["preview_id"], "confirmacion": 1})
    assert disp(fake_moodle, 2) == antes_m
    assert fake_moodle.fechas_form[21] == antes_f["21"] and fake_moodle.fechas_form[22]["duedate"] == antes_f["22"]["duedate"]


def test_solo_cuestionarios_no_toca_tareas(client, fake_moodle):
    pv = client.post("/api/acciones/regularizacion/preview?esperar=1",
                     json={"seleccion": C2, "params": {"tareas": False, "foros": False}}).json()
    assert pv["resumen"]["sin_cambios"] == 1 and fake_moodle.navegador.lecturas == []


def test_requiere_sesion_para_tareas(client, fake_moodle):
    fake_moodle.navegador.sesion = False
    r = client.post("/api/acciones/regularizacion/preview?esperar=1", json={"seleccion": C2, "params": {}})
    assert r.status_code == 422 and "sesión web" in r.json()["detail"]
