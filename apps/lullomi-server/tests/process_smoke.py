"""仅针对独立的 smoke_ 库，以子进程运行 API 与 Worker。"""

import json
import os
import secrets
import socket
import subprocess
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from uuid import uuid4

import httpx
from cryptography.fernet import Fernet

LOCAL = "127.0.0.1"


class Mock(BaseHTTPRequestHandler):
    count = 0

    def log_message(self, *args):
        pass

    def do_POST(self):
        assert self.path == "/v1/chat/completions"
        assert self.headers["Authorization"] == "Bearer local-fixture"
        data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        assert data["model"] == "local" and data["stream"]
        Mock.count += 1
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        if data.get("tools"):
            assert [tool["function"]["name"] for tool in data["tools"]] == ["search_notes"]
            turns = data["messages"]
            if turns[-1]["role"] == "user":
                assert "东边的石桥" not in str(turns)
                tool = {
                    "id": "q1",
                    "type": "function",
                    "index": 0,
                    "function": {
                        "name": "search_notes",
                        "arguments": json.dumps({"query": "石桥"}),
                    },
                }
                event = {
                    "choices": [{"delta": {"tool_calls": [tool]}, "finish_reason": "tool_calls"}],
                    "usage": {"prompt_tokens": 11, "completion_tokens": 1},
                }
                self.wfile.write(
                    (
                        "data: " + json.dumps(event) + chr(10) * 2 + "data: [DONE]" + chr(10) * 2
                    ).encode()
                )
                return
            assert turns[-2]["tool_calls"][0]["id"] == turns[-1]["tool_call_id"] == "q1"
            assert (
                turns[-1]["role"] == "tool"
                and "东边的石桥" in turns[-1]["content"]
                and "秘密" not in turns[-1]["content"]
            )
        for piece in ["微风", "入夜"]:
            self.wfile.write(
                (
                    "data: " + json.dumps({"choices": [{"delta": {"content": piece}}]}) + "\n\n"
                ).encode()
            )
        self.wfile.write(
            b'data: {"usage":{"prompt_tokens":10,"completion_tokens":2}}\n\ndata: [DONE]\n\n'
        )


def call(client, method, path, data=None, status=200, **kw):
    headers = {
        "X-CSRFToken": client.cookies.get("csrftoken", ""),
        "Idempotency-Key": uuid4().hex,
        **kw.pop("headers", {}),
    }
    r = client.request(method, path, json=data, headers=headers, **kw)
    assert r.status_code == status, (method, path, r.status_code, r.headers.get("X-Request-ID"))
    return r.json()


def login(client):
    call(client, "GET", "auth/csrf")
    data = {"username": "fixture_" + uuid4().hex, "password": secrets.token_hex(24)}
    call(client, "POST", "auth/register", data, 201)
    call(client, "POST", "auth/login", data)
    return data


def worker():
    subprocess.run([sys.executable, "manage.py", "worker", "--once"], check=True, timeout=30)


