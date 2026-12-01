import pytest
import respx
from fastapi.testclient import TestClient

from tests.fake_moodle import FakeMoodle

URL = "https://moodle.fake.test"
TOKEN = "TOKEN_SECRETO_DE_PRUEBA"


@pytest.fixture
def fake_moodle(monkeypatch, tmp_path):
    from app.config import get_settings
    from app.filtros.cache import cache
    from app.moodle.client import reset_client
    monkeypatch.setenv("MOODLE_URL", URL)
    monkeypatch.setenv("MOODLE_TOKEN", TOKEN)
    monkeypatch.setenv("DB_PATH", str(tmp_path / "test.db"))
    monkeypatch.setenv("BATCH_PAUSE_SECONDS", "0")
    monkeypatch.setenv("RATE_LIMIT_POR_SEGUNDO", "0")
    monkeypatch.setenv("TIMEZONE", "America/Santiago")
    get_settings.cache_clear()
    reset_client()
    cache.invalidar()
    from app.moodle import navegador
    from tests.fake_moodle import FakeNavegador
    fake = FakeMoodle()
    fake.navegador = FakeNavegador(fake)
    navegador.set_navegador(fake.navegador)
    with respx.mock(assert_all_called=False) as router:
        fake.install(router, URL)
        yield fake
    navegador.set_navegador(None)
    get_settings.cache_clear()
    reset_client()
    cache.invalidar()


@pytest.fixture
def client(fake_moodle):
    from app.main import app
    with TestClient(app) as c:
        yield c


def preview_y_ejecutar(client, accion, params, seleccion, confirmacion=None):
    """Helper: preview + ejecutar; devuelve (preview_json, job_id)."""
    r = client.post(f"/api/acciones/{accion}/preview?esperar=1", json={"seleccion": seleccion, "params": params})
    assert r.status_code == 200, r.text
    pv = r.json()
    n = pv["resumen"]["cambia"] + pv["resumen"]["advertencia"] if confirmacion is None else confirmacion
    r2 = client.post("/api/acciones/ejecutar", json={"preview_id": pv["preview_id"], "confirmacion": n})
    assert r2.status_code == 202, r2.text
    return pv, r2.json()["job_id"]
