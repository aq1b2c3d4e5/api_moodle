"""Scraping headless de formularios de Moodle (sin navegador)."""
import httpx
import pytest
import respx

from app.moodle.navegador import (CAMPO, actividad_igual, ErrorFormulario, SesionCaducada, SesionWeb,
                                  leer_formulario)

BASE = "https://moodle.fake.test"
AV = '{"op":"&amp;","c":[{"type":"date","d":"&gt;=","t":1}],"showc":[true]}'
FORM = f"""<html><body>
<form action="search.php"><input name="q" value="x"></form>
<form autocomplete="off" action="{BASE}/course/modedit.php" method="post" accept-charset="utf-8" id="mform1">
  <input name="course" type="hidden" value="2">
  <input name="sesskey" type="hidden" value="abc123">
  <input name="_qf__mod_quiz_mod_form" type="hidden" value="1">
  <input name="name" type="text" value="Examen &amp; final">
  <textarea name="introeditor[text]">
&lt;p&gt;Hola&lt;/p&gt;</textarea>
  <input type="hidden" name="visible" value="0"><input type="checkbox" name="visible" value="1" checked>
  <input type="checkbox" name="showdescription" value="1">
  <select name="timeopen[day]"><option value="1">1</option><option value="2" selected>2</option></select>
  <select name="grademethod"><option value="1">Alta</option><option value="2">Media</option></select>
  <select name="tags[]" multiple><option value="a" selected>a</option><option value="b">b</option><option value="c" selected>c</option></select>
  <input name="deshabilitado" value="no" disabled>
  <input type="hidden" name="{CAMPO}" value='{AV}'>
  <input type="file" name="archivo">
  <input type="submit" name="submitbutton2" value="Guardar y regresar al curso">
  <input type="submit" name="cancel" value="Cancelar">
</form></body></html>"""


def test_lector_replica_formdata():
    f, _ = leer_formulario(FORM)
    d = f.campos
    assert ("name", "Examen & final") in d
    assert ("introeditor[text]", "<p>Hola</p>") in d                     # sin el salto inicial
    assert [v for n, v in d if n == "visible"] == ["0", "1"]              # advcheckbox
    assert not any(n == "showdescription" for n, _ in d)                 # checkbox sin marcar
    assert ("timeopen[day]", "2") in d and ("grademethod", "1") in d     # select sin selected -> 1.ª
    assert [v for n, v in d if n == "tags[]"] == ["a", "c"]
    assert not any(n in ("deshabilitado", "archivo", "q") for n, _ in d)
    assert dict(d)[CAMPO] == '{"op":"&","c":[{"type":"date","d":">=","t":1}],"showc":[true]}'
    assert ("submitbutton2", "Guardar y regresar al curso") in f.botones


def sesion():
    return SesionWeb(BASE, [{"name": "MoodleSession", "value": "s1", "domain": "moodle.fake.test"}], "UA")


def test_guardar_envia_formulario_con_campo_cambiado():
    with respx.mock() as r:
        r.get(f"{BASE}/course/modedit.php?update=21").respond(200, html=FORM)
        post = r.post(f"{BASE}/course/modedit.php").respond(303, headers={"Location": f"{BASE}/course/view.php?id=2"})
        r.get(f"{BASE}/course/view.php?id=2").respond(200, html="ok")
        sesion().guardar_restriccion("module", 21, '{"op":"&","c":[{"type":"date","d":">=","t":1}]}', None)
    cuerpo = httpx.QueryParams(post.calls[0].request.content.decode())
    assert cuerpo[CAMPO] == "" and cuerpo["sesskey"] == "abc123" and cuerpo["name"] == "Examen & final"
    assert cuerpo.get_list("visible") == ["0", "1"] and "cancel" not in cuerpo
    assert cuerpo["submitbutton2"] == "Guardar y regresar al curso"
    assert "MoodleSession=s1" in post.calls[0].request.headers["cookie"]


def test_no_guarda_si_la_restriccion_cambio():
    with respx.mock(assert_all_called=False) as r:
        r.get(f"{BASE}/course/modedit.php?update=21").respond(200, html=FORM)
        post = r.post(f"{BASE}/course/modedit.php")
        with pytest.raises(ErrorFormulario, match="cambió"):
            sesion().guardar_restriccion("module", 21, '{"op":"&","c":[{"type":"group","id":3}]}', None)
        assert not post.called


def test_error_de_validacion_de_moodle():
    error = FORM.replace("</form>", '<div class="invalid-feedback">La fecha de cierre es anterior</div></form>')
    with respx.mock() as r:
        r.get(f"{BASE}/course/modedit.php?update=21").respond(200, html=FORM)
        r.post(f"{BASE}/course/modedit.php").respond(200, html=error)
        with pytest.raises(ErrorFormulario, match="fecha de cierre"):
            sesion().guardar_restriccion("module", 21, '{"op":"&","c":[{"type":"date","d":">=","t":1}]}', None)


def test_sesion_caducada_redirige_al_login():
    with respx.mock() as r:
        r.get(f"{BASE}/course/editsection.php?id=201").respond(303, headers={"Location": f"{BASE}/login/index.php"})
        r.get(f"{BASE}/login/index.php").respond(200, html="<form></form>")
        with pytest.raises(SesionCaducada):
            sesion().leer_restriccion("section", 201)
        r.get(f"{BASE}/my/").respond(303, headers={"Location": f"{BASE}/login/index.php"})
        assert sesion().activa() is False


def _selector(c, d, m, y, h, mi, activo):
    sel = lambda k, v: f'<select name="{c}[{k}]"><option value="{v}" selected>{v}</option></select>'
    chk = f'<input type="checkbox" name="{c}[enabled]" value="1"{" checked" if activo else ""}>'
    return sel("day", d) + sel("month", m) + sel("year", y) + sel("hour", h) + sel("minute", mi) + chk


