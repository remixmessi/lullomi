"""从宿主机检查隔离部署的合成作品。仅连接明确指定的本机端口。"""

import argparse
import json
import os
from pathlib import Path
from time import monotonic
from uuid import uuid4

import httpx

from tests.process_smoke import call, login

SOURCE = "# 渡口\n灯火未熄。".encode()


def seed(client, state):
    with os.fdopen(os.open(state, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as stream:
        account = login(client)
        p = call(client, "POST", "projects", {"title": "部署验收"}, 201)
        root = "projects/" + p["id"]
        upload = call(
            client, "POST", root + "/imports/preview", files={"file": ("sample.md", SOURCE)}
        )
        imported = call(
            client,
            "POST",
            root + "/imports/" + upload["id"] + "/commit",
            {"chapters": upload["chapters"], "finalized_count": 1},
        )
        branch = root + "/branches/" + p["main_branch_id"]
        chapter = branch + "/chapters/" + imported["chapter_ids"][0]
        draft = call(client, "GET", chapter + "/draft")
        assert draft["plain_text"] == "灯火未熄。" and draft["final_id"] == draft["revision_id"]
        json.dump(
            {
                "account": account,
                "chapter": chapter,
                "file": upload["file_id"],
                "final": draft["final_id"],
            },
            stream,
        )


def check(client, state, restored):
    data = json.loads(state.read_text())
    call(client, "GET", "auth/csrf")
    call(client, "POST", "auth/login", data["account"])
    raw = client.get("files/" + data["file"])
    assert raw.status_code == 200 and raw.content == SOURCE
    path = data["chapter"] + "/draft"
    draft = call(client, "GET", path)
    assert draft["final_id"] == data["final"]
    if restored:
        assert draft["revision_id"] == data["final"] and draft["plain_text"] == "灯火未熄。"
    body = {"plain_text": draft["plain_text"] + "潮声又近。"}
    headers = {"If-Match": draft["etag"], "Idempotency-Key": uuid4().hex}
    saved = call(client, "PUT", path, body, headers=headers)
    assert saved == call(client, "PUT", path, body, headers=headers)
    assert saved["final_id"] == data["final"] and saved["revision_id"] != draft["revision_id"]
    assert saved["plain_text"] == body["plain_text"] and call(client, "GET", path) == saved


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("seed", "check", "restored"))
    parser.add_argument("port", type=int)
    parser.add_argument("state", type=Path)
    args = parser.parse_args()
    if not __debug__ or not 1024 <= args.port <= 65535:
        parser.error("需要启用断言及有效的本机测试端口")
    start = monotonic()
    url = f"http://127.0.0.1:{args.port}/api/v1/"
    with httpx.Client(base_url=url, trust_env=False, timeout=15) as client:
        assert call(client, "GET", "health/ready")["status"] == "ready"
        if args.action == "seed":
            seed(client, args.state)
        else:
            check(client, args.state, args.action == "restored")
        call(client, "POST", "auth/logout", {})
        call(client, "GET", "me", status=401)
    print(f"PASS {args.action} http_seconds={monotonic() - start:.2f}")


if __name__ == "__main__":
    main()
