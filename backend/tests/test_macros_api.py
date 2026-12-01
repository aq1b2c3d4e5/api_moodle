def macro(nombre="M1", **filtro):
    return {"nombre": nombre, "descripcion": "d", "filtro": filtro}


def test_crud_completo(client):
    r = client.post("/api/macros", json=macro(formatos=["tiles"]))
    assert r.status_code == 201
    mid = r.json()["id"]
    assert client.get(f"/api/macros/{mid}").json()["filtro"]["formatos"] == ["tiles"]
    assert len(client.get("/api/macros").json()) == 1
    r = client.put(f"/api/macros/{mid}", json=macro("M1b", formatos=["weeks"]))
    assert r.status_code == 200 and r.json()["nombre"] == "M1b"
    ap = client.post(f"/api/macros/{mid}/aplicar").json()
    assert {c["id"] for c in ap} == {3, 6, 8}
    assert client.delete(f"/api/macros/{mid}").status_code == 204
    assert client.get(f"/api/macros/{mid}").status_code == 404


def test_nombre_duplicado_409(client):
    client.post("/api/macros", json=macro("X"))
    assert client.post("/api/macros", json=macro("X")).status_code == 409
    otro = client.post("/api/macros", json=macro("Y")).json()["id"]
    assert client.put(f"/api/macros/{otro}", json=macro("X")).status_code == 409


def test_regex_invalida_422(client):
    assert client.post("/api/macros", json=macro(nombre_regex="[")).status_code == 422


def test_persiste_tras_reiniciar(client, fake_moodle):
    from fastapi.testclient import TestClient
    from app.main import app
    client.post("/api/macros", json=macro("Persistente"))
    with TestClient(app) as c2:
        assert [m["nombre"] for m in c2.get("/api/macros").json()] == ["Persistente"]
