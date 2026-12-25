import json
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

import pytest
from django.db import connection, connections, transaction
from django.test import Client

from adapters import provider
from common.db import encode
from domains import discussions
from domains import models as m
from tests.conftest import Author
from worker import engine, planning_agent
from worker.engine import tick

URL = "/me/book-discussions"


@pytest.fixture
def chat(model, monkeypatch):
    a = model
    a.turn = {
        "question": "信来自未来",
        "model_profile_id": a.profile,
        "endpoint_version": 1,
        "profile_version": 1,
    }
    a.answer = {
        "reply": "信是谁寄的？",
        "changes": {"一句话灵感": "信来自未来", "主角与目标": "守灯人"},
        "directions": [{"title": x, "body": x + "的故事"} for x in ("灯塔", "海港", "渔船")],
    }

    def respond(conn, profile, prompt, delta):
        a.calls.append(json.loads(prompt))
        return json.dumps(a.answer), {"prompt_tokens": 5}

    monkeypatch.setattr(provider, "complete", respond)
    return a


def test_conversation_then_confirm(chat):
    a = chat
    before = m.Project.objects.count()
    one = a.call("POST", URL, a.turn, 202, key="one")
    assert a.call("POST", URL, a.turn, 202, key="one") == one
    first = URL + "/" + one["task_id"]
    a.call("POST", first + "/confirm", {"title": "过早"}, 409)
    assert tick()
    result = a.call("GET", first)
    assert result["draft"]["主角与目标"] == "守灯人" and len(result["turns"]) == 1
    assert len(result["turns"][0]["directions"]) == 3
    data = a.turn | {
        "previous_id": one["task_id"],
        "question": "是她自己",
        "draft": result["draft"] | {"主角与目标": "邮差"},
        "locked": ["主角与目标"],
    }
    a.answer.update(
        reply="命名为明日来信如何？",
        changes={"书名": "明日来信", "主角与目标": "船长"},
        directions=[],
    )
    two = a.call("POST", URL, data, 202)
    a.call("POST", URL, data, 409)
    assert tick() and len(a.calls) == 2
    assert [call["prompt"] for call in a.calls] == [discussions.PROMPT] * 2
    assert a.calls[1]["history"] == [{"question": "信来自未来", "reply": "信是谁寄的？"}]
    assert "海港的故事" not in str(a.calls[1]) and "灯下" not in str(a.calls[1])
    last = URL + "/" + two["task_id"]
    result = a.call("GET", last)
    assert result["draft"]["主角与目标"] == "邮差" and result["draft"]["书名"] == "明日来信"
    assert len(result["turns"]) == 2 and len(a.call("GET", URL)["items"]) == 1
    assert m.Project.objects.count() == before and m.ModelCall.objects.count() == 2
    assert not m.Task.objects.filter(kind="book_discussion", project_id__isnull=False).exists()
    payload = {
        "title": "明信片",
        "genre": "悬疑",
        "synopsis": "跨时来信",
        "language": "en",
        "word_target": 80000,
        "guide": {
            "step": 4,
            "fields": {"主角与目标": "邮差", "全书大纲": "寻找寄信人"},
            "locked": ["主角与目标"],
        },
    }
    a.call("POST", first + "/confirm", payload, 409)
    a.call("POST", last + "/confirm", payload | {"title": "   "}, 422)
    a.call("POST", last + "/confirm", payload | {"synopsis": "\x00"}, 422)
    a.call(
        "POST", last + "/confirm", payload | {"guide": {"step": 4, "fields": {"无效": "x"}}}, 422
    )
    assert m.Project.objects.count() == before
    assert not m.WritingGoal.objects.exists() and not m.PlanningItem.objects.exists()
    book = a.call("POST", last + "/confirm", payload, 201, key="confirm")
    assert a.call("POST", last + "/confirm", payload, 201, key="confirm") == book
    a.call("POST", last + "/confirm", payload, 409)
    assert m.Project.objects.count() == before + 1
    settings = a.call("GET", "/projects/" + book["id"])
    assert settings["language"] == "en" and settings["word_target"] == 80000
    assert not settings["external_allowed"] and book["title"] == "明信片"
    assert not m.Chapter.objects.filter(project_id=book["id"]).exists()
    assert m.PlanningItem.objects.get(project_id=book["id"]).proposal["guide"] == payload["guide"]
    assert m.OutlineNode.objects.get(project_id=book["id"]).body == "寻找寄信人"
    assert not a.call("GET", URL)["items"] and not tick()


def test_old_task_scope_blocks_dispatch_until_upgrade(chat):
    # 复现 0004 只接收作品和拆书的约束，回滚模拟 DDL 后可用原键再提交。
    before = m.IdempotencyRecord.objects.count()
    with transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute(
                "ALTER TABLE lullomi.task ADD CONSTRAINT task_check2 "
                "CHECK (scope IN ('project', 'study'))"
            )
        error = chat.call("POST", URL, chat.turn, 409, key="upgrade")
        assert error["code"] == "discussion_upgrade_required"
        assert "0005" in error["message"] and not error["retryable"]
        assert not m.Task.objects.exists() and not m.Outbox.objects.exists()
        assert m.IdempotencyRecord.objects.count() == before and not chat.calls
        transaction.set_rollback(True)
    chat.call("POST", URL, chat.turn, 202, key="upgrade")
    assert tick() and len(chat.calls) == 1


def test_other_discussion_conflict_is_not_an_upgrade_error(chat):
    with connection.cursor() as cursor:
        cursor.execute(
            "ALTER TABLE lullomi.task ADD CONSTRAINT fixture_other CHECK (kind <> 'book_discussion')"
        )
    error = chat.call("POST", URL, chat.turn, 409)
    assert error["code"] == "conflict" and not chat.calls


