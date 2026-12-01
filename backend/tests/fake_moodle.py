"""Moodle falso en memoria: responde por wsfunction al endpoint REST (vía respx)."""
import copy
import json
import re
from datetime import datetime
from urllib.parse import parse_qsl
from zoneinfo import ZoneInfo

import httpx

WRITE_FUNCS = {"core_course_update_courses", "local_masivo_update_availability",
               "local_masivo_shift_course_dates", "core_calendar_update_event_start_day",
               "core_courseformat_update_course", "enrol_manual_enrol_users",
               "enrol_manual_unenrol_users", "core_role_unassign_roles", "core_group_create_groups",
               "core_group_delete_groups", "mod_quiz_save_overrides", "mod_quiz_delete_overrides",
               "mod_assign_save_user_extensions", "core_course_delete_modules", "core_course_import_course",
               "core_competency_add_competency_to_course", "core_competency_set_course_competency_ruleoutcome",
               "mod_quiz_add_random_questions", "mod_quiz_update_slots"}
PLUGIN_FUNCS = ["local_masivo_get_course_availability", "local_masivo_update_availability",
                "local_masivo_shift_course_dates"]
TZ = ZoneInfo("America/Santiago")


def ts(y, m, d, h=0, mi=0, s=0) -> int:
    return int(datetime(y, m, d, h, mi, s, tzinfo=TZ).timestamp())


def unflatten(pares: list[tuple[str, str]]):
    """Inverso del aplanado PHP: a[0][b]=1 -> {"a":[{"b":"1"}]}."""
    raiz: dict = {}
    for k, v in pares:
        partes = [p for p in re.split(r"\[|\]", k) if p != ""]
        nodo = raiz
        for p in partes[:-1]:
            nodo = nodo.setdefault(p, {})
        nodo[partes[-1]] = v

    def conv(n):
        if isinstance(n, dict):
            n = {k: conv(v) for k, v in n.items()}
            if n and all(k.isdigit() for k in n):
                return [n[k] for k in sorted(n, key=int)]
        return n
    return conv(raiz)


