<?php
namespace local_masivo\external;

defined('MOODLE_INTERNAL') || die();

use core_external\external_api;
use core_external\external_function_parameters;
use core_external\external_multiple_structure;
use core_external\external_single_structure;
use core_external\external_value;

/**
 * Devuelve el JSON crudo de availability de módulos y secciones.
 */
class get_course_availability extends external_api {

    public static function execute_parameters(): external_function_parameters {
        return new external_function_parameters([
            'courseid' => new external_value(PARAM_INT, 'ID del curso'),
        ]);
    }

    public static function execute(int $courseid): array {
        $params = self::validate_parameters(self::execute_parameters(), ['courseid' => $courseid]);
        $context = \context_course::instance($params['courseid']);
        self::validate_context($context);
        require_capability('moodle/course:manageactivities', $context);

        $modinfo = get_fast_modinfo($params['courseid']);
        $modules = [];
        foreach ($modinfo->get_cms() as $cm) {
            $modules[] = [
                'cmid' => (int)$cm->id,
                'name' => format_string($cm->name, true, ['context' => $context]),
                'modname' => $cm->modname,
                'sectionnum' => (int)$cm->sectionnum,
                'availability' => $cm->availability === null ? null : (string)$cm->availability,
            ];
        }
        $sections = [];
        foreach ($modinfo->get_section_info_all() as $si) {
            $sections[] = [
                'id' => (int)$si->id,
                'section' => (int)$si->section,
                'name' => get_section_name($params['courseid'], $si),
                'availability' => $si->availability === null ? null : (string)$si->availability,
            ];
        }
        return ['modules' => $modules, 'sections' => $sections];
    }

    public static function execute_returns(): external_single_structure {
        return new external_single_structure([
            'modules' => new external_multiple_structure(new external_single_structure([
                'cmid' => new external_value(PARAM_INT, 'ID del course module'),
                'name' => new external_value(PARAM_RAW, 'Nombre'),
                'modname' => new external_value(PARAM_PLUGIN, 'Tipo de módulo'),
                'sectionnum' => new external_value(PARAM_INT, 'Número de sección'),
                'availability' => new external_value(PARAM_RAW, 'JSON de availability', VALUE_DEFAULT, null, NULL_ALLOWED),
            ])),
            'sections' => new external_multiple_structure(new external_single_structure([
                'id' => new external_value(PARAM_INT, 'ID de la sección'),
                'section' => new external_value(PARAM_INT, 'Número de sección'),
                'name' => new external_value(PARAM_RAW, 'Nombre'),
                'availability' => new external_value(PARAM_RAW, 'JSON de availability', VALUE_DEFAULT, null, NULL_ALLOWED),
            ])),
        ]);
    }
}
