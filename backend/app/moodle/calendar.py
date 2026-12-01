from .client import MoodleClient


def get_course_events(c: MoodleClient, courseid: int) -> list[dict]:
    """Eventos de actividades del curso (incluye los de módulos ocultos)."""
    r = c.call("core_calendar_get_calendar_events",
               events={"courseids": [courseid]},
               options={"userevents": 0, "siteevents": 0, "timestart": 0, "ignorehidden": 0})
    return [e for e in (r or {}).get("events", [])
            if e.get("modulename") and int(e.get("courseid") or 0) == courseid]


def update_event_start_day(c: MoodleClient, eventid: int, daytimestamp: int) -> dict:
    """Mueve el evento al día indicado conservando la hora (y actualiza la actividad)."""
    return c.call("core_calendar_update_event_start_day", eventid=eventid,
                  daytimestamp=daytimestamp) or {}
