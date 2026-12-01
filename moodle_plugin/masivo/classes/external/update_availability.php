<?php
namespace local_masivo\external;

defined('MOODLE_INTERNAL') || die();

use core_external\external_api;
use core_external\external_function_parameters;
use core_external\external_multiple_structure;
use core_external\external_single_structure;
use core_external\external_value;

/**
 * Escribe el JSON de availability de módulos y secciones (cadena vacía = sin restricciones).
 */
class update_availability extends external_api {

    public static function execute_parameters(): external_function_parameters {
        return new external_function_parameters([
            'courseid' => new external_value(PARAM_INT, 'ID del curso'),
            'items' => new external_multiple_structure(new external_single_structure([
                'type' => new external_value(PARAM_ALPHA, 'module o section'),
                'id' => new external_value(PARAM_INT, 'cmid o id de sección'),
                'availability' => new external_value(PARAM_RAW, 'JSON; vacío = quitar restricciones'),
            ])),
        ]);
    }

    public static function execute(int $courseid, array $items): array {
        global $DB;
        $params = self::validate_parameters(self::execute_parameters(),
            ['courseid' => $courseid, 'items' => $items]);
        $courseid = $params['courseid'];
        $context = \context_course::instance($courseid);
        self::validate_context($context);

        $updated = 0;
        $warnings = [];
        foreach ($params['items'] as $item) {
            $label = $item['type'] . ':' . $item['id'];
            if ($item['type'] === 'module') {
                require_capability('moodle/course:manageactivities', $context);
                $table = 'course_modules';
            } else if ($item['type'] === 'section') {
                require_capability('moodle/course:update', $context);
                $table = 'course_sections';
            } else {
                $warnings[] = ['item' => $label, 'message' => 'Tipo inválido'];
                continue;
            }
            // El id debe pertenecer al curso indicado.
            if (!$DB->record_exists($table, ['id' => $item['id'], 'course' => $courseid])) {
                $warnings[] = ['item' => $label, 'message' => 'No pertenece al curso'];
                continue;
            }
            $value = trim($item['availability']);
            if ($value === '' || $value === 'null') {
                $value = null;
            } else {
                try {
                    $decoded = json_decode($value);
                    if ($decoded === null) {
                        throw new \coding_exception('JSON inválido');
                    }
                    new \core_availability\tree($decoded);
                } catch (\Throwable $e) {
                    $warnings[] = ['item' => $label, 'message' => 'Availability inválida: ' . $e->getMessage()];
                    continue;
                }
            }
            $DB->set_field($table, 'availability', $value, ['id' => $item['id']]);
            $updated++;
        }
        if ($updated > 0) {
            rebuild_course_cache($courseid, true);
        }
        return ['updated' => $updated, 'warnings' => $warnings];
    }

    public static function execute_returns(): external_single_structure {
        return new external_single_structure([
            'updated' => new external_value(PARAM_INT, 'Cantidad de items actualizados'),
            'warnings' => new external_multiple_structure(new external_single_structure([
                'item' => new external_value(PARAM_RAW, 'Item'),
                'message' => new external_value(PARAM_RAW, 'Mensaje'),
            ])),
        ]);
    }
}
