from tests.conftest import preview_y_ejecutar

C2 = {"course_ids": [2]}


def _encuesta(fake, cid=2, cmid=30, nombre="Encuesta inicial"):
    fake.availability[cid]["modules"].append(
        {"cmid": cmid, "name": nombre, "modname": "feedback", "sectionnum": 1, "availability": None})
    fake.fechas_form[cmid] = {"timeopen": {"enabled": False},
                              "timeclose": {"enabled": True, "day": 1, "month": 3, "year": 2026,
                                            "hour": 23, "minute": 59}}


# ------------------------------------------------------------ calendarizar encuestas
def test_calendariza_encuesta(client, fake_moodle):
    _encuesta(fake_moodle)
    params = {"desde": "2026-03-02T08:00", "hasta": "2026-03-20T23:59"}
    pv, job = preview_y_ejecutar(client, "calendarizar_encuestas", params, C2)
    texto = pv["items"][0]["despues"]["_detalle"][0]["texto"]
    assert "Encuesta «Encuesta inicial»" in texto
    assert "permitir respuestas a partir de: desactivada → 02-03-2026 08:00" in texto
    assert "permitir respuestas hasta: 01-03-2026 23:59 → 20-03-2026 23:59" in texto
    f = fake_moodle.fechas_form[30]
    assert f["timeopen"] == {"enabled": True, "day": 2, "month": 3, "year": 2026, "hour": 8, "minute": 0}
    assert f["timeclose"]["day"] == 20 and f["timeclose"]["minute"] == 59
    assert client.get(f"/api/jobs/{job}").json()["ok"] == 1
    # solo se leyeron/tocaron encuestas
    assert {c for _, c in fake_moodle.navegador.lecturas} == {30}


def test_encuesta_desactivar_y_no_tocar(client, fake_moodle):
    _encuesta(fake_moodle)
    preview_y_ejecutar(client, "calendarizar_encuestas",
                       {"desde_modo": "no_tocar", "hasta_modo": "desactivar"}, C2)
    f = fake_moodle.fechas_form[30]
    assert f["timeclose"] == {"enabled": False} and f["timeopen"] == {"enabled": False}


def test_encuesta_ya_en_fecha_sin_cambios(client, fake_moodle):
    _encuesta(fake_moodle)
    pv = client.post("/api/acciones/calendarizar_encuestas/preview?esperar=1", json={
        "seleccion": C2, "params": {"desde_modo": "no_tocar", "hasta": "2026-03-01T23:59"}}).json()
    assert pv["resumen"]["sin_cambios"] == 1


def test_encuesta_se_revierte(client, fake_moodle):
    _encuesta(fake_moodle)
    _, job = preview_y_ejecutar(client, "calendarizar_encuestas",
                                {"desde": "2026-03-02T08:00", "hasta": "2026-03-20T23:59"}, C2)
    pv = client.post(f"/api/jobs/{job}/revertir/preview").json()
    client.post("/api/acciones/ejecutar", json={"preview_id": pv["preview_id"], "confirmacion": 1})
    assert fake_moodle.fechas_form[30]["timeopen"] == {"enabled": False}
    assert fake_moodle.fechas_form[30]["timeclose"]["day"] == 1


def test_encuesta_valida_fechas(client, fake_moodle):
    r = client.post("/api/acciones/calendarizar_encuestas/preview?esperar=1", json={
        "seleccion": C2, "params": {"desde": "2026-03-20T08:00", "hasta": "2026-03-02T08:00"}})
    assert r.status_code == 422


def test_encuesta_requiere_sesion(client, fake_moodle):
    fake_moodle.navegador.sesion = False
    r = client.post("/api/acciones/calendarizar_encuestas/preview?esperar=1", json={
        "seleccion": C2, "params": {"desde": "2026-03-02T08:00", "hasta": "2026-03-20T08:00"}})
    assert r.status_code == 422 and "sesión web" in r.json()["detail"]


