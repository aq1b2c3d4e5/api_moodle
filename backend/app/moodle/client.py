import logging
import threading
import time
from typing import Any
from urllib.parse import urlencode

import httpx

from ..config import get_settings

log = logging.getLogger("api_moodle.moodle")


class MoodleError(Exception):
    def __init__(self, wsfunction: str, errorcode: str, message: str, debuginfo: str = ""):
        super().__init__(f"{wsfunction}: [{errorcode}] {message}")
        self.wsfunction = wsfunction
        self.errorcode = errorcode
        self.message = message
        self.debuginfo = debuginfo


def flatten_params(params: dict) -> list[tuple[str, str]]:
    """Aplanado estilo PHP: {"a":[{"b":1}]} -> a[0][b]=1."""
    out: list[tuple[str, str]] = []

    def rec(prefix: str, val: Any) -> None:
        if val is None:
            return
        if isinstance(val, dict):
            for k, v in val.items():
                rec(f"{prefix}[{k}]" if prefix else str(k), v)
        elif isinstance(val, (list, tuple)):
            for i, v in enumerate(val):
                rec(f"{prefix}[{i}]", v)
        elif isinstance(val, bool):
            out.append((prefix, "1" if val else "0"))
        else:
            out.append((prefix, str(val)))

    rec("", params)
    return out


class LimitadorTasa:
    """Limita las peticiones a N por segundo entre TODOS los hilos (espaciado uniforme)."""

    def __init__(self, por_segundo: float):
        self.intervalo = 1.0 / por_segundo if por_segundo and por_segundo > 0 else 0.0
        self._lock = threading.Lock()
        self._proximo = 0.0

    def esperar(self) -> None:
        if not self.intervalo:
            return
        with self._lock:
            ahora = time.monotonic()
            turno = max(ahora, self._proximo)
            self._proximo = turno + self.intervalo
        if turno > ahora:
            time.sleep(turno - ahora)


# Respuestas HTTP transitorias que vale la pena reintentar (servidor saturado o caído un momento).
HTTP_REINTENTABLES = {429, 502, 503, 504}


class MoodleClient:
    """Cliente REST de Moodle, seguro para usar desde varios hilos a la vez."""

    def __init__(self, base_url: str, token: str, timeout: float = 60,
                 http: httpx.Client | None = None, limitador: LimitadorTasa | None = None,
                 intentos: int = 3, espera_base: float = 0.5):
        self.endpoint = base_url.rstrip("/") + "/webservice/rest/server.php"
        self._token = token
        self._http = http or httpx.Client(timeout=timeout)
        self._limitador = limitador or LimitadorTasa(0)
        self._intentos = max(1, intentos)
        self._espera_base = espera_base

    def _pausa(self, intento: int, retry_after: str | None = None) -> None:
        espera = self._espera_base * (2 ** intento)
        if retry_after and retry_after.isdigit():
            espera = max(espera, float(retry_after))
        time.sleep(min(espera, 30))

    def call(self, wsfunction: str, _timeout: float | None = None, **params: Any) -> Any:
        pares = [("wstoken", self._token), ("wsfunction", wsfunction),
                 ("moodlewsrestformat", "json")] + flatten_params(params)
        body = urlencode(pares)
        log.info("llamada %s wstoken=*** (%d params)", wsfunction, len(pares) - 3)
        ultimo: Exception | None = None
        resp = None
        for intento in range(self._intentos):
            if intento:
                self._pausa(intento - 1, resp.headers.get("Retry-After") if resp is not None else None)
            self._limitador.esperar()
            try:
                resp = self._http.post(
                    self.endpoint, content=body,
                    headers={"Content-Type": "application/x-www-form-urlencoded"},
                    **({"timeout": _timeout} if _timeout else {}))
            except (httpx.TransportError, httpx.TimeoutException) as e:
                ultimo, resp = e, None
                log.warning("error de red en %s: %s", wsfunction, type(e).__name__)
                continue
            if resp.status_code in HTTP_REINTENTABLES:
                log.warning("Moodle respondió HTTP %s en %s; reintentando", resp.status_code, wsfunction)
                continue
            break
        if resp is None:
            raise MoodleError(wsfunction, "network_error",
                              f"Error de red: {type(ultimo).__name__}")
        if resp.status_code != 200:
            raise MoodleError(wsfunction, f"http_{resp.status_code}",
                              f"HTTP {resp.status_code}")
        try:
            data = resp.json()
        except ValueError:
            if not resp.content.strip():
                return None
            raise MoodleError(wsfunction, "invalid_json", "Respuesta no es JSON")
        if isinstance(data, dict) and "exception" in data:
            raise MoodleError(wsfunction, str(data.get("errorcode", "")),
                              str(data.get("message", "")), str(data.get("debuginfo", "")))
        return data


_client: MoodleClient | None = None


def get_client() -> MoodleClient:
    global _client
    if _client is None:
        s = get_settings()
        _client = MoodleClient(s.base_url, s.moodle_token.get_secret_value(), s.http_timeout,
                               limitador=LimitadorTasa(s.rate_limit_por_segundo),
                               intentos=s.reintentos + 1)
    return _client


def reset_client() -> None:
    global _client
    _client = None