def paths(a, other, endpoint):
    data = login(a)
    login(other)
    with httpx.Client(base_url=a.base_url, trust_env=False) as second:
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier

        call(second, "GET", "auth/csrf")
        call(second, "POST", "auth/login", data)
        project = call(a, "POST", "projects", {"title": "并发写作"}, 201)
        b = "projects/" + project["id"] + "/branches/" + project["main_branch_id"]
        c = b + "/chapters/" + call(a, "POST", b + "/chapters", {"title": "并发"}, 201)["id"]
        d = call(a, "GET", c + "/draft")
        start = Barrier(2)

        def race(client):
            start.wait(timeout=5)
            return client.put(
                c + "/draft",
                headers={
                    "Idempotency-Key": uuid4().hex,
                    "If-Match": d["etag"],
                    "X-CSRFToken": client.cookies.get("csrftoken"),
                },
                json={"plain_text": uuid4().hex},
            ).status_code

        with ThreadPoolExecutor(2) as pool:
            assert sorted(pool.map(race, [a, second])) == [200, 412]
        assert len(call(a, "GET", c + "/revisions")["items"]) == 2
        print("PASS two-session HTTP ETag conflict, one revision added")
    profile = call(
        a,
        "POST",
        "connections",
        {
            "name": "本地模拟",
            "model_name": "local",
            "endpoint": endpoint,
            "secret": "local-fixture",
        },
        201,
    )["model_profile_id"]
    for old in (False, True):
        p = call(a, "POST", "projects", {"title": "旧稿" if old else "新书"}, 201)
        root = "projects/" + p["id"]
        b = root + "/branches/" + p["main_branch_id"]
        call(other, "GET", root, status=404)
        if old:
            i = call(
                a,
                "POST",
                root + "/imports/preview",
                files={"file": ("sample.md", "# 序\n天亮。".encode())},
            )
            call(other, "GET", "files/" + i["file_id"], status=404)
            chapter = call(
                a, "POST", root + "/imports/" + i["id"] + "/commit", {"chapters": i["chapters"]}
            )["chapter_ids"][0]
        else:
            chapter = call(a, "POST", b + "/chapters", {"title": "序"}, 201)["id"]
        c = b + "/chapters/" + chapter
        d = call(a, "GET", c + "/draft")
        assert d["plain_text"] == ("天亮。" if old else "")
        d = call(
            a,
            "PUT",
            c + "/draft",
            {"plain_text": d["plain_text"] + "灯响。"},
            headers={"If-Match": d["etag"]},
        )
        call(
            a,
            "POST",
            c + "/finalizations",
            {"revision_id": d["revision_id"]},
            headers={"If-Match": d["etag"]},
        )
        call(a, "PATCH", root, {"external_allowed": True})
        options = {}
        if old:
            graph = {
                "nodes": [
                    {"id": "gate", "type": "author_confirm"},
                    {"id": "writer", "type": "write_candidate"},
                ],
                "edges": [["gate", "writer"]],
            }
            flow = call(a, "POST", "workflows", {"title": "人工确认", "definition": graph})
            options["workflow_version_id"] = flow["id"]
        task = call(
            a,
            "POST",
            b + "/tasks",
            {
                **options,
                "kind": "generate_chapter",
                "base_revision_id": d["revision_id"],
                "model_profile_id": profile,
                "instruction": "续写一句",
                "chapter_id": chapter,
            },
            202,
        )
        path = b + "/tasks/" + task["id"]
        url = path + "/events"
        call(other, "GET", url, status=404)
        with a.stream("GET", url) as stream:
            assert stream.status_code == 200 and next(stream.iter_lines()) == "id: 1"
        worker()
        worker()
        if old:
            paused = call(a, "GET", path)
            assert paused["status"] == "awaiting_confirmation" and Mock.count == 1
            call(
                a,
                "POST",
                path + "/actions",
                {"action": "confirm", "expected_generation": paused["generation"]},
            )
            worker()
            print("PASS waiting for author survives Worker restart without dispatch")
        response = a.get(url, headers={"Last-Event-ID": "1"})
        lines = response.text.splitlines()
        seq = [int(s[4:]) for s in lines if s.startswith("id: ")]
        assert (
            seq == list(range(2, len(seq) + 2))
            and lines.count("event: delta") == 2
            and "event: completed" in lines
        ), seq
        result = call(a, "GET", path)
        assert result["status"] == "completed"
        h = call(a, "GET", c + "/draft")
        assert h["final_id"] == h["revision_id"] == d["revision_id"]
        new = call(
            a,
            "POST",
            b + "/suggestions/" + result["candidates"][0]["id"] + "/apply",
            {},
            headers={"If-Match": h["etag"]},
        )
        assert (
            new["plain_text"] == d["plain_text"] + "微风入夜"
            and new["final_id"] == d["revision_id"]
        )
        call(
            a,
            "POST",
            c + "/finalizations",
            {"revision_id": new["revision_id"]},
            headers={"If-Match": new["etag"]},
        )
        file = call(a, "POST", root + "/exports", {"format": "txt"})["file_id"]
        assert new["plain_text"] in a.get("files/" + file).text
        call(other, "GET", "files/" + file, status=404)
    assert call(a, "GET", "me/usage")["calls"] == Mock.count == 2
    print(
        "PASS 4 writing paths, 2 authors, 2 independent worker restarts, 2 streams resumed, 2 model calls, file isolation"
    )

    resource = call(
        a, "POST", "resources", {"title": "渡口", "body": "东边的石桥" + chr(10) + "秘密"}
    )
    call(a, "PUT", "resources/" + resource["id"] + "/grants", {"project_id": p["id"]})
    role = call(
        a,
        "POST",
        "agents",
        {"title": "核查", "definition": {"prompt": "核查路线", "tools": ["search_notes"]}},
    )
    graph = {"nodes": [{"id": "w", "type": "write_candidate", "agent_version_id": role["id"]}]}
    flow = call(a, "POST", "workflows", {"title": "先查资料", "definition": graph})
    request = {
        "kind": "generate_chapter",
        "workflow_version_id": flow["id"],
        "model_profile_id": profile,
        "instruction": "核查路线再写",
        "chapter_id": chapter,
        "base_revision_id": new["revision_id"],
        "allowed_tools": ["search_notes"],
        "max_tool_rounds": 1,
        "asset_ids": [resource["id"]],
    }
    preview = call(a, "POST", b + "/context/preview", request)
    assert preview["nodes"][0]["tools"] == ["search_notes"] and Mock.count == 2
    request["context_hash"] = preview["context_hash"]
    receipt = call(
        a, "POST", b + "/tasks", request, 202, headers={"Idempotency-Key": "one-tool-task"}
    )
    worker()
    path = b + "/tasks/" + receipt["task_id"]
    call(other, "GET", path + "/trace", status=404)
    task = call(a, "GET", path)
    assert task["status"] == "completed" and task["candidates"][0]["candidate_ref"] == "微风入夜"
    events = a.get(path + "/events").text
    assert (
        events.count("event: tool_completed") == 1
        and events.count("event: usage") == 2
        and "石桥" not in events
    )
    assert call(a, "GET", c + "/draft")["revision_id"] == new["revision_id"]
    assert (
        call(a, "POST", b + "/tasks", request, 202, headers={"Idempotency-Key": "one-tool-task"})
        == receipt
    )
    worker()
    assert call(a, "GET", "me/usage")["calls"] == Mock.count == 4
    print(
        "PASS single-chapter Agent, HTTP tool round trip, isolated SSE replay, exactly two additional model calls, original preserved"
    )


