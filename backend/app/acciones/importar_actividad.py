"""Importar una evaluación desde el aula normal a su aula RAP.

Para cada aula seleccionada (nombre corto con sufijo, p. ej. ESP175RAP):
1. Busca el aula normal quitando el sufijo (ESP175).
2. En el aula normal busca la evaluación cuyo nombre contenga un texto («recuperativ»).
3. La importa con el asistente «Reutilizar curso → Importar» de Moodle, marcando solo esa
   actividad (no hay función de API para importar una actividad suelta).
4. La renombra («Examen») y le copia la descripción de la actividad plantilla del aula RAP
   («Examen - Asignatura RAP»), y la deja en el mismo mosaico que la plantilla.
5. Le vincula las mismas competencias que tiene la evaluación en el aula normal: primero las
   agrega al aula RAP por API (con la regla del curso de origen) y luego las marca en la
   configuración de la actividad (no hay función de API para vincularlas a una actividad).
6. Elimina la plantilla.

Si el aula ya tiene su «Examen», solo completa lo que falte (competencias, borrar la plantilla).
Usa la sesión web para el asistente y el formulario; la API para leer y mover. No se revierte.
"""
import time
from typing import ClassVar, Literal

from pydantic import BaseModel, Field

from ..filtros.evaluador import normalizar
from ..moodle import api
from ..moodle.navegador import get_navegador
from .base import Accion
from .opciones_importar import OpcionesImportar, opciones_actividad

TIPOS = {"quiz": "Cuestionario", "assign": "Tarea"}
REGLAS = {0: "no hacer nada", 1: "adjuntar evidencia", 2: "enviar a revisión", 3: "completar la competencia"}


def _mods(contents: list[dict]) -> list[dict]:
    return [{**m, "_seccion": s["id"], "_secnum": s.get("section"), "_secnombre": s.get("name", "")}
            for s in contents for m in s.get("modules", [])]


class ParamsImportarActividad(BaseModel):
    sufijo: str = Field("RAP", min_length=1)
    buscar: str = Field("recuperativ", min_length=2)      # texto en el nombre (aula normal)
    tipos: list[Literal["quiz", "assign"]] = ["quiz", "assign"]
    nombre_nuevo: str = Field("Examen", min_length=1)
    plantilla: str | None = "Examen - Asignatura RAP"      # actividad del aula RAP
    copiar_descripcion: bool = True
    mover_a_plantilla: bool = True
    eliminar_plantilla: bool = True        # al final, borra la actividad plantilla
    competencias: bool = True              # vincular las competencias de la evaluación original
    importar: OpcionesImportar = Field(default_factory=opciones_actividad)   # «Importar configuraciones»


