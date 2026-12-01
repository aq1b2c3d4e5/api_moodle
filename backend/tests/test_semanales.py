"""Subir los recursos semanales de las aulas bimestrales desde SharePoint (lección, aplicación,
material complementario y evaluaciones con banco de preguntas)."""
import zipfile

import pytest

from app.acciones import semanales, xml_preguntas as xp
from tests.conftest import preview_y_ejecutar

W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" ' \
    'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'


def hacer_docx(ruta, parrafos=(), tabla=None):
    """Word mínimo: párrafos y una tabla [[(texto, enlace|None), ...], ...]."""
    rels, cuerpo = [], []
    for t in parrafos:
        cuerpo.append(f"<w:p><w:r><w:t>{t}</w:t></w:r></w:p>")
    if tabla:
        filas = []
        for fila in tabla:
            celdas = []
            for texto, enlace in fila:
                if enlace:
                    rid = f"rId{len(rels) + 10}"
                    rels.append(f'<Relationship Id="{rid}" Type="x" Target="{enlace}" TargetMode="External"/>')
                    celdas.append(f'<w:tc><w:p><w:hyperlink r:id="{rid}"><w:r><w:t>{texto}</w:t></w:r></w:hyperlink></w:p></w:tc>')
                else:
                    celdas.append(f"<w:tc><w:p><w:r><w:t>{texto}</w:t></w:r></w:p></w:tc>")
            filas.append("<w:tr>" + "".join(celdas) + "</w:tr>")
        cuerpo.append("<w:tbl>" + "".join(filas) + "</w:tbl>")
    with zipfile.ZipFile(ruta, "w") as z:
        z.writestr("word/document.xml", f"<w:document {W}><w:body>{''.join(cuerpo)}</w:body></w:document>")
        z.writestr("word/_rels/document.xml.rels",
                   '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   + "".join(rels) + "</Relationships>")


def hacer_xlsx(ruta, hojas):
    """Excel mínimo con celdas de texto en línea: {nombre: [[celda, ...], ...]}."""
    ns = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
    with zipfile.ZipFile(ruta, "w") as z:
        sheets, rels = [], []
        for i, (nombre, filas) in enumerate(hojas.items(), 1):
            sheets.append(f'<sheet name="{nombre}" sheetId="{i}" r:id="rId{i}" '
                          'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"/>')
            rels.append(f'<Relationship Id="rId{i}" Type="x" Target="worksheets/sheet{i}.xml"/>')
            xml_f = []
            for n, fila in enumerate(filas, 1):
                cs = "".join(f'<c r="{chr(65 + k)}{n}" t="inlineStr"><is><t>{v}</t></is></c>'
                             for k, v in enumerate(fila) if v != "")
                xml_f.append(f'<row r="{n}">{cs}</row>')
            z.writestr(f"xl/worksheets/sheet{i}.xml", f"<worksheet {ns}><sheetData>{''.join(xml_f)}</sheetData></worksheet>")
        z.writestr("xl/workbook.xml", f"<workbook {ns}><sheets>{''.join(sheets)}</sheets></workbook>")
        z.writestr("xl/_rels/workbook.xml.rels",
                   '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   + "".join(rels) + "</Relationships>")


def om(codigo, tipo_eval, enunciado, correcta="Sí", incorrecta="No"):
    return [["Datos generales de pregunta"], ["Tipo Evaluación", "", tipo_eval], ["Código", "", codigo],
            ["Pregunta de Opción múltiple"], ["Enunciado", enunciado],
            ["Alternativa", "Texto de la opción", "", "Retroalimentación"],
            ["Correcta", correcta, "", "Bien"], ["Incorrecta", incorrecta, "", "Revisa"]]


def ensayo(codigo):
    return [["Datos generales de pregunta"], ["Tipo Evaluación", "", "Parcial 1"], ["Código", "", codigo],
            ["Ensayo"], ["Enunciado", "Explique el plan de ventas"],
            ["Objetivo", "Líneas", "Retroalimentación"], ["Evalúa el análisis", "10", "Buen trabajo"]]


@pytest.fixture
def escenario(fake_moodle, tmp_path, monkeypatch):
    raiz = tmp_path / "2026" / "2026-1" / "ESP07" / "05 Recursos aula final"
    s1, s2 = raiz / "01 Semana 1", raiz / "02 Semana 2"
    for d in ("01 Lección semanal", "02 Aplicación interactiva", "03 Material complementario", "04 Evaluaciones"):
        (s1 / d).mkdir(parents=True)
        (s2 / d).mkdir(parents=True)
    (s1 / "01 Lección semanal" / "ESP07.1.711.pdf").write_bytes(b"%PDF")
    (s2 / "01 Lección semanal" / "ESP07.1.712.pdf").write_bytes(b"%PDF")
    app = s1 / "02 Aplicación interactiva"
    (app / "ESP07.1.721.png").write_bytes(b"png")
    (app / "ESP07.1.722.zip").write_bytes(b"zip")
    (app / "ESP07.1.723.pptx").write_bytes(b"ppt")                        # no se sube
    (app / "ESP07.1.724").mkdir()                                          # Storyline sin empaquetar: no
    (s2 / "02 Aplicación interactiva" / "vimeo.com.url").write_text("[InternetShortcut]\nURL=https://vimeo.com/123\n")
    hacer_docx(s1 / "03 Material complementario" / "ESP07.810.docx", ["Material complementario"], [
        [("Nombre", None), ("Enlace del archivo", None), ("Descripción", None), ("Código", None)],
        [("Administración de Venta.", None), ("https://elibro.net/x", "https://elibro.net/x"),
         ("Libro base", None), ("ESP07.811", None)],
        [("Video viejo", None), ("https://youtu.be/ya", "https://youtu.be/ya"), ("Video", None), ("ESP07.812", None)],
    ])
    ev1 = s1 / "04 Evaluaciones"
    hacer_docx(ev1 / "ESPE07.1.711.docx", ["Administración de ventas", "Unidad 1",
                                           "Cuestionario: Explorando lo aprendido – Semana 1", "Tiempo: 30 minutos",
                                           "Intentos: Ilimitado", "Instrucciones: lee con atención",
                                           "Instrucciones específicas", "Son 2 preguntas", "Para que se visualicen 1"])
    hacer_xlsx(ev1 / "ESPE07.1.711.xlsx", {"Opc_mult": om("ESP07.1AC.601", "Explorando lo aprendido", "¿Qué es CRM?")
                                           + om("ESP07.1AC.602", "Explorando lo aprendido", "¿Qué es ERP?"),
                                           "Control de cambios": [["x"]]})
    hacer_docx(ev1 / "ESP07.1.101.docx", ["Plantilla glosario", "Asignatura", "Ventas"])
    ev2 = s2 / "04 Evaluaciones"
    hacer_docx(ev2 / "ESP07.201.docx", ["Administración de ventas", "Parcial I", "Unidad 1",
                                        "Cuestionario: Evaluación sumativa – Semana 1 y 2", "Límite de tiempo: 90",
                                        "Número de intentos: 3", "Instrucciones específicas",
                                        "Preguntas de selección múltiple (5 pts. c/u)", "Para que se visualicen 2",
                                        "Son una pregunta de ensayo cada una vale 10 puntos"])
    hacer_xlsx(ev2 / "ESP07.201.xlsx", {"Opc_mult": om("ESP07.1BA.201", "Parcial 1", "P1") + om("ESP07.1BA.202", "Parcial 1", "P2")
                                        + om("ESP07.1BA.203", "Parcial 1", "P3"),
                                        "Ensayo": ensayo("ESP07.1BA.204")})
    # aula: Semana 1 = sección 3 (ya tiene la lección), Semana 2 = sección 4
    fake_moodle._curso(81, "Aula ESP07", "ESP07", 3, "tiles", 0, 0)
    fake_moodle.availability[81]["sections"] = [
        {"id": 8103, "section": 3, "name": "Semana 1", "availability": None},
        {"id": 8104, "section": 4, "name": "Semana 2", "availability": None}]
    fake_moodle.availability[81]["modules"] = [
        {"cmid": 8110, "name": "Lección semanal 1", "modname": "resource", "sectionnum": 3, "availability": None},
        {"cmid": 8111, "name": "Video viejo", "modname": "url", "sectionnum": 3, "availability": None,
         "externalurl": "https://youtu.be/ya/"}]
    fake_moodle.bancos[81] = [
        {"id": 7000, "contextid": 981, "nombre": "ESP07", "nivel": 0, "preguntas": None, "contexto": "Curso: ESP07"},
        {"id": 7001, "contextid": 981, "nombre": "ESP07.Expl1", "nivel": 1, "preguntas": 0, "contexto": "Curso: ESP07"},
        {"id": 7, "contextid": 1, "nombre": "LEGACY", "nivel": 0, "preguntas": 5, "contexto": "Sistema"}]
    semanales._indices.clear()
    monkeypatch.setattr(semanales, "titulo_imagen", lambda ruta: "Rol de la Administración de Ventas")
    return {"carpetas": [str(tmp_path / "2026")]}


def _mods(fake, cid, sec):
    return [m for m in fake.availability[cid]["modules"] if m["sectionnum"] == sec]


def test_sube_semanas_en_orden_con_marcas_y_cuestionarios(client, fake_moodle, escenario):
    pv, job = preview_y_ejecutar(client, "subir_semanales", escenario, {"course_ids": [81]})
    it = pv["items"][0]
    assert it["estado"] == "advertencia", it
    textos = [d["texto"] for d in it["despues"]["_detalle"]]
    assert textos[0] == "Semana 1: crear la página «Rol de la Administración de Ventas» con ESP07.1.721.png, marca ESP07.1.721"
    assert any("glosario" in a for a in it["advertencias"])
    assert any("ESP07.Expl1" in t and "importa 2 preguntas" in t and "muestra 1 de multichoice" in t for t in textos)
    j = client.get(f"/api/jobs/{job}").json()
    assert j["ok"] == 1 and j["errores"] == 0, client.get(f"/api/jobs/{job}/informe.csv").text

    s1 = [(m["modname"], m["name"]) for m in _mods(fake_moodle, 81, 3)]
    assert s1 == [("resource", "Lección semanal 1"), ("url", "Video viejo"),
                  ("page", "Rol de la Administración de Ventas"), ("scorm", "Aplicación interactiva"),
                  ("url", "Administración de Venta."),
                  ("quiz", "Cuestionario: Explorando lo aprendido – Semana 1")]
    s2 = [(m["modname"], m["name"]) for m in _mods(fake_moodle, 81, 4)]
    assert s2 == [("resource", "Lección semanal 2"), ("url", "Video"), ("quiz", "Evaluación Parcial 1")]
    por = {m["name"]: m for m in fake_moodle.availability[81]["modules"]}
    pag = por["Rol de la Administración de Ventas"]
    assert pag["tags"] == ["ESP07.1.721"] and pag["imagen"] == "ESP07.1.721.png"
    assert por["Lección semanal 2"]["tags"] == ["ESP07.1.712"]
    assert por["Administración de Venta."]["tags"] == ["ESP07.811"]
    assert por["Video"]["externalurl"] == "https://vimeo.com/123"

    # cuestionarios: configuración del Word y preguntas aleatorias del banco
    creados = {c[2]["name"]: c[2] for c in fake_moodle.navegador.creadas if c[1] == "quiz"}
    ex = creados["Cuestionario: Explorando lo aprendido – Semana 1"]
    assert ex["timelimit[number]"] == "30" and ex["attempts"] == "0" and ex["tags[]"] == ["ESP07.1.711"]
    assert "lee con atención" in ex["introeditor[text]"] and "visualicen" not in ex["introeditor[text]"]
    pa = creados["Evaluación Parcial 1"]
    assert pa["timelimit[number]"] == "90" and pa["attempts"] == "3" and pa["grade"] == "100"
    assert pa["tags[]"] == ["ESP07.201"]
    xmls = [x for _, x in fake_moodle.navegador.xml_importados]
    assert "$course$/top/ESP07/ESP07.Expl1" in xmls[0] and xmls[0].count('<question type="multichoice">') == 2
    assert "$course$/top/ESP07/ESP07.Parcial01/ESP07.Parcial01.OM" in xmls[1]
    assert "$course$/top/ESP07/ESP07.Parcial01/ESP07.Parcial01.EN" in xmls[1]
    quiz = {q["name"]: q for q in fake_moodle.quizzes.values()}
    slots_ex = fake_moodle.slots[quiz["Cuestionario: Explorando lo aprendido – Semana 1"]["id"]]
    assert [s["categoria"] for s in slots_ex] == [7001]
    slots_pa = fake_moodle.slots[quiz["Evaluación Parcial 1"]["id"]]
    assert [s["maxmark"] for s in slots_pa] == [5.0, 5.0, 10.0]

    # segunda pasada: nada que hacer en lo que se subió
    pv = client.post("/api/acciones/subir_semanales/preview?esperar=1",
                     json={"seleccion": {"course_ids": [81]}, "params": escenario}).json()
    assert pv["items"][0]["despues"].get("_detalle") is None


def test_solo_semanas_y_tipos_elegidos(client, fake_moodle, escenario):
    params = {**escenario, "semanas": [2], "evaluaciones": False, "aplicacion": False}
    pv = client.post("/api/acciones/subir_semanales/preview?esperar=1",
                     json={"seleccion": {"course_ids": [81]}, "params": params}).json()
    textos = [d["texto"] for d in pv["items"][0]["despues"]["_detalle"]]
    assert textos == ["Semana 2: subir «Lección semanal 2» (ESP07.1.712.pdf), marca ESP07.1.712"]


def test_nombre_corto_con_sufijo(client, fake_moodle, escenario):
    fake_moodle.courses[81]["shortname"] = "ESP07(NEW)"
    pv = client.post("/api/acciones/subir_semanales/preview?esperar=1",
                     json={"seleccion": {"course_ids": [81]}, "params": escenario}).json()
    it = pv["items"][0]
    assert it["estado"] in ("cambia", "advertencia") and not any("nombre corto" in a for a in it["advertencias"])
    assert any("marca ESP07.1.721" in d["texto"] for d in it["despues"]["_detalle"])


def test_sin_carpeta_ni_sesion(client, fake_moodle, escenario):
    fake_moodle._curso(82, "Aula ESP99", "ESP99", 3, "tiles", 0, 0)
    pv = client.post("/api/acciones/subir_semanales/preview?esperar=1",
                     json={"seleccion": {"course_ids": [82]}, "params": escenario}).json()
    assert pv["items"][0]["estado"] == "error" and "No hay carpeta ESP99" in pv["items"][0]["advertencias"][0]
    fake_moodle.navegador.sesion = False
    r = client.post("/api/acciones/subir_semanales/preview?esperar=1",
                    json={"seleccion": {"course_ids": [82]}, "params": escenario})
    assert r.status_code == 422


def test_codigos_de_archivo_y_config_word():
    assert semanales.codigo("x/ESPE07.1.711.docx", "ESP07") == ("ESP07.1.711", 711)
    assert semanales.codigo("x/ESP07,1.602.docx", "ESP07") == ("ESP07.1.602", 602)
    assert semanales.codigo("x/U2.ESP07.2.102.xlsx", "ESP07") == ("ESP07.2.102", 102)
    assert semanales.codigo("x/U3 ESP07.3.103.docx", "ESP07") == ("ESP07.3.103", 103)
    assert semanales.codigo("x/ESP07.6.800_MC.docx", "ESP07") == ("ESP07.6.800", 800)
    assert semanales.codigo("x/ESP130.1.601.INS.docx", "ESP130") == ("ESP130.1.601", 601)
    assert semanales.tipo_eval("Explorando lo aprendido", 711) == "expl"
    assert semanales.tipo_eval("Integradora 2", 901) == "recu"
    cfg = semanales.config_word([
        "Cuestionario: Evaluación sumativa", "Límite de tiempo: 90 minutos", "Número de intentos: 1",
        "Son cinco preguntas de ensayo cada una vale 10 puntos (hay una rubrica).",
        "Son 10 preguntas de selección múltiple para que se visualicen 5, cada una vale 10 puntos"])
    assert cfg["tiempo"] == 90 and cfg["intentos"] == 1
    assert cfg["grupos"] == {"essay": {"puntaje": 10.0}, "multichoice": {"mostrar": 5, "puntaje": 10.0}}
    assert semanales.config_word(["Tiempo: 2 horas", "Para que se visualicen las cinco"])["tiempo"] == 120


def test_xml_verdadero_falso_y_emparejamiento():
    filas = [["Datos generales de pregunta"], ["Código", "", "X.1.601"], ["Verdadero o Falso"],
             ["4. Enunciado", "", "El CRM gestiona clientes"], ["Alternativa", "Texto", "", "Retroalimentación"],
             ["Correcta", "1", "", "Sí"], ["Incorrecta", "0", "", "No"],
             ["Datos generales de pregunta"], ["Código", "", "X.1.602"], ["Emparejamiento"],
             ["Enunciado", "Relacione"], ["Columna A", "Columna B", "Retroalimentación"],
             ["CRM", "Clientes", "ok"], ["ERP", "Recursos"]]
    qs = xp.parse_hoja(filas)
    assert [q["type"] for q in qs] == ["truefalse", "matching"] and qs[0]["tf"] is True
    x = xp.generar_xml(qs, "$course$/top/ESP07/ESP07.EXPL01")
    assert '<answer fraction="100" format="moodle_auto_format">\n    <text>true</text>' in x
    assert "<subquestion" in x and "Recursos" in x and "<name>\n    <text>X.1.602</text>" in x


def test_titulo_de_infografia_por_ocr():
    L = lambda t, y, alto, x=0.1: {"texto": t, "y": y, "alto": alto, "x": x}  # noqa: E731
    base = [L("ECS", 0.02, 0.02), L("ESCUELA DE", 0.02, 0.006), L("IUL-:", 0.0, 0.025)]
    assert semanales.titulo_de_lineas(base + [
        L("Gráficos de control por atributos", 0.08, 0.014), L("Tipos, aplicaciones y limitaciones", 0.1, 0.014),
        L("¿Qué es?", 0.2, 0.009)]) == "Gráficos de control por atributos: Tipos, aplicaciones y limitaciones"
    assert semanales.titulo_de_lineas(base + [
        L("EI mercado financiero", 0.1, 0.012), L("Definición:", 0.3, 0.01)]) == "El mercado financiero"
    # dos columnas en el mismo renglón no se juntan al título
    assert semanales.titulo_de_lineas(base + [
        L("Gestión de Residuos", 0.08, 0.013), L("¿Por qué es", 0.095, 0.012, 0.1),
        L("Tipos de residuos", 0.095, 0.012, 0.6)]) == "Gestión de Residuos"
    assert semanales.titulo_de_lineas(base) == ""
