import pytest

from tests.conftest import preview_y_ejecutar

SEL = {"course_ids": [2, 3, 8]}


def revertir(client, job):
    r = client.post(f"/api/jobs/{job}/revertir/preview")
    assert r.status_code == 200, r.text
    pv = r.json()
    r2 = client.post("/api/acciones/ejecutar",
                     json={"preview_id": pv["preview_id"], "confirmacion": pv["resumen"]["cambia"]})
    assert r2.status_code == 202, r2.text
    return r2.json()["job_id"]


@pytest.mark.parametrize("accion,params,sel", [
    ("fechas", {"modo": "desplazar", "dias": 10}, SEL),
    ("fechas", {"modo": "desplazar", "dias": 10, "mover_actividades": True}, SEL),
    ("fechas", {"modo": "absoluto", "inicio": "2026-01-05", "quitar_fin": True}, SEL),
    ("restricciones_fecha", {}, SEL),
    ("formato_tema", {}, {"course_ids": [2, 3, 5]}),
])
def test_revertir_deja_igual(client, fake_moodle, accion, params, sel):
    inicial = fake_moodle.snapshot()
    _, job = preview_y_ejecutar(client, accion, params, sel)
    assert fake_moodle.snapshot() != inicial
    rjob = revertir(client, job)
    j = client.get(f"/api/jobs/{rjob}").json()
    assert j["estado"] == "terminado" and j["errores"] == 0 and j["omitidos"] == 0
    assert j["revierte_job_id"] == job
    assert fake_moodle.snapshot() == inicial


def test_no_revertir_reversion(client, fake_moodle):
    _, job = preview_y_ejecutar(client, "formato_tema", {}, {"course_ids": [2]})
    rjob = revertir(client, job)
    assert client.post(f"/api/jobs/{rjob}/revertir/preview").status_code == 422


def test_revertir_omite_si_cambio(client, fake_moodle):
    _, job = preview_y_ejecutar(client, "formato_tema", {}, {"course_ids": [2, 3]})
    fake_moodle.courses[2]["format"] = "weeks"
    rjob = revertir(client, job)
    j = client.get(f"/api/jobs/{rjob}").json()
    assert (j["ok"], j["omitidos"]) == (1, 1)
