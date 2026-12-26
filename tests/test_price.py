"""`aimpg price`: a commit's cost follows its lines to where they are now. Every answer here can be worked out by hand."""

import json
from datetime import datetime

import pytest
from gitrepo import Repo

from aimpg import ledger, price
from aimpg.cli import main

T = datetime(2026, 11, 2, 12).timestamp()


def lines(tag, n):
    return "".join(f"{tag}_value_{i} = compute_something({i})\n" for i in range(n))


@pytest.fixture
def repo(tmp_path, monkeypatch):
    monkeypatch.setattr(ledger, "LEDGER", tmp_path / "ledger.json")
    return Repo(tmp_path / "shop")


def pay(repo, usd):
    """Record what the latest commit cost."""
    sha = repo.git("rev-parse", "HEAD").strip()
    data = ledger.load()
    data[ledger.key(str(repo.path), sha)] = {"sha": sha, "repo": str(repo.path), "usd": usd, "ts": T}
    ledger.LEDGER.write_text(json.dumps(data))
    return sha


def by_file(s):
    return {f["file"]: round(f["usd"], 4) for f in s["files"]}


def test_a_commits_cost_is_spread_over_its_lines(repo):
    repo.commit({"a.py": lines("a", 30), "b.py": lines("b", 10)}, "two files", T)
    pay(repo, 8.0)
    s = price.summarize(str(repo.path))
    assert by_file(s) == {"a.py": 6.0, "b.py": 2.0} and s["standing"] == pytest.approx(8.0) and s["gone"] == 0


def test_deleted_lines_are_money_thrown_away(repo):
    repo.commit({"a.py": lines("a", 20)}, "a", T)
    pay(repo, 10.0)
    repo.commit({"a.py": lines("a", 5)}, "trim", T + 60)  # no recorded cost
    s = price.summarize(str(repo.path))
    assert s["standing"] == pytest.approx(2.5) and s["gone"] == pytest.approx(7.5)
    assert s["gone_files"] == [{"file": "a.py", "usd": pytest.approx(7.5), "lines": 15, "deleted": False}]


def test_a_renamed_file_keeps_its_price(repo):
    repo.commit({"a.py": lines("a", 20)}, "a", T)
    pay(repo, 4.0)
    repo.git("mv", "a.py", "core.py")
    repo.git("commit", "-qm", "rename", when=T + 60)
    s = price.summarize(str(repo.path))
    assert by_file(s) == {"core.py": 4.0} and s["gone"] == pytest.approx(0)


def test_squashed_work_is_still_found(repo):
    repo.commit({"README.md": "a project with a readme line\n"}, "start", T)
    repo.git("switch", "-qc", "feature")
    repo.commit({"a.py": lines("a", 10)}, "one", T + 60)
    pay(repo, 3.0)
    repo.git("switch", "-q", "main")
    repo.git("merge", "-q", "--squash", "feature")
    repo.git("commit", "-qm", "feature (#1)", when=T + 120)
    assert by_file(price.summarize(str(repo.path))) == {"a.py": 3.0}


def test_work_not_merged_yet_is_not_thrown_away(repo):
    repo.commit({"README.md": "a project with a readme line\n"}, "start", T)
    repo.git("switch", "-qc", "feature")
    repo.commit({"a.py": lines("a", 10)}, "one", T + 60)
    pay(repo, 3.0)
    repo.git("switch", "-q", "main")
    s = price.summarize(str(repo.path))
    assert s["not_merged"] == pytest.approx(3.0) and s["gone"] == 0 and s["standing"] == 0


def test_squashed_then_deleted_is_thrown_away_even_if_the_branch_is_still_there(repo):
    repo.commit({"README.md": "a project with a readme line\n"}, "start", T)
    repo.git("switch", "-qc", "feature")
    repo.commit({"a.py": lines("a", 10)}, "one", T + 60)
    pay(repo, 3.0)
    repo.git("switch", "-q", "main")
    repo.git("merge", "-q", "--squash", "feature")
    repo.git("commit", "-qm", "feature (#1)", when=T + 120)
    repo.remove("a.py", "drop it", T + 180)
    s = price.summarize(str(repo.path))
    assert s["gone"] == pytest.approx(3.0) and s["not_merged"] == 0