FORM_TAREA = FORM.replace('<input type="file"', _selector("duedate", 24, 11, 2026, 23, 30, True)
                          + _selector("cutoffdate", 30, 11, 2026, 23, 59, True)
                          + _selector("gradingduedate", 1, 12, 2026, 0, 0, True) + '<input type="file"')
ESPERADO = {"restr": '{"op":"&","c":[{"type":"date","d":">=","t":1}]}',
            "fechas": {"cutoffdate": {"enabled": True, "day": 30, "month": 11, "year": 2026, "hour": 23, "minute": 59},
                       "gradingduedate": {"enabled": True, "day": 1, "month": 12, "year": 2026, "hour": 0, "minute": 0}}}


def test_leer_y_desactivar_fechas_de_tarea():
    with respx.mock() as r:
        r.get(f"{BASE}/course/modedit.php?update=21").respond(200, html=FORM_TAREA)
        post = r.post(f"{BASE}/course/modedit.php").respond(303, headers={"Location": f"{BASE}/course/view.php?id=2"})
        r.get(f"{BASE}/course/view.php?id=2").respond(200, html="ok")
        s = sesion()
        leido = s.leer_actividad(21, ["cutoffdate", "gradingduedate"])
        assert leido["fechas"] == ESPERADO["fechas"] and actividad_igual(leido, ESPERADO)
        nuevo = {"restr": None, "fechas": {"cutoffdate": {"enabled": False}, "gradingduedate": {"enabled": False}}}
        s.editar_actividad(21, ESPERADO, nuevo)
    q = httpx.QueryParams(post.calls[0].request.content.decode())
    assert "cutoffdate[enabled]" not in q and "gradingduedate[enabled]" not in q     # desactivadas
    assert q["duedate[enabled]"] == "1" and q["duedate[day]"] == "24"                 # entrega intacta
    assert q["cutoffdate[day]"] == "30" and q[CAMPO] == ""


def test_reactivar_fecha_con_valores_originales():
    form = FORM_TAREA.replace('name="cutoffdate[enabled]" value="1" checked', 'name="cutoffdate[enabled]" value="1"')
    actual = {"restr": ESPERADO["restr"], "fechas": {"cutoffdate": {"enabled": False}}}
    with respx.mock() as r:
        r.get(f"{BASE}/course/modedit.php?update=21").respond(200, html=form)
        post = r.post(f"{BASE}/course/modedit.php").respond(303, headers={"Location": f"{BASE}/course/view.php?id=2"})
        r.get(f"{BASE}/course/view.php?id=2").respond(200, html="ok")
        sesion().editar_actividad(21, actual, {"restr": ESPERADO["restr"],
                                               "fechas": {"cutoffdate": ESPERADO["fechas"]["cutoffdate"]}})
    q = httpx.QueryParams(post.calls[0].request.content.decode())
    assert q["cutoffdate[enabled]"] == "1" and q["cutoffdate[minute]"] == "59" and q["cutoffdate[month]"] == "11"


def test_no_envia_campos_deshabilitados_por_moodle():
    """Caso real del foro: «completiongradeitemnumber» está deshabilitado si «completionusegrade»
    no está marcado; enviarlo hacía fallar la validación de Moodle."""
    deps = ('{"completionusegrade":{"notchecked":{"1":{"0":["completiongradeitemnumber","completionpassgrade"]}}},'
            '"assessed":{"eq":{"0":{"0":["scale"],"1":["ratingtime"]}}}}')
    form = FORM.replace('<input type="file"', '<input type="hidden" name="completionusegrade" value="0">'
                        '<input type="checkbox" name="completionusegrade" value="1">'
                        '<select name="completiongradeitemnumber"><option value="0">Calificación</option></select>'
                        '<input type="hidden" name="completionpassgrade" value="0">'
                        '<select name="assessed"><option value="0" selected>Ninguno</option></select>'
                        '<select name="scale"><option value="100" selected>100</option></select>'
                        '<input name="ratingtime" type="hidden" value="1"><input type="file"')
    form = form.replace("</body>", f'<script>M.form.initFormDependencies(Y, "mform1", {deps});</script></body>')
    with respx.mock() as r:
        r.get(f"{BASE}/course/modedit.php?update=21").respond(200, html=form)
        post = r.post(f"{BASE}/course/modedit.php").respond(303, headers={"Location": f"{BASE}/course/view.php?id=2"})
        r.get(f"{BASE}/course/view.php?id=2").respond(200, html="ok")
        sesion().guardar_restriccion("module", 21, '{"op":"&","c":[{"type":"date","d":">=","t":1}]}', None)
    q = httpx.QueryParams(post.calls[0].request.content.decode())
    assert "completiongradeitemnumber" not in q and "completionpassgrade" not in q
    assert "scale" not in q                      # deshabilitado porque assessed = 0
    assert q["ratingtime"] == "1"                # hideIf ("1") no quita campos
    assert q.get_list("completionusegrade") == ["0"]


def test_dependencias_en_formato_lista_de_php():
    from app.moodle.navegador import aplicar_dependencias
    datos = [("assessed", "0"), ("scale", "100"), ("ratingtime", "1"), ("x[enabled]", "1"), ("x[day]", "3")]
    deps = {"assessed": {"eq": [{"0": ["scale"]}, [["ratingtime"]]]},      # valor 0 -> dict, valor 1 -> lista
            "x[enabled]": {"notchecked": {"1": [["x"]]}}}
    assert aplicar_dependencias(datos, deps) == [("assessed", "0"), ("ratingtime", "1"),
                                                ("x[enabled]", "1"), ("x[day]", "3")]