def test_discussion_access_and_revocation(chat):
    a = chat
    a.call("POST", URL, a.turn | {"endpoint_version": 2}, 409)
    a.call("POST", URL, a.turn | {"question": " "}, 422)
    one = a.call("POST", URL, a.turn, 202)
    assert tick()
    path = URL + "/" + one["task_id"]
    other = Author("other")
    other.call("GET", path, status=404)
    other.call("GET", path + "/events", status=404)
    other.call("POST", path + "/confirm", {"title": "不可见"}, 404)
    other.call("POST", URL, a.turn | {"previous_id": one["task_id"]}, 404)
    assert not other.call("GET", URL)["items"]
    two = a.call("POST", URL, a.turn | {"previous_id": one["task_id"]}, 202)
    a.call("PATCH", "/me/preferences", {"external_allowed": False})
    assert not tick() and len(a.calls) == 1
    assert a.call("GET", URL + "/" + two["task_id"])["status"] == "stale"
    a.call("POST", URL, a.turn, 403)
    assert m.Project.objects.count() == 1


def test_invalid_discussion_output(chat):
    a = chat
    a.answer["changes"]["external_allowed"] = "true"
    task = a.call("POST", URL, a.turn, 202)
    assert tick()
    path = URL + "/" + task["task_id"]
    assert a.call("GET", path)["status"] == "failed"
    a.call("POST", path + "/confirm", {"title": "不可建书"}, 409)
    assert m.Project.objects.count() == 1


def test_draft_is_not_validated_as_a_book_when_sending(chat):
    a = chat
    draft = {"书名": "", "目标字数": "待定", "创作语言": "讨论中"}
    one = a.call("POST", URL, a.turn | {"draft": draft}, 202)
    assert tick() and a.calls[0]["draft"] == draft
    two = a.call("POST", URL, a.turn | {"previous_id": one["task_id"]}, 202)
    assert tick() and a.calls[1]["draft"]["书名"] == ""
    assert a.call("GET", URL + "/" + two["task_id"])["status"] == "completed"
    assert m.Project.objects.count() == 1


def test_revoked_conversation_cannot_create_or_continue(chat):
    a = chat
    task = a.call("POST", URL, a.turn, 202)["task_id"]
    assert tick()
    for allowed in (False, True):
        a.call("PATCH", "/me/preferences", {"external_allowed": allowed})
        error = a.call("POST", f"{URL}/{task}/confirm", {"title": "来信"}, 409)
        assert error["code"] == "stale_result"
    a.call("POST", URL, a.turn | {"previous_id": task}, 409)
    assert m.Project.objects.count() == 1 and not tick()


def test_revoke_while_discussing(chat, monkeypatch):
    a = chat

    def delayed(*args):
        a.call("PATCH", "/me/preferences", {"external_allowed": False})
        return json.dumps(a.answer), {"prompt_tokens": 5}

    monkeypatch.setattr(provider, "complete", delayed)
    task = a.call("POST", URL, a.turn, 202)["task_id"]
    assert tick()
    result = a.call("GET", f"{URL}/{task}")
    assert result["status"] == "stale" and not result["turns"] and not result["draft"]
    assert m.Project.objects.count() == 1 and not tick()


@pytest.mark.django_db(transaction=True)
def test_concurrent_confirmation(chat):
    task = chat.call("POST", URL, chat.turn, 202)["task_id"]
    assert tick()
    barrier = Barrier(2)

    def confirm(title):
        client = Client(enforce_csrf_checks=True)
        client.cookies.update(chat.client.cookies)
        try:
            barrier.wait(timeout=5)
            return client.post(
                f"/api/v1{URL}/{task}/confirm",
                {"title": title},
                content_type="application/json",
                HTTP_IDEMPOTENCY_KEY=uuid4().hex,
                HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value,
            ).status_code
        finally:
            connections.close_all()

    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(confirm, ["昨日", "明日"])) == [201, 409]
    created = chat.call("GET", f"{URL}/{task}")["project_id"]
    assert m.Project.objects.get(id=created).title in ("昨日", "明日")
    assert m.Project.objects.count() == 2 and len(chat.calls) == 1


def test_stop_and_continue_without_resending(chat):
    task = chat.call("POST", URL, chat.turn, 202)["task_id"]
    path = f"{URL}/{task}"
    stop = {"expected_generation": 1}
    Author("other").call("POST", path + "/stop", stop, 404)
    chat.call("POST", path + "/stop", {"expected_generation": 2}, 409)
    for key in ["stop", "stop", "other-stop"]:
        assert chat.call("POST", path + "/stop", stop, key=key)["status"] == "cancelled"
    assert not tick() and not chat.calls
    chat.call("POST", path + "/confirm", {"title": "禁建"}, 409)
    chat.call("POST", URL, chat.turn | {"previous_id": task, "question": "别的问题"}, 202)
    assert tick() and chat.calls[0]["history"] == []


def test_partial_stream_replay_and_late_output(chat, monkeypatch):
    task = chat.call("POST", URL, chat.turn, 202)["task_id"]
    path = f"{URL}/{task}"

    def slow(conn, profile, prompt, delta):
        raw = json.dumps(
            {"changes": {"书名": "不要泄漏"}, "reply": '灯塔\n"潮汐"🌊'}, ensure_ascii=True
        )
        for char in raw:
            delta(char)
        delta.flush()
        detail = chat.call("GET", path)
        assert detail["partial"] == '灯塔\n"潮汐"🌊'
        assert detail["last_seq"] < 12 and not detail["draft"]
        chat.call("POST", path + "/stop", {"expected_generation": 1})
        return raw, {"prompt_tokens": 10}

    monkeypatch.setattr(provider, "complete", slow)
    assert tick()
    row = chat.call("GET", path)
    assert row["status"] == "cancelled" and row["partial"].endswith("🌊")
    assert not row["draft"] and not row["turns"]
    assert m.TaskEvent.objects.filter(task_id=task).latest("seq").kind == "cancelled"
    assert not m.NodeRun.objects.filter(task_id=task, status="running").exists()