def test_the_money_always_adds_up(repo):
    repo.commit({"a.py": lines("a", 9), "b.py": lines("b", 7)}, "one", T)
    pay(repo, 1.7)
    repo.remove("b.py", "two", T + 60)
    pay(repo, 0.4)  # added no lines
    repo.git("switch", "-qc", "later")
    repo.commit({"c.py": lines("c", 11)}, "three", T + 120)
    pay(repo, 2.3)
    repo.git("switch", "-q", "main")
    s = price.summarize(str(repo.path))
    assert s["standing"] + s["gone"] + s["not_merged"] + s["no_lines"] == pytest.approx(s["usd"]) == pytest.approx(4.4)
    assert s["no_lines"] == pytest.approx(0.4) and s["not_merged"] == pytest.approx(2.3)


def test_a_line_written_twice_was_paid_for_twice(repo):
    repo.commit({"a.py": lines("a", 10)}, "first", T)
    pay(repo, 1.0)
    repo.commit({"a.py": lines("other", 10)}, "changed", T + 60)
    pay(repo, 2.0)
    repo.commit({"a.py": lines("a", 10)}, "and back", T + 120)
    pay(repo, 4.0)
    s = price.summarize(str(repo.path))
    assert by_file(s) == {"a.py": 5.0} and s["gone"] == pytest.approx(2.0)


def test_uncommitted_edits_lock_files_and_binaries_have_no_price(repo):
    repo.commit({"a.py": lines("a", 10), "uv.lock": lines("lock", 90)}, "a", T)
    pay(repo, 5.0)
    (repo.path / "a.py").write_text("")
    s = price.summarize(str(repo.path))
    assert by_file(s) == {"a.py": 5.0}


SOURCE = '''import os_module_with_long_name

class Cart:
    title = "a cart that holds things"

    def total(self):
        first_step = add_up_the_prices(self)
        return first_step + shipping_costs

def outer():
    def inner():
        return something_quite_expensive
    return inner
'''


def test_functions_get_their_own_lines(repo):
    repo.commit({"cart.py": SOURCE}, "cart", T)
    counted = [x for x in SOURCE.splitlines() if price._key(x)]
    pay(repo, float(len(counted)))  # a dollar a line
    s = price.summarize(str(repo.path))
    got = {p["name"]: p["usd"] for p in price.parts(s["_here"]["cart.py"], s["_paid"]["cart.py"])}
    assert got["total"] == pytest.approx(3) and got["inner"] == pytest.approx(sum(price._key(x) is not None for x in ["def inner():", "return something_quite_expensive"]))
    assert sum(got.values()) == pytest.approx(len(counted))


@pytest.mark.parametrize("line, name", [
    ("export async function loadCart(id) {", "loadCart"), ("func (s *Server) Start(ctx context.Context) error {", "Start"),
    ("pub fn parse(input: &str) -> Result<()> {", "parse"), ("export const useCart = (id) => {", "useCart"), ("    async def fetch(self):", "fetch"),
    ("class Cart extends Base {", "Cart"), ("return function_result(x)", None), ("const total = 5", None), ("# def not_code", None)])
def test_named_pieces_in_several_languages(line, name):
    m = price._NAMED.match(line)
    assert (m and (m["name"] or m["name2"])) == name


def test_the_command(repo, tmp_path, capsys, monkeypatch):
    repo.commit({"secret_plan.py": SOURCE}, "feat: secret", T)
    assert main(["price", str(repo.path)]) == 0
    assert "aimpg report" in capsys.readouterr().out  # nothing recorded yet: says what to do
    pay(repo, 9.0)
    monkeypatch.setattr("aimpg.card.to_png", lambda svg: None)
    assert main(["price", str(repo.path), "--share", str(tmp_path / "c.svg"), "--json", str(tmp_path / "p.json")]) == 0
    out = capsys.readouterr().out
    assert "$9.00" in out and "secret_plan.py" in out
    card = (tmp_path / "c.svg").read_text()
    assert "secret" not in card and "shop" not in card and "total" not in card
    assert json.loads((tmp_path / "p.json").read_text())["standing"] == pytest.approx(9.0)
    assert main(["price", str(repo.path / "secret_plan.py")]) == 0
    assert "total" in capsys.readouterr().out
    assert main(["price", str(tmp_path / "nope")]) == 1


def test_outside_a_repo_and_in_an_empty_one(tmp_path, repo, capsys):
    assert main(["price", str(repo.path)]) == 1 and "no commits yet" in capsys.readouterr().out
    (tmp_path / "plain").mkdir()
    assert main(["price", str(tmp_path / "plain")]) == 1
