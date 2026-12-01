"""Subir el SCORM y el PDF de estudio desde las carpetas de SharePoint sincronizadas."""
import csv
import io

import pytest

from app.acciones import materiales
from tests.conftest import preview_y_ejecutar

MAT = "Materiales de estudio"


def _aula(fake, cid, short, mods, mosaico=True):
    fake._curso(cid, f"Aula {short}", short, 3, "tiles", 0, 0)
    if mosaico:
        fake.availability[cid]["sections"] = [{"id": cid * 100 + 1, "section": 1, "name": MAT, "availability": None}]
    fake.availability[cid]["modules"] = [{**m, "cmid": cid * 10 + i, "sectionnum": 1, "availability": None}
                                         for i, m in enumerate(mods)]


SCORM_MAESTRO = {"name": "Material de estudio", "modname": "scorm", "reference": "ESP01RAP.zip"}


@pytest.fixture
def escenario(fake_moodle, tmp_path, monkeypatch):
    # SharePoint sincronizado: ESP34 con zip y pdf; ESP22 solo zip; ESP01 con los dos
    for carpeta, archivos in {"2026/2026-2/ESP34/05 Recursos aula final/08 RAP": ["ESP34RAP.zip", "ESP34RAP.pdf"],
                              "2025/B1/ESP22/05 Recursos aula final/09 RAP": ["ESP22RAP.zip"],
                              "2025/B1/ESP01/05 Recursos aula final/09 RAP": ["ESP01RAP.zip", "ESP01RAP.pdf"]}.items():
        d = tmp_path / carpeta
        d.mkdir(parents=True)
        for a in archivos:
            (d / a).write_bytes(b"x" * 100)
    monkeypatch.setattr(materiales, "titulo_pdf", lambda ruta: "Material de estudio " + ruta[-12:-7])
    materiales._indices.clear()
    _aula(fake_moodle, 71, "ESP01RAP", [{"name": "Material de estudio", "modname": "scorm", "reference": "ESP01RAP.zip"},
                                        {"name": "Material de estudio ESP01", "modname": "resource",
                                         "archivo": "ESP01RAP.pdf", "tamano": 100, "tmod": 2**31 - 1}])
    _aula(fake_moodle, 72, "ESP22RAP", [SCORM_MAESTRO])
    _aula(fake_moodle, 73, "ESP34RAP", [SCORM_MAESTRO])
    _aula(fake_moodle, 74, "ESP99RAP", [], mosaico=False)
    _aula(fake_moodle, 75, "ESP50RAP", [SCORM_MAESTRO])
    return {"carpetas": [str(tmp_path / "2026"), str(tmp_path / "2025")]}


def _mods(fake, cid):
    return {m["modname"]: m for m in fake.availability[cid]["modules"]}


def test_sube_reemplaza_y_omite(client, fake_moodle, escenario):
    pv, job = preview_y_ejecutar(client, "subir_materiales", escenario, {"course_ids": [71, 72, 73, 74, 75]})
    por = {i["courseid"]: i for i in pv["items"]}
    assert por[71]["estado"] == "sin_cambios" and por[71]["advertencias"] == ["Ya tiene sus recursos"]
    assert por[72]["estado"] == "advertencia"
    assert "Falta en SharePoint: PDF (ESP22RAP.pdf)" in por[72]["advertencias"]
    assert por[73]["despues"]["_detalle"][0]["texto"] == (
        "reemplazar el paquete del SCORM «Material de estudio» (ESP01RAP.zip → ESP34RAP.zip), "
        "subir el PDF «Material de estudio ESP34» (ESP34RAP.pdf) oculto para estudiantes; con la marca ESP34RAP")
    assert por[74]["estado"] == "error" and "No tiene el mosaico «Materiales de estudio»" in por[74]["advertencias"][0]
    assert por[75]["estado"] == "sin_cambios" and len(por[75]["advertencias"]) == 2

    m73 = _mods(fake_moodle, 73)
    assert m73["scorm"]["reference"] == "ESP34RAP.zip" and m73["scorm"]["tags"] == ["ESP34RAP"]
    assert m73["resource"]["name"] == "Material de estudio ESP34" and m73["resource"]["visible"] == 0
    assert m73["resource"]["tags"] == ["ESP34RAP"] and m73["resource"]["sectionnum"] == 1
    assert _mods(fake_moodle, 72)["scorm"]["reference"] == "ESP22RAP.zip" and "resource" not in _mods(fake_moodle, 72)
    j = client.get(f"/api/jobs/{job}").json()
    assert j["ok"] == 2 and j["errores"] == 0

    filas = list(csv.reader(io.StringIO(client.get(f"/api/jobs/{job}/informe.csv").text.lstrip("\ufeff")),
                            delimiter=";"))
    inf = {f[1]: f for f in filas[1:]}
    assert inf["Aula ESP22RAP"][2] == "hecho" and "Falta en SharePoint: PDF" in inf["Aula ESP22RAP"][4]
    assert inf["Aula ESP99RAP"][2] == "omitido" and "mosaico" in inf["Aula ESP99RAP"][4]
    assert inf["Aula ESP01RAP"][2] == "sin cambios"

    # segunda pasada: ya está todo
    pv = client.post("/api/acciones/subir_materiales/preview?esperar=1",
                     json={"seleccion": {"course_ids": [72, 73]}, "params": escenario}).json()
    assert pv["resumen"]["cambia"] == 0 and pv["resumen"]["advertencia"] == 0


