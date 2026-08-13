"""Atlas Multi-Agent Research Orchestrator CLI Entrypoint."""

import argparse
import asyncio
import sys

from rich.console import Console
from rich.panel import Panel
from rich.progress import Progress, SpinnerColumn, TextColumn
from rich.table import Table

from app.services.orchestrator import run_atlas_workflow

console = Console()


async def run_research_cli(user_query: str, verbose: bool = False) -> None:
    """Executes research task using Rich CLI formatting and real-time status output."""
    console.print()
    console.print(
        Panel(
            f"[bold cyan]Atlas Multi-Agent Research Orchestrator[/bold cyan]\n"
            f"[bold yellow]Objective:[/bold yellow] {user_query}",
            title="[bold green]Atlas Research Session[/bold green]",
            border_style="green",
        )
    )

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        console=console,
        transient=True,
    ) as progress:
        progress.add_task("[yellow]Initializing Multi-Agent System...", total=None)

        def handle_node_event(node_name: str, node_update: dict) -> None:
            if verbose:
                console.print(f"[dim blue][Node: {node_name}][/dim blue] Update: {node_update}")

            if node_name == "planner":
                steps_count = len(node_update.get("plan", []))
                queries_count = len(node_update.get("search_queries", []))
                console.print(
                    f"[bold magenta]Planner[/bold magenta] ✓ Created {steps_count}-step plan "
                    f"with {queries_count} search queries"
                )
            elif node_name == "search":
                results = node_update.get("search_results", [])
                console.print(
                    f"[bold cyan]Search[/bold cyan] ✓ Executed query | "
                    f"Retained {len(results)} search targets"
                )
            elif node_name == "scraper":
                docs = node_update.get("scraped_documents", [])
                visited = node_update.get("visited_urls", [])
                console.print(
                    f"[bold blue]Scraper[/bold blue] ✓ Retrieved {len(docs)} pages | "
                    f"Visited {len(visited)} URLs"
                )
            elif node_name == "data_processor":
                console.print(
                    "[bold bright_black]Data Processor[/bold bright_black] ✓ "
                    "Deterministic boilerplate cleaning complete"
                )
            elif node_name == "researcher":
                findings = node_update.get("findings", [])
                evidence = node_update.get("evidence", [])
                console.print(
                    f"[bold yellow]Researcher[/bold yellow] ✓ Extracted {len(findings)} "
                    f"findings & {len(evidence)} evidence claims"
                )
            elif node_name == "validator":
                score = node_update.get("validation_score", 0.0)
                passed = node_update.get("validation_passed", False)
                color = "green" if passed else "yellow"
                console.print(
                    f"[bold {color}]Validator[/bold {color}] Completeness: "
                    f"{score * 100:.0f}% | Passed: {passed}"
                )
            elif node_name == "supervisor":
                next_agent = node_update.get("next_agent", "planner")
                console.print(
                    f"[dim green]Supervisor[/dim green] → Next Specialist: "
                    f"[bold]{next_agent}[/bold]"
                )
            elif node_name == "writer":
                console.print(
                    "[bold green]Writer[/bold green] ✓ Structured research report synthesized"
                )

        current_state, report = await run_atlas_workflow(
            user_query=user_query,
            on_node_event=handle_node_event,
        )

    if report:
        console.print()
        console.print(
            Panel(
                f"[bold white]{report.get('summary', '')}[/bold white]\n\n"
                f"[bold green]Key Findings:[/bold green]\n"
                + "\n".join(f"• {f}" for f in report.get("findings", []))
                + "\n\n[bold cyan]Cited Sources:[/bold cyan]\n"
                + "\n".join(f"• {s}" for s in report.get("sources", [])),
                title="[bold green]Final Executive Research Report[/bold green]",
                border_style="green",
            )
        )

        exec_meta = report.get("execution", {})
        table = Table(
            title="Execution Metrics & Safety Guards",
            show_header=True,
            header_style="bold magenta",
        )
        table.add_column("Metric", style="dim")
        table.add_column("Value", justify="right")

        table.add_row("Total Graph Iterations", str(exec_meta.get("iterations", 0)))
        table.add_row("LLM Calls Used", str(exec_meta.get("llm_calls", 0)))
        table.add_row("Search Queries Run", str(exec_meta.get("search_queries", 0)))
        table.add_row("Pages Scraped", str(exec_meta.get("pages_scraped", 0)))
        table.add_row("Total Time", f"{exec_meta.get('execution_time_seconds', 0.0):.2f}s")
        table.add_row("Termination Reason", str(exec_meta.get("termination_reason", "COMPLETED")))

        console.print(table)
    else:
        console.print(
            f"[bold red]Workflow completed without final report. "
            f"Status: {current_state.get('status')}[/bold red]"
        )


def main() -> None:
    parser = argparse.ArgumentParser(description="Atlas Multi-Agent Research Orchestrator")
    parser.add_argument("query", nargs="?", type=str, help="Research task prompt")
    parser.add_argument(
        "--verbose", "-v", action="store_true", help="Enable verbose execution logs"
    )
    args = parser.parse_args()

    query = args.query
    if not query:
        console.print("[bold green]Atlas Multi-Agent Research System[/bold green]")
        query = console.input("[bold yellow]Enter research task: [/bold yellow]").strip()

    if not query:
        console.print("[bold red]Error: Query cannot be empty.[/bold red]")
        sys.exit(1)

    asyncio.run(run_research_cli(query, verbose=args.verbose))


if __name__ == "__main__":
    main()