def configure_context(a, window, output):
    path = (
        "/connections/" + a.call("GET", "/connections")["items"][0]["id"] + "/profiles/" + a.profile
    )
    updated = a.call(
        "PATCH",
        path,
        {
            "lock_version": a.turn["profile_version"],
            "settings": {"context_window": window, "max_tokens": output},
        },
    )
    a.turn["profile_version"] = updated["lock_version"]


@pytest.mark.parametrize("prompt", [discussions.COMPACT_PROMPT, discussions.PROMPT])
def test_planning_prompt_contains_all_prohibited_behaviors(prompt):
    assert "你叫「叙白」" in prompt and "知墨" not in prompt
    heading = "# 十四、禁止行为"
    assert prompt.count(heading) == 1
    section = prompt.split(heading, 1)[1].strip().split("\n\n", 1)[0]
    rules = section.splitlines()
    assert len(rules) == 20
    assert all(rule.startswith(f"{i}. ") for i, rule in enumerate(rules, 1))
    assert "候选创意当作正式设定" in rules[4]
    assert "作者可见的回复" in rules[14]
    assert "转为正文创作" in rules[18]
    assert "打断有价值的灵感讨论" in rules[19]
    assert "只输出 JSON 对象" in prompt
    if prompt == discussions.PROMPT:
        assert all(
            f"\n# {chapter}、" in prompt
            for chapter in [
                "一",
                "二",
                "三",
                "四",
                "五",
                "六",
                "七",
                "八",
                "九",
                "十",
                "十一",
                "十二",
                "十三",
                "十四",
                "十五",
                "十六",
            ]
        )
        assert "## 35. 后续策划计划" in prompt
    else:
        assert "# 十二、完整小说策划书结构" not in prompt
        assert len(encode(prompt)) <= len(encode(discussions.LEGACY_PROMPT))


@pytest.mark.parametrize(
    ("window", "output", "question"),
    [(2048, 1024, "abcdefghijkl"), (2048, 1024, "甲" * 186), (8192, 4096, "甲" * 3000)],
)
def test_compact_prompt_preserves_legacy_window_requests(chat, window, output, question):
    configure_context(chat, window, output)
    data = chat.turn | {"question": question}
    view = chat.call("POST", URL + "/context/preview", data)
    assert view["after_chars"] <= view["limit"]
    task = chat.call("POST", URL, data | {"context_hash": view["context_hash"]}, 202)
    assert tick()
    assert (
        m.Task.objects.get(id=task["task_id"]).input_refs["planning_prompt"]
        == discussions.COMPACT_PROMPT
    )
    assert len(chat.calls) == 1
    assert len(encode(chat.calls[0])) == view["after_chars"] <= view["limit"]


def test_prompt_selection_uses_actual_size_at_threshold(chat):
    for limit in (32767, 32768):
        configure_context(chat, limit + 1, 1)
        data = chat.turn | {
            "question": "问题" * 10000,
            "draft": {"作品简介": "简介" * 1500},
        }
        view = chat.call("POST", URL + "/context/preview", data)
        assert view["after_chars"] <= limit
        task = chat.call("POST", URL, data | {"context_hash": view["context_hash"]}, 202)
        assert tick()
        row = m.Task.objects.get(id=task["task_id"])
        assert row.input_refs["planning_prompt"] == discussions.COMPACT_PROMPT
        assert chat.calls[-1]["prompt"] == discussions.COMPACT_PROMPT
        assert view["after_chars"] == len(encode(chat.calls[-1]))


def test_prompt_selection_respects_exact_serialized_limit(chat):
    data = {"question": "潮水把昨天送回来了", "draft": {"作品简介": '有"回声"\n也有静默'}}
    preview = URL + "/context/preview"
    full_size = chat.call("POST", preview, chat.turn | data)["after_chars"]
    for limit, prompt in (
        (full_size, discussions.PROMPT),
        (full_size - 1, discussions.COMPACT_PROMPT),
    ):
        configure_context(chat, limit + 1, 1)
        view = chat.call("POST", preview, chat.turn | data)
        chat.call("POST", URL, chat.turn | data | {"context_hash": view["context_hash"]}, 202)
        assert tick()
        assert chat.calls[-1]["prompt"] == prompt
        assert len(encode(chat.calls[-1])) == view["after_chars"] <= limit

    size = len(encode(chat.calls[-1]))
    configure_context(chat, size, 1)
    count = m.Task.objects.count()
    for path in (preview, URL):
        error = chat.call("POST", path, chat.turn | data, 413)
        assert error["code"] == "narrow_selection"
    assert m.Task.objects.count() == count and not tick() and len(chat.calls) == 2


def test_compact_prompt_preserves_recent_turn_when_full_prompt_requires_compaction(chat):
    configure_context(chat, 16001, 1)
    chat.answer["reply"] = "潮汐" * 1800
    first = chat.call("POST", URL, chat.turn, 202)["task_id"]
    assert tick() and chat.calls[0]["prompt"] == discussions.PROMPT

    data = chat.turn | {"previous_id": first}
    view = chat.call("POST", URL + "/context/preview", data)
    assert view["covered"] == 0 and view["summary"] == ""
    chat.call("POST", URL, data | {"context_hash": view["context_hash"]}, 202)
    assert tick()
    assert chat.calls[1]["prompt"] == discussions.COMPACT_PROMPT
    assert chat.calls[1]["history"] == [
        {"question": chat.turn["question"], "reply": chat.answer["reply"]}
    ]


@pytest.mark.parametrize("small_window", [False, True])
def test_queued_discussion_uses_frozen_prompt(chat, monkeypatch, small_window):
    if small_window:
        configure_context(chat, 8192, 4096)
    view = chat.call("POST", URL + "/context/preview", chat.turn)
    task = chat.call("POST", URL, chat.turn | {"context_hash": view["context_hash"]}, 202)[
        "task_id"
    ]
    frozen = m.Task.objects.get(id=task).input_refs["planning_prompt"]
    monkeypatch.setattr(discussions, "PROMPT", "后续版本的策划规则")
    monkeypatch.setattr(discussions, "COMPACT_PROMPT", "后续版本的小窗口规则")
    assert tick()
    assert chat.calls[0]["prompt"] == frozen
    assert len(encode(chat.calls[0])) == view["after_chars"]


