"""Lectura (solo lectura) de los bancos de preguntas del curso con la sesión web."""
import respx

from app.moodle.navegador import SesionWeb, leer_categorias

HTML = """<form><select name="category" id="id_category">
<optgroup label="Curso: ESP07">
<option value="10,500">Por defecto en ESP07 (0)</option>
<option value="11,500">&nbsp;&nbsp;&nbsp;ESP07.EXPL01 (5)</option>
<option value="12,500">&nbsp;&nbsp;&nbsp;ESP07.Format01 (8)</option>
</optgroup>
<optgroup label="Sistema"><option value="1,1">Superior</option></optgroup>
</select><select name="otro"><option value="9,9">x (1)</option></select></form>"""


def test_leer_categorias():
    c = leer_categorias(HTML)
    assert [x["nombre"] for x in c] == ["Por defecto en ESP07", "ESP07.EXPL01", "ESP07.Format01", "Superior"]
    assert c[1] == {"id": 11, "contextid": 500, "nombre": "ESP07.EXPL01", "nivel": 1, "preguntas": 5,
                    "contexto": "Curso: ESP07"}
    assert c[3]["preguntas"] is None and c[3]["contexto"] == "Sistema"


def test_bancos_preguntas_con_sesion(client, fake_moodle):
    base = "https://moodle.fake.test"
    s = SesionWeb(base, [{"name": "MoodleSession", "value": "s1", "domain": "moodle.fake.test"}], "UA")
    with respx.mock() as r:
        r.get(f"{base}/question/bank/importquestions/import.php?courseid=24604").respond(200, html=HTML)
        assert len(s.bancos_preguntas(24604)) == 4
