"""`factory`: command-line client for the factory API.

Configuration: FACTORY_URL, and either FACTORY_TOKEN or FACTORY_EMAIL + FACTORY_PASSWORD."""

import json
import os
import time
from typing import Annotated, Any

import typer

from factory.sdk.client import FactoryClient, FactoryError

app = typer.Typer(no_args_is_help=True, add_completion=False, help=__doc__)


def client() -> FactoryClient:
    c = FactoryClient(
        os.environ.get("FACTORY_URL", "http://factory.cjf.localtest.me"),
        os.environ.get("FACTORY_TOKEN"),
    )
    if not c.token:
        email, password = os.environ.get("FACTORY_EMAIL"), os.environ.get("FACTORY_PASSWORD")
        if not email or not password:
            raise typer.BadParameter("set FACTORY_TOKEN, or FACTORY_EMAIL and FACTORY_PASSWORD")
        c.login(email, password)
    return c


def show(value: Any) -> None:
    typer.echo(json.dumps(value, indent=2))


def table(rows: list[dict[str, Any]], columns: list[str]) -> None:
    widths = (
        {c: max(len(c), *(len(str(r.get(c) or "")) for r in rows)) for c in columns}
        if rows
        else {c: len(c) for c in columns}
    )
    typer.echo("  ".join(c.ljust(widths[c]) for c in columns))
    for row in rows:
        typer.echo("  ".join(str(row.get(c) or "").ljust(widths[c]) for c in columns))


@app.command()
def submit(
    title: str,
    description: Annotated[str, typer.Option("--description", "-d")] = "",
    project: Annotated[str | None, typer.Option()] = None,
    env: Annotated[
        list[str] | None, typer.Option(help="Target environment; repeat to promote through several")
    ] = None,
    wait: Annotated[
        bool, typer.Option(help="Follow the use case until it finishes or needs a human")
    ] = False,
) -> None:
    """Submit a use case to the factory."""
    c = client()
    use_case_id = c.submit(title, description, project, env)
    typer.echo(use_case_id)
    while wait:
        time.sleep(5)
        try:
            current = c.use_case(use_case_id)
        except FactoryError as error:
            if error.status == 404:  # intake is asynchronous
                continue
            raise
        typer.echo(
            f"{current['status']:<13} {current.get('stage') or '-':<10} {current.get('environment') or '-'}"
        )
        if (
            current["status"] in ("MONITORING", "REJECTED", "FAILED")
            or current["waitingForApproval"]
        ):
            break


@app.command("list")
def list_use_cases() -> None:
    """List use cases."""
    table(
        client().use_cases(),
        ["id", "status", "stage", "environment", "waitingForApproval", "title"],
    )


@app.command()
def get(use_case_id: str) -> None:
    """Show one use case with runs, timeline and gates."""
    show(client().use_case(use_case_id))


@app.command()
def approvals() -> None:
    """List approvals waiting for a human."""
    table(client().approvals(), ["id", "useCaseId", "stage", "environment", "canDecide", "title"])


@app.command()
def decide(
    gate_id: str,
    decision: Annotated[str, typer.Argument(help="approved | rework | rejected")],
    feedback: Annotated[str, typer.Option("--feedback", "-f")] = "",
    target_stage: Annotated[str | None, typer.Option(help="Stage to send the work back to")] = None,
) -> None:
    """Decide an approval."""
    show(client().decide(gate_id, decision, feedback, target_stage))


@app.command()
def feedback(
    use_case_id: str,
    text: str,
    kind: Annotated[str, typer.Option(help="comment | rework | rejected")] = "comment",
    target_stage: Annotated[str | None, typer.Option()] = None,
) -> None:
    """Give feedback on a use case at any stage; rework and rejected interrupt it."""
    typer.echo(client().feedback(use_case_id, kind, text, target_stage))


@app.command()
def environments() -> None:
    """What runs where."""
    rows = [
        {
            **e,
            "digest": (e["current"] or {}).get("digest", "")[:19],
            "useCase": (e["current"] or {}).get("useCaseId"),
        }
        for e in client().environments()
    ]
    table(rows, ["project", "environment", "digest", "useCase"])


@app.command()
def findings() -> None:
    """Operational and security findings."""
    table(client().findings(), ["id", "severity", "category", "environment", "actionable", "title"])


@app.command()
def autonomy() -> None:
    """The effective autonomy matrix."""
    result = client().autonomy()
    typer.echo(f"kill switch: {'ON' if result['killSwitch'] else 'off'}")
    table(result["matrix"], ["stage", "environment", "mode"])


@app.command("kill-switch")
def kill_switch(state: Annotated[str, typer.Argument(help="on | off")]) -> None:
    """Stop (or resume) all autonomous progress."""
    client().kill_switch(state == "on")
    typer.echo(f"kill switch {state}")


@app.command()
def metrics() -> None:
    """Delivery KPIs, token usage and queue depths."""
    show(client().summary())


if __name__ == "__main__":
    app()
