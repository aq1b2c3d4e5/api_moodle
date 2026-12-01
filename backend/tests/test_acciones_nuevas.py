from tests.conftest import preview_y_ejecutar
from tests.test_accion_restricciones import disp


def test_quitar_todas_las_restricciones(client, fake_moodle):
    pv, job = preview_y_ejecutar(client, "restricciones_todas", {}, {"course_ids": [2]})
    mods, secs = disp(fake_moodle, 2)
    assert mods[21] is None and mods[22] is None and secs[201] is None
    det = {d["id"]: d["quitadas"] for d in pv["items"][0]["despues"]["_detalle"]}
    assert det == {"21": 1, "22": 2, "201": 2}
    assert client.get(f"/api/jobs/{job}").json()["ok"] == 1


def test_quitar_todas_por_categoria(client, fake_moodle):
    # Categoría 4 (Postgrado): solo el curso 8 tiene restricciones.
    pv, _ = preview_y_ejecutar(client, "restricciones_todas", {},
                               {"filtro": {"categorias": [4], "incluir_subcategorias": True}})
    assert pv["resumen"]["total"] == 3 and pv["resumen"]["cambia"] == 1
    assert disp(fake_moodle, 8)[0][81] is None


def test_todas_y_revertir(client, fake_moodle):
    antes = disp(fake_moodle, 3)
    _, job = preview_y_ejecutar(client, "restricciones_todas", {}, {"course_ids": [3]})
    assert disp(fake_moodle, 3)[0][31] is None
    r = client.post(f"/api/jobs/{job}/revertir/preview")
    assert r.status_code == 200, r.text
    pv = r.json()
    client.post("/api/acciones/ejecutar", json={"preview_id": pv["preview_id"], "confirmacion": 1})
    assert disp(fake_moodle, 3) == antes


def test_visibilidad(client, fake_moodle):
    pv, _ = preview_y_ejecutar(client, "visibilidad", {"visible": False}, {"course_ids": [2, 7]})
    assert pv["resumen"] == {"total": 2, "cambia": 1, "sin_cambios": 1, "error": 0, "advertencia": 0}
    assert fake_moodle.courses[2]["visible"] == 0


def test_mover_categoria(client, fake_moodle):
    preview_y_ejecutar(client, "mover_categoria", {"categoria_id": 4}, {"course_ids": [2]})
    assert fake_moodle.courses[2]["categoryid"] == 4


def test_mover_categoria_invalida(client):
    r = client.post("/api/acciones/mover_categoria/preview?esperar=1",
                    json={"seleccion": {"course_ids": [2]}, "params": {"categoria_id": 0}})
    assert r.status_code == 422


def test_catalogo_incluye_nuevas(client):
    nombres = [a["nombre"] for a in client.get("/api/acciones").json()]
    assert {"restricciones_todas", "visibilidad", "mover_categoria"} <= set(nombres)