@pytest.mark.parametrize("long_question", [False, True])
def test_pre_upgrade_queued_discussion_keeps_original_request(chat, monkeypatch, long_question):
    def legacy_prepare(refs, rows, old, data, conn, model):
        view = planning_agent.prepare(
            refs,
            rows,
            old,
            discussions.LEGACY_PROMPT,
            data.compact,
            data.summary,
            conn.protocol,
            model,
        )
        return refs, view

    data = chat.turn
    if long_question:
        configure_context(chat, 32769, 1)
        data = chat.turn | {"question": "甲" * 20000, "draft": {"作品简介": "乙" * 3000}}
    with monkeypatch.context() as patch:
        patch.setattr(discussions, "prepare_prompt", legacy_prepare)
        view = chat.call("POST", URL + "/context/preview", data)
        task = chat.call("POST", URL, data | {"context_hash": view["context_hash"]}, 202)

    refs = m.Task.objects.get(id=task["task_id"]).input_refs
    assert "planning_prompt" not in refs
    expected = planning_agent.message(refs, [], discussions.LEGACY_PROMPT)
    assert tick() and len(chat.calls) == 1
    assert encode(chat.calls[0]) == expected
    assert len(expected) == view["after_chars"]


def test_pre_upgrade_worker_rejects_frozen_discussion_before_external_call(chat, monkeypatch):
    task = chat.call("POST", URL, chat.turn, 202)
    authorization = engine._authorization

    def legacy_authorization(uid, pid, refs, targets):
        return authorization(
            uid, pid, {k: v for k, v in refs.items() if k != "planning_prompt"}, targets
        )

    monkeypatch.setattr(engine, "_authorization", legacy_authorization)
    assert not tick()
    row = m.Task.objects.get(id=task["task_id"])
    assert (row.status, row.queue_reason) == ("stale", "authorization_changed")
    assert not chat.calls and not m.ModelCall.objects.exists()


def test_planning_prompt_is_fixed_and_counted_in_preview(chat, monkeypatch):
    preview = URL + "/context/preview"
    for field in ("prompt", "planning_prompt", "agent_version_id"):
        data = chat.turn | {field: str(uuid4())}
        chat.call("POST", preview, data, 422)
        chat.call("POST", URL, data, 422)

    with monkeypatch.context() as patch:
        patch.setattr(discussions, "PROMPT", "旧版策划规则")
        old = chat.call("POST", preview, chat.turn)
    chat.call("POST", URL, chat.turn | {"context_hash": old["context_hash"]}, 409)
    assert not chat.calls and not m.Task.objects.exists()

    view = chat.call("POST", preview, chat.turn)
    chat.call("POST", URL, chat.turn | {"context_hash": view["context_hash"]}, 202)
    assert tick() and len(chat.calls) == 1
    payload = chat.calls[0]
    assert view["after_chars"] == len(encode(payload))
    assert payload["question"] == chat.turn["question"]
    assert payload["prompt"] == discussions.PROMPT
    assert "小说策划师" in payload["prompt"]
    assert "已确认、暂定、候选、已废弃" in payload["prompt"]
    assert all(
        section in payload["prompt"]
        for section in (
            "世界观构建",
            "力量体系与金手指设计",
            "人物塑造",
            "商业网络小说策划能力",
            "完整小说策划书结构",
            "十四、禁止行为",
        )
    )
    assert all(key in payload["prompt"] for key in discussions.KEYS)


def test_book_discussion_inherits_window_and_switches_models(chat):
    a = chat
    preview = URL + "/context/preview"
    assert a.call("POST", preview, a.turn)["limit"] == 64000
    a.call("POST", preview, a.turn | {"context_chars": 120000}, 422)
    configure_context(a, 1000000, 131072)
    view = a.call("POST", preview, a.turn)
    assert view["limit"] == 868928
    task = a.call("POST", URL, a.turn | {"context_hash": view["context_hash"]}, 202)
    assert m.Task.objects.get(id=task["task_id"]).input_refs["context_chars"] == 868928
    assert tick()
    assert a.calls[0]["prompt"] == discussions.PROMPT
    assert "# 十二、完整小说策划书结构" in a.calls[0]["prompt"]
    assert view["after_chars"] == len(encode(a.calls[0]))
    path = "/connections/" + a.call("GET", "/connections")["items"][0]["id"] + "/profiles"
    other = a.call(
        "POST",
        path,
        {"model_name": "small", "settings": {"context_window": 8192, "max_tokens": 4096}},
        201,
    )
    data = a.turn | {
        "previous_id": task["task_id"],
        "model_profile_id": other["id"],
        "profile_version": 1,
    }
    assert a.call("POST", preview, data)["limit"] == 4096
    a.call("POST", URL, data | {"question": "甲" * 5000}, 413)
    assert len(a.calls) == 1 and m.Task.objects.count() == 1
    small = a.call("POST", preview, data)
    a.call("POST", URL, data | {"context_hash": small["context_hash"]}, 202)
    assert tick() and len(a.calls) == 2
    payload = a.calls[-1]
    assert small["after_chars"] == len(encode(payload)) <= 4096
    assert payload["prompt"] == discussions.COMPACT_PROMPT
    assert payload["history"] and "只输出 JSON 对象" in payload["prompt"]


