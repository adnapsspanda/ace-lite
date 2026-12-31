from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

SCRIPTS_DIR = Path(__file__).resolve().parents[2] / "scripts"


def _load_script(name: str):
    module_name = f"script_{name.replace('.', '_')}"
    module_path = SCRIPTS_DIR / name
    spec = importlib.util.spec_from_file_location(module_name, module_path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _write_pyproject(tmp_path: Path, dev_requirements: list[str]) -> Path:
    pyproject = tmp_path / "pyproject.toml"
    quoted = ", ".join(f'"{requirement}"' for requirement in dev_requirements)
    pyproject.write_text(
        "[project]\n"
        'name = "ace-lite"\n'
        'version = "0.0.0"\n'
        "\n"
        "[project.optional-dependencies]\n"
        f"dev = [{quoted}]\n",
        encoding="utf-8",
    )
    return pyproject


def test_pinned_mypy_version_reads_lower_bound() -> None:
    module = _load_script("check_mypy_version.py")
    assert module.pinned_mypy_version("mypy>=2.5.0,<2.6") == "2.5.0"
    assert module.pinned_mypy_version("mypy>=2.5.0") == "2.5.0"


def test_pinned_mypy_version_rejects_exact_pin_without_lower_bound() -> None:
    module = _load_script("check_mypy_version.py")
    with pytest.raises(module.PinError):
        module.pinned_mypy_version("mypy==2.5.0")


def test_mypy_requirement_comes_from_dev_extra(tmp_path: Path) -> None:
    module = _load_script("check_mypy_version.py")
    pyproject = _write_pyproject(tmp_path, ["pytest>=8.0", "mypy>=2.5.0,<2.6"])
    assert module.mypy_requirement(pyproject) == "mypy>=2.5.0,<2.6"


def test_mypy_requirement_without_mypy_pin_raises(tmp_path: Path) -> None:
    module = _load_script("check_mypy_version.py")
    pyproject = _write_pyproject(tmp_path, ["pytest>=8.0"])
    with pytest.raises(module.PinError):
        module.mypy_requirement(pyproject)


def test_main_passes_when_installed_version_matches_pin(monkeypatch: pytest.MonkeyPatch) -> None:
    module = _load_script("check_mypy_version.py")
    monkeypatch.setattr(module, "mypy_requirement", lambda *_args, **_kwargs: "mypy>=2.5.0,<2.6")
    monkeypatch.setattr(module, "installed_mypy_version", lambda: "2.5.0")
    assert module.main([]) == 0


def test_main_fails_and_prints_both_versions_on_mismatch(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    module = _load_script("check_mypy_version.py")
    monkeypatch.setattr(module, "mypy_requirement", lambda *_args, **_kwargs: "mypy>=2.5.0,<2.6")
    monkeypatch.setattr(module, "installed_mypy_version", lambda: "1.18.2")

    assert module.main([]) == 1

    captured = capsys.readouterr()
    assert captured.out == ""
    assert "refusing to run" in captured.err
    assert "mypy 2.5.0" in captured.err
    assert "mypy 1.18.2" in captured.err
    assert "mypy>=2.5.0,<2.6" in captured.err


def test_main_reports_missing_checker(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    module = _load_script("check_mypy_version.py")
    monkeypatch.setattr(module, "mypy_requirement", lambda *_args, **_kwargs: "mypy>=2.5.0,<2.6")
    monkeypatch.setattr(module, "installed_mypy_version", lambda: None)

    assert module.main([]) == 1
    assert "<not installed>" in capsys.readouterr().err
