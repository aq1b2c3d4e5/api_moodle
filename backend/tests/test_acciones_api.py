"""Acciones masivas que solo usan la API estándar de Moodle."""
from tests.conftest import preview_y_ejecutar
from tests.fake_moodle import ts

C2 = {"course_ids": [2]}


def previsualizar(client, accion, params, sel=C2):
    return client.post(f"/api/acciones/{accion}/preview?esperar=1",
                       json={"seleccion": sel, "params": params})


def revertir(client, job):
    pv = client.post(f"/api/jobs/{job}/revertir/preview").json()
    n = pv["resumen"]["cambia"]
    r = client.post("/api/acciones/ejecutar", json={"preview_id": pv["preview_id"], "confirmacion": n})
    assert r.status_code == 202, r.text


# ---------- actividades ----------
def test_ocultar_por_tipo_y_revertir(client, fake_moodle):
    pv, job = preview_y_ejecutar(client, "visibilidad_actividades", {"visible": False, "modulos": ["quiz"]}, C2)
    assert fake_moodle.cm_visible == {24: 0}
    assert "Ocultar «Quiz 1»" in pv["items"][0]["despues"]["_detalle"][0]["texto"]
    revertir(client, job)
    assert fake_moodle.cm_visible == {24: 1}


def test_ocultar_por_nombre(client, fake_moodle):
    preview_y_ejecutar(client, "visibilidad_actividades", {"visible": False, "nombre_contiene": "tarea"}, C2)
    assert fake_moodle.cm_visible == {21: 0}


def test_ocultar_sin_criterio_rechazado(client):
    assert previsualizar(client, "visibilidad_actividades", {"visible": False}).status_code == 422


def test_informe_restricciones_solo_lectura(client, fake_moodle):
    r = previsualizar(client, "informe_restricciones", {"solo_fecha": True})
    item = r.json()["items"][0]
    textos = [d["texto"] for d in item["antes"]["_detalle"]]
    assert item["antes"]["restricciones"] == 3 and any("Tarea 1" in t and "desde el" in t for t in textos)
    r2 = client.post("/api/acciones/ejecutar", json={"preview_id": r.json()["preview_id"], "confirmacion": 0})
    assert r2.status_code == 422
    assert not fake_moodle.write_calls()


# ---------- cursos ----------
def test_renombrar_y_revertir(client, fake_moodle):
    _, job = preview_y_ejecutar(client, "renombrar", {"buscar": "101", "reemplazar": "201"},
                                {"course_ids": [2, 3]})
    assert fake_moodle.courses[2]["shortname"] == "ALG201" and fake_moodle.courses[3]["shortname"] == "CAL201"
    revertir(client, job)
    assert fake_moodle.courses[2]["shortname"] == "ALG101"


def test_renombrar_nombre_corto_duplicado_queda_en_error(client, fake_moodle):
    _, job = preview_y_ejecutar(client, "renombrar", {"buscar": "ALG101", "reemplazar": "CAL101",
                                                      "en_nombre": False}, C2)
    j = client.get(f"/api/jobs/{job}").json()
    assert j["errores"] == 1 and fake_moodle.courses[2]["shortname"] == "ALG101"


def test_configuracion(client, fake_moodle):
    preview_y_ejecutar(client, "configuracion_cursos", {"enablecompletion": True, "groupmode": 1, "lang": "es"}, C2)
    c = fake_moodle.courses[2]
    assert (c["enablecompletion"], c["groupmode"], c["lang"], c["showgrades"]) == (1, 1, "es", 1)


def test_configuracion_vacia_rechazada(client):
    assert previsualizar(client, "configuracion_cursos", {}).status_code == 422


# ---------- matrículas ----------
def test_matricular_por_email_y_revertir(client, fake_moodle):
    pv, job = preview_y_ejecutar(client, "matricula", {"operacion": "matricular", "usuario": "jperez@ecs.test",
                                                       "roleid": 3}, {"course_ids": [2, 3]})
    assert fake_moodle.enrol[(100, 2)] == [3] and fake_moodle.enrol[(100, 3)] == [3]
    revertir(client, job)
    assert (100, 2) not in fake_moodle.enrol and (100, 3) not in fake_moodle.enrol


def test_matricular_agrega_rol_y_desmatricular(client, fake_moodle):
    preview_y_ejecutar(client, "matricula", {"operacion": "matricular", "usuario": "ana", "roleid": 4}, C2)
    assert sorted(fake_moodle.enrol[(101, 2)]) == [4, 5]
    _, job = preview_y_ejecutar(client, "matricula", {"operacion": "desmatricular", "usuario": "ana"}, C2)
    assert (101, 2) not in fake_moodle.enrol
    revertir(client, job)
    assert sorted(fake_moodle.enrol[(101, 2)]) == [4, 5]


