from unittest.mock import patch

from tests.conftest import preview_y_ejecutar

TILES = {"cambiar_formato": True, "tema": None}
SEL5 = {"course_ids": [2, 3, 5, 6, 8]}


def test_fallo_en_uno_de_cinco(client, fake_moodle):
    fake_moodle.fail_on[("core_course_update_courses", 5)] = "accessexception"
    _, job = preview_y_ejecutar(client, "formato_tema", TILES, SEL5)
    j = client.get(f"/api/jobs/{job}").json()
    assert (j["ok"], j["errores"], j["estado"]) == (4, 1, "terminado")
    log = client.get(f"/api/jobs/{job}/log").json()
    assert [l for l in log if l["estado"] == "error"][0]["courseid"] == 5
    assert all(l["antes"] for l in log)


def test_curso_modificado_es_omitido(client, fake_moodle):
    r = client.post("/api/acciones/formato_tema/preview?esperar=1", json={"seleccion": SEL5, "params": TILES})
    fake_moodle.courses[3]["format"] = "social"      # alguien edita entre preview y ejecución
    client.post("/api/acciones/ejecutar", json={"preview_id": r.json()["preview_id"], "confirmacion": 5})
    j = client.get("/api/jobs").json()[0]
    assert (j["ok"], j["omitidos"]) == (4, 1)
    assert fake_moodle.courses[3]["format"] == "social"


def test_confirmacion_y_reuso(client, fake_moodle):
    r = client.post("/api/acciones/formato_tema/preview?esperar=1", json={"seleccion": SEL5, "params": TILES})
    pid = r.json()["preview_id"]
    assert client.post("/api/acciones/ejecutar", json={"preview_id": pid, "confirmacion": 4}).status_code == 422
    assert fake_moodle.write_calls() == []
    assert client.post("/api/acciones/ejecutar", json={"preview_id": pid, "confirmacion": 5}).status_code == 202
    assert client.post("/api/acciones/ejecutar", json={"preview_id": pid, "confirmacion": 5}).status_code == 422


def test_preview_expirado(client, fake_moodle):
    from app.db import connect
    r = client.post("/api/acciones/formato_tema/preview?esperar=1", json={"seleccion": SEL5, "params": TILES})
    db = connect()
    db.execute("UPDATE previews SET expira='2000-01-01T00:00:00+00:00'")
    db.commit()
    db.close()
    r2 = client.post("/api/acciones/ejecutar", json={"preview_id": r.json()["preview_id"], "confirmacion": 5})
    assert r2.status_code == 422 and "expir" in r2.text


def test_lotes(client, fake_moodle, monkeypatch):
    from app.config import get_settings
    monkeypatch.setenv("BATCH_SIZE", "2")
    get_settings.cache_clear()
    with patch("app.jobs.runner.time.sleep") as sl:
        preview_y_ejecutar(client, "formato_tema", TILES, SEL5)
    assert sl.call_count == 2           # 5 cursos en lotes de 2 -> 3 lotes -> 2 pausas


def test_cancelacion(client, fake_moodle, monkeypatch):
    from app.config import get_settings
    from app.db import connect
    monkeypatch.setenv("BATCH_SIZE", "2")
    get_settings.cache_clear()

    def cancelar(_):
        db = connect()
        db.execute("UPDATE jobs SET estado='cancelado'")
        db.commit()
        db.close()
    with patch("app.jobs.runner.time.sleep", side_effect=cancelar):
        _, job = preview_y_ejecutar(client, "formato_tema", TILES, SEL5)
    j = client.get(f"/api/jobs/{job}").json()
    assert j["estado"] == "cancelado" and j["ok"] == 2


def test_preview_no_escribe_y_limite(client, fake_moodle, monkeypatch):
    from app.config import get_settings
    client.post("/api/acciones/formato_tema/preview?esperar=1", json={"seleccion": SEL5, "params": TILES})
    assert fake_moodle.write_calls() == []
    monkeypatch.setenv("MAX_CURSOS_POR_JOB", "2")
    get_settings.cache_clear()
    r = client.post("/api/acciones/formato_tema/preview?esperar=1", json={"seleccion": SEL5, "params": TILES})
    assert r.status_code == 422


def test_csv_y_excluir(client, fake_moodle):
    _, job = preview_y_ejecutar(client, "formato_tema", TILES,
                                {"course_ids": [2, 3, 5], "excluir_ids": [5]})
    r = client.get(f"/api/jobs/{job}/log.csv")
    assert r.content.startswith(b"\xef\xbb\xbf") and r.text.count("\n") == 3
    assert ";" in r.text.splitlines()[0]
    assert fake_moodle.courses[5]["format"] == "topics"


def test_cancelar_job_terminado_422(client, fake_moodle):
    _, job = preview_y_ejecutar(client, "formato_tema", TILES, {"course_ids": [2]})
    assert client.post(f"/api/jobs/{job}/cancelar").status_code == 422


def test_token_no_en_respuestas(client, fake_moodle):
    _, job = preview_y_ejecutar(client, "formato_tema", TILES, {"course_ids": [2]})
    for url in ("/api/salud", "/api/jobs", f"/api/jobs/{job}/log", "/api/acciones"):
        assert "TOKEN_SECRETO" not in client.get(url).text