# ------------------------------------------------------------ clonar maestro
def test_clona_maestro_solo_en_vacias(client, fake_moodle):
    # maestro = curso 2 (4 actividades, 2 secciones + general); curso 4 vacío; curso 3 con un quiz
    pv, job = preview_y_ejecutar(client, "clonar_maestro", {"origen_id": 2}, {"course_ids": [3, 4]})
    por = {i["courseid"]: i for i in pv["items"]}
    assert por[3]["estado"] == "sin_cambios" and "Ya tiene 1 actividad" in por[3]["advertencias"][0]
    assert "dejar la estructura del maestro: 2 mosaico(s) y 4 actividad(es)" in \
        por[4]["despues"]["_detalle"][0]["texto"]
    assert fake_moodle.navegador.importaciones == [(4, 2, [21, 22, 23, 24])]
    # por defecto, las casillas que trae marcadas el asistente del campus
    cas = fake_moodle.navegador.casillas[0]
    assert cas["setting_root_activities"] and cas["setting_root_competencies"]
    assert not cas["setting_root_permissions"] and not cas["setting_root_badges"]
    assert len(fake_moodle.availability[4]["modules"]) == 4
    assert len(fake_moodle.availability[3]["modules"]) == 1           # no se tocó
    j = client.get(f"/api/jobs/{job}").json()
    assert j["ok"] == 1
    assert client.post(f"/api/jobs/{job}/revertir/preview").status_code == 422


def test_clonar_reemplazar_y_agregar(client, fake_moodle):
    preview_y_ejecutar(client, "clonar_maestro", {"origen_id": 2, "modo": "reemplazar"}, {"course_ids": [3]})
    assert [m["name"] for m in fake_moodle.availability[3]["modules"]] == ["Tarea 1", "Foro", "Lectura", "Quiz 1"]
    preview_y_ejecutar(client, "clonar_maestro", {"origen_id": 2, "modo": "agregar"}, {"course_ids": [8]})
    assert len(fake_moodle.availability[8]["modules"]) == 5


def test_clonar_respeta_opciones_de_importacion(client, fake_moodle):
    pv, _ = preview_y_ejecutar(client, "clonar_maestro", {
        "origen_id": 2, "importar": {"bloques": False, "grupos": False}}, {"course_ids": [4]})
    assert "sin bloques, insignias, grupos y agrupamientos" not in pv["items"][0]["despues"]["_detalle"][0]["texto"]
    assert "(importar: sin anulaciones de permisos, bloques, insignias, grupos y agrupamientos)" in \
        pv["items"][0]["despues"]["_detalle"][0]["texto"]
    cas = fake_moodle.navegador.casillas[0]
    assert cas["setting_root_blocks"] is False and cas["setting_root_groups"] is False
    assert cas["setting_root_files"] is True


def test_clonar_requiere_actividades_y_sesion(client, fake_moodle):
    r = client.post("/api/acciones/clonar_maestro/preview?esperar=1", json={
        "seleccion": {"course_ids": [4]}, "params": {"origen_id": 2, "importar": {"actividades": False}}})
    assert r.status_code == 422 and "actividades" in r.json()["detail"]
    fake_moodle.navegador.sesion = False
    r = client.post("/api/acciones/clonar_maestro/preview?esperar=1", json={
        "seleccion": {"course_ids": [4]}, "params": {"origen_id": 2}})
    assert r.status_code == 422


def test_clonar_no_sobre_si_mismo(client, fake_moodle):
    pv = client.post("/api/acciones/clonar_maestro/preview?esperar=1", json={
        "seleccion": {"course_ids": [2]}, "params": {"origen_id": 2}}).json()
    assert pv["items"][0]["estado"] == "error"


def test_clonar_maestro_inexistente(client, fake_moodle):
    r = client.post("/api/acciones/clonar_maestro/preview?esperar=1", json={
        "seleccion": {"course_ids": [4]}, "params": {"origen_id": 999}})
    assert r.status_code == 422
