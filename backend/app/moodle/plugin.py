from .client import MoodleClient

FUNCION_SONDA = "local_masivo_get_course_availability"


def plugin_disponible(site_info: dict) -> bool:
    return any(f.get("name") == FUNCION_SONDA for f in site_info.get("functions", []))


def get_course_availability(c: MoodleClient, courseid: int) -> dict:
    return c.call("local_masivo_get_course_availability", courseid=courseid) or {}


def update_availability(c: MoodleClient, courseid: int, items: list[dict]) -> dict:
    return c.call("local_masivo_update_availability", courseid=courseid, items=items) or {}


def shift_course_dates(c: MoodleClient, courseid: int, startdate: int, enddate: int) -> dict:
    return c.call("local_masivo_shift_course_dates", courseid=courseid,
                  startdate=startdate, enddate=enddate) or {}
