import json

from tests.conftest import preview_y_ejecutar


def disp(fake, cid):
    a = fake.availability[cid]
    return ({m["cmid"]: m["availability"] for m in a["modules"]},
            {s["id"]: s["availability"] for s in a["sections"]})


def test_quita_fechas_y_preserva_resto(client, fake_moodle):
    pv, job = preview_y_ejecutar(client, "restricciones_fecha", {}, {"course_ids": [2]})
    mods, secs = disp(fake_moodle, 2)
    assert mods[21] is None                      # solo fecha -> sin restricción
    assert json.loads(mods[22]) == {"op": "&", "c": [{"type": "group", "id": 7}], "showc": [False]}
    assert secs[201] is None                     # rango -> sin restricción
    assert mods[23] is None
    assert client.get(f"/api/jobs/{job}").json()["ok"] == 1


def test_solo_modulos(client, fake_moodle):
    preview_y_ejecutar(client, "restricciones_fecha", {"incluir_secciones": False},
                       {"course_ids": [2]})
    mods, secs = disp(fake_moodle, 2)
    assert mods[21] is None and secs[201] is not None


def test_preview_no_escribe_y_detalle(client, fake_moodle):
    r = client.post("/api/acciones/restricciones_fecha/preview?esperar=1",
                    json={"seleccion": {"course_ids": [2, 3, 8]}, "params": {}})
    assert fake_moodle.write_calls() == []
    items = {i["courseid"]: i for i in r.json()["items"]}
    assert items[2]["estado"] == "cambia" and len(items[2]["despues"]["_detalle"]) == 3
    assert items[3]["estado"] == "advertencia"      # date dentro de OR
    assert items[8]["estado"] == "advertencia" or items[8]["estado"] == "cambia"


def test_curso_sin_restricciones_sin_cambios(client, fake_moodle):
    r = client.post("/api/acciones/restricciones_fecha/preview?esperar=1",
                    json={"seleccion": {"course_ids": [4]}, "params": {}})
    assert r.json()["items"][0]["estado"] == "sin_cambios"
    r2 = client.post("/api/acciones/ejecutar",
                     json={"preview_id": r.json()["preview_id"], "confirmacion": 0})
    assert r2.status_code == 422


def test_funciona_sin_plugin_con_navegador(client, fake_moodle):
    fake_moodle.plugin = False
    pv, job = preview_y_ejecutar(client, "restricciones_fecha", {}, {"course_ids": [2]})
    assert client.get(f"/api/jobs/{job}").json()["ok"] == 1
    # se guardó por el navegador: 2 actividades y 1 sección
    assert sorted((t, i) for t, i, _ in fake_moodle.navegador.guardados) == [
        ("module", 21), ("module", 22), ("section", 201)]
    # solo se abrió el formulario de las secciones con restricciones (la 202 no tiene)
    assert ("section", 202) not in fake_moodle.navegador.lecturas


def test_preview_sin_sesion_lee_actividades_y_avisa_secciones(client, fake_moodle):
    fake_moodle.navegador.sesion = False
    r = client.post("/api/acciones/restricciones_fecha/preview?esperar=1",
                    json={"seleccion": {"course_ids": [2]}, "params": {}})
    assert r.status_code == 200
    item = r.json()["items"][0]
    assert sorted(item["antes"]["modules"]) == ["21", "22"] and item["antes"]["sections"] == {}
    assert any("no se revisaron" in a for a in item["advertencias"])
    assert fake_moodle.navegador.lecturas == []
    # ejecutar sí exige la sesión
    r2 = client.post("/api/acciones/ejecutar",
                     json={"preview_id": r.json()["preview_id"], "confirmacion": 1})
    assert r2.status_code == 412 and "Sesión web" in r2.json()["detail"]
    # con sesión, la misma vista previa ejecuta solo las actividades (lo que se vio)
    fake_moodle.navegador.sesion = True
    r3 = client.post("/api/acciones/ejecutar",
                     json={"preview_id": r.json()["preview_id"], "confirmacion": 1})
    assert r3.status_code == 202
    assert sorted(t for t, _, _ in fake_moodle.navegador.guardados) == ["module", "module"]


def test_sesion_caducada_antes_de_ejecutar(client, fake_moodle):
    r = client.post("/api/acciones/restricciones_fecha/preview?esperar=1",
                    json={"seleccion": {"course_ids": [2]}, "params": {}})
    fake_moodle.navegador.sesion = False
    r2 = client.post("/api/acciones/ejecutar",
                     json={"preview_id": r.json()["preview_id"], "confirmacion": 1})
    assert r2.status_code == 412
    assert fake_moodle.navegador.guardados == []


def test_cambio_entre_preview_y_ejecucion_se_omite(client, fake_moodle):
    r = client.post("/api/acciones/restricciones_fecha/preview?esperar=1",
                    json={"seleccion": {"course_ids": [2]}, "params": {}})
    fake_moodle.availability[2]["modules"][0]["availability"] = None      # alguien la editó a mano
    client.post("/api/acciones/ejecutar", json={"preview_id": r.json()["preview_id"], "confirmacion": 1})
    job = client.get("/api/jobs").json()[0]
    assert job["omitidos"] == 1 and fake_moodle.navegador.guardados == []
