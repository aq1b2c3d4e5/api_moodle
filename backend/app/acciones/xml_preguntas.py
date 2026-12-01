"""Lectura de archivos de Office sin dependencias y conversión de la plantilla institucional de
preguntas (Excel/ODS) a Moodle XML.

La conversión replica las reglas del «Conversor Moodle XML» del equipo (plantilla en ficha
vertical: «Datos generales de pregunta», «Código», «Enunciado», «Correcta/Incorrecta»...):
mismos tipos de pregunta, nombre = código de la pregunta, puntaje 1, alternativas mezcladas.
"""
import re
import unicodedata
import zipfile
from xml.etree import ElementTree as ET

# ---------------------------------------------------------------- utilidades de texto
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
S = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
PR = "{http://schemas.openxmlformats.org/package/2006/relationships}"
OT = "{urn:oasis:names:tc:opendocument:xmlns:table:1.0}"
OX = "{urn:oasis:names:tc:opendocument:xmlns:text:1.0}"


def norm(s) -> str:
    """Minúsculas, sin tildes, espacios simples y sin puntos finales (como el conversor)."""
    s = unicodedata.normalize("NFD", str(s or "").lower())
    s = "".join(c for c in s if not unicodedata.combining(c))
    s = re.sub(r"\s+", " ", s)
    return re.sub(r"[.\s]+$", "", s).strip()