def test_context_checkpoint_branch_and_tool_boundaries(chat, monkeypatch):
    configure_context(chat, 8000, 2000)
    ids = []
    for i in range(4):
        chat.answer["reply"] = "记得灯塔吗？" + "海风" * 1000
        data = chat.turn | {
            "question": f"决定第{i}次去灯塔",
            "previous_id": ids[-1] if ids else None,
        }
        ids.append(chat.call("POST", URL, data, 202)["task_id"])
        assert tick()
    preview_url = URL + "/context/preview"
    data = chat.turn | {
        "previous_id": ids[-1],
        "tools": True,
        "draft": {"主角与目标": "船长"},
        "locked": ["主角与目标"],
    }
    view = chat.call("POST", preview_url, data)
    assert 0 < view["covered"] < 4 and view["after_chars"] <= 6000 < view["before_chars"]
    assert "灯塔" in view["summary"] and "海港的故事" not in view["summary"]
    assert len(chat.calls) == 4
    chat.call("POST", URL, data | {"context_hash": "stale"}, 409)
    calls = []

    def lookup(conn, profile, prompt, delta):
        calls.append(prompt)
        if len(calls) == 1:
            return provider.ToolBatch(
                [
                    {
                        "id": "x",
                        "type": "function",
                        "function": {"name": "search_history", "arguments": '{"query":"第0次"}'},
                    }
                ]
            ), {}
        assert "第0次" in prompt.messages[-1]["content"] and "海港的故事" not in str(
            prompt.messages
        )
        return json.dumps(chat.answer), {"completion_tokens": 2}

    monkeypatch.setattr(provider, "complete", lookup)
    key = chat.call("POST", URL, data | {"context_hash": view["context_hash"]}, 202)["task_id"]
    assert tick()
    detail = chat.call("GET", URL + "/" + key)
    assert detail["status"] == "completed" and len(detail["turns"]) == 5
    assert detail["draft"]["主角与目标"] == "船长" and detail["tools"][0]["matches"] == 1
    assert len(calls) == 2 and detail["usage"][-1]["output_tokens"] == 2
    for request in calls:
        payload = json.loads(request.messages[1]["content"])
        assert payload["prompt"] == discussions.COMPACT_PROMPT
        assert payload["history"][-1]["question"] == "决定第3次去灯塔"
    fork = chat.turn | {"previous_id": ids[1], "mode": "fork", "compact": True}
    assert chat.call("POST", preview_url, fork)["covered"] == 1
    chat.call("POST", URL, fork, 202)
    assert chat.call("GET", URL + "/" + ids[1])["next_id"] == ids[2]
    assert len(chat.call("GET", URL)["items"]) == 2


def test_redirect_and_followup_ownership(chat):
    task = chat.call("POST", URL, chat.turn, 202)["task_id"]
    path = f"{URL}/{task}"
    queue = {"questions": ["待发甲", "待发乙"], "expected_version": 0}
    for key in ("add", "add"):
        assert chat.call("POST", path + "/queue", queue, key=key)["queue_version"] == 1
    chat.call("POST", path + "/queue", queue, 409)
    other = Author("other")
    other.call("POST", path + "/queue", queue, 404)
    redirect = chat.turn | {"previous_id": task, "question": "重新思考", "mode": "steer"}
    other.call("POST", URL + "/context/preview", redirect, 404)
    chat.call("POST", URL, redirect | {"profile_version": 2}, 409)
    assert chat.call("GET", path)["status"] == "queued"
    new = chat.call("POST", URL, redirect, 202, key="steer")
    assert chat.call("POST", URL, redirect, 202, key="steer") == new
    assert chat.call("GET", path)["status"] == "cancelled"
    assert tick() and not tick() and len(chat.calls) == 1
    assert "待发" not in str(chat.calls)
    path = URL + "/" + new["task_id"]
    assert chat.call("GET", path)["questions"] == queue["questions"]
    data = chat.turn | {"previous_id": new["task_id"], "queued_index": 0, "queue_version": 0}
    chat.call("POST", URL, data | {"queue_version": 2}, 409)
    last = chat.call("POST", URL, data, 202)["task_id"]
    assert chat.call("GET", URL + "/" + last)["questions"] == ["待发乙"]


@pytest.mark.parametrize(
    "name,expected", [("unapproved", "tool_not_allowed"), ("search_history", "tool_repeated")]
)
def test_agent_denies_unapproved_or_looping_tools(chat, monkeypatch, name, expected):
    def lookup(conn, profile, prompt, delta):
        chat.calls.append(prompt)
        return provider.ToolBatch(
            [
                {
                    "id": str(len(chat.calls)),
                    "type": "function",
                    "function": {"name": name, "arguments": '{"query":"灯塔"}'},
                }
            ]
        ), {}

    monkeypatch.setattr(provider, "complete", lookup)
    task = chat.call("POST", URL, chat.turn | {"tools": True}, 202)["task_id"]
    assert tick() and not tick()
    detail = chat.call("GET", URL + "/" + task)
    assert detail["status"] == "failed" and detail["reason"] == expected
    assert len(chat.calls) == (1 if name == "unapproved" else 2)
    assert not detail["draft"] and m.Project.objects.count() == 1


def test_unknown_result_requires_explicit_resolution(chat, monkeypatch):
    def interrupt(conn, profile, prompt, delta):
        chat.calls.append(prompt)
        delta('{"reply":"收到半句')
        delta.flush()
        raise EOFError

    monkeypatch.setattr(provider, "complete", interrupt)
    task = chat.call("POST", URL, chat.turn, 202)["task_id"]
    assert tick() and not tick() and len(chat.calls) == 1
    path = URL + "/" + task
    row = chat.call("GET", path)
    assert row["status"] == "uncertain" and row["partial"] == "收到半句"
    chat.call("POST", URL, chat.turn | {"previous_id": task}, 409)
    chat.call("POST", path + "/stop", {"expected_generation": 1})
    chat.call("POST", URL, chat.turn | {"previous_id": task}, 202)
    assert len(chat.calls) == 1


