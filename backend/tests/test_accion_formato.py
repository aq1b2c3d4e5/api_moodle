from tests.conftest import preview_y_ejecutar


def test_ya_en_tiles_sin_cambios(client, fake_moodle):
    r = client.post("/api/acciones/formato_tema/preview?esperar=1",
                    json={"seleccion": {"course_ids": [4]}, "params": {}})
    assert r.json()["items"][0]["estado"] == "sin_cambios"
    assert fake_moodle.write_calls() == []


def test_cambio_normal(client, fake_moodle):
    preview_y_ejecutar(client, "formato_tema", {}, {"course_ids": [2, 3]})
    for i in (2, 3):
        assert fake_moodle.courses[i]["format"] == "tiles"
        assert fake_moodle.courses[i]["theme"] == "boost_union"


def test_opciones_formato(client, fake_moodle):
    preview_y_ejecutar(client, "formato_tema", {"opciones_formato": {"tilephoto": "1"}},
                       {"course_ids": [2]})
    assert fake_moodle.courses[2]["_options"] == {"tilephoto": "1"}


def test_solo_tema(client, fake_moodle):
    preview_y_ejecutar(client, "formato_tema", {"cambiar_formato": False}, {"course_ids": [2]})
    assert fake_moodle.courses[2]["format"] == "topics"
    assert fake_moodle.courses[2]["theme"] == "boost_union"
    call = fake_moodle.calls_of("core_course_update_courses")[0][1]["courses"][0]
    assert "format" not in call


def test_warnings_es_error(client, fake_moodle):
    fake_moodle.warnings_on[2] = "Tema no permitido"
    _, job = preview_y_ejecutar(client, "formato_tema", {}, {"course_ids": [2, 3]})
    j = client.get(f"/api/jobs/{job}").json()
    assert j["ok"] == 1 and j["errores"] == 1
    log = client.get(f"/api/jobs/{job}/log").json()
    assert "Tema no permitido" in [l for l in log if l["courseid"] == 2][0]["mensaje"]


def test_tema_ignorado_mensaje(client, fake_moodle):
    fake_moodle.allowcoursethemes = False
    _, job = preview_y_ejecutar(client, "formato_tema", {}, {"course_ids": [2]})
    log = client.get(f"/api/jobs/{job}/log").json()[0]
    assert log["estado"] == "ok" and "allowcoursethemes" in log["mensaje"]