def esc(s) -> str:
    return str("" if s is None else s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def cdata(s: str) -> str:
    return "<![CDATA[" + str(s).replace("]]>", "]]]]><![CDATA[>") + "]]>"


def html_p(s: str) -> str:
    return "<p>" + esc(s).replace("\n", "<br>") + "</p>"


def rich(s) -> str:
    return cdata(html_p(str(s).strip())) if s and str(s).strip() else ""


# ---------------------------------------------------------------- lectores
def _celda_texto(v) -> str:
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return str(v)


def leer_xlsx(ruta: str) -> list[tuple[str, list[list[str]]]]:
    """[(nombre de hoja, filas)] en el orden del libro; cada fila es una lista por columna."""
    z = zipfile.ZipFile(ruta)
    ss: list[str] = []
    if "xl/sharedStrings.xml" in z.namelist():
        for si in ET.fromstring(z.read("xl/sharedStrings.xml")).iter(S + "si"):
            ss.append("".join(t.text or "" for t in si.iter(S + "t")))
    wb = ET.fromstring(z.read("xl/workbook.xml"))
    rels = {r.get("Id"): r.get("Target") for r in ET.fromstring(z.read("xl/_rels/workbook.xml.rels")).iter(PR + "Relationship")}
    out = []
    for sh in wb.iter(S + "sheet"):
        destino = rels.get(sh.get(R + "id"), "")
        ruta_h = destino.lstrip("/") if destino.startswith("/") else "xl/" + destino
        if ruta_h not in z.namelist():
            continue
        filas: list[list[str]] = []
        for row in ET.fromstring(z.read(ruta_h)).iter(S + "row"):
            fila: list[str] = []
            for c in row.iter(S + "c"):
                ref = re.match(r"([A-Z]+)", c.get("r") or "")
                col = 0
                if ref:
                    for ch in ref.group(1):
                        col = col * 26 + ord(ch) - 64
                    col -= 1
                else:
                    col = len(fila)
                v, isv, val = c.find(S + "v"), c.find(S + "is"), ""
                if v is not None and v.text is not None:
                    if c.get("t") == "s":
                        val = ss[int(v.text)]
                    elif c.get("t") in ("str", "b", "e"):
                        val = v.text
                    else:
                        try:
                            val = _celda_texto(float(v.text))
                        except ValueError:
                            val = v.text
                elif isv is not None:
                    val = "".join(t.text or "" for t in isv.iter(S + "t"))
                while len(fila) <= col:
                    fila.append("")
                fila[col] = val
            n = int(row.get("r") or len(filas) + 1)
            while len(filas) < n - 1:
                filas.append([])
            filas.append(fila)
        out.append((sh.get("name") or "", filas))
    return out


def leer_ods(ruta: str) -> list[tuple[str, list[list[str]]]]:
    z = zipfile.ZipFile(ruta)
    root = ET.fromstring(z.read("content.xml"))
    out = []
    for t in root.iter(OT + "table"):
        filas: list[list[str]] = []
        for row in t.iter(OT + "table-row"):
            fila: list[str] = []
            for c in row:
                if c.tag not in (OT + "table-cell", OT + "covered-table-cell"):
                    continue
                rep = int(c.get(OT + "number-columns-repeated") or 1)
                texto = "\n".join("".join(p.itertext()) for p in c.iter(OX + "p"))
                fila += [texto] * (min(rep, 30) if not texto else rep)
            while fila and not fila[-1]:
                fila.pop()
            rep_f = int(row.get(OT + "number-rows-repeated") or 1)
            filas += [fila] * (1 if not fila else min(rep_f, 50))
        out.append((t.get(OT + "name") or "", filas))
    return out


def leer_hojas(ruta: str):
    return leer_ods(ruta) if ruta.lower().endswith(".ods") else leer_xlsx(ruta)


def _docx(ruta: str):
    z = zipfile.ZipFile(ruta)
    root = ET.fromstring(z.read("word/document.xml"))
    links = {}
    if "word/_rels/document.xml.rels" in z.namelist():
        links = {r.get("Id"): r.get("Target") for r in
                 ET.fromstring(z.read("word/_rels/document.xml.rels")).iter(PR + "Relationship")
                 if (r.get("TargetMode") or "") == "External"}
    return root, links


def _texto_p(p) -> str:
    partes = []
    for el in p.iter():
        if el.tag == W + "t":
            partes.append(el.text or "")
        elif el.tag in (W + "br", W + "cr"):
            partes.append("\n")
        elif el.tag == W + "tab":
            partes.append(" ")
    return "".join(partes)


def docx_parrafos(ruta: str) -> list[str]:
    """Párrafos no vacíos del documento (también los de las tablas), en orden."""
    root, _ = _docx(ruta)
    return [t.strip() for p in root.iter(W + "p") if (t := _texto_p(p)).strip()]


def docx_tablas(ruta: str) -> list[list[list[dict]]]:
    """Tablas → filas → celdas {texto, enlaces} (enlaces de hipervínculos y URLs escritas)."""
    root, links = _docx(ruta)
    out = []
    for tbl in root.iter(W + "tbl"):
        filas = []
        for tr in tbl.findall(W + "tr"):
            celdas = []
            for tc in tr.findall(W + "tc"):
                texto = "\n".join(t.strip() for p in tc.iter(W + "p") if (t := _texto_p(p)).strip())
                enl = [links[h.get(R + "id")] for h in tc.iter(W + "hyperlink") if h.get(R + "id") in links]
                enl += [u.rstrip(".,;)") for u in re.findall(r"https?://\S+", texto)]
                celdas.append({"texto": texto, "enlaces": list(dict.fromkeys(enl))})
            filas.append(celdas)
        out.append(filas)
    return out


# ---------------------------------------------------------------- plantilla de preguntas
PLACEHOLDER = re.compile(r"^proporcione\s+un\s+contexto\s+que\s+sit", re.I)
LETRAS = "abcdefgh"


def tipo_de_celda(s) -> str | None:
    t = norm(s)
    if not t:
        return None
    if re.fullmatch(r"vf|v/f|v-f|tf|t/f|truefalse|true/false", t) or "verdadero" in t:
        return "truefalse"
    reglas = [(r"descrip|caso|contexto|lectura|enunciado general|texto base", "description"),
              (r"ensayo|desarroll|essay|abierta", "essay"), (r"numeric|numer", "numerical"),
              (r"corta|shortanswer|short", "shortanswer"),
              (r"empareja|relacion|matching|asocia|pareo|terminos pareados", "matching"),
              (r"ordenamiento|ordenar|^orden|ordering|secuencia", "ordering"), (r"arrastr|ddwtos|drag", "ddwtos"),
              (r"desplegable|gapselect|perdida|seleccionar palabra|huecos|completar", "gapselect"),
              (r"cloze|anidad|incrustad|embedded", "cloze"),
              (r"multi|seleccion|^sm$|opcion|alternativa|^mc$|^om$", "multichoice")]
    return next((tp for rx, tp in reglas if re.search(rx, t)), None)


def to_num(x) -> str | None:
    x = str(x).strip()
    if re.fullmatch(r"-?\d{1,3}(\.\d{3})+(,\d+)?", x):
        x = x.replace(".", "").replace(",", ".")
    else:
        x = x.replace(",", ".")
    return x if re.fullmatch(r"-?\d+(\.\d+)?", x) else None


def parse_tf(s) -> bool | None:
    if s is None:
        return None
    t = str(s).strip().lower()
    t = re.sub(r"^[*✓✔\s]+|[*✓✔\s]+$", "", t)
    t = re.sub(r"^\(?[a-d]\s*[).\-]\s+", "", t)
    t = re.sub(r"^[\"'«“]+|[\"'»”.)!]+$", "", t).strip()
    if re.fullmatch(r"v|verdadero|verdadera|true|t|cierto|cierta|correcto|correcta", t):
        return True
    if re.fullmatch(r"f|falso|falsa|false|incorrecto|incorrecta", t):
        return False
    return None


def tabla_codigos(filas) -> dict:
    L = {"a2024": {}, "a2025": {}, "eval": {}}
    for i, r in enumerate(filas):
        if not i:
            continue
        c = lambda k: str(r[k]).strip() if k < len(r) and r[k] is not None else ""  # noqa: E731
        if c(0) and c(1):
            L["a2024"][norm(c(0))] = c(1)
        if c(3) and c(4):
            L["a2025"][norm(c(3))] = c(4)
        if c(14) and c(15):
            L["eval"][norm(c(14))] = c(15)
    return L


def _mal_codigo(c) -> bool:
    return not c or bool(re.search(r"\.\.|N/A|#|^0$|undefined", c, re.I))


def codigo_formado(f: dict, L: dict | None) -> str:
    asig = f.get("codAsig", "")
    if _mal_codigo(asig) and L:
        tabla = L["a2024"] if str(f.get("plan", "")).strip() == "2024" else L["a2025"]
        k = norm(f.get("asig"))
        asig = tabla.get(k) or L["a2025"].get(k) or L["a2024"].get(k) or ""
    ev = f.get("codEval", "")
    if _mal_codigo(ev) and L:
        ev = L["eval"].get(norm(f.get("tipoEval")), "")
    try:
        n = int(str(f.get("numPreg", "")).strip())
    except ValueError:
        return ""
    if not (asig and f.get("ae") and f.get("ind") and f.get("crit") and ev):
        return ""
    return f"{asig}.{f['ae']}{f['ind']}{f['crit']}.{ev}{n:02d}"


FK = {"plan de estudios": "plan", "asignatura": "asig", "cod_asignatura": "codAsig", "cod asignatura": "codAsig",
      "codigo asignatura": "codAsig", "aprendizaje esperado": "ae", "indicador": "ind", "criterio": "crit",
      "tipo evaluacion": "tipoEval", "codigo evaluacion": "codEval", "numero pregunta": "numPreg",
      "numero de pregunta": "numPreg"}


def parse_hoja(filas: list[list[str]], L: dict | None = None) -> list[dict]:
    """Preguntas de una hoja con la plantilla en ficha vertical. [] si la hoja no es de preguntas."""
    filas = [[str(c if c is not None else "").replace("\xa0", " ").strip() for c in r] for r in filas]
    # «1. Enunciado» también vale (algunos DI numeran las filas)
    lab = lambda r: re.sub(r"^\d+\s*[.)\-]\s*", "", norm(r[0])) if r else ""  # noqa: E731
    if not any(lab(r) == "enunciado" for r in filas) or \
            not any(re.match(r"(correcta|incorrecta|columna a|respuesta|objetivo|lista para palabra)", lab(r)) for r in filas):
        return []
    bloques: list[dict] = []
    cur: dict | None = None

    def nuevo():
        nonlocal cur
        cur = {"code": "", "f": {}, "type": None, "text": "", "mode": None, "cols": {}, "options": [],
               "pairs": [], "answer": None, "tol": None, "fb": "", "grader": [], "lines": None, "group": 0}
        bloques.append(cur)

    def g(r, i):
        return r[i] if 0 <= i < len(r) else ""

    def val(r):
        for i in range(1, 5):
            if g(r, i) and not re.fullmatch(r"::.*::", g(r, i)):
                return g(r, i)
        return ""

    es_gift = lambda s: bool(re.match(r"(::|[=~]|\{)", s) or s.endswith("}") and s == "}")  # noqa: E731

    def pick(r, desde, hasta=None):
        for i in range(desde, desde + 2 if hasta is None else hasta):
            if g(r, i) and not es_gift(g(r, i)):
                return g(r, i)
        return ""

    def col_de(r, rx, defecto):
        return next((k for k, c in enumerate(r) if k > 0 and re.search(rx, norm(c))), defecto)

    for r in filas:
        a = lab(r)
        otros = [x for x in r[1:] if x]
        if re.match(r"datos generales de (la )?pregunta", a):
            nuevo()
            continue
        if not any(r):
            continue
        ty = tipo_de_celda(r[0]) if a and not otros else None
        if ty and re.search(r"pregunta|verdadero|emparejamiento|numerica|ensayo|desplegable|palabra", a):
            if cur is None or cur["text"]:
                nuevo()
            cur["type"] = ty
            continue
        if cur is None:
            nuevo()
        if a == "codigo":
            cur["code"] = val(r)
            continue
        if a == "enunciado":
            cur["text"] = val(r)
            continue
        fk = next((k for k in FK if a == k or a.startswith(k + " (")), None)
        if fk:
            cur["f"][FK[fk]] = val(r)
            continue
        if a == "alternativa":
            cur["mode"], cur["cols"] = "opts", {"text": col_de(r, r"texto", 1), "fb": col_de(r, r"retro", 3)}
            continue
        if a == "columna a":
            cur["mode"], cur["cols"] = "pairs", {"left": 0, "right": col_de(r, r"columna b", 1), "fb": col_de(r, r"retro", 2)}
            continue
        if a == "respuesta" and re.search(r"margen|toleranc|error", norm(" ".join(r))):
            cur["mode"], cur["cols"] = "num", {"tol": col_de(r, r"margen|toleranc|error", 1), "fb": col_de(r, r"retro", 2)}
            continue
        if a == "objetivo":
            cur["mode"], cur["cols"] = "essay", {"lines": col_de(r, r"linea", 1), "fb": col_de(r, r"retro", 2)}
            continue
        if re.match(r"lista para palabra", a):
            cur["mode"], cur["cols"] = "gaps", {"num": 1, "text": col_de(r, r"texto", 2), "fb": col_de(r, r"retro", 3)}
            continue
        C = cur["cols"]
        if cur["mode"] == "opts" and re.match(r"(correcta|incorrecta)", a):
            t = pick(r, C["text"], C["fb"] if C["fb"] > C["text"] else C["text"] + 2)
            if t:
                cur["options"].append({"text": t, "correct": a.startswith("correcta"),
                                       "feedback": pick(r, C["fb"], C["fb"] + 2)})
        elif cur["mode"] == "pairs":
            right = pick(r, C["right"], C["fb"] if C["fb"] > C["right"] else C["right"] + 1)
            if right:
                cur["pairs"].append({"left": g(r, C["left"]), "right": right})
            pf = pick(r, C["fb"], C["fb"] + 2)
            if pf and not cur["fb"]:
                cur["fb"] = pf
        elif cur["mode"] == "num":
            if cur["answer"] is None and g(r, 0):
                cur["answer"] = g(r, 0)
                m = re.search(r"\d+(?:[.,]\d+)?", g(r, C["tol"]))
                cur["tol"] = to_num(m.group(0)) if m else None
                if g(r, C["fb"]):
                    cur["fb"] = g(r, C["fb"])
        elif cur["mode"] == "essay":
            if cur["lines"] is None:
                if g(r, 0) and not re.match(r"retroalimentaci", a):
                    cur["grader"].append(g(r, 0))
                try:
                    cur["lines"] = int(g(r, C["lines"]))
                except ValueError:
                    cur["lines"] = ""
                if g(r, C["fb"]):
                    cur["fb"] = g(r, C["fb"])
        elif cur["mode"] == "gaps":
            if g(r, 0):
                cur["group"] += 1
            num = re.fullmatch(r"\[\[(\d+)\]\]", g(r, C["num"]))
            t = pick(r, C["text"], C["fb"] if C["fb"] > C["text"] else C["text"] + 2)
            if num and t and not re.match(r"puede agregar", t, re.I):
                t = re.sub(r"\s*\(la\s+opci[oó]n\s+correcta[^)]*\)\s*\.?$", "", t, flags=re.I).strip()
                cur["options"].append({"text": t, "correct": False, "feedback": "", "group": max(1, cur["group"]),
                                       "idx": int(num.group(1))})
                gf = pick(r, C["fb"], C["fb"] + 2)
                if gf and not cur["fb"]:
                    cur["fb"] = gf
        if cur["type"] == "essay":
            cur["grader"] += [x for x in r[10:] if x and not re.fullmatch(r"r[uú]brica", x, re.I)]

    preguntas = []
    for b in bloques:
        if not b["text"] and not b["options"] and not b["pairs"]:
            continue
        if PLACEHOLDER.match(b["text"]):
            continue
        tipo = b["type"] or {"pairs": "matching", "num": "numerical", "essay": "essay",
                             "gaps": "gapselect"}.get(b["mode"], "multichoice")
        ops = b["options"]
        if tipo == "gapselect":
            ops = sorted(ops, key=lambda o: o["idx"])
        q = {"code": codigo_formado(b["f"], L) if _mal_codigo(b["code"]) else b["code"], "text": b["text"].strip(),
             "tipo_eval": b["f"].get("tipoEval", ""),
             "type": tipo, "feedback": b["fb"], "options": [], "pairs": b["pairs"], "tf": None,
             "tfFb": {"t": "", "f": ""}, "num": {"value": "", "tol": "0"},
             "essay": {"lines": b["lines"] or 15, "grader": "\n".join(b["grader"])}}
        tf_ops = len(ops) == 2 and all(parse_tf(o["text"]) is not None for o in ops) and \
            parse_tf(ops[0]["text"]) != parse_tf(ops[1]["text"])
        if tipo == "multichoice" and tf_ops:
            tipo = q["type"] = "truefalse"
        if tipo == "multichoice":
            q["options"] = [{"text": o["text"], "correct": o["correct"], "feedback": o.get("feedback", "")} for o in ops]
        elif tipo == "truefalse":
            ok = next((o for o in ops if o["correct"]), None)
            tf = lambda t: {"1": True, "0": False}.get(str(t).strip(), parse_tf(t))  # noqa: E731
            q["tf"] = tf(ok["text"]) if ok else None
            for o in ops:
                v = tf(o["text"])
                if v is True:
                    q["tfFb"]["t"] = o.get("feedback", "")
                elif v is False:
                    q["tfFb"]["f"] = o.get("feedback", "")
        elif tipo == "numerical":
            q["num"] = {"value": to_num(b["answer"] or "") or (b["answer"] or ""), "tol": b["tol"] or "0"}
        elif tipo in ("gapselect", "ddwtos"):
            q["options"] = [{"text": o["text"], "group": o["group"]} for o in ops]
        preguntas.append(q)
    return preguntas


def preguntas_de_libro(ruta: str) -> list[dict]:
    """Todas las preguntas del libro (xlsx u ods), con la hoja Listas_Codigos para formar códigos."""
    hojas = leer_hojas(ruta)
    L = next((tabla_codigos(f) for n, f in hojas if norm(n) == "listas_codigos"), None)
    out = []
    for nombre, filas in hojas:
        if norm(nombre) in ("listas_codigos", "control de cambios"):
            continue
        out += parse_hoja(filas, L)
    return out


# ---------------------------------------------------------------- Moodle XML
def _frac(n: int) -> str:
    v = 100 / n
    return str(int(v)) if v.is_integer() else f"{v:.5f}".rstrip("0")


def _datos_huecos(q):
    texto = q["text"]
    huecos = [m.strip() for m in re.findall(r"\[\[([^\[\]]+?)\]\]", texto)]
    ops = [o for o in q["options"] if o["text"].strip()]
    if huecos and ops and all(h.isdigit() and 1 <= int(h) <= len(ops) for h in huecos):
        return texto, [(o["text"].strip(), int(o.get("group") or 1)) for o in ops]
    elecciones: list[tuple[str, int]] = []

    def agregar(t, grupo):
        if (t, grupo) not in elecciones:
            elecciones.append((t, grupo))
        return elecciones.index((t, grupo)) + 1

    def reemplazo(m):
        p = m.group(1).split("|")
        try:
            grupo = max(1, min(20, int(p[1])))
        except (IndexError, ValueError):
            grupo = 1
        return f"[[{agregar(p[0].strip(), grupo)}]]"
    texto = re.sub(r"\[\[([^\[\]]+?)\]\]", reemplazo, texto)
    for o in ops:
        agregar(o["text"].strip(), max(1, int(o.get("group") or 1)))
    return texto, elecciones


def pregunta_xml(q: dict, nombre: str) -> str:
    I = "  "
    L: list[str] = []

    def blk(tag, contenido, fmt="html", ind=I):
        return [f'{ind}<{tag} format="{fmt}">', f"{ind}{I}<text>{contenido}</text>", f"{ind}</{tag}>"]

    def fb_resp(t):
        return [f'{I}{I}<feedback format="html">', f"{I}{I}{I}<text>{rich(t)}</text>", f"{I}{I}</feedback>"]

    def combinada():
        return blk("correctfeedback", "") + blk("partiallycorrectfeedback", "") + blk("incorrectfeedback", "")
    tipo = q["type"]
    nota = 0 if tipo == "description" else 1
    penal = {"truefalse": "1.0000000", "essay": "0.0000000", "description": "0.0000000"}.get(tipo, "0.3333333")
    texto = q["text"]
    elecciones = None
    if tipo in ("gapselect", "ddwtos"):
        texto, elecciones = _datos_huecos(q)
    L.append(f'<question type="{tipo}">')
    L += [f"{I}<name>", f"{I}{I}<text>{esc(nombre)}</text>", f"{I}</name>"]
    L += [f'{I}<questiontext format="html">', f"{I}{I}<text>{cdata(html_p(texto))}</text>", f"{I}</questiontext>"]
    L += blk("generalfeedback", rich(q.get("feedback")))
    if tipo != "cloze":
        L.append(f"{I}<defaultgrade>{nota:.7f}</defaultgrade>")
    L += [f"{I}<penalty>{penal}</penalty>", f"{I}<hidden>0</hidden>", f"{I}<idnumber></idnumber>"]
    if tipo == "multichoice":
        ops = [o for o in q["options"] if o["text"].strip()]
        n_ok = sum(1 for o in ops if o["correct"])
        unica = n_ok <= 1
        L += [f"{I}<single>{'true' if unica else 'false'}</single>", f"{I}<shuffleanswers>true</shuffleanswers>",
              f"{I}<answernumbering>abc</answernumbering>", f"{I}<showstandardinstruction>0</showstandardinstruction>"]
        L += combinada()
        if not unica:
            L.append(f"{I}<shownumcorrect/>")
        for o in ops:
            f = ("100" if unica else _frac(n_ok)) if o["correct"] else "0"
            L += [f'{I}<answer fraction="{f}" format="html">', f"{I}{I}<text>{cdata(html_p(o['text'].strip()))}</text>",
                  *fb_resp(o.get("feedback", "")), f"{I}</answer>"]
    elif tipo == "truefalse":
        for v, ok, fb in (("true", q["tf"] is True, q["tfFb"]["t"]), ("false", q["tf"] is False, q["tfFb"]["f"])):
            L += [f'{I}<answer fraction="{100 if ok else 0}" format="moodle_auto_format">', f"{I}{I}<text>{v}</text>",
                  *fb_resp(fb), f"{I}</answer>"]
    elif tipo == "numerical":
        L += [f'{I}<answer fraction="100" format="moodle_auto_format">', f"{I}{I}<text>{esc(q['num']['value'])}</text>",
              *fb_resp(""), f"{I}{I}<tolerance>{esc(q['num']['tol'] or '0')}</tolerance>", f"{I}</answer>",
              f"{I}<unitgradingtype>0</unitgradingtype>", f"{I}<unitpenalty>0.1000000</unitpenalty>",
              f"{I}<showunits>3</showunits>", f"{I}<unitsleft>0</unitsleft>"]
    elif tipo == "essay":
        L += [f"{I}<responseformat>editor</responseformat>", f"{I}<responserequired>1</responserequired>",
              f"{I}<responsefieldlines>{int(q['essay']['lines'] or 15)}</responsefieldlines>",
              f"{I}<minwordlimit></minwordlimit>", f"{I}<maxwordlimit></maxwordlimit>",
              f"{I}<attachments>0</attachments>", f"{I}<attachmentsrequired>0</attachmentsrequired>",
              f"{I}<maxbytes>0</maxbytes>", f"{I}<filetypeslist></filetypeslist>",
              *blk("graderinfo", rich(q["essay"]["grader"])), *blk("responsetemplate", "")]
    elif tipo == "matching":
        L += [f"{I}<shuffleanswers>true</shuffleanswers>", *combinada(), f"{I}<shownumcorrect/>"]
        for p in q["pairs"]:
            if p["right"].strip():
                izq = cdata(html_p(p["left"].strip())) if p["left"].strip() else ""
                L += [f'{I}<subquestion format="html">', f"{I}{I}<text>{izq}</text>", f"{I}{I}<answer>",
                      f"{I}{I}{I}<text>{esc(p['right'].strip())}</text>", f"{I}{I}</answer>", f"{I}</subquestion>"]
    elif tipo in ("gapselect", "ddwtos"):
        etiqueta = "selectoption" if tipo == "gapselect" else "dragbox"
        L += [f"{I}<shuffleanswers>1</shuffleanswers>", *combinada(), f"{I}<shownumcorrect/>"]
        for t, grupo in elecciones or []:
            L += [f"{I}<{etiqueta}>", f"{I}{I}<text>{esc(t)}</text>", f"{I}{I}<group>{grupo}</group>", f"{I}</{etiqueta}>"]
    L.append("</question>")
    return "\n".join(L)


def generar_xml(preguntas: list[dict], categoria: str, prefijo: str = "P") -> str:
    return generar_xml_bancos([(categoria, preguntas)], prefijo)


def generar_xml_bancos(grupos: list[tuple[str, list[dict]]], prefijo: str = "P") -> str:
    """Moodle XML con uno o más bancos [(ruta de categoría, preguntas)], la ruta tipo
    `$course$/top/ESP07/ESP07.EXPL01` (Moodle crea las categorías que falten)."""
    partes: list[str] = []
    n = 0
    for categoria, preguntas in grupos:
        partes += _bloque_categoria(categoria)
        for q in preguntas:
            n += 1
            partes.append(pregunta_xml(q, q["code"].strip() or f"{prefijo}{n:02d}"))
    return '<?xml version="1.0" encoding="UTF-8"?>\n<quiz>\n\n' + "\n\n".join(partes) + "\n\n</quiz>\n"


def _bloque_categoria(categoria: str) -> list[str]:
    return [f'<question type="category">\n  <category>\n    <text>{esc(categoria)}</text>\n  </category>\n'
            f'  <info format="html">\n    <text></text>\n  </info>\n</question>']
