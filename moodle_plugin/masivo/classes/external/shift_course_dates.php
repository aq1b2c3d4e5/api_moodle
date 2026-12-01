<?php
namespace local_masivo\external;

defined('MOODLE_INTERNAL') || die();

use core_external\external_api;
use core_external\external_function_parameters;
use core_external\external_multiple_structure;
use core_external\external_single_structure;
use core_external\external_value;

/**
 * Cambia las fechas del curso y desplaza las fechas de las actividades.
 *
 * Usa el mismo mecanismo que "Reiniciar curso" de Moodle, pero SOLO con las claves
 * de fecha (reset_start_date / reset_end_date): no se activa ningún otro reset_*,
 * por lo que no se borran datos de usuarios. No mueve fechas de condiciones de
 * availability de tipo "date".
 */
class shift_course_dates extends external_api {

    public static function execute_parameters(): external_function_parameters {
        return new external_function_parameters([
            'courseid' => new external_value(PARAM_INT, 'ID del curso'),
            'startdate' => new external_value(PARAM_INT, 'Nueva fecha de inicio (epoch)'),
            'enddate' => new external_value(PARAM_INT, 'Nueva fecha de fin (epoch, 0 = sin fin)'),
        ]);
    }

    public static function execute(int $courseid, int $startdate, int $enddate): array {
        global $CFG, $DB;
        require_once($CFG->dirroot . '/course/lib.php');
        $params = self::validate_parameters(self::execute_parameters(),
            ['courseid' => $courseid, 'startdate' => $startdate, 'enddate' => $enddate]);
        $courseid = $params['courseid'];
        $context = \context_course::instance($courseid);
        self::validate_context($context);
        require_capability('moodle/course:update', $context);
        require_capability('moodle/course:reset', $context);

        $course = get_course($courseid);
        $timeshift = $params['startdate'] - (int)$course->startdate;

        $data = (object)[
            'id' => $courseid,
            'courseid' => $courseid,
            'reset_start_date' => $params['startdate'],
            'reset_start_date_old' => (int)$course->startdate,
        ];
        if ($params['enddate'] > 0) {
            $data->reset_end_date = $params['enddate'];
            $data->reset_end_date_old = (int)$course->enddate;
        }
        $result = reset_course_userdata($data);

        // Asegurar la fecha de fin exacta (incluye el caso "sin fin" = 0).
        $DB->set_field('course', 'enddate', $params['enddate'], ['id' => $courseid]);
        rebuild_course_cache($courseid, true);

        $status = [];
        foreach ((array)$result as $row) {
            $status[] = [
                'component' => (string)($row['component'] ?? ''),
                'item' => (string)($row['item'] ?? ''),
                'error' => empty($row['error']) ? '' : (is_string($row['error']) ? $row['error'] : 'error'),
            ];
        }
        return ['timeshift' => $timeshift, 'status' => $status];
    }

    public static function execute_returns(): external_single_structure {
        return new external_single_structure([
            'timeshift' => new external_value(PARAM_INT, 'Segundos desplazados'),
            'status' => new external_multiple_structure(new external_single_structure([
                'component' => new external_value(PARAM_RAW, 'Componente'),
                'item' => new external_value(PARAM_RAW, 'Item'),
                'error' => new external_value(PARAM_RAW, 'Error (vacío si OK)'),
            ])),
        ]);
    }
}
