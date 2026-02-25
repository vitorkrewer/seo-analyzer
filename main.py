"""
main.py — Landing Page SEO Analyzer
Uso:
    python main.py <arquivo_ou_glob> [opções]

Exemplos:
    python main.py ../projeto/oferta-1.html
    python main.py "../projeto/*.html" --gemini --verbose
    python main.py "../projeto/oferta-1.html" "../projeto/oferta-2.html" --compare
    python main.py "../projeto/*.html" --output relatorio.json
"""

import argparse
import json
import sys
import glob
from pathlib import Path
from rich.console import Console

from analyzers import run_all_analyzers
from gemini_advisor import get_gemini_insights
from reporter import (
    print_final_summary,
    print_module_detail,
    print_all_issues_and_tips,
    print_gemini_section,
    print_comparison_table,
    console,
)

# ─────────────────────────────────────────────────────────────────────────────

def resolve_files(args_files: list[str]) -> list[str]:
    """Expande globs e valida caminhos."""
    resolved = []
    for pattern in args_files:
        matches = glob.glob(pattern, recursive=True)
        if matches:
            resolved.extend(matches)
        elif Path(pattern).exists():
            resolved.append(pattern)
        else:
            console.print(f"[yellow]⚠️  Padrão não encontrou arquivos: {pattern}[/yellow]")
    return list(dict.fromkeys(resolved))  # dedup


def analyze_file(path: str, verbose: bool, use_gemini: bool) -> dict:
    console.rule(f"[dim]Analisando: {path}[/dim]")
    analysis = run_all_analyzers(path)

    print_final_summary(analysis, path)
    print_module_detail(analysis["modules"], verbose=verbose)
    print_all_issues_and_tips(analysis["modules"])

    if use_gemini:
        console.print("\n[cyan]Consultando Gemini AI...[/cyan]")
        insight = get_gemini_insights(analysis)
        print_gemini_section(insight)
        analysis["gemini_insights"] = insight

    return analysis


def main():
    parser = argparse.ArgumentParser(
        description="🔍 Landing Page SEO Analyzer — com integração Gemini AI",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument(
        "files",
        nargs="+",
        help="Arquivo(s) HTML ou padrão glob (ex: '../projeto/*.html')",
    )
    parser.add_argument(
        "--gemini", "-g",
        action="store_true",
        help="Ativa análise com IA via Gemini (requer GEMINI_API_KEY no .env)",
    )
    parser.add_argument(
        "--verbose", "-v",
        action="store_true",
        help="Exibe dicas de melhoria detalhadas por módulo",
    )
    parser.add_argument(
        "--compare", "-c",
        action="store_true",
        help="Mostra tabela comparativa ao analisar múltiplos arquivos",
    )
    parser.add_argument(
        "--output", "-o",
        metavar="FILE.json",
        default="relatorio.json",
        help="Salva relatório completo em JSON (default: relatorio.json)",
    )
    parser.add_argument(
        "--no-save",
        action="store_true",
        help="Não salva o relatório JSON automaticamente",
    )
    parser.add_argument(
        "--no-detail",
        action="store_true",
        help="Exibe apenas o resumo, sem detalhe por módulo",
    )

    args = parser.parse_args()
    files = resolve_files(args.files)

    if not files:
        console.print("[red]❌ Nenhum arquivo HTML encontrado. Verifique o caminho.[/red]")
        sys.exit(1)

    console.print(f"\n[bold]🔍 SEO Analyzer — {len(files)} arquivo(s) selecionado(s)[/bold]\n")

    results = []
    for path in files:
        try:
            result = analyze_file(
                path,
                verbose=args.verbose,
                use_gemini=args.gemini,
            )
            results.append(result)
        except Exception as e:
            console.print(f"[red]❌ Erro ao analisar {path}: {e}[/red]")

    # Comparativo (múltiplos arquivos)
    if args.compare and len(results) > 1:
        console.print()
        print_comparison_table(results)

    # Exportar JSON
    if args.output and not args.no_save:
        out = Path(args.output)
        out.write_text(
            json.dumps(results, ensure_ascii=False, indent=2),
            encoding="utf-8"
        )
        console.print(f"\n[green]✅ Relatório salvo em: {out.resolve()}[/green]")
        console.print(
            f"[dim]💡 Para aplicar correções automáticas via IA, execute:[/dim]\n"
            f"[bold cyan]   python auto_fixer.py {args.output}[/bold cyan]\n"
        )

    # Resumo final
    if len(results) > 1 and not args.compare:
        avg = sum(r["final_score"] for r in results) / len(results)
        console.print(f"\n[bold]📊 Média geral: {avg:.1f}/100 ({len(results)} páginas)[/bold]")

    console.print("\n[dim]Análise concluída.[/dim]\n")


if __name__ == "__main__":
    main()