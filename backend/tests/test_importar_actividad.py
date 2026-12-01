"""Importar la evaluación recuperativa del aula normal a su aula RAP."""
import httpx
import respx

from app.acciones.importar_actividad import AccionImportarActividad
from app.moodle.navegador import SesionWeb
from tests.conftest import preview_y_ejecutar

SEL = {"nombres_cortos": ["ALG101RAP"]}
INTRO = "<p>Instrucciones generales RAP</p>"


def _preparar(fake):
    # aula normal ALG101 (#2): recuperativa en la sección 2. Aula RAP ALG101RAP (#50): plantilla en «Examen».
    fake.availability[2]["modules"].append(
        {"cmid": 25, "name": "Evaluación Recuperativa", "modname": "quiz", "sectionnum": 2, "availability": None})
    fake._curso(70, "Álgebra RAP", "ALG101RAP", 3, "tiles", 0, 0)
    fake.availability[70]["sections"] = [{"id": 7001, "section": 1, "name": "Examen", "availability": None}]
    fake.availability[70]["modules"] = [
        {"cmid": 51, "name": "Examen - Asignatura RAP", "modname": "quiz", "sectionnum": 1,
         "availability": None, "intro": INTRO}]
    AccionImportarActividad.pausa = 0


def _rap(fake):
    return {m["name"]: m for m in fake.availability[70]["modules"]}


def test_importa_renombra_copia_descripcion_y_mueve(client, fake_moodle):
    _preparar(fake_moodle)
    pv, job = preview_y_ejecutar(client, "importar_actividad", {}, SEL)
    item = pv["items"][0]
    assert item["estado"] == "advertencia"          # el original no tiene competencias: se avisa
    assert "no tiene competencias vinculadas" in item["advertencias"][0]
    assert item["despues"]["_detalle"][0]["texto"] == (
        "importar cuestionario «Evaluación Recuperativa» desde ALG101 (#2), renombrarla a «Examen», "
        "copiar la descripción de «Examen - Asignatura RAP», dejarla en el mosaico «Examen», "
        "y eliminar «Examen - Asignatura RAP»")
    assert fake_moodle.navegador.importaciones == [(70, 2, [25])]
    rap = _rap(fake_moodle)
    assert set(rap) == {"Examen"}                                  # la plantilla se eliminó
    assert fake_moodle.calls_of("core_course_delete_modules")[0][1]["cmids"] in (["51"], [51], {"0": "51"})
    assert rap["Examen"]["intro"] == INTRO and rap["Examen"]["sectionnum"] == 1
    # la sección 2 que creó la importación quedó vacía y se borró
    assert [s["section"] for s in fake_moodle.availability[70]["sections"]] == [1]
    j = client.get(f"/api/jobs/{job}").json()
    assert j["ok"] == 1 and j["errores"] == 0
    log = client.get(f"/api/jobs/{job}/log").json()
    assert "no coincide" not in (log[0].get("mensaje") or "")
    assert client.post(f"/api/jobs/{job}/revertir/preview").status_code == 422


def test_no_importa_dos_veces(client, fake_moodle):
    _preparar(fake_moodle)
    preview_y_ejecutar(client, "importar_actividad", {}, SEL)
    pv = client.post("/api/acciones/importar_actividad/preview?esperar=1",
                     json={"seleccion": SEL, "params": {}}).json()
    assert pv["resumen"]["sin_cambios"] == 1 and len(fake_moodle.navegador.importaciones) == 1


def test_conservar_plantilla_y_borrarla_despues(client, fake_moodle):
    _preparar(fake_moodle)
    preview_y_ejecutar(client, "importar_actividad", {"eliminar_plantilla": False}, SEL)
    assert set(_rap(fake_moodle)) == {"Examen - Asignatura RAP", "Examen"}
    # segunda pasada: ya tiene «Examen», solo se elimina la plantilla (sin importar de nuevo)
    pv, _ = preview_y_ejecutar(client, "importar_actividad", {}, SEL)
    assert pv["items"][0]["despues"]["_detalle"][0]["texto"] == \
        "ya tiene «Examen»: eliminar «Examen - Asignatura RAP»"
    assert set(_rap(fake_moodle)) == {"Examen"} and len(fake_moodle.navegador.importaciones) == 1


