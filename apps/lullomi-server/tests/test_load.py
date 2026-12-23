"""合成稿本机基线。延迟只用于诊断，目标机发布指标单独验收。"""

import json
from concurrent.futures import ThreadPoolExecutor
from statistics import quantiles
from threading import Event
from time import perf_counter, sleep

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connections

from adapters import provider
from domains import models as m
from worker.engine import tick


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("size", [10, 50, 100])
def test_write_while_analyzing(model, monkeypatch, size):
    a = model
    started = Event()
    release = Event()
    calls = []
    text = "潮水涌上石阶。" * 1428 + "雾灯照夜"
    raw = chr(10).join(f"# 章{i}{chr(10)}{text}" for i in range(size)).encode()
    preview = a.call(
        "POST",
        a.p + "/imports/preview",
        {"file": SimpleUploadedFile("fixture.md", raw)},
        upload=True,
    )
    a.call(
        "POST",
        a.p + "/imports/" + preview["id"] + "/commit",
        {"chapters": preview["chapters"], "finalized_count": size},
    )
    assert not m.Task.objects.exists()
    d = a.call("GET", a.c + "/draft")
    d = a.call("PUT", a.c + "/draft", {"plain_text": text}, etag=d["etag"])
    a.call("POST", a.c + "/finalizations", {"revision_id": d["revision_id"]}, etag=d["etag"])
    d = a.call("GET", a.c + "/draft")

    def model_reply(c, p, prompt, delta):
        calls.append(len(json.loads(prompt)["text"]))
        started.set()
        assert release.wait(20)
        sleep(0.025)
        return "[]", {}

    monkeypatch.setattr(provider, "complete", model_reply)

    def work():
        try:
            return tick()
        finally:
            connections.close_all()

    task = a.call("POST", a.b + "/analysis", {"scope": "all", "model_profile_id": a.profile}, 202)
    save = []
    search = []
    before = perf_counter()
    with ThreadPoolExecutor(max_workers=1) as pool:
        result = pool.submit(work)
        assert started.wait(10)
        try:
            for i in range(20):
                if i == 1:
                    release.set()
                start = perf_counter()
                d = a.call("PUT", a.c + "/draft", {"plain_text": text + str(i)}, etag=d["etag"])
                save.append(1000 * (perf_counter() - start))
                start = perf_counter()
                hits = a.call("GET", a.b + "/search?q=雾灯照夜&limit=5")
                search.append(1000 * (perf_counter() - start))
                assert len(hits["items"]) == 5
        finally:
            release.set()
        assert result.result(timeout=60)
    elapsed = perf_counter() - before
    assert calls == [10000] * (size + 1)
    assert a.call("GET", a.b + "/tasks/" + task["task_id"])["status"] == "completed"
    assert a.call("GET", a.c + "/draft")["plain_text"] == text + "19"

    def p95(values):
        return round(quantiles(values, n=100, method="inclusive")[94], 1)

    print(
        f"archive={size * 10000} save_p95_ms={p95(save)} search_p95_ms={p95(search)} analysis_s={elapsed:.2f}"
    )
