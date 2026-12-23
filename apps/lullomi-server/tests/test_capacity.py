import pytest

from common.db import actor, change, one
from domains import capacity
from domains import models as m


@pytest.mark.parametrize(
    "cores,mb,expected",
    [
        (2, 2048, "A"),
        (2, 4096, "B"),
        (8, 8192, "B"),
        (8, 16384, "C"),
        (1, 2048, None),
        (4, None, None),
    ],
)
def test_sizing_thresholds(cores, mb, expected):
    info = capacity.recommend(cores, mb)
    assert info["resource_profile"] == expected
    assert info["worker_limit"] == {"A": 1, "B": 2, "C": 8}.get(expected)


def test_container_bounds(tmp_path):
    (tmp_path / "memory.max").write_text(str(2048 * 1024**2))
    (tmp_path / "cpu.max").write_text("200000 100000")
    assert capacity.constrain(16, 32768, tmp_path) == (2, 2048)
    (tmp_path / "memory.max").write_text("max")
    (tmp_path / "cpu.max").write_text("max 100000")
    assert capacity.constrain(4, 4096, tmp_path) == (4, 4096)
    for name in ("cpu", "memory"):
        (tmp_path / name).mkdir()
    (tmp_path / "memory/memory.limit_in_bytes").write_text(str(6144 * 1024**2))
    (tmp_path / "cpu/cpu.cfs_quota_us").write_text("350000")
    (tmp_path / "cpu/cpu.cfs_period_us").write_text("100000")
    assert capacity.constrain(8, 16384, tmp_path) == (3, 6144)
    (tmp_path / "cpu/cpu.cfs_period_us").write_text("0")
    assert capacity.constrain(4, None, tmp_path) == (4, None)


def test_profile_is_admin_choice(author, monkeypatch):
    path = "/admin/policy"
    author.call("GET", path, status=403)
    with actor(author.id):
        change(one(m.Account, id=author.id), is_staff=True)
    monkeypatch.setattr(capacity, "detect", lambda: capacity.recommend(8, 16384))
    before = author.call("GET", path)
    assert before["recommendation"]["resource_profile"] == "C"
    assert (before["resource_profile"], before["worker_limit"]) == ("B", 2)
    assert author.call("PATCH", path, {"resource_profile": "A"})["worker_limit"] == 1
    assert (
        author.call("PATCH", path, {"worker_limit": 3, "resource_profile": "B"})["worker_limit"]
        == 3
    )
    assert author.call("PATCH", path, {"registration_mode": "open"})["worker_limit"] == 3
    author.call("PATCH", path, {"resource_profile": "D"}, 422)
    author.call("PATCH", path, {"worker_limit": 9}, 422)
