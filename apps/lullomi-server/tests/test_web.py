from django.test import override_settings


def test_optional_web_distribution(client, tmp_path):
    assert client.get("/").status_code == 404
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text('<div id="app"></div>')
    (tmp_path / "assets" / "main-B1234567.js").write_text("export {}")
    with override_settings(WEB_ROOT=tmp_path):
        for route in ["/", "/book/demo/write/example", "/study/test", "/tasks?notice=1"]:
            res = client.get(route)
            assert res.status_code == 200 and "text/html" in res["Content-Type"]
            assert "no-store" in res["Cache-Control"]
        js = client.get("/assets/main-B1234567.js")
        assert b"".join(js.streaming_content) == b"export {}"
        assert "javascript" in js["Content-Type"] and "immutable" in js["Cache-Control"]
        for url in [
            "/api/v1/unknown",
            "/api",
            "/assets/missing.js",
            "/assets/index.html",
            "/assets/other/file.js",
            "/anything.map",
        ]:
            assert client.get(url).status_code == 404
        assert client.post("/book/demo").status_code in (403, 405)
        assert client.get("/api/v1/health/live").json() == {"status": "live"}


def test_offline_script_is_explicit_and_not_immutable(client, tmp_path):
    with override_settings(WEB_ROOT=tmp_path):
        assert client.get("/offline.js").status_code == 404
        (tmp_path / "offline.js").write_text("self.skipWaiting()")
        script = client.get("/offline.js")
        assert script.status_code == 200 and "javascript" in script["Content-Type"]
        assert script["Cache-Control"] == "no-store"
        assert client.get("/other.js").status_code == 404
        assert client.post("/offline.js").status_code in (403, 405)
