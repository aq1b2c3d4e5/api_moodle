"""Opciones de «Importar configuraciones» del asistente de importación de Moodle (etapa 1).

Cada opción corresponde a una casilla `setting_root_<nombre>` del formulario. Las acciones que
importan (clonar maestro, importar evaluación) las reciben como parámetro y el asistente las
marca o desmarca según lo elegido.
"""
from pydantic import BaseModel

# clave del parámetro -> (casilla en Moodle, texto en Moodle)
CASILLAS: dict[str, tuple[str, str]] = {
    "permisos": ("setting_root_permissions", "Incluir anulaciones de permisos"),
    "actividades": ("setting_root_activities", "Incluir actividades y recursos"),
    "bloques": ("setting_root_blocks", "Incluir bloques"),
    "archivos": ("setting_root_files", "Incluir archivos"),
    "filtros": ("setting_root_filters", "Incluir filtros"),
    "insignias": ("setting_root_badges", "Incluir insignias"),
    "calendario": ("setting_root_calendarevents", "Incluir eventos del calendario"),
    "banco_preguntas": ("setting_root_questionbank", "Incluir banco de preguntas"),
    "grupos": ("setting_root_groups", "Incluir grupos y agrupamientos"),
    "competencias": ("setting_root_competencies", "Incluir competencias"),
    "campos_personalizados": ("setting_root_customfield", "Incluir campos personalizados"),
    "banco_contenido": ("setting_root_contentbankcontent", "Incluir contenido del banco de contenido"),
    "archivos_heredados": ("setting_root_legacyfiles", "Incluir archivos heredados de curso"),
}


class OpcionesImportar(BaseModel):
    """Valores por defecto = los que trae marcados el asistente de Moodle del campus."""
    permisos: bool = False
    actividades: bool = True
    bloques: bool = True
    archivos: bool = True
    filtros: bool = True
    insignias: bool = False
    calendario: bool = True
    banco_preguntas: bool = True
    grupos: bool = True
    competencias: bool = True
    campos_personalizados: bool = True
    banco_contenido: bool = True
    archivos_heredados: bool = True

    def casillas(self) -> dict[str, bool]:
        """{setting_root_x: marcada}"""
        return {CASILLAS[k][0]: bool(v) for k, v in self.model_dump().items()}

    def resumen(self) -> str:
        no = [CASILLAS[k][1].removeprefix("Incluir ") for k, v in self.model_dump().items() if not v]
        return "todo" if not no else "sin " + ", ".join(no)


def opciones_actividad() -> OpcionesImportar:
    """Para importar una sola evaluación: solo lo que necesita la actividad (sin bloques, grupos,
    filtros ni eventos del curso de origen)."""
    return OpcionesImportar(bloques=False, filtros=False, calendario=False, grupos=False,
                            campos_personalizados=False, banco_contenido=False, archivos_heredados=False)