def test_long_history_compaction_retains_author_decisions(chat):
    configure_context(chat, 40000, 8000)
    data = chat.turn | {
        "draft": {"主角与目标": "邮差"},
        "locked": ["主角与目标"],
    }
    for i in range(9):
        chat.answer.update(reply="信" * 16000, memory=f"第{i}个决定，待确认来信人。")
        data["question"] = f"第{i}次提问"
        view = chat.call("POST", URL + "/context/preview", data)
        assert view["after_chars"] <= 32000
        data["previous_id"] = chat.call(
            "POST", URL, data | {"context_hash": view["context_hash"]}, 202
        )["task_id"]
        assert tick()
    assert view["before_chars"] > 120000
    assert len(chat.calls[-1]["history"]) == 1 and "第0个决定" in chat.calls[-1]["summary"]
    assert chat.calls[-1]["draft"]["主角与目标"] == "邮差"
    assert len(chat.call("GET", URL + "/" + data["previous_id"])["turns"]) == 9
    data["summary"] = "作者已核定纪要"
    view = chat.call("POST", URL + "/context/preview", data)
    assert view["summary"] == data["summary"]
    chat.call(
        "POST",
        URL,
        data
        | {"question": "甲" * 20000, "draft": {"主角与目标": "乙" * 10000, "书名": "丙" * 5000}},
        413,
    )


@pytest.mark.django_db(transaction=True)
def test_stream_resume_after_cancel(chat, monkeypatch):
    from tests.test_handoff import check_stream

    task = chat.call("POST", URL, chat.turn, 202)["task_id"]
    path = URL + "/" + task

    def reply(conn, profile, prompt, delta):
        delta('{"reply":"风从海上来')
        delta.flush()
        chat.call("POST", path + "/stop", {"expected_generation": 1})
        delta('。","changes":{"书名":"已失效"}}')
        delta.flush()
        raise AssertionError("迟到的数据不应提交")

    monkeypatch.setattr(provider, "complete", reply)
    assert tick()
    check_stream(chat, path, "cancelled")
    row = chat.call("GET", path)
    assert row["partial"] == "风从海上来" and not row["draft"]
    assert not m.TaskEvent.objects.filter(task_id=task, payload_ref__contains="已失效").exists()
    assert m.ModelCall.objects.get().status == "uncertain"


def test_abort_at_tool_boundary_and_no_automatic_retry(chat, monkeypatch):
    task = chat.call("POST", URL, chat.turn | {"tools": True}, 202)["task_id"]
    path = URL + "/" + task

    def tool(conn, profile, prompt, delta):
        chat.calls.append(prompt)
        chat.call("POST", path + "/stop", {"expected_generation": 1})
        return provider.ToolBatch(
            [
                {
                    "id": "query",
                    "type": "function",
                    "function": {"name": "search_history", "arguments": '{"query":"信"}'},
                }
            ]
        ), {}

    monkeypatch.setattr(provider, "complete", tool)
    assert tick() and not tick()
    row = chat.call("GET", path)
    assert len(chat.calls) == 1 and row["status"] == "cancelled" and not row["tools"]


def test_idle_heartbeat_does_not_hold_worker_forever(chat, monkeypatch):
    from worker import discussion_stream

    def idle(conn, profile, prompt, delta):
        chat.calls.append(prompt)
        monkeypatch.setattr(discussion_stream, "monotonic", lambda: delta.started + 91)
        delta(None)

    monkeypatch.setattr(provider, "complete", idle)
    task = chat.call("POST", URL, chat.turn, 202)["task_id"]
    assert tick() and not tick()
    row = chat.call("GET", URL + "/" + task)
    assert len(chat.calls) == 1 and row["status"] == "uncertain" and row["reason"] == "TimeoutError"


def test_session_titles_and_follow_up_are_private(chat):
    prompt = {"prompt": "信是谁寄的？", "options": ["未来的自己", "陌生的船长"]}
    chat.answer.update(reply="寄信人尚未确定。", follow_up=prompt, directions=[])
    first = chat.call("POST", URL, chat.turn, 202)["task_id"]
    assert tick()
    assert chat.call("GET", URL + "/" + first)["turns"][0]["follow_up"] == prompt
    answer = chat.turn | {"previous_id": first, "question": "信是谁寄的？\n我选未来的自己"}
    chat.answer.pop("follow_up")
    second = chat.call("POST", URL, answer, 202)["task_id"]
    assert tick()
    assert chat.calls[1]["history"][0]["reply"] == "寄信人尚未确定。\n信是谁寄的？"
    assert "陌生的船长" not in str(chat.calls[1])
    assert chat.calls[1]["question"] == answer["question"]
    branch = chat.call("POST", URL, answer | {"mode": "fork", "question": "灯塔小路"}, 202)[
        "task_id"
    ]
    page = chat.call("GET", URL + "?limit=1")
    assert page["next_cursor"] == 1 and page["items"][0]["id"] == branch
    assert page["items"][0]["title"] == "灯塔小路" and page["items"][0]["created_at"]
    tail = chat.call("GET", URL + "?cursor=1")["items"]
    assert len(tail) == 1 and tail[0]["id"] == second
    assert tail[0]["title"] == chat.turn["question"] and tail[0]["question"] == answer["question"]
    assert not Author("another").call("GET", URL)["items"]
    assert tick()
    chat.call("POST", URL, chat.turn | {"previous_id": branch, "question": "继续"}, 202)
    assert chat.call("GET", URL)["items"][0]["title"] == "灯塔小路"


@pytest.mark.parametrize(
    "options", [["A"], ["A", " A "], ["A", " "], ["A", "B\x00"], list("1234567")]
)
def test_invalid_follow_up_never_commits(chat, options):
    chat.answer["follow_up"] = {"prompt": "下一步？", "options": options}
    task = chat.call("POST", URL, chat.turn, 202)["task_id"]
    assert tick()
    result = chat.call("GET", URL + "/" + task)
    assert result["status"] == "failed" and result["draft"] == {} and result["turns"] == []


def remove_session(chat, pk, *, key=None):
    row = next(row for row in chat.call("GET", URL)["items"] if row["id"] == pk)
    version = f'"{row["lock_version"]}"'
    assert pk in chat.call("DELETE", URL + "/" + pk, etag=version, key=key)["removed_ids"]
    return version


