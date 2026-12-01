import logging

import httpx
import pytest
import respx

from app.moodle.client import MoodleClient, MoodleError, flatten_params

URL = "https://m.test"
EP = URL + "/webservice/rest/server.php"


def test_flatten_anidado():
    p = {"courses": [{"id": 1, "visible": True, "x": None,
                      "courseformatoptions": [{"name": "a", "value": "b"}]}]}
    assert dict(flatten_params(p)) == {
        "courses[0][id]": "1", "courses[0][visible]": "1",
        "courses[0][courseformatoptions][0][name]": "a",
        "courses[0][courseformatoptions][0][value]": "b"}


def test_error_exception():
    with respx.mock() as r:
        r.post(EP).respond(json={"exception": "moodle_exception", "errorcode": "invalidtoken",
                                 "message": "Token inválido"})
        with pytest.raises(MoodleError) as e:
            MoodleClient(URL, "tok").call("core_x")
    assert e.value.errorcode == "invalidtoken" and e.value.wsfunction == "core_x"


def test_respuesta_null_y_http_error():
    with respx.mock() as r:
        r.post(EP).respond(200, content=b"null")
        assert MoodleClient(URL, "tok").call("f") is None
    with respx.mock() as r:
        r.post(EP).respond(500)
        with pytest.raises(MoodleError) as e:
            MoodleClient(URL, "tok").call("f")
        assert e.value.errorcode == "http_500"


def test_reintenta_solo_red():
    with respx.mock() as r:
        ruta = r.post(EP).mock(side_effect=[httpx.ConnectError("x"), httpx.ConnectError("x"),
                                            httpx.Response(200, json={"ok": 1})])
        assert MoodleClient(URL, "tok").call("f") == {"ok": 1}
        assert ruta.call_count == 3
    with respx.mock() as r:
        ruta = r.post(EP).respond(json={"exception": "e", "errorcode": "c", "message": "m"})
        with pytest.raises(MoodleError):
            MoodleClient(URL, "tok").call("f")
        assert ruta.call_count == 1


def test_token_no_en_logs(caplog):
    caplog.set_level(logging.DEBUG)
    with respx.mock() as r:
        r.post(EP).respond(json=[])
        MoodleClient(URL, "SECRETO123").call("f", a=1)
    assert "SECRETO123" not in caplog.text
    assert "wstoken=***" in caplog.text
