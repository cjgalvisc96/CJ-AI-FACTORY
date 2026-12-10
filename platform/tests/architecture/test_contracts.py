import ast
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
CONTEXTS = ROOT / "src" / "factory" / "contexts"
FRAMEWORKS = {"boto3", "botocore", "fastapi", "httpx", "psycopg", "typer", "uvicorn"}


def imported_top_level_packages(path: Path) -> set[str]:
    names: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(), filename=str(path))):
        if isinstance(node, ast.Import):
            names.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            names.add(node.module.split(".")[0])
    return names


def modules_in(layer: str) -> list[Path]:
    return sorted(CONTEXTS.glob(f"*/{layer}/**/*.py"))


def test_import_linter_contracts_are_kept():
    result = subprocess.run(
        [str(Path(sys.executable).with_name("lint-imports")), "--no-cache"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stdout + result.stderr
    assert "Contracts: 5 kept, 0 broken." in result.stdout


def test_every_context_has_domain_modules_to_check():
    contexts = {path.relative_to(CONTEXTS).parts[0] for path in modules_in("domain")}

    assert contexts == {
        "shared",
        "usecases",
        "governance",
        "agents",
        "channels",
        "integrations",
    }


@pytest.mark.parametrize(
    "module", modules_in("domain"), ids=lambda p: p.relative_to(CONTEXTS).as_posix()
)
def test_domain_modules_import_no_framework_or_sdk(module):
    assert imported_top_level_packages(module) & FRAMEWORKS == set()


@pytest.mark.parametrize(
    "module", modules_in("domain"), ids=lambda p: p.relative_to(CONTEXTS).as_posix()
)
def test_domain_modules_import_nothing_from_outer_layers(module):
    tree = ast.parse(module.read_text())
    imported = {
        node.module
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom) and node.module and node.module.startswith("factory.")
    }

    outer = {m for m in imported if ".application" in m or ".infrastructure" in m}
    assert {m for m in outer if not m.startswith("factory.contexts.shared.application")} == set()
    assert not any(m.startswith(("factory.presentation", "factory.core")) for m in imported)


def test_the_import_scan_sees_through_every_import_form(tmp_path):
    source = tmp_path / "sample.py"
    source.write_text(
        "import boto3.session\nfrom fastapi.routing import APIRouter\n"
        "from . import sibling\n\ndef late():\n    import httpx\n"
    )

    assert imported_top_level_packages(source) == {"boto3", "fastapi", "httpx"}
