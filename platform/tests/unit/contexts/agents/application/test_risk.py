import pytest

from factory.contexts.agents.application import risk


@pytest.mark.parametrize(
    "text",
    [
        "Add a Terraform module",
        "we need a new SQS queue",
        "open the VPC to the partner",
        "needs a database migration",
        "new load balancer rule",
        "Route53 record",
    ],
)
def test_infrastructure_words_are_flagged(text):
    assert risk.infra_touching(text)


@pytest.mark.parametrize("text", ["Add CSV export", "the roles of the team", "policymaker page"])
def test_ordinary_text_is_not_infrastructure(text):
    assert not risk.infra_touching(text)


@pytest.mark.parametrize(
    "text",
    ["Fix the login form", "rotate the API tokens", "CVE-2026-1 in parser", "Authentication bug"],
)
def test_security_words_are_flagged(text):
    assert risk.security_touching(text)


def test_ordinary_text_is_not_security():
    assert not risk.security_touching("Change the button colour on the orders page")


@pytest.mark.parametrize(
    "path",
    [
        ".gitea/workflows/ci.yaml",
        ".github/workflows/ci.yaml",
        "Dockerfile",
        "modules/vpc/main.tf",
        "live/terragrunt.hcl",
        "src/app/auth/session.py",
        "config/secrets.yaml",
        "charts/shop/values.yaml",
        "infra/README.md",
    ],
)
def test_sensitive_paths_in_a_diff_are_flagged(path):
    assert risk.diff_touches_sensitive_paths(f"--- a/{path}\n+++ b/{path}\n@@ -1 +1 @@\n")


def test_ordinary_paths_are_not_sensitive():
    diff = "--- a/src/app/export.py\n+++ b/src/app/export.py\n+# talks about auth in a comment\n"

    assert not risk.diff_touches_sensitive_paths(diff)
    assert not risk.diff_touches_infra(diff)


@pytest.mark.parametrize(
    ("path", "expected"),
    [("main.tf", True), ("env/root.hcl", True), ("infra/x.md", True), ("Dockerfile", False)],
)
def test_infrastructure_paths_in_a_diff(path, expected):
    assert risk.diff_touches_infra(f"+++ b/{path}\n") is expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Add CSV export!", "add-csv-export"),
        ("  --Weird__ Title--  ", "weird-title"),
        ("!!!", "change"),
        ("", "change"),
        ("a" * 39 + " b", "a" * 39),
    ],
)
def test_slug(text, expected):
    assert risk.slug(text) == expected


def test_slug_respects_the_limit():
    assert risk.slug("one two three", limit=7) == "one-two"
