"""独立专用空库的 HTTP 并发基线。只连接本机回环地址，不接收外部模型配置。"""

import os
import socket
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from http.server import ThreadingHTTPServer
from statistics import quantiles
from threading import Barrier, Event, Lock, Thread
from time import monotonic, sleep

import httpx
from cryptography.fernet import Fernet

from tests.process_smoke import LOCAL, Mock, call, login


class Delayed(Mock):
    lock = Lock()
    ready = Event()
    target = 0
    peak = 0
    active = 0

    def do_POST(self):
        with self.lock:
            Delayed.active += 1
            Delayed.peak = max(self.peak, self.active)
            if self.active == self.target:
                self.ready.set()
        try:
            sleep(2)
            super().do_POST()
        finally:
            with self.lock:
                Delayed.active -= 1


def exercise(url, endpoint):
    def new_client():
        return httpx.Client(base_url=url, trust_env=False, timeout=15)

    def prepare(client):
        login(client)
        p = call(client, "POST", "projects", {"title": "合成并发样书"}, 201)
        b = "projects/" + p["id"] + "/branches/" + p["main_branch_id"]
        ch = call(client, "POST", b + "/chapters", {"title": "编辑"}, 201)["id"]
        path = b + "/chapters/" + ch + "/draft"
        return client, b, path, call(client, "GET", path)["etag"]

    with ExitStack() as stack, ThreadPoolExecutor(max_workers=30) as pool:
        admin = stack.enter_context(new_client())
        login(admin)
        uid = call(admin, "GET", "me")["id"]
        subprocess.run([sys.executable, "manage.py", "grant_admin", uid], check=True, timeout=15)
        clients = [stack.enter_context(new_client()) for _ in range(30)]
        with ThreadPoolExecutor(max_workers=5) as signup:
            authors = list(signup.map(prepare, clients))
        proc = subprocess.Popen([sys.executable, "manage.py", "worker"])
        try:
            for count, limit in [(3, 1), (15, 3), (30, 8)]:
                call(admin, "PATCH", "admin/policy", {"worker_limit": limit})
                Delayed.ready.clear()
                Delayed.peak = 0
                Delayed.target = limit
                jobs = []
                for client, b, _, _ in authors[:limit]:
                    call(client, "PATCH", b.split("/branches/")[0], {"external_allowed": True})
                    profile = call(
                        client,
                        "POST",
                        "connections",
                        {
                            "name": f"local-{limit}",
                            "model_name": "local",
                            "endpoint": endpoint,
                            "secret": "local-fixture",
                        },
                        201,
                    )
                    ch = call(client, "POST", b + "/chapters", {"title": "独立候选"}, 201)["id"]
                    d = call(client, "GET", b + "/chapters/" + ch + "/draft")
                    task = call(
                        client,
                        "POST",
                        b + "/tasks",
                        {
                            "kind": "generate_chapter",
                            "chapter_id": ch,
                            "base_revision_id": d["revision_id"],
                            "instruction": "单章合成稿",
                            "model_profile_id": profile["model_profile_id"],
                        },
                        202,
                    )
                    jobs.append((client, b + "/tasks/" + task["id"]))
                assert Delayed.ready.wait(12), (count, Delayed.peak)
                barrier = Barrier(count)

                def write(index, barrier=barrier):
                    client, branch, path, tag = authors[index]
                    times = []
                    barrier.wait(timeout=10)
                    for i in range(20):
                        text = f"合成稿{index}。" + "山" * 10000 + str(i)
                        before = monotonic()
                        result = call(
                            client, "PUT", path, {"plain_text": text}, headers={"If-Match": tag}
                        )
                        times.append((monotonic() - before) * 1000)
                        tag = result["etag"]
                        assert result["plain_text"] == text
                    assert call(client, "GET", path)["plain_text"] == text
                    authors[index] = (client, branch, path, tag)
                    return times

                times = [x for series in pool.map(write, range(count)) for x in series]
                for client, path in jobs:
                    with client.stream("GET", path + "/events") as response:
                        assert response.status_code == 200
                        assert "event: completed" in list(response.iter_lines())
                    result = call(client, "GET", path)
                    assert (
                        len(result["candidates"]) == 1
                        and result["candidates"][0]["status"] == "pending"
                    )
                assert Delayed.peak == limit
                p95 = quantiles(times, n=100, method="inclusive")[94]
                print(
                    f"PASS authors={count} tasks_peak={Delayed.peak} saves={len(times)} save_p95_ms={p95:.1f}",
                    flush=True,
                )
        finally:
            proc.terminate()
            assert proc.wait(timeout=20) == 0


def main():
    if not os.environ.get("PGDATABASE", "").startswith("smoke_load_") or not os.environ.get(
        "LULLOMI_FILES"
    ):
        raise SystemExit("仅供 smoke_load_ 开头的全新测试库与专用附件目录使用")
    os.environ.pop("LULLOMI_BACKUPS", None)
    with ThreadingHTTPServer((LOCAL, 0), Delayed) as server, socket.socket() as sock:
        endpoint = f"http://{LOCAL}:{server.server_port}/v1"
        os.environ.update(
            LULLOMI_MODEL_KEY=Fernet.generate_key().decode(),
            LULLOMI_SECURE="0",
            # 全部 31 个合成账号共用一个回环地址，仅此负载脚本调整阈值。
            LULLOMI_REGISTER_LIMIT="31",
            LULLOMI_LOGIN_LIMIT="31",
            LULLOMI_PRIVATE_ENDPOINTS=endpoint,
            LULLOMI_HOSTS=LOCAL,
            DJANGO_SETTINGS_MODULE="config.settings",
        )
        import django

        django.setup()
        from django.db import connections

        from domains import models as m

        if m.Account.objects.exclude(account_kind="service").exists() or m.Task.objects.exists():
            raise SystemExit("需要全新迁移的测试库")
        connections.close_all()
        Thread(target=server.serve_forever, daemon=True).start()
        sock.bind((LOCAL, 0))
        sock.listen()
        url = f"http://{LOCAL}:{sock.getsockname()[1]}/api/v1/"
        api = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "config.asgi:application",
                "--fd",
                str(sock.fileno()),
                "--no-access-log",
                "--log-level",
                "warning",
            ],
            pass_fds=(sock.fileno(),),
        )
        try:
            exercise(url, endpoint)
        finally:
            api.terminate()
            api.wait(timeout=15)
            server.shutdown()


if __name__ == "__main__":
    main()