def test_usuario_inexistente_422(client):
    r = previsualizar(client, "matricula", {"operacion": "matricular", "usuario": "nadie"})
    assert r.status_code == 422 and "nadie" in r.json()["detail"]


# ---------- grupos ----------
def test_crear_grupos_omite_existentes_y_revertir(client, fake_moodle):
    pv, job = preview_y_ejecutar(client, "crear_grupos", {"nombres": ["Sección A", "Sección C", " "]},
                                 {"course_ids": [2, 3]})
    nombres = lambda cid: sorted(g["name"] for g in fake_moodle.groups.values() if g["courseid"] == cid)
    assert nombres(2) == ["Sección A", "Sección C"]
    assert nombres(3) == ["Sección A", "Sección B", "Sección C"]
    revertir(client, job)
    assert nombres(2) == ["Sección A"] and nombres(3) == ["Sección B"]


# ---------- excepciones y prórrogas ----------
def test_excepcion_cuestionario_por_grupo_y_revertir(client, fake_moodle):
    pv, job = preview_y_ejecutar(client, "excepcion_cuestionario", {"grupo": "sección a", "dias_extra": 3}, C2)
    (ov,) = fake_moodle.overrides.values()
    assert ov["groupid"] == 7 and ov["timeclose"] == ts(2025, 4, 18, 20, 0)
    # volver a correrla no duplica ni acumula días
    pv2 = previsualizar(client, "excepcion_cuestionario", {"grupo": "Sección A", "dias_extra": 3}).json()
    assert pv2["resumen"]["sin_cambios"] == 1
    revertir(client, job)
    assert fake_moodle.overrides == {}


def test_excepcion_curso_sin_grupo_es_error(client):
    pv = previsualizar(client, "excepcion_cuestionario", {"grupo": "Sección A", "dias_extra": 2},
                       {"course_ids": [3]}).json()
    assert pv["resumen"]["error"] == 1 and "no tiene un grupo" in pv["items"][0]["advertencias"][0]


def test_prorroga_tareas_por_grupo(client, fake_moodle):
    fake_moodle.extensions[(1, 102)] = ts(2025, 6, 1)       # Luis ya tiene una prórroga mayor
    pv, job = preview_y_ejecutar(client, "prorroga_tareas", {"grupo": "Sección A", "dias_extra": 5}, C2)
    assert fake_moodle.extensions[(1, 101)] == ts(2025, 4, 15, 23, 59)
    assert fake_moodle.extensions[(1, 102)] == ts(2025, 6, 1)          # no se acorta
    revertir(client, job)
    assert fake_moodle.extensions[(1, 101)] == 0


# ---------- filtros por restricción y por nombre ----------
def test_ocultar_solo_con_restriccion_por_fecha(client, fake_moodle):
    # curso 2: 21 (fecha), 22 (fecha + grupo), 23 y 24 sin restricciones
    _, job = preview_y_ejecutar(client, "visibilidad_actividades", {"visible": False, "con_restriccion": "fecha"}, C2)
    assert fake_moodle.cm_visible == {21: 0, 22: 0}
    revertir(client, job)
    assert fake_moodle.cm_visible == {21: 1, 22: 1}


def test_ocultar_solo_sin_restricciones_de_un_tipo(client, fake_moodle):
    preview_y_ejecutar(client, "visibilidad_actividades",
                       {"visible": False, "con_restriccion": "ninguna", "modulos": ["page", "quiz"]}, C2)
    assert fake_moodle.cm_visible == {23: 0, 24: 0}


def test_quitar_restriccion_fecha_solo_por_nombre(client, fake_moodle):
    from tests.test_accion_restricciones import disp
    preview_y_ejecutar(client, "restricciones_fecha", {"nombre_contiene": "foro"}, C2)
    mods, secs = disp(fake_moodle, 2)
    assert mods[21] is not None and secs[201] is not None          # no coinciden con «foro»
    assert '"date"' not in mods[22]                                  # al Foro se le quitó la fecha


def test_informe_filtra_por_nombre(client):
    item = previsualizar(client, "informe_restricciones", {"solo_fecha": True, "nombre_contiene": "tarea"}).json()["items"][0]
    assert item["antes"]["restricciones"] == 1 and "Tarea 1" in item["antes"]["_detalle"][0]["texto"]
