from datetime import date

import pytest

from app.filtros.evaluador import aplicar_filtro
from app.filtros.modelos import Filtro
from app.moodle.courses import get_categories, get_courses


@pytest.fixture
def datos(fake_moodle):
    from app.moodle.client import get_client
    c = get_client()
    return get_courses(c), get_categories(c)


def ids(datos, **kw):
    return {c.id for c in aplicar_filtro(*datos[:1], datos[1], Filtro(**kw), "America/Santiago")}


def test_excluye_sitio(datos):
    assert 1 not in {c.id for c in datos[0]} and len(datos[0]) == 8


def test_categorias_subcategorias(datos):
    assert ids(datos, categorias=[2]) == {2, 3, 4, 5}
    assert ids(datos, categorias=[2], incluir_subcategorias=False) == {4, 5}
    assert ids(datos, categorias=[1]) == {2, 3, 4, 5, 6}


def test_nombre_acentos(datos):
    assert ids(datos, nombre_contiene="algebra") == {2}
    assert ids(datos, nombre_contiene="CALCULO") == {3}
    assert ids(datos, nombre_contiene="pro101") == {4}


def test_regex(datos):
    assert ids(datos, nombre_regex=r"^(FIS|DER)\d+") == {5, 6}


def test_fechas(datos):
    assert ids(datos, inicio_desde=date(2025, 8, 1)) == {7, 8}
    assert ids(datos, inicio_hasta=date(2024, 12, 31)) == {6}
    assert ids(datos, fin_desde=date(2025, 1, 1), fin_hasta=date(2025, 7, 31)) == {2, 3, 4}


def test_fin_cero_no_cumple_filtro_fin(datos):
    assert 5 not in ids(datos, fin_desde=date(2000, 1, 1))
    assert 5 in ids(datos, inicio_desde=date(2000, 1, 1))


def test_formatos_visible(datos):
    assert ids(datos, formatos=["tiles"]) == {4, 9}
    assert ids(datos, formatos=["tiles", "weeks"]) == {3, 4, 6, 8, 9}
    assert ids(datos, visible=False) == {7}


def test_incluir_excluir_combinado(datos):
    assert ids(datos, formatos=["tiles"], categorias=[2]) == {4}
    assert ids(datos, formatos=["tiles"], incluir_ids=[2]) == {2, 4, 9}
    assert ids(datos, formatos=["tiles"], excluir_ids=[4]) == {9}
    assert ids(datos, incluir_ids=[4], excluir_ids=[4], formatos=["tiles"]) == {9}


def test_filtrar_endpoint(client):
    r = client.post("/api/cursos/filtrar", json={"formatos": ["tiles"]})
    assert r.status_code == 200 and {c["id"] for c in r.json()} == {4, 9}
    assert client.post("/api/cursos/filtrar", json={"nombre_regex": "("}).status_code == 422


def test_cursos_categorias_salud(client):
    assert len(client.get("/api/cursos").json()) == 8
    assert len(client.get("/api/categorias").json()) == 4
    s = client.get("/api/salud").json()
    assert s["plugin_disponible"] is True and s["sitio"] == "Campus Fake"
    assert "TOKEN_SECRETO" not in client.get("/api/salud").text