class FakeNavegador:
    """Navegador falso: lee y guarda restricciones directamente en el FakeMoodle."""

    def __init__(self, fake: "FakeMoodle"):
        self.fake = fake
        self.sesion = True
        self.guardados: list[tuple[str, int, str | None]] = []
        self.lecturas: list[tuple[str, int]] = []
        self.importaciones: list[tuple[int, int, list[int]]] = []
        self.casillas: list[dict | None] = []
        self.creadas: list[tuple] = []
        self.xml_importados: list[tuple[int, str]] = []

    def leer_campos(self, cmid, nombres):
        it = self._item("module", cmid)
        vals = {"name": it["name"], "introeditor[text]": it.get("intro", ""), "introeditor[format]": "1",
                "competencies[]": [str(x["competencyid"]) for x in self.fake.cm_comp.get(int(cmid), [])],
                "competency_rule": "0", "tags[]": list(it.get("tags", []))}
        return {n: vals.get(n) for n in nombres}

    def crear_actividad(self, courseid, seccion, modname, cambios, archivos=None):
        """Como «Añadir actividad o recurso»: queda al final de la sección `seccion`."""
        import os
        m = {"cmid": self.fake._id(), "name": cambios["name"], "modname": modname, "sectionnum": seccion,
             "availability": None, "tags": list(cambios.get("tags[]", [])),
             "visible": int(cambios.get("visible", 1))}
        self._archivos(m, archivos or {})
        if modname == "url":
            m["externalurl"] = cambios.get("externalurl")
        self.fake.availability[int(courseid)]["modules"].append(m)
        if modname == "quiz":
            qid = self.fake._id()
            self.fake.quizzes[qid] = {"id": qid, "course": int(courseid), "coursemodule": m["cmid"],
                                      "name": m["name"], "timelimit": int(cambios.get("timelimit[number]", 0)) * 60,
                                      "attempts": int(cambios.get("attempts", 0)), "grade": float(cambios.get("grade", 10))}
            self.fake.slots[qid] = []
        self.creadas.append((int(courseid), modname, dict(cambios), dict(archivos or {})))
        return None

    def crear_pagina_imagen(self, courseid, seccion, cambios, imagen):
        import os
        self.crear_actividad(courseid, seccion, "page", cambios)
        self.fake.availability[int(courseid)]["modules"][-1]["imagen"] = os.path.basename(imagen)

    def bancos_preguntas(self, courseid):
        return [dict(b) for b in self.fake.bancos.get(int(courseid), [])]

    def importar_preguntas(self, courseid, xml_local):
        """Como Moodle con «categoría desde el archivo»: crea las categorías de la ruta y cuenta preguntas."""
        import re as _re
        texto = open(xml_local, encoding="utf-8").read()
        self.xml_importados.append((int(courseid), texto))
        lista = self.fake.bancos.setdefault(int(courseid), [])
        actual = None
        for trozo in _re.split(r"(?=<question type=)", texto):
            m = _re.match(r'<question type="(\w+)"', trozo)
            if not m:
                continue
            if m.group(1) == "category":
                ruta = _re.search(r"<text>\$course\$/top/(.*?)</text>", trozo).group(1).split("/")
                for nivel in range(len(ruta)):
                    if not any(b["nombre"] == ruta[nivel] and b["nivel"] == nivel for b in lista):
                        padre = max((i for i, b in enumerate(lista) if nivel and b["nombre"] == ruta[nivel - 1]), default=len(lista) - 1)
                        lista.insert(padre + 1, {"id": self.fake._id(), "contextid": 900 + int(courseid),
                                                 "nombre": ruta[nivel], "nivel": nivel, "preguntas": 0,
                                                 "contexto": next((b["contexto"] for b in lista if b["contexto"].startswith("Curso")), "Curso: X")})
                actual = next(b for b in lista if b["nombre"] == ruta[-1])
            else:
                actual["preguntas"] = (actual["preguntas"] or 0) + 1
        return "ok"

    def _archivos(self, m, archivos):
        import os
        for campo, ruta in archivos.items():
            if campo == "packagefile":
                m["reference"] = os.path.basename(ruta)
            elif campo == "files":
                m["archivo"], m["tamano"], m["tmod"] = os.path.basename(ruta), os.path.getsize(ruta), 2**31 - 1

    def editar_campos(self, cmid, cambios, archivos=None):
        from app.moodle.navegador import ErrorFormulario
        it = self._item("module", cmid)
        self._archivos(it, archivos or {})
        if "tags[]" in cambios:
            it["tags"] = list(cambios["tags[]"])
        if "competencies[]" in cambios:
            # como Moodle: solo acepta competencias del curso; la regla se aplica a todas
            curso = next(c for c, a in self.fake.availability.items() if it in a["modules"])
            del_curso = {x["competencyid"] for x in self.fake.course_comp.get(curso, [])}
            ids = [int(i) for i in cambios["competencies[]"]]
            if any(i not in del_curso for i in ids):
                raise ErrorFormulario("competencia que no está en el curso")
            regla = int(cambios.get("competency_rule", 0))
            self.fake.cm_comp[int(cmid)] = [{"competencyid": i, "ruleoutcome": regla} for i in ids]
        if "name" in cambios:
            it["name"] = cambios["name"]
        if "introeditor[text]" in cambios:
            it["intro"] = cambios["introeditor[text]"]
        self.guardados.append(("campos", int(cmid), dict(cambios)))

    def importar_actividades(self, destino, origen, cmids, secciones, casillas=None):
        """Como «Importar» de Moodle: la actividad llega a la sección con el mismo número.
        cmids=None importa todo el curso."""
        src, dst = self.fake.availability[int(origen)], self.fake.availability[int(destino)]
        if cmids is None:
            cmids = [m["cmid"] for m in src["modules"]]
            existentes = {s["section"] for s in dst["sections"]}
            dst["sections"] += [{**s, "id": self.fake._id()} for s in src["sections"]
                                if s["section"] not in existentes]
        self.importaciones.append((int(destino), int(origen), [int(c) for c in cmids]))
        self.casillas.append(casillas)
        for m in src["modules"]:
            if m["cmid"] not in cmids:
                continue
            n = m["sectionnum"]
            if n and n not in {s["section"] for s in dst["sections"]}:
                nombre = next((s["name"] for s in src["sections"] if s["section"] == n), f"Sección {n}")
                dst["sections"].append({"id": self.fake._id(), "section": n, "name": nombre, "availability": None})
            dst["modules"].append({**m, "cmid": self.fake._id()})
        return "ok"

    def abierto(self):
        return self.sesion

    def sesion_activa(self):
        return self.sesion

    def abrir(self):
        self.sesion = True

    def cerrar(self):
        self.sesion = False

    def _item(self, tipo, id_):
        clave, campo = ("modules", "cmid") if tipo == "module" else ("sections", "id")
        for a in self.fake.availability.values():
            for x in a[clave]:
                if x[campo] == int(id_):
                    return x
        raise LookupError(f"{tipo} {id_} no existe")

    def leer_restriccion(self, tipo, id_):
        from app.moodle.navegador import SesionCaducada
        if not self.sesion:
            raise SesionCaducada("sin sesión")
        self.lecturas.append((tipo, int(id_)))
        v = self._item(tipo, id_)["availability"]
        return v or None

    def leer_actividad(self, cmid, campos):
        from app.moodle.navegador import SesionCaducada
        if not self.sesion:
            raise SesionCaducada("sin sesión")
        self.lecturas.append(("module", int(cmid)))
        f = self.fake.fechas_form.get(int(cmid), {})
        return {"restr": self._item("module", cmid)["availability"] or None,
                "fechas": {c: dict(f.get(c, {"enabled": False})) for c in campos}}

    def editar_actividad(self, cmid, esperado, nuevo):
        from app.moodle.navegador import ErrorFormulario, actividad_igual
        actual = self.leer_actividad(cmid, list(nuevo["fechas"]))
        if not actividad_igual(actual, esperado):
            raise ErrorFormulario("La actividad cambió desde la vista previa; no se tocó")
        self._item("module", cmid)["availability"] = nuevo["restr"] or None
        for c, fe in nuevo["fechas"].items():
            self.fake.fechas_form.setdefault(int(cmid), {})[c] = dict(fe)
        self.guardados.append(("module", int(cmid), nuevo["restr"]))

    def guardar_restriccion(self, tipo, id_, esperado, nuevo):
        from app.moodle.navegador import ErrorFormulario, SesionCaducada, normalizar
        if not self.sesion:
            raise SesionCaducada("sin sesión")
        it = self._item(tipo, id_)
        if normalizar(it["availability"]) != normalizar(esperado):
            raise ErrorFormulario("La restricción cambió desde la vista previa; no se tocó")
        it["availability"] = nuevo or None
        self.guardados.append((tipo, int(id_), nuevo))


