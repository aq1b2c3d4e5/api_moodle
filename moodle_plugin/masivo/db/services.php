<?php
defined('MOODLE_INTERNAL') || die();

$functions = [
    'local_masivo_get_course_availability' => [
        'classname'    => 'local_masivo\external\get_course_availability',
        'methodname'   => 'execute',
        'description'  => 'Devuelve el JSON crudo de availability de módulos y secciones de un curso.',
        'type'         => 'read',
        'ajax'         => false,
        'capabilities' => 'moodle/course:manageactivities',
    ],
    'local_masivo_update_availability' => [
        'classname'    => 'local_masivo\external\update_availability',
        'methodname'   => 'execute',
        'description'  => 'Escribe el JSON de availability de módulos y secciones de un curso.',
        'type'         => 'write',
        'ajax'         => false,
        'capabilities' => 'moodle/course:manageactivities, moodle/course:update',
    ],
    'local_masivo_shift_course_dates' => [
        'classname'    => 'local_masivo\external\shift_course_dates',
        'methodname'   => 'execute',
        'description'  => 'Cambia fechas del curso y desplaza las fechas de sus actividades (solo fechas).',
        'type'         => 'write',
        'ajax'         => false,
        'capabilities' => 'moodle/course:update, moodle/course:reset',
    ],
];

$services = [
    'Masivo API' => [
        'functions' => [
            'local_masivo_get_course_availability',
            'local_masivo_update_availability',
            'local_masivo_shift_course_dates',
            'core_webservice_get_site_info',
            'core_course_get_categories',
            'core_course_get_courses',
            'core_course_get_courses_by_field',
            'core_course_update_courses',
        ],
        'restrictedusers' => 0,
        'enabled'         => 1,
        'shortname'       => 'masivo_api',
    ],
];