def test_actualiza_pdf_cambiado_y_su_nombre(client, fake_moodle, escenario):
    m = _mods(fake_moodle, 71)["resource"]
    m["tamano"], m["tmod"] = 50, 0                                     # en SharePoint hay uno distinto
    pv, _ = preview_y_ejecutar(client, "subir_materiales", {**escenario, "actualizar_pdf": True}, {"course_ids": [71]})
    assert pv["items"][0]["despues"]["_detalle"][0]["texto"] == (
        "actualizar el PDF «Material de estudio ESP01» con el archivo nuevo de SharePoint; con la marca ESP01RAP")
    m = _mods(fake_moodle, 71)["resource"]
    assert m["tamano"] == 100 and m["tags"] == ["ESP01RAP"]
    # sin la opción, un PDF distinto no se toca
    m["tamano"] = 50
    pv = client.post("/api/acciones/subir_materiales/preview?esperar=1",
                     json={"seleccion": {"course_ids": [71]}, "params": escenario}).json()
    assert pv["items"][0]["estado"] == "sin_cambios"


def test_carpeta_inexistente_y_sesion(client, fake_moodle, escenario):
    r = client.post("/api/acciones/subir_materiales/preview?esperar=1",
                    json={"seleccion": {"course_ids": [73]}, "params": {"carpetas": ["C:/no/existe"]}})
    assert r.status_code == 422 and "No existen" in r.json()["detail"]
    fake_moodle.navegador.sesion = False
    r = client.post("/api/acciones/subir_materiales/preview?esperar=1",
                    json={"seleccion": {"course_ids": [73]}, "params": escenario})
    assert r.status_code == 422


def test_crear_recurso_sube_al_borrador_y_guarda(tmp_path):
    import httpx
    import respx
    from app.moodle.navegador import SesionWeb
    base = "https://moodle.fake.test"
    pdf = tmp_path / "ESP34RAP.pdf"
    pdf.write_bytes(b"%PDF-1.4 x")
    html = """<html><body><form action="modedit.php" method="post" id="mform1">
<input type="hidden" name="sesskey" value="abc"><input type="hidden" name="files" value="555">
<input type="hidden" name="availabilityconditionsjson" value="">
<input name="name" value=""><select name="visible"><option value="1" selected>Mostrar</option><option value="0">Ocultar</option></select>
<input type="hidden" name="tags" value="_qf__force_multiselect_submission"><select name="tags[]" multiple></select>
<input type="submit" name="submitbutton2" value="Guardar y regresar al curso"></form>
<script>M.form_filemanager.init(Y, {"maxbytes":0,"context":{"id":9876,"contextlevel":50},
"repositories":{"3":{"id":"3","name":"Subir un archivo","type":"upload","icon":"x"}}});</script></body></html>"""
    s = SesionWeb(base, [{"name": "MoodleSession", "value": "s1", "domain": "moodle.fake.test"}], "UA")
    with respx.mock() as r:
        r.get(url__startswith=f"{base}/course/modedit.php?add=resource&type=&course=73&section=1").respond(200, html=html)
        sub = r.post(f"{base}/repository/repository_ajax.php?action=upload").respond(200, json={"id": 1, "file": "ESP34RAP.pdf"})
        guardar = r.post(f"{base}/course/modedit.php").respond(303, headers={"Location": f"{base}/course/view.php?id=73"})
        r.get(f"{base}/course/view.php?id=73").respond(200, html="<html>curso</html>")
        s.crear_actividad(73, 1, "resource", {"name": "Material de estudio X", "visible": "0", "tags[]": ["ESP34RAP"]},
                          {"files": str(pdf)})
    cuerpo = sub.calls[0].request.content
    assert b'name="repo_id"\r\n\r\n3' in cuerpo and b'name="ctx_id"\r\n\r\n9876' in cuerpo
    assert b'name="itemid"\r\n\r\n555' in cuerpo and b'filename="ESP34RAP.pdf"' in cuerpo
    q = httpx.QueryParams(guardar.calls[0].request.content.decode())
    assert q["files"] == "555" and q["name"] == "Material de estudio X" and q["visible"] == "0"
    assert q.get_list("tags[]") == ["ESP34RAP"] and q["submitbutton2"]
