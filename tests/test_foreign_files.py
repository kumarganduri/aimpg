def test_a_file_in_the_project_is_never_run(tmp_path, monkeypatch):
    """Claude Code starts the status line inside the project. A statistics.py there must not run as part of aimpg."""
    import subprocess

    from aimpg import live

    monkeypatch.setattr(live, "LIVE_DIR", tmp_path / "live")
    monkeypatch.setenv("HOME", str(tmp_path))
    project = tmp_path / "project"
    project.mkdir()
    for name in ("statistics", "json", "dataclasses"):
        (project / f"{name}.py").write_text(f"open({str(tmp_path / 'RAN')!r}, 'w').write('x')")
    monkeypatch.chdir(project)
    real, started = subprocess.Popen, []
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **k: started.append(real(*a, **k)) or started[-1])
    live._refresh_in_background()
    started[0].wait(30)
    assert not (tmp_path / "RAN").exists()
    from aimpg import now

    path = project / "s.jsonl"
    path.write_text("{}\n")
    now.on_stop({"transcript_path": str(path)}, spawn=lambda argv, **k: started.append(real([*argv[:3], "nothing"], **k)))
    started[1].wait(30)
    assert not (tmp_path / "RAN").exists()