def main():
    if not os.environ.get("PGDATABASE", "").startswith("smoke_") or not os.environ.get(
        "LULLOMI_FILES"
    ):
        raise SystemExit("需要独立 smoke_ 数据库与 LULLOMI_FILES 测试目录")
    with ThreadingHTTPServer((LOCAL, 0), Mock) as server, socket.socket() as sock:
        Thread(target=server.serve_forever, daemon=True).start()
        endpoint = f"http://{LOCAL}:{server.server_port}/v1"
        os.environ.update(
            LULLOMI_MODEL_KEY=Fernet.generate_key().decode(),
            LULLOMI_SECURE="0",
            LULLOMI_PRIVATE_ENDPOINTS=endpoint,
            LULLOMI_HOSTS=LOCAL,
        )
        sock.bind((LOCAL, 0))
        sock.listen()
        url = f"http://{LOCAL}:{sock.getsockname()[1]}/api/v1/"
        proc = subprocess.Popen(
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
            with (
                httpx.Client(base_url=url, trust_env=False, timeout=10) as a,
                httpx.Client(base_url=url, trust_env=False) as other,
            ):
                assert call(a, "GET", "health/ready")["status"] == "ready"
                paths(a, other, endpoint)
        finally:
            proc.terminate()
            proc.wait(timeout=10)
            server.shutdown()


if __name__ == "__main__":
    main()