def test_remove_session_guards_and_replay(chat):
    first = chat.call("POST", URL, chat.turn, 202)["task_id"]
    assert tick()
    last = chat.call("POST", URL, chat.turn | {"previous_id": first}, 202)["task_id"]
    assert tick()
    path = URL + "/" + last
    other = Author("other")
    other.call("DELETE", path, status=404, etag='"1"')
    chat.call("DELETE", URL + "/" + first, status=409, etag='"1"')
    chat.call("DELETE", path, status=412)
    chat.call("DELETE", path, status=412, etag='"0"')
    chat.call("PATCH", "/me/preferences", {"external_allowed": False})
    tag = remove_session(chat, last, key="delete")
    assert chat.call("DELETE", path, key="delete", etag=tag) == {"removed_ids": [last, first]}
    chat.call("DELETE", path, status=404, etag=tag)
    assert not chat.call("GET", URL)["items"]
    for pk in [first, last]:
        chat.call("GET", URL + "/" + pk, status=404)
        chat.call("GET", URL + "/" + pk + "/events", status=404)
        chat.call("POST", URL + "/" + pk + "/confirm", {"title": "误建"}, 404)
        chat.call("POST", URL + "/context/preview", chat.turn | {"previous_id": pk}, 404)
    assert not chat.call("GET", "/me/notifications")["items"]
    assert len(chat.calls) == m.ModelCall.objects.count() == 2 and not tick()


def test_remove_session_keeps_other_branches_and_book(chat):
    first = chat.call("POST", URL, chat.turn, 202)["task_id"]
    assert tick()
    fork = chat.turn | {"mode": "fork", "previous_id": first, "question": "另一条路"}
    child = chat.call("POST", URL, fork, 202)["task_id"]
    remove_session(chat, first)
    assert tick()
    chat.call("GET", URL + "/" + first, status=404)
    assert len(chat.call("GET", URL + "/" + child)["turns"]) == 2
    chat.call("POST", URL, fork, 404)
    via = fork | {"via_id": child}
    assert chat.call("GET", URL + "/" + first + "?via_id=" + child)["turns"][0]["id"] == first
    other = chat.call("POST", URL, via, 202)["task_id"]
    assert tick()
    remove_session(chat, other)
    data = chat.turn | {"previous_id": child, "question": "接下来呢"}
    last = chat.call("POST", URL, data, 202)["task_id"]
    assert tick() and len(chat.calls[-1]["history"]) == 2
    book = chat.call("POST", URL + "/" + last + "/confirm", {"title": "另一路"}, 201)
    chat.call("DELETE", URL + "/" + last, status=409, etag='"1"')
    assert chat.call("GET", "/projects/" + book["id"])["title"] == "另一路"


def test_remove_session_cancels_queue_and_keeps_parent(chat):
    parent = chat.call("POST", URL, chat.turn, 202)["task_id"]
    assert tick()
    fork = chat.turn | {"mode": "fork", "previous_id": parent}
    child = chat.call("POST", URL, fork, 202)["task_id"]
    chat.call("POST", URL + "/" + child + "/stop", {"expected_generation": 1})
    last = chat.call("POST", URL, chat.turn | {"previous_id": child}, 202)["task_id"]
    remove_session(chat, last)
    assert not tick() and len(chat.calls) == 1
    assert [row["id"] for row in chat.call("GET", URL)["items"]] == [parent]
    chat.call("GET", URL + "/" + child, status=404)
    chat.call("POST", URL, chat.turn | {"previous_id": parent}, 202)
    assert tick()


def test_remove_session_while_streaming(chat, monkeypatch):
    pk = chat.call("POST", URL, chat.turn, 202)["task_id"]

    def respond(conn, profile, prompt, delta):
        delta('{"reply":"半句')
        remove_session(chat, pk)
        return json.dumps(chat.answer), {"prompt_tokens": 3}

    monkeypatch.setattr(provider, "complete", respond)
    assert tick() and not tick()
    chat.call("GET", URL + "/" + pk, status=404)
    assert m.ModelCall.objects.get().input_tokens == 3
    assert not chat.call("GET", URL)["items"]
    assert not chat.call("GET", "/me/notifications")["items"]


def test_remove_session_releases_shared_turn_only_after_last_branch(chat):
    first = chat.call("POST", URL, chat.turn, 202)["task_id"]
    assert tick()
    child = chat.call("POST", URL, chat.turn | {"previous_id": first, "mode": "fork"}, 202)[
        "task_id"
    ]
    assert tick()
    sibling = chat.call("POST", URL, chat.turn | {"previous_id": first, "mode": "fork"}, 202)[
        "task_id"
    ]
    assert tick()
    unrelated = chat.call("POST", URL, chat.turn, 202)["task_id"]
    assert tick()
    remove_session(chat, first)
    remove_session(chat, child)
    for via in [child, unrelated, first]:
        chat.call("GET", f"{URL}/{first}?via_id={via}", status=404)
        chat.call(
            "POST", URL, chat.turn | {"previous_id": first, "mode": "fork", "via_id": via}, 404
        )
    assert len(chat.call("GET", f"{URL}/{sibling}")["turns"]) == 2
    remove_session(chat, sibling)
    assert m.Task.objects.get(id=first).is_deleted
    assert [row["id"] for row in chat.call("GET", URL)["items"]] == [unrelated]


def test_remove_session_rejects_stale_queue_and_unauthorized_calls(chat):
    pk = chat.call("POST", URL, chat.turn, 202)["task_id"]
    path = URL + "/" + pk
    before = chat.call("GET", URL)["items"][0]["lock_version"]
    chat.call("POST", path + "/queue", {"questions": ["待发"], "expected_version": 0})
    tag = f'"{before}"'
    assert chat.call("DELETE", path, status=412, etag=tag)["code"] == "version_conflict"
    assert chat.client.delete("/api/v1" + path).status_code == 403
    missing = chat.client.delete(
        "/api/v1" + path, HTTP_X_CSRFTOKEN=chat.client.cookies["csrftoken"].value
    )
    assert missing.status_code == 422 and missing.json()["code"] == "missing_idempotency_key"
    assert chat.call("GET", path)["questions"] == ["待发"]
    remove_session(chat, pk)
    assert not tick() and not chat.calls