def test_si_falla_la_importacion_no_borra_la_plantilla(client, fake_moodle):
    from app.moodle.navegador import ErrorFormulario
    _preparar(fake_moodle)

    def falla(*a, **k):
        raise ErrorFormulario("Importación: error de prueba")
    fake_moodle.navegador.importar_actividades = falla
    _, job = preview_y_ejecutar(client, "importar_actividad", {}, SEL)
    assert client.get(f"/api/jobs/{job}").json()["errores"] == 1
    assert "Examen - Asignatura RAP" in _rap(fake_moodle)
    assert not fake_moodle.calls_of("core_course_delete_modules")


def _con_competencias(fake):
    fake.competencias.update({751: "ALG101-AE1", 752: "ALG101-AE2"})
    fake.course_comp[2] = [{"id": 1, "competencyid": 751, "ruleoutcome": 3},
                           {"id": 2, "competencyid": 752, "ruleoutcome": 3}]
    fake.cm_comp[25] = [{"competencyid": 751, "ruleoutcome": 3}, {"competencyid": 752, "ruleoutcome": 3}]


def test_vincula_las_competencias_del_original(client, fake_moodle):
    _preparar(fake_moodle)
    _con_competencias(fake_moodle)
    pv, job = preview_y_ejecutar(client, "importar_actividad", {}, SEL)
    assert "vincular las competencias ALG101-AE1, ALG101-AE2 (completar la competencia)" in \
        pv["items"][0]["despues"]["_detalle"][0]["texto"]
    assert client.get(f"/api/jobs/{job}").json()["ok"] == 1
    # quedaron en el aula RAP con la regla del curso original, y vinculadas al Examen
    assert {(x["competencyid"], x["ruleoutcome"]) for x in fake_moodle.course_comp[70]} == {(751, 3), (752, 3)}
    ex = _rap(fake_moodle)["Examen"]["cmid"]
    assert {(x["competencyid"], x["ruleoutcome"]) for x in fake_moodle.cm_comp[ex]} == {(751, 3), (752, 3)}
    assert set(_rap(fake_moodle)) == {"Examen"}


def test_completa_competencias_de_examenes_ya_importados(client, fake_moodle):
    _preparar(fake_moodle)
    preview_y_ejecutar(client, "importar_actividad", {}, SEL)          # primera pasada sin competencias
    _con_competencias(fake_moodle)
    pv, _ = preview_y_ejecutar(client, "importar_actividad", {}, SEL)
    assert pv["items"][0]["despues"]["_detalle"][0]["texto"] == \
        "ya tiene «Examen»: vincular las competencias ALG101-AE1, ALG101-AE2 (completar la competencia)"
    ex = _rap(fake_moodle)["Examen"]["cmid"]
    assert {x["competencyid"] for x in fake_moodle.cm_comp[ex]} == {751, 752}
    assert len(fake_moodle.navegador.importaciones) == 1
    pv = client.post("/api/acciones/importar_actividad/preview?esperar=1",
                     json={"seleccion": SEL, "params": {}}).json()
    assert pv["resumen"]["sin_cambios"] == 1


def test_errores_de_correspondencia(client, fake_moodle):
    _preparar(fake_moodle)
    fake_moodle._curso(51, "Sin normal RAP", "ZZZ9RAP", 3, "tiles", 0, 0)
    fake_moodle._curso(52, "Cálculo RAP", "CAL101RAP", 3, "tiles", 0, 0)    # CAL101 no tiene recuperativa
    pv = client.post("/api/acciones/importar_actividad/preview?esperar=1", json={
        "seleccion": {"nombres_cortos": ["ZZZ9RAP", "CAL101RAP", "ALG101"]}, "params": {}}).json()
    err = {i["curso"]: i["advertencias"][0] for i in pv["items"]}
    assert "No existe el aula normal «ZZZ9»" in err["Sin normal RAP"]
    assert "no tiene una evaluación que contenga «recuperativ»" in err["Cálculo RAP"]
    assert "no termina en «RAP»" in err["Álgebra Lineal"]
    assert pv["resumen"]["error"] == 3


def test_nombres_cortos_inexistentes(client, fake_moodle):
    r = client.post("/api/acciones/importar_actividad/preview?esperar=1",
                    json={"seleccion": {"nombres_cortos": ["NOEXISTE1"]}, "params": {}})
    assert r.status_code == 422 and "NOEXISTE1" in r.json()["detail"]


def test_requiere_sesion(client, fake_moodle):
    _preparar(fake_moodle)
    fake_moodle.navegador.sesion = False
    r = client.post("/api/acciones/importar_actividad/preview?esperar=1", json={"seleccion": SEL, "params": {}})
    assert r.status_code == 422


