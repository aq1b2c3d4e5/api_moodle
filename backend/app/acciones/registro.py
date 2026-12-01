from .actividades import AccionInformeRestricciones, AccionVisibilidadActividades
from .base import Accion
from .categoria import AccionMoverCategoria
from .clonar import AccionClonar
from .encuestas import AccionEncuestas
from .importar_actividad import AccionImportarActividad
from .materiales import AccionMateriales
from .semanales import AccionSemanales
from .cursos_config import AccionConfiguracion, AccionRenombrar
from .fechas import AccionFechas
from .fechas_evaluaciones import AccionFechasEvaluaciones
from .formato import AccionFormatoTema
from .regularizacion import AccionRegularizacion
from .personas import (AccionCrearGrupos, AccionExcepcionCuestionario, AccionMatricula,
                       AccionProrrogaTareas)
from .restricciones import AccionQuitarRestriccionesFecha, AccionQuitarTodasRestricciones
from .revertir import AccionRevertir
from .visibilidad import AccionVisibilidad

ACCIONES: dict[str, Accion] = {
    a.nombre: a for a in (
        AccionRegularizacion(), AccionEncuestas(), AccionClonar(), AccionImportarActividad(), AccionMateriales(), AccionSemanales(), AccionFechas(), AccionFechasEvaluaciones(), AccionExcepcionCuestionario(),
        AccionProrrogaTareas(), AccionQuitarRestriccionesFecha(), AccionQuitarTodasRestricciones(),
        AccionInformeRestricciones(), AccionVisibilidadActividades(), AccionFormatoTema(),
        AccionVisibilidad(), AccionMoverCategoria(), AccionRenombrar(), AccionConfiguracion(),
        AccionMatricula(), AccionCrearGrupos(), AccionRevertir())
}

# Las acciones que se ofrecen al usuario (revertir se usa solo desde el historial).
CATALOGO = ("regularizacion", "calendarizar_encuestas", "clonar_maestro", "importar_actividad", "subir_materiales", "subir_semanales", "fechas", "fechas_evaluaciones", "excepcion_cuestionario", "prorroga_tareas",
            "restricciones_fecha", "restricciones_todas", "informe_restricciones",
            "visibilidad_actividades", "formato_tema", "visibilidad", "mover_categoria",
            "renombrar", "configuracion_cursos", "matricula", "crear_grupos")