class FakeMoodle:
    def __init__(self, plugin: bool = True, allowcoursethemes: bool = True):
        self.plugin = plugin
        self.allowcoursethemes = allowcoursethemes
        self.calls: list[tuple[str, dict]] = []
        self.fail_on: dict[tuple[str, int], str] = {}
        self.warnings_on: dict[int, str] = {}
        self.categories = {
            1: {"id": 1, "name": "Pregrado", "parent": 0, "path": "/1"},
            2: {"id": 2, "name": "Ingeniería", "parent": 1, "path": "/1/2"},
            3: {"id": 3, "name": "Cursos 2025", "parent": 2, "path": "/1/2/3"},
            4: {"id": 4, "name": "Postgrado", "parent": 0, "path": "/4"},
        }
        self.courses: dict[int, dict] = {1: {"id": 1, "fullname": "Sitio", "shortname": "sitio",
                                              "categoryid": 0, "startdate": 0, "enddate": 0,
                                              "format": "site", "visible": 1}}
        self.availability: dict[int, dict] = {}
        self.activity_dates: dict[int, list[int]] = {}
        self.events: dict[int, dict] = {}
        self.cm_visible: dict[int, int] = {}
        # competencias: {id: shortname}; del curso [{id, competencyid, ruleoutcome}]; de actividad
        self.competencias: dict[int, str] = {}
        self.course_comp: dict[int, list[dict]] = {}
        self.cm_comp: dict[int, list[dict]] = {}
        # fechas opcionales del formulario: tarea 21 con fecha límite y recordatorio; foro 22 con entrega
        self.fechas_form: dict[int, dict] = {
            21: {"cutoffdate": {"enabled": True, "day": 30, "month": 4, "year": 2025, "hour": 23, "minute": 59},
                 "gradingduedate": {"enabled": True, "day": 7, "month": 5, "year": 2025, "hour": 0, "minute": 0}},
            22: {"duedate": {"enabled": True, "day": 20, "month": 4, "year": 2025, "hour": 23, "minute": 0}},
        }
        self.users = {100: {"id": 100, "username": "jperez", "email": "jperez@ecs.test",
                            "fullname": "Juan Pérez"},
                      101: {"id": 101, "username": "ana", "email": "ana@ecs.test", "fullname": "Ana Soto"},
                      102: {"id": 102, "username": "luis", "email": "luis@ecs.test", "fullname": "Luis Rojas"}}
        self.enrol: dict[tuple[int, int], list[int]] = {}      # (userid, courseid) -> roles
        self.groups: dict[int, dict] = {}
        self.members: dict[int, list[int]] = {}
        self.quizzes: dict[int, dict] = {}
        self.slots: dict[int, list[dict]] = {}                # quizid -> [{id, maxmark, categoria}]
        self.bancos: dict[int, list[dict]] = {}               # courseid -> categorías de preguntas
        self.overrides: dict[int, dict] = {}
        self.extensions: dict[tuple[int, int], int] = {}       # (assignid, userid) -> fecha
        self._next = 5000
        self._seed()

    # ---- datos semilla ----
    def _curso(self, id, nombre, short, cat, fmt, ini, fin, visible=1, theme=""):
        self.courses[id] = {"id": id, "fullname": nombre, "shortname": short, "categoryid": cat,
                            "startdate": ini, "enddate": fin, "format": fmt, "visible": visible,
                            "theme": theme, "enablecompletion": 0, "groupmode": 0, "groupmodeforce": 0,
                            "lang": "", "showgrades": 1, "showreports": 0}
        self.availability[id] = {"modules": [], "sections": []}
        self.activity_dates[id] = [ini + 86400, ini + 7 * 86400]

    def _seed(self):
        I, F = ts(2025, 3, 3), ts(2025, 7, 4, 23, 59, 59)
        self._curso(2, "Álgebra Lineal", "ALG101", 3, "topics", I, F)
        self._curso(3, "Cálculo I", "CAL101", 3, "weeks", I, F)
        self._curso(4, "Programación", "PRO101", 2, "tiles", I, F, theme="boost_union")
        self._curso(5, "Física General", "FIS101", 2, "topics", I, 0)
        self._curso(6, "Derecho Civil", "DER201", 1, "weeks", ts(2024, 3, 4), ts(2024, 7, 5))
        self._curso(7, "Marketing", "MKT301", 4, "topics", ts(2025, 8, 4), ts(2025, 12, 5), visible=0)
        self._curso(8, "Estadística", "EST202", 4, "weeks", ts(2025, 8, 4), ts(2025, 12, 5))
        self._curso(9, "Taller de Tesis", "TES900", 4, "tiles", ts(2025, 3, 3), ts(2025, 12, 5))
        d = ts(2025, 4, 1)
        # curso 2: módulo solo fecha; módulo fecha + grupo; sección con rango de fechas
        self.availability[2]["modules"] = [
            {"cmid": 21, "name": "Tarea 1", "modname": "assign", "sectionnum": 1,
             "availability": json.dumps({"op": "&", "c": [{"type": "date", "d": ">=", "t": d}],
                                         "showc": [True]}, separators=(",", ":"))},
            {"cmid": 22, "name": "Foro", "modname": "forum", "sectionnum": 1,
             "availability": json.dumps({"op": "&", "c": [{"type": "date", "d": ">=", "t": d},
                                                          {"type": "group", "id": 7}],
                                         "showc": [True, False]}, separators=(",", ":"))},
            {"cmid": 23, "name": "Lectura", "modname": "page", "sectionnum": 2, "availability": None},
        ]
        self.availability[2]["sections"] = [
            {"id": 201, "section": 1, "name": "Unidad 1",
             "availability": json.dumps({"op": "&", "c": [{"type": "date", "d": ">=", "t": d},
                                                          {"type": "date", "d": "<", "t": d + 99999}],
                                         "showc": [True, True]}, separators=(",", ":"))},
            {"id": 202, "section": 2, "name": "Unidad 2", "availability": ""},
        ]
        self.availability[3]["modules"] = [
            {"cmid": 31, "name": "Quiz", "modname": "quiz", "sectionnum": 1,
             "availability": json.dumps({"op": "|", "c": [{"type": "date", "d": ">=", "t": d},
                                                          {"type": "group", "id": 3}],
                                         "show": True}, separators=(",", ":"))},
        ]
        self.availability[8]["modules"] = [
            {"cmid": 81, "name": "Examen", "modname": "quiz", "sectionnum": 1,
             "availability": json.dumps({"op": "&", "c": [{"type": "date", "d": "<", "t": d}],
                                         "showc": [False]}, separators=(",", ":"))},
        ]

        # eventos de calendario: tarea + cuestionario (apertura/cierre) + excepción de grupo
        def ev(id, cid, mod, inst, tipo, t, grupo=0, nombre=""):
            self.events[id] = {"id": id, "courseid": cid, "modulename": mod, "instance": inst,
                               "eventtype": tipo, "timestart": t, "groupid": grupo,
                               "name": nombre or f"{mod} {inst} {tipo}"}
        ev(901, 2, "assign", 1, "due", ts(2025, 4, 10, 23, 59))
        ev(902, 2, "quiz", 2, "open", ts(2025, 4, 14, 8, 0))
        ev(903, 2, "quiz", 2, "close", ts(2025, 4, 15, 20, 0))
        ev(904, 2, "quiz", 2, "close", ts(2025, 4, 20, 20, 0), grupo=5)
        ev(905, 2, "", 0, "course", ts(2025, 4, 1))   # evento de curso: se ignora
        # matrículas, grupos, cuestionario y tarea para las acciones de personas
        self.enrol[(101, 2)] = [5]
        self.enrol[(102, 2)] = [5]
        self.groups[7] = {"id": 7, "courseid": 2, "name": "Sección A"}
        self.groups[8] = {"id": 8, "courseid": 3, "name": "Sección B"}
        self.members[7] = [101, 102]
        self.members[8] = []
        self.quizzes[2] = {"id": 2, "course": 2, "coursemodule": 24, "name": "Quiz 1",
                           "timeopen": ts(2025, 4, 14, 8, 0), "timeclose": ts(2025, 4, 15, 20, 0)}
        self.availability[2]["modules"].append(
            {"cmid": 24, "name": "Quiz 1", "modname": "quiz", "sectionnum": 2, "availability": None})

    # ---- utilidades de test ----
    def write_calls(self):
        return [c for c in self.calls if c[0] in WRITE_FUNCS]

    def calls_of(self, wsfunction: str):
        return [c for c in self.calls if c[0] == wsfunction]

    def snapshot(self):
        return copy.deepcopy((self.courses, self.availability, self.activity_dates, self.events))

    def install(self, router, base_url: str):
        router.post(base_url.rstrip("/") + "/webservice/rest/server.php").mock(
            side_effect=self._handle)

    # ---- despacho ----
    def _handle(self, request: httpx.Request) -> httpx.Response:
        params = unflatten(parse_qsl(request.content.decode(), keep_blank_values=True))
        fn = params.pop("wsfunction")
        params.pop("wstoken", None)
        params.pop("moodlewsrestformat", None)
        self.calls.append((fn, params))
        cid = self._courseid(fn, params)
        code = self.fail_on.get((fn, cid))
        if code:
            return httpx.Response(200, json={"exception": "moodle_exception", "errorcode": code,
                                             "message": f"fallo simulado {code}"})
        handler = getattr(self, "ws_" + fn, None)
        if handler is None:
            return httpx.Response(200, json={"exception": "webservice_access_exception",
                                             "errorcode": "accessexception",
                                             "message": f"función {fn} no disponible"})
        return httpx.Response(200, json=handler(params))

    @staticmethod
    def _courseid(fn, p):
        try:
            if "courseid" in p:
                return int(p["courseid"])
            if "courses" in p:
                return int(p["courses"][0]["id"])
            if fn == "core_course_get_courses_by_field":
                return int(p["value"])
        except (KeyError, ValueError, IndexError, TypeError):
            pass
        return -1

    # ---- funciones ----
    def ws_core_webservice_get_site_info(self, p):
        fns = [{"name": "core_course_get_courses"}]
        if self.plugin:
            fns += [{"name": n} for n in PLUGIN_FUNCS]
        return {"sitename": "Campus Fake", "username": "gestor", "fullname": "Gestor Masivo",
                "release": "4.3.2 (Build: 20240101)", "version": "2023100900", "functions": fns}

    def ws_core_course_get_categories(self, p):
        return list(self.categories.values())

    def ws_core_course_get_courses(self, p):
        return [{k: v for k, v in c.items() if k != "theme"} for c in self.courses.values()]

    def ws_core_course_get_courses_by_field(self, p):
        campo, valor = p.get("field", "id"), str(p["value"])
        if campo == "shortname":
            cs = [c for c in self.courses.values() if c["shortname"] == valor]
        elif campo == "category":
            cs = [c for c in self.courses.values() if c["categoryid"] == int(valor)]
        elif campo == "ids":
            ids = [int(x) for x in valor.split(",") if x]
            cs = [self.courses[i] for i in ids if i in self.courses]
        else:
            cs = [self.courses[int(valor)]] if int(valor) in self.courses else []
        return {"courses": [dict(c) for c in cs], "warnings": []}

    def ws_core_calendar_get_calendar_events(self, p):
        cids = {int(x) for x in p.get("events", {}).get("courseids", [])}
        return {"events": [dict(e) for e in self.events.values() if e["courseid"] in cids],
                "warnings": []}

    def ws_core_calendar_update_event_start_day(self, p):
        e = self.events[int(p["eventid"])]
        dia = datetime.fromtimestamp(int(p["daytimestamp"]), TZ).date()
        hora = datetime.fromtimestamp(e["timestart"], TZ)
        nuevo = int(datetime.combine(dia, hora.timetz()).timestamp())
        if e["modulename"] == "quiz" and not e["groupid"]:
            otros = {x["eventtype"]: x["timestart"] for x in self.events.values()
                     if x["instance"] == e["instance"] and x["modulename"] == "quiz"
                     and not x["groupid"] and x["id"] != e["id"]}
            if (e["eventtype"] == "open" and "close" in otros and nuevo >= otros["close"]) or                     (e["eventtype"] == "close" and "open" in otros and nuevo <= otros["open"]):
                return {"exception": "moodle_exception", "errorcode": "invalidtimestart",
                        "message": "La apertura debe ser anterior al cierre"}
        e["timestart"] = nuevo
        return {"event": dict(e)}

    def _id(self):
        self._next += 1
        return self._next

    @staticmethod
    def _error(code, msg):
        return {"exception": "moodle_exception", "errorcode": code, "message": msg}

    # contenidos: secciones + actividades (con fecha de entrega de la tarea 21)
    def ws_core_course_get_contents(self, p):
        cid = int(p["courseid"])
        a = self.availability[cid]
        secs = {0: {"id": cid * 100, "section": 0, "name": "General", "availability": None, "visible": 1}}
        for sct in a["sections"]:
            secs[sct["section"]] = {"id": sct["id"], "section": sct["section"], "name": sct["name"],
                                    "availability": sct["availability"], "visible": 1}
        out = {k: {**v, "modules": []} for k, v in secs.items()}
        for m in a["modules"]:
            inst = {21: 1, 24: 2}.get(m["cmid"], m["cmid"])
            dates = []
            if m["modname"] == "assign" and inst == 1:
                dates = [{"label": "Cierre:", "timestamp": self.events[901]["timestart"], "dataid": "duedate"}]
            out.setdefault(m["sectionnum"], {"id": cid * 100 + m["sectionnum"], "section": m["sectionnum"],
                                             "name": "", "availability": None, "visible": 1, "modules": []})
            out[m["sectionnum"]]["modules"].append({
                "id": m["cmid"], "name": m["name"], "modname": m["modname"], "instance": inst,
                "visible": self.cm_visible.get(m["cmid"], 1), "availability": m["availability"],
                "dates": dates})
        return [out[k] for k in sorted(out)]

    def ws_core_course_delete_modules(self, p):
        ids = {int(x) for x in p.get("cmids", [])}
        for a in self.availability.values():
            a["modules"] = [m for m in a["modules"] if m["cmid"] not in ids]
        return None

    def _mods_de(self, p, modname):
        ids = {int(x) for x in p.get("courseids", [])}
        return [(cid, m) for cid in ids for m in self.availability.get(cid, {}).get("modules", [])
                if m["modname"] == modname]

    def ws_mod_scorm_get_scorms_by_courses(self, p):
        return {"scorms": [{"coursemodule": m["cmid"], "course": cid, "name": m["name"],
                            "reference": m.get("reference")} for cid, m in self._mods_de(p, "scorm")]}

    def ws_mod_resource_get_resources_by_courses(self, p):
        return {"resources": [{"coursemodule": m["cmid"], "course": cid, "name": m["name"],
                               "contentfiles": [{"filename": m.get("archivo"), "filesize": m.get("tamano"),
                                                 "timemodified": m.get("tmod", 0)}]}
                              for cid, m in self._mods_de(p, "resource")]}

    def _comp(self, cid):
        return {"id": cid, "shortname": self.competencias[cid], "ruleoutcome": 0}

    def ws_core_competency_list_course_competencies(self, p):
        return [{"competency": self._comp(x["competencyid"]),
                 "coursecompetency": {**x, "courseid": int(p["id"])}}
                for x in self.course_comp.get(int(p["id"]), [])]

    def ws_core_competency_list_course_module_competencies(self, p):
        return [{"competency": self._comp(x["competencyid"]),
                 "coursemodulecompetency": {**x, "cmid": int(p["cmid"])}}
                for x in self.cm_comp.get(int(p["cmid"]), [])]

    def ws_core_competency_add_competency_to_course(self, p):
        lst = self.course_comp.setdefault(int(p["courseid"]), [])
        cid = int(p["competencyid"])
        if not any(x["competencyid"] == cid for x in lst):
            lst.append({"id": self._id(), "competencyid": cid, "ruleoutcome": 0})
        return True

    def ws_core_competency_set_course_competency_ruleoutcome(self, p):
        for lst in self.course_comp.values():
            for x in lst:
                if x["id"] == int(p["coursecompetencyid"]):
                    x["ruleoutcome"] = int(p["ruleoutcome"])
        return True

    def ws_core_course_import_course(self, p):
        """Importar: copia secciones y actividades de importfrom en importto."""
        src, dst = int(p["importfrom"]), int(p["importto"])
        if src not in self.courses or dst not in self.courses:
            return self._error("invalidrecord", "Curso inexistente")
        a_src, a_dst = self.availability[src], self.availability[dst]
        mods = [{**m, "cmid": self._id()} for m in a_src["modules"]]
        secs = [{**s, "id": self._id()} for s in a_src["sections"]]
        if int(p.get("deletecontent", 0)):
            a_dst["modules"], a_dst["sections"] = mods, secs
        else:
            a_dst["modules"] += mods
            existentes = {s["section"] for s in a_dst["sections"]}
            a_dst["sections"] += [s for s in secs if s["section"] not in existentes]
        return None

    def ws_core_courseformat_get_state(self, p):
        cid = int(p["courseid"])
        secs = [{"id": str(s["id"]), "number": s["section"], "title": s["name"],
                 "hasrestrictions": bool(s["availability"] and s["availability"] not in ("", "null"))}
                for s in self.availability[cid]["sections"]]
        return json.dumps({"course": {"id": cid}, "section": secs, "cm": []})

    def ws_core_courseformat_update_course(self, p):
        cid, accion = int(p["courseid"]), p["action"]
        ids = [int(i) for i in p.get("ids", [])]
        if accion == "cm_move":
            destino = int(p["targetsectionid"])
            secs = {cid * 100: 0, **{s["id"]: s["section"] for s in self.availability[cid]["sections"]}}
            for m in self.availability[cid]["modules"]:
                if m["cmid"] in ids:
                    m["sectionnum"] = secs[destino]
            return "[]"
        if accion == "section_delete":
            self.secciones_borradas = getattr(self, "secciones_borradas", []) + ids
            self.availability[cid]["sections"] = [s for s in self.availability[cid]["sections"]
                                                  if s["id"] not in ids]
            return "[]"
        vis = {"cm_hide": 0, "cm_show": 1}[accion]
        for i in p.get("ids", []):
            self.cm_visible[int(i)] = vis
        return "[]"

    def ws_core_user_get_users_by_field(self, p):
        campo, vals = p["field"], [str(v) for v in p.get("values", [])]
        return [dict(u) for u in self.users.values() if str(u[campo]) in vals]

    def ws_core_user_get_course_user_profiles(self, p):
        out = []
        for it in p["userlist"]:
            uid, cid = int(it["userid"]), int(it["courseid"])
            u = dict(self.users[uid])
            cursos = [c for (x, c) in self.enrol if x == uid]
            u["enrolledcourses"] = [{"id": c} for c in cursos]
            if (uid, cid) in self.enrol:
                u["roles"] = [{"roleid": r, "shortname": str(r)} for r in self.enrol[(uid, cid)]]
            out.append(u)
        return out

    def ws_enrol_manual_enrol_users(self, p):
        for e in p["enrolments"]:
            k = (int(e["userid"]), int(e["courseid"]))
            roles = self.enrol.setdefault(k, [])
            if int(e["roleid"]) not in roles:
                roles.append(int(e["roleid"]))
        return None

    def ws_enrol_manual_unenrol_users(self, p):
        for e in p["enrolments"]:
            self.enrol.pop((int(e["userid"]), int(e["courseid"])), None)
        return None

    def ws_core_role_unassign_roles(self, p):
        for u in p["unassignments"]:
            k = (int(u["userid"]), int(u["instanceid"]))
            if k in self.enrol and int(u["roleid"]) in self.enrol[k]:
                self.enrol[k].remove(int(u["roleid"]))
        return None

    def ws_core_group_get_course_groups(self, p):
        return [dict(g) for g in self.groups.values() if g["courseid"] == int(p["courseid"])]

    def ws_core_group_create_groups(self, p):
        out = []
        for g in p["groups"]:
            if any(x["courseid"] == int(g["courseid"]) and x["name"] == g["name"] for x in self.groups.values()):
                return self._error("groupnameexists", "Ya existe un grupo con ese nombre")
            gid = self._id()
            self.groups[gid] = {"id": gid, "courseid": int(g["courseid"]), "name": g["name"]}
            self.members[gid] = []
            out.append(dict(self.groups[gid]))
        return out

    def ws_core_group_delete_groups(self, p):
        for gid in p["groupids"]:
            self.groups.pop(int(gid), None)
        return None

    def ws_core_group_get_group_members(self, p):
        return [{"groupid": int(g), "userids": self.members.get(int(g), [])} for g in p["groupids"]]

    def ws_mod_url_get_urls_by_courses(self, p):
        return {"urls": [{"coursemodule": m["cmid"], "course": cid, "name": m["name"],
                          "externalurl": m.get("externalurl")} for cid, m in self._mods_de(p, "url")]}

    def ws_mod_quiz_add_random_questions(self, p):
        cmid = int(p["cmid"])
        q = next(x for x in self.quizzes.values() if x["coursemodule"] == cmid)
        f = json.loads(p["filtercondition"])
        cat = int(f["filter"]["category"]["values"][0])
        for _ in range(int(p["randomcount"])):
            self.slots[q["id"]].append({"id": self._id(), "maxmark": 1.0, "categoria": cat})
        return {"message": ""}

    def ws_mod_quiz_get_edit_grading_page_data(self, p):
        sl = self.slots[int(p["quizid"])]
        return json.dumps({"sections": [{"slots": [{"id": str(x["id"]), "maxmark": f"{x['maxmark']:.2f}".replace(".", ",")}
                                                   for x in sl]}]})

    def ws_mod_quiz_update_slots(self, p):
        cambios = {int(x["id"]): float(x["maxmark"]) for x in p["slots"]}
        for x in self.slots[int(p["quizid"])]:
            if x["id"] in cambios:
                x["maxmark"] = cambios[x["id"]]
        return {"warnings": []}

    def ws_mod_quiz_get_quizzes_by_courses(self, p):
        cids = {int(c) for c in p.get("courseids", [])}
        return {"quizzes": [dict(q) for q in self.quizzes.values() if q["course"] in cids], "warnings": []}

    def ws_mod_quiz_get_overrides(self, p):
        q = int(p["quizid"])
        return {"overrides": [dict(o) for o in self.overrides.values() if o["quiz"] == q]}

    def ws_mod_quiz_save_overrides(self, p):
        d = p["data"]
        q = int(d["quizid"])
        ids = []
        for o in d["overrides"]:
            oid = int(o["id"]) if o.get("id") else self._id()
            base = self.overrides.get(oid, {"id": oid, "quiz": q, "groupid": None, "userid": None,
                                             "timeopen": None, "timeclose": None, "timelimit": None,
                                             "attempts": None, "password": None})
            for k in ("groupid", "timeopen", "timeclose", "timelimit", "attempts"):
                if k in o:
                    base[k] = int(o[k])
            self.overrides[oid] = base
            ids.append(oid)
        return {"ids": ids}

    def ws_mod_quiz_delete_overrides(self, p):
        for i in p["data"]["ids"]:
            self.overrides.pop(int(i), None)
        return {"ids": [int(i) for i in p["data"]["ids"]]}

    def ws_mod_assign_get_user_flags(self, p):
        out = []
        for a in p["assignmentids"]:
            aid = int(a)
            flags = [{"userid": u, "extensionduedate": f} for (x, u), f in self.extensions.items() if x == aid]
            out.append({"assignmentid": aid, "userflags": flags})
        return {"assignments": out, "warnings": []}

    def ws_mod_assign_save_user_extensions(self, p):
        aid = int(p["assignmentid"])
        res = []
        for u, f in zip(p["userids"], p["dates"]):
            self.extensions[(aid, int(u))] = int(f)
            res.append({"userid": int(u), "success": True})
        return res

    def ws_core_course_update_courses(self, p):
        warnings = []
        for u in p["courses"]:
            c = self.courses[int(u["id"])]
            if int(u["id"]) in self.warnings_on:
                warnings.append({"item": "course", "itemid": int(u["id"]), "warningcode": "x",
                                 "message": self.warnings_on[int(u["id"])]})
                continue
            if "shortname" in u and any(x["shortname"] == u["shortname"] and x["id"] != c["id"]
                                        for x in self.courses.values()):
                return self._error("shortnametaken", f"El nombre corto ({u['shortname']}) ya se ha utilizado")
            for k in ("startdate", "enddate", "visible", "categoryid", "enablecompletion", "groupmode",
                      "groupmodeforce", "showgrades", "showreports"):
                if k in u:
                    c[k] = int(u[k])
            for k in ("fullname", "shortname", "lang"):
                if k in u:
                    c[k] = u[k]
            if "format" in u:
                c["format"] = u["format"]
            if "forcetheme" in u and self.allowcoursethemes:
                c["theme"] = u["forcetheme"]
            if "courseformatoptions" in u:
                c.setdefault("_options", {}).update(
                    {o["name"]: o["value"] for o in u["courseformatoptions"]})
        return {"warnings": warnings}

    def ws_local_masivo_get_course_availability(self, p):
        return copy.deepcopy(self.availability[int(p["courseid"])])

    def ws_local_masivo_update_availability(self, p):
        a = self.availability[int(p["courseid"])]
        n = 0
        for it in p["items"]:
            lista = a["modules"] if it["type"] == "module" else a["sections"]
            clave = "cmid" if it["type"] == "module" else "id"
            for x in lista:
                if x[clave] == int(it["id"]):
                    x["availability"] = it["availability"] or None
                    n += 1
        return {"updated": n, "warnings": []}

    def ws_local_masivo_shift_course_dates(self, p):
        c = self.courses[int(p["courseid"])]
        ini, fin = int(p["startdate"]), int(p["enddate"])
        shift = ini - c["startdate"]
        self.activity_dates[c["id"]] = [d + shift for d in self.activity_dates[c["id"]]]
        c["startdate"], c["enddate"] = ini, fin
        return {"timeshift": shift, "status": []}
