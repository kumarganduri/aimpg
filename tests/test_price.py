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


# ---- each of these once gave a confident wrong number

def test_an_open_branch_amended_or_rebased_is_not_thrown_away(repo):
    repo.commit({"README.md": "a project with a readme line\n"}, "start", T)
    repo.git("switch", "-qc", "feature")
    repo.commit({"a.py": lines("a", 10)}, "one", T + 60)
    pay(repo, 99.0)
    repo.git("commit", "-q", "--amend", "-m", "a better title", when=T + 90)  # the paid commit is now only in the reflog
    repo.git("switch", "-q", "main")
    s = price.summarize(str(repo.path))
    assert s["gone"] == 0 and s["not_merged"] == pytest.approx(99.0)


def test_what_a_branch_rewrote_itself_is_thrown_away_while_the_branch_exists(repo):
    repo.commit({"README.md": "a project with a readme line\n"}, "start", T)
    repo.git("switch", "-qc", "feature")
    repo.commit({"a.py": lines("a", 10)}, "one", T + 60)
    pay(repo, 50.0)
    repo.commit({"a.py": lines("better", 10)}, "again", T + 90)
    pay(repo, 5.0)
    repo.git("switch", "-q", "main")
    repo.git("merge", "-q", "--squash", "feature")
    repo.git("commit", "-qm", "feature (#1)", when=T + 120)
    s = price.summarize(str(repo.path))
    assert s["gone"] == pytest.approx(50.0) and s["standing"] == pytest.approx(5.0) and s["not_merged"] == 0


def test_a_formatter_does_not_throw_code_away(repo):
    repo.commit({"a.js": "".join(f'const value{i} = compute("{i}");\n' for i in range(20))}, "a", T)
    pay(repo, 100.0)
    repo.commit({"a.js": "".join(f"  const value{i} = compute('{i}')\n" for i in range(20))}, "prettier", T + 60)
    s = price.summarize(str(repo.path))
    assert s["gone"] == 0 and s["standing"] == pytest.approx(100.0)


def test_small_renamed_files_are_followed(repo):
    repo.commit({f"old{i}.css": f".c{i} {{\n  top: {i}px;\n  left: {i}px;\n}}\n" for i in range(10)}, "small files", T)
    pay(repo, 10.0)
    for i in range(10):
        repo.git("mv", f"old{i}.css", f"new{i}.css")
    repo.git("commit", "-qm", "rename", when=T + 60)
    s = price.summarize(str(repo.path))
    assert s["gone"] == 0 and s["standing"] == pytest.approx(10.0)


def test_links_and_odd_line_ends_are_not_thrown_away(repo):
    (repo.path / "link.py").symlink_to("a_place_that_does_not_exist.py")
    repo.commit({"a.py": lines("a", 5) + "text = 'one\u2028two and a bit more'\n"}, "a", T)
    pay(repo, 6.0)
    s = price.summarize(str(repo.path))
    assert s["gone"] == 0 and by_file(s) == {"a.py": 6.0}


def test_a_licence_header_does_not_hide_a_deleted_file(repo):
    header = "".join(f"# line {i} of a licence that is in every file\n" for i in range(12))
    repo.commit({f"keep{i}.py": header + lines(f"k{i}", 3) for i in range(4)}, "others", T)
    repo.commit({"gone.py": header + lines("g", 12)}, "one more", T + 60)
    pay(repo, 24.0)
    repo.remove("gone.py", "drop it", T + 120)
    assert price.summarize(str(repo.path))["gone"] == pytest.approx(24.0)


def test_a_class_is_not_called_a_function(repo):
    source = "export class Cart {\n" + "".join(f"  field{i} = compute({i});\n" for i in range(18)) + "}\n\nexport function small() {\n  return compute(1);\n}\n"
    repo.commit({"cart.ts": source}, "cart", T)
    pay(repo, 21.0)
    assert price.summarize(str(repo.path))["dearest"]["lines"] == 3


def test_the_same_commit_in_two_copies_counts_once_and_in_full(repo):
    repo.commit({"a.py": lines("a", 10)}, "a", T)
    sha = pay(repo, 40.0)
    data = ledger.load()
    data["/elsewhere|" + sha] = {"sha": sha, "repo": "/elsewhere", "usd": 1.0, "ts": T}
    ledger.LEDGER.write_text(json.dumps(data))
    assert price.summarize(str(repo.path))["usd"] == pytest.approx(40.0)


def test_commits_git_no_longer_has_are_mentioned(repo, capsys):
    repo.commit({"a.py": lines("a", 10)}, "a", T)
    pay(repo, 1.0)
    data = ledger.load()
    top = repo.git("rev-parse", "--show-toplevel").strip()
    data["x"] = {"sha": "f" * 40, "repo": top, "usd": 7.5, "ts": T}
    ledger.LEDGER.write_text(json.dumps(data))
    assert main(["price", str(repo.path)]) == 0
    assert "$7.50          (1 commit git no longer has)" in capsys.readouterr().out


def test_one_folder(repo):
    repo.commit({"api/a.py": lines("a", 10), "web/b.py": lines("b", 30)}, "both", T)
    pay(repo, 8.0)
    s = price.summarize(str(repo.path), under="api/")
    assert by_file(s) == {"api/a.py": 2.0} and s["usd"] == pytest.approx(2.0)


def test_prose_and_type_names_are_not_functions():
    for line in ("    This function computes the total", "class of bugs that we saw", "the type of thing we want", "def"):
        assert price._NAMED.match(line) is None, line
    for line, name in (("pub(crate) fn run<T>(x: T) {", "run"), ("impl<T> Stack<T> {", "Stack"), ("type Server struct {", "Server"), ("const pick = <T,>(x: T) => {", "pick")):
        m = price._NAMED.match(line)
        assert m and (m["name"] or m["name2"]) == name, line
