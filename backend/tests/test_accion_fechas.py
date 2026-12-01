from tests.conftest import preview_y_ejecutar
from tests.fake_moodle import ts


def sel(*ids):
    return {"course_ids": list(ids)}


def test_absoluto(client, fake_moodle):
    pv, job = preview_y_ejecutar(client, "fechas",
                                 {"modo": "absoluto", "inicio": "2026-03-02", "fin": "2026-07-03"},
                                 sel(2))
    assert fake_moodle.courses[2]["startdate"] == ts(2026, 3, 2)
    assert fake_moodle.courses[2]["enddate"] == ts(2026, 7, 4) - 1
    assert client.get(f"/api/jobs/{job}").json()["ok"] == 1
    assert fake_moodle.calls_of("local_masivo_shift_course_dates") == []


def test_desplazar_negativo(client, fake_moodle):
    ini, fin = fake_moodle.courses[3]["startdate"], fake_moodle.courses[3]["enddate"]
    preview_y_ejecutar(client, "fechas", {"modo": "desplazar", "dias": -7}, sel(3))
    assert fake_moodle.courses[3]["startdate"] == ini - 7 * 86400
    assert fake_moodle.courses[3]["enddate"] == fin - 7 * 86400


def test_fin_menor_que_inicio_error(client, fake_moodle):
    r = client.post("/api/acciones/fechas/preview?esperar=1", json={
        "seleccion": sel(2), "params": {"modo": "absoluto", "inicio": "2027-01-01", "fin": "2026-01-01"}})
    it = r.json()["items"][0]
    assert it["estado"] == "error" and "anterior" in it["advertencias"][0]
    assert r.json()["resumen"]["error"] == 1


def test_quitar_fin(client, fake_moodle):
    preview_y_ejecutar(client, "fechas", {"modo": "absoluto", "quitar_fin": True}, sel(2))
    assert fake_moodle.courses[2]["enddate"] == 0


def test_params_invalidos_422(client):
    r = client.post("/api/acciones/fechas/preview?esperar=1",
                    json={"seleccion": sel(2), "params": {"modo": "desplazar", "dias": 0}})
    assert r.status_code == 422
    r = client.post("/api/acciones/fechas/preview?esperar=1",
                    json={"seleccion": sel(2), "params": {"modo": "absoluto"}})
    assert r.status_code == 422


def test_mover_actividades_usa_plugin(client, fake_moodle):
    antes = list(fake_moodle.activity_dates[2])
    preview_y_ejecutar(client, "fechas", {"modo": "desplazar", "dias": 7, "mover_actividades": True},
                       sel(2))
    assert fake_moodle.calls_of("core_course_update_courses") == []
    assert len(fake_moodle.calls_of("local_masivo_shift_course_dates")) == 1
    assert fake_moodle.activity_dates[2] == [d + 7 * 86400 for d in antes]


def test_sin_plugin_412(client, fake_moodle):
    fake_moodle.plugin = False
    r = client.post("/api/acciones/fechas/preview?esperar=1", json={
        "seleccion": sel(2), "params": {"modo": "desplazar", "dias": 7, "mover_actividades": True}})
    assert r.status_code == 412
    # sin mover actividades no requiere plugin
    r = client.post("/api/acciones/fechas/preview?esperar=1", json={
        "seleccion": sel(2), "params": {"modo": "desplazar", "dias": 7}})
    assert r.status_code == 200


def test_seleccion_invalida(client):
    r = client.post("/api/acciones/fechas/preview?esperar=1", json={
        "seleccion": {"course_ids": [2], "filtro": {}}, "params": {"modo": "desplazar", "dias": 1}})
    assert r.status_code == 422
