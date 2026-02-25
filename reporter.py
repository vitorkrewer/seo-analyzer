"""
reporter.py — Renderização de relatórios no terminal com Rich
"""

from rich.console import Console
from rich.table import Table
from rich.panel import Panel
from rich.markdown import Markdown
from rich.progress import track
from rich import box
from rich.text import Text

from config import RATING_LABELS

console = Console()


def _rating(score: float) -> tuple[str, str]:
    for (lo, hi), (label, color) in RATING_LABELS.items():
        if lo <= score < hi:
            return label, color
    return "❓ Desconhecido", "white"


def print_module_table(modules: list):
    table = Table(
        title="📊 Pontuação por Módulo",
        box=box.ROUNDED,
        show_header=True,
        header_style="bold magenta",
        border_style="bright_black",
    )
    table.add_column("Módulo",      style="bold", min_width=28)
    table.add_column("Peso",        justify="center", style="dim", width=6)
    table.add_column("Score",       justify="center", width=8)
    table.add_column("Barra",       width=22)
    table.add_column("Issues",      justify="center", width=7)

    for m in modules:
        pct   = round(m["raw_score"] * 100, 1)
        _, color = _rating(pct)
        bar_filled = int(m["raw_score"] * 20)
        bar = f"[{color}]{'█' * bar_filled}[/{color}]{'░' * (20 - bar_filled)}"
        n_issues = len(m.get("issues", []))
        issue_str = f"[red]{n_issues}[/red]" if n_issues else "[green]0[/green]"

        table.add_row(
            m["module"],
            str(m["weight"]),
            f"[{color}]{pct}[/{color}]",
            bar,
            issue_str,
        )

    console.print(table)


def print_module_detail(modules: list, verbose: bool = False):
    for m in modules:
        pct = round(m["raw_score"] * 100, 1)
        label, color = _rating(pct)

        title = f"[bold {color}]{m['module']}[/bold {color}]  [{color}]{pct}/100 — {label}[/{color}]"
        lines = []

        for c in m.get("checks", []):
            lines.append(f"  [green]{c}[/green]")
        for i in m.get("issues", []):
            lines.append(f"  [red]{i}[/red]")
        if verbose:
            for t in m.get("tips", []):
                lines.append(f"  [yellow]💡 {t}[/yellow]")

        console.print(Panel("\n".join(lines) or "  Sem itens", title=title, border_style=color, expand=False))


def print_final_summary(analysis: dict, file_path: str):
    score = analysis["final_score"]
    label, color = _rating(score)

    console.rule(f"[bold {color}]ANÁLISE SEO — {file_path}[/bold {color}]")

    # Score grande
    score_text = Text(f"\n  {score}/100  {label}\n", style=f"bold {color}", justify="center")
    console.print(Panel(score_text, border_style=color, expand=False))

    # Tabela de módulos
    print_module_table(analysis["modules"])


def print_all_issues_and_tips(modules: list):
    all_issues = []
    all_tips   = []
    for m in modules:
        for i in m.get("issues", []):
            all_issues.append(f"[{m['module']}] {i}")
        for t in m.get("tips", []):
            all_tips.append(f"[{m['module']}] {t}")

    if all_issues:
        console.print("\n[bold red]🔴 PROBLEMAS IDENTIFICADOS[/bold red]")
        for issue in all_issues:
            console.print(f"  {issue}", style="red")

    if all_tips:
        console.print("\n[bold yellow]💡 OPORTUNIDADES DE MELHORIA[/bold yellow]")
        for tip in all_tips:
            console.print(f"  • {tip}", style="yellow")


def print_gemini_section(text: str):
    console.rule("[bold cyan]🤖 ANÁLISE COM IA — GEMINI[/bold cyan]")
    console.print(Markdown(text))


def print_comparison_table(results: list):
    """Comparação entre múltiplos arquivos."""
    table = Table(
        title="🏁 Comparativo de Landing Pages",
        box=box.DOUBLE_EDGE,
        show_header=True,
        header_style="bold white on dark_blue",
    )
    table.add_column("Arquivo", min_width=30)
    table.add_column("Score Total", justify="center", width=14)
    table.add_column("Rating",      width=18)
    table.add_column("Issues",      justify="center", width=8)
    table.add_column("Tips",        justify="center", width=6)

    for r in sorted(results, key=lambda x: x["final_score"], reverse=True):
        sc   = r["final_score"]
        label, color = _rating(sc)
        n_issues = sum(len(m.get("issues",[])) for m in r["modules"])
        n_tips   = sum(len(m.get("tips",[]))   for m in r["modules"])
        fname    = r["file"].split("/")[-1].split("\\")[-1]

        table.add_row(
            fname,
            f"[{color}]{sc}[/{color}]",
            f"[{color}]{label}[/{color}]",
            f"[red]{n_issues}[/red]",
            f"[yellow]{n_tips}[/yellow]",
        )

    console.print(table)
