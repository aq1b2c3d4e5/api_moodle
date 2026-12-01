import threading
import time

import httpx
import respx

from app.moodle.client import LimitadorTasa, MoodleClient

EP = "https://m.test/webservice/rest/server.php"


def test_limitador_espacia_entre_hilos():
    lim = LimitadorTasa(20)                # 20 por segundo -> 50 ms entre peticiones
    marcas = []

    def tarea():
        for _ in range(5):
            lim.esperar()
            marcas.append(time.monotonic())
    hilos = [threading.Thread(target=tarea) for _ in range(4)]
    t0 = time.monotonic()
    for h in hilos:
        h.start()
    for h in hilos:
        h.join()
    assert len(marcas) == 20
    assert time.monotonic() - t0 >= 19 * 0.05 * 0.95   # 20 peticiones -> al menos 19 intervalos


def test_reintenta_429_y_503():
    with respx.mock() as r:
        ruta = r.post(EP).mock(side_effect=[httpx.Response(429, headers={"Retry-After": "0"}),
                                            httpx.Response(503), httpx.Response(200, json={"ok": 1})])
        c = MoodleClient("https://m.test", "t", intentos=3, espera_base=0.01)
        assert c.call("f") == {"ok": 1}
        assert ruta.call_count == 3


def test_preview_asincronica_con_progreso(client):
    r = client.post("/api/acciones/visibilidad/preview",
                    json={"seleccion": {"course_ids": [2, 3, 4, 5]}, "params": {"visible": False}})
    assert r.status_code == 200
    pv = r.json()
    assert pv["estado"] in ("procesando", "listo") and pv["total"] == 4
    for _ in range(100):
        st = client.get(f"/api/acciones/preview/{pv['preview_id']}").json()
        if st["estado"] == "listo":
            break
        time.sleep(0.05)
    assert st["estado"] == "listo" and st["hechos"] == 4
    assert [i["courseid"] for i in st["items"]] == [2, 3, 4, 5]     # conserva el orden
    assert st["resumen"]["cambia"] == 4


def test_no_ejecuta_preview_sin_terminar(client, fake_moodle):
    from app.db import connect
    db = connect()
    db.execute("INSERT INTO previews(id,accion,params_json,items_json,creado,expira,estado,total) "
               "VALUES('x','visibilidad','{}','[]','2026-01-01','2999-01-01','procesando',3)")
    db.commit()
    r = client.post("/api/acciones/ejecutar", json={"preview_id": "x", "confirmacion": 1})
    assert r.status_code == 422 and "todavía" in r.json()["detail"]