class AccionImportarActividad(Accion):
    nombre = "importar_actividad"
    descripcion = ("Importar una evaluación del aula normal a su aula RAP, renombrarla, darle la "
                   "descripción RAP y vincularle sus competencias.")
    requiere_navegador: ClassVar[bool] = True
    reversible: ClassVar[bool] = False
    max_concurrencia: ClassVar[int] = 1
    Params = ParamsImportarActividad
    espera_maxima: ClassVar[float] = 600      # segundos esperando que la importación aparezca
    pausa: ClassVar[float] = 5

    def preparar(self, client, p: ParamsImportarActividad):
        if not p.importar.actividades:
            raise ValueError("Marca «Incluir actividades y recursos»: sin eso no se importa la evaluación")
        if "quiz" in p.tipos and not p.importar.banco_preguntas:
            raise ValueError("Marca «Incluir banco de preguntas»: sin eso el cuestionario llega sin preguntas")
        if not get_navegador().sesion_activa():
            raise ValueError("Conecta la sesión web («Conectar» en el panel lateral): la importación "
                             "y la descripción se hacen desde Moodle con tu sesión.")
        return p

    def leer_estado(self, client, curso):
        raise NotImplementedError("Usa leer() con los parámetros")

    # ------------------------------------------------------------------ lectura
    def leer(self, client, curso, p: ParamsImportarActividad) -> dict:
        short = api.get_course_raw(client, curso.id).get("shortname", "")
        if not short.casefold().endswith(p.sufijo.casefold()) or len(short) <= len(p.sufijo):
            raise ValueError(f"El nombre corto «{short}» no termina en «{p.sufijo}»")
        base = short[:-len(p.sufijo)]
        origen = api.curso_por_shortname(client, base)
        if not origen:
            raise LookupError(f"No existe el aula normal «{base}»")
        buscar = normalizar(p.buscar)
        cand = [m for m in _mods(api.get_contents(client, origen["id"]))
                if m.get("modname") in p.tipos and buscar in normalizar(m.get("name", ""))]
        if not cand:
            raise LookupError(f"El aula normal «{base}» no tiene una evaluación que contenga «{p.buscar}»")
        if len(cand) > 1:
            raise ValueError(f"El aula normal «{base}» tiene {len(cand)} evaluaciones que contienen "
                             f"«{p.buscar}»: " + ", ".join(f"«{m['name']}»" for m in cand))
        src = cand[0]
        dst = api.get_contents(client, curso.id)
        mods = _mods(dst)
        nuevo = normalizar(p.nombre_nuevo)
        ex = next((m for m in mods if m.get("modname") == src["modname"]
                   and normalizar(m.get("name", "")).strip() == nuevo), None)
        plant = None
        if p.plantilla:
            pl = normalizar(p.plantilla)
            plant = next((m for m in mods if pl in normalizar(m.get("name", ""))
                          and (not ex or m["id"] != ex["id"])), None)
        comp = self._leer_competencias(client, origen["id"], curso.id, src["id"], ex) if p.competencias else None
        intro = None
        if plant and p.copiar_descripcion and not ex:
            v = get_navegador().leer_campos(int(plant["id"]),
                                            ["introeditor[text]", "introeditor[format]"])
            intro = {"text": v.get("introeditor[text]") or "", "format": v.get("introeditor[format]") or "1"}
        return {
            "examen": {"nombre": ex["name"], "seccion": ex["_seccion"]} if ex else None,
            "plantilla": plant["name"] if plant else None,
            **({"competencias": comp["actual"]} if comp else {}),
            "_comp": comp,
            "_examen_cmid": ex["id"] if ex else None,
            "_curso": short,
            "_origen": {"curso": base, "courseid": origen["id"], "cmid": src["id"], "nombre": src["name"],
                        "modname": src["modname"], "seccion": src["_seccion"]},
            "_plantilla": {"cmid": plant["id"], "nombre": plant["name"], "seccion": plant["_seccion"],
                           "secnombre": plant["_secnombre"]} if plant else None,
            "_intro": intro,
            "_cms": [m["id"] for m in mods],
            "_secciones": [s["id"] for s in dst],
        }

    def _leer_competencias(self, client, origen_id: int, curso_id: int, src_cmid: int, ex) -> dict:
        objetivo = api.competencias_actividad(client, src_cmid)
        if objetivo:
            regla_origen = {x["competencyid"]: x["ruleoutcome"] for x in api.competencias_curso(client, origen_id)}
            for x in objetivo:
                x["regla_curso"] = regla_origen.get(x["competencyid"], 0)
        en_curso = {str(x["competencyid"]): x["coursecompetencyid"]
                    for x in api.competencias_curso(client, curso_id)}
        actual_l = api.competencias_actividad(client, int(ex["id"])) if ex else []
        actual = {x["shortname"]: x["ruleoutcome"] for x in actual_l}
        if ex and any(actual.get(x["shortname"]) != x["ruleoutcome"] for x in objetivo):
            # comprobar ya en la vista previa que el formulario permite vincularlas
            v = get_navegador().leer_campos(int(ex["id"]), ["competencies[]", "competency_rule"])
            if v.get("competencies[]") is None:
                raise ValueError(f"La configuración de «{ex['name']}» no tiene la sección Competencias")
        return {"objetivo": objetivo, "en_curso": en_curso, "actual": actual,
                "actual_ids": [x["competencyid"] for x in actual_l]}

    # ------------------------------------------------------------------ plan
    @staticmethod
    def _plan_competencias(estado, p, adv: list) -> tuple[str | None, dict | None, int]:
        """(paso del detalle, competencias después, regla), o (None, None, 0) si no hay que tocar."""
        comp = estado.get("_comp")
        if not p.competencias or not comp:
            return None, None, 0
        obj = comp["objetivo"]
        if not obj:
            adv.append(f"«{estado['_origen']['nombre']}» no tiene competencias vinculadas en "
                       f"{estado['_origen']['curso']}")
            return None, None, 0
        reglas = [x["ruleoutcome"] for x in obj]
        regla = max(sorted(set(reglas)), key=reglas.count)
        if len(set(reglas)) > 1:
            adv.append("Las competencias del original tienen reglas distintas y Moodle usa una sola por "
                       f"actividad: se deja «{REGLAS.get(regla, regla)}»")
        actual = comp["actual"] if estado["examen"] else {}
        if not any(actual.get(x["shortname"]) != regla for x in obj):
            return None, None, 0
        despues = {sn: regla for sn in sorted(set(actual) | {x["shortname"] for x in obj})}
        nombres = ", ".join(x["shortname"] for x in obj)
        return f"vincular las competencias {nombres} ({REGLAS.get(regla, regla)})", despues, regla

    def calcular(self, estado, p: ParamsImportarActividad, curso):
        o, pl = estado["_origen"], estado["_plantilla"]
        adv: list[str] = []
        paso_comp, comp_despues, regla = self._plan_competencias(estado, p, adv)
        if estado["examen"]:          # ya importada antes: solo completar lo que falte
            pasos, despues = [], {**estado, "_regla": regla}
            if paso_comp:
                pasos.append(paso_comp)
                despues["competencias"] = comp_despues
            if pl and p.eliminar_plantilla:
                pasos.append(f"eliminar «{pl['nombre']}»")
                despues["plantilla"] = None
            if not pasos:
                return dict(estado), adv + [f"Ya tiene «{estado['examen']['nombre']}»; no se importa de nuevo"]
            despues["_detalle"] = [{"texto": f"ya tiene «{estado['examen']['nombre']}»: " + ", ".join(pasos)}]
            return despues, adv
        seccion = pl["seccion"] if (pl and p.mover_a_plantilla) else None
        pasos = [f"importar {TIPOS[o['modname']].lower()} «{o['nombre']}» desde {o['curso']} (#{o['courseid']})",
                 f"renombrarla a «{p.nombre_nuevo}»"]
        if p.plantilla and not pl:
            adv.append(f"No hay una actividad «{p.plantilla}» en el aula: no se cambia la descripción "
                       "ni el mosaico")
        if pl and p.copiar_descripcion:
            if estado["_intro"] and estado["_intro"]["text"].strip():
                pasos.append(f"copiar la descripción de «{pl['nombre']}»")
            else:
                adv.append(f"«{pl['nombre']}» no tiene descripción: se deja la original")
        if paso_comp:
            pasos.append(paso_comp)
        if seccion:
            pasos.append(f"dejarla en el mosaico «{pl['secnombre']}»")
        if pl and p.eliminar_plantilla:
            pasos.append(f"y eliminar «{pl['nombre']}»")
        despues = {**estado, "examen": {"nombre": p.nombre_nuevo, "seccion": seccion},
                   "plantilla": None if (pl and p.eliminar_plantilla) else estado["plantilla"],
                   "_regla": regla, "_detalle": [{"texto": ", ".join(pasos)}]}
        if comp_despues is not None:
            despues["competencias"] = comp_despues
        return despues, adv

    # ------------------------------------------------------------------ aplicar
    def _esperar_nueva(self, client, courseid: int, previos: set, modname: str, nombre: str):
        fin = time.monotonic() + self.espera_maxima
        while True:
            contents = api.get_contents(client, courseid)
            nuevos = [m for m in _mods(contents) if m["id"] not in previos and m.get("modname") == modname]
            if nuevos:
                exacto = [m for m in nuevos if m.get("name") == nombre]
                return (exacto or nuevos)[0], contents
            if time.monotonic() > fin:
                raise RuntimeError("La importación no dejó la actividad en el aula; revisa el aula en Moodle")
            time.sleep(self.pausa)

    def aplicar(self, client, curso, antes, despues, p: ParamsImportarActividad):
        notas: list[str] = []
        cmid = antes.get("_examen_cmid")
        if not antes["examen"]:
            n, cmid = self._importar(client, curso, antes, despues, p)
            notas += n
        if despues.get("competencias") is not None and despues["competencias"] != antes.get("competencias"):
            self._vincular(client, curso, int(cmid), antes, despues)
        pl = antes["_plantilla"]
        if pl and despues.get("plantilla") is None and antes.get("plantilla"):
            # solo se llega aquí si el «Examen» quedó listo (cualquier error anterior corta)
            api.borrar_actividades(client, [int(pl["cmid"])])
        return " ".join(notas) or None

    def _vincular(self, client, curso, cmid: int, antes, despues) -> None:
        """Agrega al aula las competencias que falten (con la regla del curso de origen) y las
        marca en la configuración de la actividad."""
        comp = antes["_comp"]
        nuevas = [x for x in comp["objetivo"] if str(x["competencyid"]) not in comp["en_curso"]]
        for x in nuevas:
            api.agregar_competencia_curso(client, curso.id, x["competencyid"])
        if nuevas:
            en_curso = {x["competencyid"]: x for x in api.competencias_curso(client, curso.id)}
            for x in nuevas:
                cc = en_curso.get(x["competencyid"])
                if cc is None:
                    raise RuntimeError(f"Moodle no agregó la competencia {x['shortname']} al aula")
                if cc["ruleoutcome"] != x["regla_curso"]:
                    api.regla_competencia_curso(client, cc["coursecompetencyid"], x["regla_curso"])
        previas = comp["actual_ids"] if antes["examen"] else []
        ids = list(dict.fromkeys([*previas, *(x["competencyid"] for x in comp["objetivo"])]))
        get_navegador().editar_campos(cmid, {"competencies[]": [str(i) for i in ids],
                                             "competency_rule": str(despues.get("_regla", 0))})

    def _importar(self, client, curso, antes, despues, p: ParamsImportarActividad) -> tuple[list[str], int]:
        nav, o, pl = get_navegador(), antes["_origen"], antes["_plantilla"]
        nav.importar_actividades(curso.id, o["courseid"], [o["cmid"]], [o["seccion"]], p.importar.casillas())
        cm, contents = self._esperar_nueva(client, curso.id, set(antes["_cms"]), o["modname"], o["nombre"])
        cambios = {"name": p.nombre_nuevo}
        intro = antes.get("_intro")
        if pl and p.copiar_descripcion and intro and intro["text"].strip():
            cambios["introeditor[text]"] = intro["text"]
            cambios["introeditor[format]"] = intro["format"]
        nav.editar_campos(int(cm["id"]), cambios)
        notas = []
        destino = despues["examen"]["seccion"]
        if destino and cm["_seccion"] != destino:
            api.mover_actividad(client, curso.id, int(cm["id"]), destino)
        # secciones que creó la importación y quedaron vacías tras mover la actividad
        vacias = [s["id"] for s in api.get_contents(client, curso.id)
                  if s["id"] not in set(antes["_secciones"]) and not s.get("modules")]
        if vacias:
            try:
                api.update_course_state(client, curso.id, "section_delete", vacias)
            except Exception as e:
                notas.append(f"Quedaron {len(vacias)} sección(es) vacía(s) nuevas que no se pudieron borrar: {e}")
        return notas, int(cm["id"])

    def coincide(self, esperado, real):
        e, r = esperado.get("examen"), real.get("examen")
        ce = esperado.get("competencias")
        if ce and any((real.get("competencias") or {}).get(k) != v for k, v in ce.items()):
            return False
        if "plantilla" in esperado and esperado["plantilla"] is None and real.get("plantilla"):
            return False
        if not e:
            return True
        return bool(r) and normalizar(r["nombre"]).strip() == normalizar(e["nombre"]).strip() and \
            (e.get("seccion") is None or r["seccion"] == e["seccion"])
