"""Modo demo: levanta la app contra un Moodle FALSO en memoria (sin red, sin tocar el real).

Uso (desde la raíz):  .venv\\Scripts\\python.exe backend\\demo.py
Abrí http://127.0.0.1:8642
"""
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

os.environ.update({
    "MOODLE_URL": "https://demo.moodle.invalid",
    "MOODLE_TOKEN": "demo-token",
    "DB_PATH": str(Path(tempfile.gettempdir()) / "api_moodle_demo.db"),
    "BATCH_PAUSE_SECONDS": "0.3",
})

import respx  # noqa: E402
import uvicorn  # noqa: E402

from tests.fake_moodle import FakeMoodle  # noqa: E402

if __name__ == "__main__":
    fake = FakeMoodle()
    with respx.mock(assert_all_called=False) as router:
        fake.install(router, os.environ["MOODLE_URL"])
        from app.main import app
        uvicorn.run(app, host="127.0.0.1", port=8642)