# ------------------------------------------------------------ asistente de importación (HTML)
BASE = "https://moodle.fake.test"


def _etapa(stage, campos):
    inputs = "".join(f'<input type="checkbox" name="{n}" value="1" checked>' for n in campos)
    return f"""<html><body><form action="search.php"><input name="q"></form>
<form action="import.php" method="post" id="mform1">
<input type="hidden" name="stage" value="{stage}"><input type="hidden" name="backup" value="bk1">
<input type="hidden" name="id" value="50"><input type="hidden" name="importid" value="2">
<input type="hidden" name="sesskey" value="abc">{inputs}
<input type="submit" name="submitbutton" value="Siguiente"><input type="submit" name="cancel" value="Cancelar">
</form></body></html>"""


def test_asistente_importar_marca_solo_la_actividad():
    s = SesionWeb(BASE, [{"name": "MoodleSession", "value": "s1", "domain": "moodle.fake.test"}], "UA")
    with respx.mock() as r:
        r.get(f"{BASE}/backup/import.php?id=50&importid=2").respond(200, html=_etapa(1, [
            "setting_root_activities", "setting_root_blocks", "setting_root_filters", "setting_root_questionbank"]))
        post = r.post(f"{BASE}/backup/import.php").mock(side_effect=[
            httpx.Response(200, html=_etapa(2, [
                "setting_section_section_201_included", "setting_section_section_202_included",
                "setting_activity_assign_21_included", "setting_activity_quiz_25_included"])),
            httpx.Response(200, html=_etapa(4, [])),
            httpx.Response(200, html="<html><body><p>Importación completada</p></body></html>"),
        ])
        s.importar_actividades(50, 2, [25], [202])
    cuerpos = [httpx.QueryParams(c.request.content.decode()) for c in post.calls]
    assert len(cuerpos) == 3
    assert cuerpos[0]["stage"] == "1" and "setting_root_activities" in cuerpos[0] \
        and "setting_root_questionbank" in cuerpos[0] and "setting_root_blocks" not in cuerpos[0]
    assert {k for k in cuerpos[1].keys() if k.startswith("setting_")} == {
        "setting_section_section_202_included", "setting_activity_quiz_25_included"}
    assert all(c["submitbutton"] == "Siguiente" and "cancel" not in c for c in cuerpos)


def test_asistente_curso_completo_con_casillas_elegidas():
    s = SesionWeb(BASE, [{"name": "MoodleSession", "value": "s1", "domain": "moodle.fake.test"}], "UA")
    etapa1 = _etapa(1, ["setting_root_activities", "setting_root_blocks"]).replace(
        '<input type="hidden" name="sesskey" value="abc">',
        '<input type="hidden" name="sesskey" value="abc">'
        '<input type="checkbox" name="setting_root_permissions" value="1">')     # sin marcar
    with respx.mock() as r:
        r.get(f"{BASE}/backup/import.php?id=50&importid=2").respond(200, html=etapa1)
        post = r.post(f"{BASE}/backup/import.php").mock(side_effect=[
            httpx.Response(200, html=_etapa(2, ["setting_section_section_201_included",
                                                "setting_activity_assign_21_included"])),
            httpx.Response(200, html="<html><body><p>Importación completada</p></body></html>"),
        ])
        s.importar_actividades(50, 2, None, None, {"setting_root_permissions": True,
                                                    "setting_root_blocks": False,
                                                    "setting_root_badges": True})   # no está: se ignora
    c0, c1 = [httpx.QueryParams(c.request.content.decode()) for c in post.calls]
    assert c0.get("setting_root_permissions") == "1" and "setting_root_blocks" not in c0
    assert "setting_root_activities" in c0 and "setting_root_badges" not in c0
    assert {k for k in c1.keys() if k.startswith("setting_")} == {          # todo el curso
        "setting_section_section_201_included", "setting_activity_assign_21_included"}


def test_asistente_falla_si_la_actividad_no_esta():
    import pytest
    from app.moodle.navegador import ErrorFormulario
    s = SesionWeb(BASE, [{"name": "MoodleSession", "value": "s1", "domain": "moodle.fake.test"}], "UA")
    with respx.mock() as r:
        r.get(f"{BASE}/backup/import.php?id=50&importid=2").respond(200, html=_etapa(2, [
            "setting_section_section_202_included", "setting_activity_quiz_99_included"]))
        with pytest.raises(ErrorFormulario, match="no aparece"):
            s.importar_actividades(50, 2, [25], [202])