def test_renaming_model_preserves_discussion_and_confirmation(chat):
    a = chat
    path = (
        "/connections/" + a.call("GET", "/connections")["items"][0]["id"] + "/profiles/" + a.profile
    )
    task = a.call("POST", URL, a.turn, 202)
    assert tick()
    current = URL + "/" + task["task_id"]
    old = a.call("GET", current)
    row = a.call("PATCH", path, {"lock_version": 1, "settings": {"alias": "策划"}})
    assert a.call("GET", current)["draft"] == old["draft"]
    a.call("POST", current + "/confirm", {"title": "合成策划"}, 201)
    a.call("POST", URL, a.turn, 202)
    a.call("POST", URL, a.turn | {"profile_version": row["lock_version"]}, 202)
    a.call("PATCH", path, {"lock_version": row["lock_version"], "settings": {"max_tokens": 4096}})
    a.call("POST", URL, a.turn, 409)
    a.call("POST", URL, a.turn | {"profile_version": row["lock_version"]}, 409)


def test_replay_legacy_default_budget_without_restoring_input(chat):
    from common.db import actor, change, digest
    from domains.discussions import ConversationInput

    a = chat
    key = "old-default"
    receipt = a.call("POST", URL, a.turn, 202, key=key)
    assert tick()
    body = ConversationInput(**a.turn).model_dump(exclude={"via_id"})
    row = m.IdempotencyRecord.objects.get(request_key=key)
    assert row.request_hash == digest([body, None])
    with actor(a.id):
        change(row, request_hash=digest([body | {"context_chars": 64000}, None]))
    assert a.call("POST", URL, a.turn, 202, key=key) == receipt
    for patch in ({"question": "另一个问题"}, {"via_id": str(uuid4())}):
        assert a.call("POST", URL, a.turn | patch, 409, key=key)["code"] == "idempotency_conflict"
    a.call("POST", URL, a.turn, 409, key=key, etag='"2"')
    explicit = a.turn | {"context_chars": 64000}
    assert a.call("POST", URL, explicit, 202, key=key) == receipt
    a.call("POST", URL, explicit, 409, key=key, etag='"2"')
    a.call("POST", URL, explicit | {"question": "异参"}, 409, key=key)
    with actor(a.id):
        change(row, request_hash=digest([body | {"context_chars": 32000}, None]))
    assert a.call("POST", URL, a.turn, 409, key=key)["code"] == "idempotency_conflict"
    a.call("POST", URL, explicit, 409, key=key)
    assert m.Task.objects.count() == len(a.calls) == 1 and not tick()


@pytest.mark.parametrize("budget", [64000, 32000])
def test_old_web_retries_preview_and_send_after_lost_receipt(chat, budget):
    from common.db import actor, change, digest
    from domains.discussions import ConversationInput

    a = chat
    preview = URL + "/context/preview"
    key = "old-web"
    if budget != 64000:
        configure_context(a, budget + 8192, 8192)
    body = a.turn | {
        "previous_id": None,
        "draft": {},
        "locked": [],
        "tools": False,
        "mode": "continue",
        "compact": False,
    }
    old = body | {"context_chars": budget}
    view = a.call("POST", preview, body)
    send = body | {"context_hash": view["context_hash"]}
    submitted = send | {"context_chars": budget}
    receipt = a.call("POST", URL, send, 202, key=key)
    assert tick()
    # 新版回执不能当作旧版请求重放，即使窗口碰巧相同。
    a.call("POST", preview, old, 422)
    a.call("POST", URL, submitted, 409, key=key)
    row = m.IdempotencyRecord.objects.get(request_key=key)
    signature = ConversationInput(**send).model_dump(exclude={"via_id"}) | {"context_chars": budget}
    with actor(a.id):
        change(row, request_hash=digest([signature, None]))
    configure_context(a, 1000000, 8192)
    # 旧页面直发重试先用独立请求键重新预览。只有提交会重用原键。
    assert a.call("POST", preview, old) == view
    assert a.call("POST", URL, submitted, 202, key=key) == receipt
    if budget == 64000:
        assert a.call("POST", URL, send, 202, key=key) == receipt
    else:
        a.call("POST", URL, send, 409, key=key)
    a.call("POST", preview, old | {"draft": {"书名": "异稿"}}, 422)
    a.call("POST", URL, submitted | {"context_hash": "different"}, 409, key=key)
    a.call("POST", URL, submitted, 422, key="unused")
    assert not m.IdempotencyRecord.objects.filter(request_key="unused").exists()
    other = Author("other_author")
    other.call("POST", preview, old, 422)
    other.call("POST", URL, submitted, 422, key=key)
    assert m.Task.objects.count() == m.ModelCall.objects.count() == len(a.calls) == 1
    assert not tick()
    remove_session(a, receipt["task_id"])
    a.call("POST", preview, old, 422)
    a.call("POST", URL, submitted, 404, key=key)


def test_old_budget_never_creates_a_new_discussion(chat):
    a = chat
    configure_context(a, 1000000, 8192)
    for value in (64000, 32000, 120000, 4095, 120001, None, True, "64000"):
        body = a.turn | {"context_chars": value}
        a.call("POST", URL + "/context/preview", body, 422)
        a.call("POST", URL, body, 422, key="same-key")
    a.call("POST", URL, a.turn | {"legacy_budget": 64000}, 422, key="same-key")
    assert not m.Task.objects.exists() and not m.Outbox.objects.exists()
    assert not m.IdempotencyRecord.objects.filter(request_key="same-key").exists()
    a.call("POST", URL, a.turn, 202, key="same-key")
    assert m.Task.objects.get().input_refs["context_chars"] == 991808
