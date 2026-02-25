"""
auto_fixer.py — Aplica correções automáticas nas páginas analisadas usando Gemini AI.

Fluxo:
  1. Lê o relatório JSON gerado pelo main.py (--output)
  2. Para cada página, lista os problemas críticos encontrados
  3. Chama Gemini para gerar os patches HTML corretos
  4. Copia a página original para pages_optimized/<nome_arquivo>
  5. Aplica os patches HTML cirurgicamente (sem reescrever a página inteira)
  6. Re-executa a análise na página corrigida e exibe o ganho de score

Uso:
    python auto_fixer.py relatorio.json
    python auto_fixer.py relatorio.json --dry-run        # mostra patches, não aplica
    python auto_fixer.py relatorio.json --page oferta-1.html  # página específica
"""

import argparse
import json
import re
import shutil
import sys
from pathlib import Path

from rich.console import Console
from rich.panel import Panel
from rich.markdown import Markdown
from rich.table import Table
from rich import box

from config import GEMINI_API_KEY, GEMINI_MODEL

try:
    import google.generativeai as genai
    GEMINI_OK = bool(GEMINI_API_KEY)
except ImportError:
    GEMINI_OK = False

console = Console()

OUTPUT_DIR = Path(__file__).parent / "pages_optimized"

# ─────────────────────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────────────────────

def _load_report(path: str) -> list[dict]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if isinstance(data, dict):
        data = [data]
    return data


def _short_issues(modules: list) -> list[str]:
    """Retorna todos os problemas e dicas, priorizados por módulo."""
    items = []
    for m in modules:
        for issue in m.get("issues", []):
            items.append(f"PROBLEMA [{m['module']}]: {issue}")
        for tip in m.get("tips", []):
            items.append(f"DICA [{m['module']}]: {tip}")
    return items


def _module_scores(modules: list) -> str:
    lines = []
    for m in modules:
        pct = round(m["raw_score"] * 100, 1)
        lines.append(f"  - {m['module']}: {pct}/100")
    return "\n".join(lines)


# ─────────────────────────────────────────────────────────────────────────────
# Gemini: gera os patches
# ─────────────────────────────────────────────────────────────────────────────

_PATCH_SYSTEM = """
Você é um engenheiro de SEO especializado em landing pages educacionais brasileiras.
Receberá o bloco <head> + início do <body> de uma landing page e uma lista de problemas SEO detectados.

Retorne APENAS JSON válido (sem markdown, sem ```, sem texto fora do JSON). Formato exato:
{
  "patches": [
    {
      "id": "patch_01",
      "description": "Descrição curta",
      "module": "módulo SEO",
      "impact": "alto",
      "type": "insert_in_head",
      "search": "",
      "replace": "<HTML a inserir>"
    }
  ],
  "summary": "Resumo em 2 frases."
}

Tipos permitidos: insert_in_head | insert_before_body | replace_tag
Regras OBRIGATÓRIAS:
- Máximo 10 patches. Priorize alto impacto.
- Para Open Graph, JSON-LD, canonical, Twitter Card → sempre insert_in_head com search="".
- Para JSON-LD de curso use @type Course com name, description, provider.
- og:url e canonical → use "https://example.com" se URL real desconhecida.
- Alt text em imagens: use replace_tag, mude só o atributo alt="descrição".
- NUNCA inclua o HTML completo no replace. Apenas o trecho cirúrgico.
- Se um problema não tiver correção de HTML (ex: legibilidade), OMITA o patch.
""".strip()


def _extract_head_block(html: str) -> str:
    """
    Extrai APENAS as meta tags, title e links do <head>.
    Remove <style> e <script> para minimizar tokens enviados ao Gemini.
    Adiciona amostra das primeiras <img> do body para geração de alt texts.
    """
    # Pega o bloco <head> completo
    head_match = re.search(r'<head[^>]*>(.*?)</head>', html, re.DOTALL | re.IGNORECASE)
    head_raw = head_match.group(1) if head_match else ""

    # Remove blocos <style>...</style> e <script>...</script>
    head_clean = re.sub(r'<style[^>]*>.*?</style>', '<!-- style removido -->', head_raw, flags=re.DOTALL | re.IGNORECASE)
    head_clean = re.sub(r'<script[^>]*>.*?</script>', '<!-- script removido -->', head_clean, flags=re.DOTALL | re.IGNORECASE)
    # Remove linhas em branco múltiplas
    head_clean = re.sub(r'\n{3,}', '\n', head_clean).strip()

    # Pega as primeiras <img> do body (para alt text)
    img_matches = re.findall(r'<img[^>]{0,300}>', html, re.IGNORECASE)[:8]
    imgs_snippet = "\n".join(img_matches)

    return (
        f"<head>\n{head_clean}\n</head>\n"
        f"<!-- Primeiras imagens do body para correção de alt text: -->\n"
        f"{imgs_snippet}"
    )


def _build_fix_prompt(html_excerpt: str, issues: list[str], score: float, file_name: str) -> str:
    # Apenas problemas — não enviar dicas de conteúdo que não têm patch HTML
    html_fixable = [
        p for p in issues
        if not any(kw in p.lower() for kw in ["legibilidade", "simplif", "frases longas", "async/defer", "webp"])
    ]
    issues_text = "\n".join(f"  {i+1}. {p}" for i, p in enumerate(html_fixable[:15]))
    return (
        f"Arquivo: {file_name}\n"
        f"Score SEO: {score}/100\n\n"
        f"Problemas a corrigir com patches HTML:\n{issues_text}\n\n"
        f"HTML da página (head completo + início do body):\n{html_excerpt}"
    )


def _safe_text(response) -> str | None:
    """Extrai texto da resposta Gemini de forma segura, verificando finish_reason."""
    try:
        # Verifica finish_reason: 1=STOP, 2=MAX_TOKENS, 3=SAFETY, 5=OTHER
        candidate = response.candidates[0] if response.candidates else None
        if candidate is None:
            return None
        finish_reason = getattr(candidate, 'finish_reason', None)
        if finish_reason and finish_reason not in (1,):  # só aceita STOP
            reason_map = {2: "MAX_TOKENS", 3: "SAFETY", 4: "RECITATION", 5: "OTHER"}
            reason_name = reason_map.get(int(finish_reason), str(finish_reason))
            console.print(f"[yellow]⚠️  Gemini parou cedo: finish_reason={reason_name}[/yellow]")
            # Para MAX_TOKENS tenta pegar o texto parcial mesmo assim
            if finish_reason != 2:
                return None
        # Acessa texto de forma segura
        parts = candidate.content.parts if candidate.content else []
        if not parts:
            return None
        return "".join(p.text for p in parts if hasattr(p, 'text'))
    except Exception as e:
        console.print(f"[yellow]⚠️  Erro ao extrair texto da resposta: {e}[/yellow]")
        return None


def _parse_json_response(raw: str) -> dict | None:
    """Tenta parsear JSON, incluindo respostas truncadas com fechamento incompleto."""
    raw = raw.strip()
    # Remove blocos ```json ... ```
    raw = re.sub(r'^```json\s*', '', raw, flags=re.MULTILINE)
    raw = re.sub(r'\s*```$', '', raw, flags=re.MULTILINE)
    raw = raw.strip()
    # Tenta parse direto
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        pass
    # Tenta recuperar JSON truncado fechando estruturas abertas
    for suffix in [']}', "\"]}" , "\"}]", "]}", "}"]:
        try:
            return json.loads(raw + suffix)
        except json.JSONDecodeError:
            continue
    return None


def _call_gemini(model, prompt: str, label: str) -> dict | None:
    """Executa uma chamada ao Gemini e retorna dict de patches ou None."""
    try:
        response = model.generate_content(
            prompt,
            generation_config={"temperature": 0.1},
        )
        raw = _safe_text(response)
        if not raw:
            console.print(f"  [yellow]⚠️  [{label}] Resposta vazia[/yellow]")
            return None
        result = _parse_json_response(raw)
        if result and isinstance(result.get("patches"), list):
            console.print(f"  [green]✅ [{label}] {len(result['patches'])} patch(es)[/green]")
            return result
        else:
            console.print(f"  [yellow]⚠️  [{label}] JSON inválido:[/yellow] {raw[:250]}")
            return None
    except Exception as e:
        console.print(f"  [red]❌ [{label}] Erro: {e}[/red]")
        return None


def get_patches_from_gemini(html: str, issues: list[str], score: float, file_name: str) -> dict | None:
    """Executa 2 chamadas especializadas ao Gemini (head tags + alt texts) e combina os patches."""
    if not GEMINI_OK:
        console.print("[red]❌ GEMINI_API_KEY não configurada no .env[/red]")
        return None

    genai.configure(api_key=GEMINI_API_KEY)
    model = genai.GenerativeModel(GEMINI_MODEL, system_instruction=_PATCH_SYSTEM)

    # ── Extrai dados do head (sem CSS/JS) ────────────────────────────────────
    head_excerpt = _extract_head_block(html)

    # ── Passo 1: patches de head (OG, JSON-LD, canonical, title, Twitter) ────
    head_issues = [
        p for p in issues
        if any(kw in p.lower() for kw in [
            "json-ld", "open graph", "og:", "canonical", "twitter", "schema",
            "title", "description", "meta"
        ])
    ]
    console.print(f"  [dim]Chamada 1/2: head tags ({len(head_issues)} problemas, ~{len(head_excerpt)//1000}k chars)[/dim]")

    prompt_head = (
        f"Arquivo: {file_name} | Score SEO: {score}/100\n"
        f"Problemas:\n" + "\n".join(f"  {i+1}. {p}" for i, p in enumerate(head_issues[:10])) +
        f"\n\nHTML do head (sem CSS/JS):\n{head_excerpt[:2500]}"
    )
    result_head = _call_gemini(model, prompt_head, "HEAD")

    # ── Passo 2: patches de alt text das imagens ──────────────────────────────
    img_issues = [
        p for p in issues
        if "alt" in p.lower() or "imagem" in p.lower() or "image" in p.lower()
    ]
    result_imgs = None
    if img_issues:
        imgs = re.findall(r'<img[^>]{0,400}>', html, re.IGNORECASE)[:10]
        imgs_text = "\n".join(f"  {i+1}. {img}" for i, img in enumerate(imgs))
        console.print(f"  [dim]Chamada 2/2: alt text ({len(imgs)} imagens)[/dim]")
        prompt_imgs = (
            f"Arquivo: {file_name}\n"
            f"Problema: {img_issues[0]}\n"
            f"Gere patches do tipo replace_tag para adicionar alt text descritivo nestas imagens:\n"
            f"{imgs_text}\n"
            f"Use o src/data-src da imagem para inferir um alt text relevante para o público."
        )
        result_imgs = _call_gemini(model, prompt_imgs, "IMGS")
    else:
        console.print(f"  [dim]Chamada 2/2: sem problemas de alt text, pulando[/dim]")

    # ── Combina resultados ────────────────────────────────────────────────────
    all_patches = []
    summary_parts = []

    if result_head:
        all_patches.extend(result_head.get("patches", []))
        if result_head.get("summary"):
            summary_parts.append(result_head["summary"])

    if result_imgs:
        all_patches.extend(result_imgs.get("patches", []))
        if result_imgs.get("summary"):
            summary_parts.append(result_imgs["summary"])

    if not all_patches:
        console.print("[red]❌ Nenhum patch válido obtido do Gemini.[/red]")
        return None

    return {
        "patches": all_patches,
        "summary": " ".join(summary_parts) or "Correções SEO aplicadas pelo Gemini.",
    }


# ─────────────────────────────────────────────────────────────────────────────
# Aplicador de patches
# ─────────────────────────────────────────────────────────────────────────────

def apply_patches(html: str, patches: list[dict]) -> tuple[str, list[str]]:
    """Aplica os patches no HTML e retorna (html_corrigido, log)."""
    applied, skipped = [], []

    for p in patches:
        pid   = p.get("id", "?")
        ptype = p.get("type", "replace_tag")
        search  = p.get("search", "")
        replace = p.get("replace", "")
        desc    = p.get("description", "")

        try:
            if ptype == "insert_in_head":
                # Insere antes de </head>
                if replace and "</head>" in html:
                    if replace.strip() not in html:
                        html = html.replace("</head>", f"\n    {replace}\n</head>", 1)
                        applied.append(f"✅ [{pid}] {desc}")
                    else:
                        skipped.append(f"⏭ [{pid}] {desc} (já existe)")
                else:
                    skipped.append(f"⏭ [{pid}] {desc} (</head> não encontrado)")

            elif ptype == "insert_before_body":
                if replace and "</body>" in html:
                    if replace.strip() not in html:
                        html = html.replace("</body>", f"\n    {replace}\n</body>", 1)
                        applied.append(f"✅ [{pid}] {desc}")
                    else:
                        skipped.append(f"⏭ [{pid}] {desc} (já existe)")

            elif ptype in ("replace_tag", "add_attribute", "remove_attribute", "wrap_element"):
                if search and search in html:
                    html = html.replace(search, replace, 1)
                    applied.append(f"✅ [{pid}] {desc}")
                elif search:
                    skipped.append(f"⚠️  [{pid}] {desc} — trecho não encontrado no HTML")
                else:
                    skipped.append(f"⚠️  [{pid}] {desc} — search vazio")

            else:
                skipped.append(f"❓ [{pid}] tipo desconhecido: {ptype}")

        except Exception as e:
            skipped.append(f"❌ [{pid}] Erro ao aplicar patch: {e}")

    log = applied + skipped
    return html, log


# ─────────────────────────────────────────────────────────────────────────────
# Processo por página
# ─────────────────────────────────────────────────────────────────────────────

def fix_page(page_data: dict, dry_run: bool = False) -> dict:
    """Processa uma entrada do relatório JSON e retorna o resultado."""
    file_path   = page_data["file"]
    score_before = page_data["final_score"]
    modules     = page_data["modules"]

    file_name = Path(file_path).name
    console.rule(f"[bold cyan]🔧 Corrigindo: {file_name}  (score atual: {score_before}/100)[/bold cyan]")

    # Lê HTML original
    try:
        original_html = Path(file_path).read_text(encoding="utf-8", errors="ignore")
    except FileNotFoundError:
        console.print(f"[red]❌ Arquivo não encontrado: {file_path}[/red]")
        return {"file": file_path, "error": "Arquivo não encontrado"}

    issues = _short_issues(modules)
    if not issues:
        console.print("[green]✅ Nenhum problema para corrigir![/green]")
        return {"file": file_path, "score_before": score_before, "patches_applied": 0}

    # Exibe problemas
    console.print(f"\n[yellow]📋 {len(issues)} problema(s)/dica(s) a corrigir[/yellow]")
    for i in issues[:10]:
        console.print(f"  [dim]{i}[/dim]")
    if len(issues) > 10:
        console.print(f"  [dim]... e mais {len(issues)-10}[/dim]")

    # Consulta Gemini
    console.print("\n[cyan]🤖 Consultando Gemini para gerar patches...[/cyan]")
    patch_result = get_patches_from_gemini(original_html, issues, score_before, file_name)

    if not patch_result:
        return {"file": file_path, "score_before": score_before, "error": "Falha ao obter patches"}

    patches = patch_result.get("patches", [])
    summary = patch_result.get("summary", "")

    console.print(f"\n[green]📦 {len(patches)} patch(es) gerado(s) pelo Gemini[/green]")

    # Exibe patches em tabela
    t = Table(box=box.SIMPLE, header_style="bold", show_header=True)
    t.add_column("ID",          width=10)
    t.add_column("Módulo",      width=22)
    t.add_column("Impacto",     width=8)
    t.add_column("Descrição",   min_width=35)
    t.add_column("Tipo",        width=18)

    for p in patches:
        impact_color = {"alto": "red", "médio": "yellow", "baixo": "dim"}.get(p.get("impact",""), "white")
        t.add_row(
            p.get("id","?"),
            p.get("module","?"),
            f"[{impact_color}]{p.get('impact','?')}[/{impact_color}]",
            p.get("description","")[:50],
            p.get("type","?"),
        )
    console.print(t)

    if summary:
        console.print(Panel(summary, title="📝 Resumo Gemini", border_style="cyan"))

    if dry_run:
        console.print("[yellow]⚠️  Modo DRY-RUN — nenhum arquivo foi modificado.[/yellow]")
        return {
            "file": file_path,
            "score_before": score_before,
            "patches_generated": len(patches),
            "dry_run": True,
        }

    # ── Cria pasta pages_optimized e copia arquivo ───────────────────────────
    OUTPUT_DIR.mkdir(exist_ok=True)
    dest_path = OUTPUT_DIR / file_name
    shutil.copy2(file_path, dest_path)
    console.print(f"\n[dim]📁 Cópia criada em: {dest_path}[/dim]")

    # ── Aplica patches ────────────────────────────────────────────────────────
    fixed_html, log = apply_patches(original_html, patches)

    dest_path.write_text(fixed_html, encoding="utf-8")
    console.print(f"[green]💾 Arquivo corrigido salvo: {dest_path}[/green]")

    # Log de aplicação
    console.print("\n[bold]Log de aplicação:[/bold]")
    for entry in log:
        color = "green" if entry.startswith("✅") else ("yellow" if entry.startswith("⏭") else "red")
        console.print(f"  [{color}]{entry}[/{color}]")

    n_applied = sum(1 for e in log if e.startswith("✅"))

    # ── Re-analisa a página corrigida ─────────────────────────────────────────
    console.print("\n[cyan]🔄 Re-analisando página corrigida...[/cyan]")
    try:
        from analyzers import run_all_analyzers
        new_analysis = run_all_analyzers(str(dest_path))
        score_after  = new_analysis["final_score"]
        gain = round(score_after - score_before, 1)
        gain_str = f"+{gain}" if gain >= 0 else str(gain)
        gain_color = "green" if gain > 0 else ("yellow" if gain == 0 else "red")

        console.print(Panel(
            f"[bold]Score antes:[/bold]  {score_before}/100\n"
            f"[bold]Score depois:[/bold] [bold {gain_color}]{score_after}/100[/bold {gain_color}]\n"
            f"[bold]Ganho:[/bold]        [{gain_color}]{gain_str} pontos[/{gain_color}]\n"
            f"[bold]Patches aplicados:[/bold] {n_applied}/{len(patches)}",
            title="📈 Resultado da Correção",
            border_style=gain_color,
        ))

        return {
            "file": file_path,
            "optimized_file": str(dest_path),
            "score_before": score_before,
            "score_after": score_after,
            "gain": gain,
            "patches_generated": len(patches),
            "patches_applied": n_applied,
            "summary": summary,
        }

    except Exception as e:
        console.print(f"[yellow]⚠️  Re-análise falhou: {e}[/yellow]")
        return {
            "file": file_path,
            "optimized_file": str(dest_path),
            "score_before": score_before,
            "patches_applied": n_applied,
            "summary": summary,
        }


# ─────────────────────────────────────────────────────────────────────────────
# CLI
# ─────────────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description="🔧 Auto-Fixer SEO — Aplica correções automáticas via Gemini AI",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument(
        "report",
        help="Caminho para o relatorio.json gerado pelo main.py",
    )
    parser.add_argument(
        "--dry-run", "-d",
        action="store_true",
        help="Mostra os patches sem aplicar no arquivo",
    )
    parser.add_argument(
        "--page", "-p",
        metavar="NOME.html",
        help="Processa apenas a página com este nome de arquivo",
    )
    parser.add_argument(
        "--output-fix", "-o",
        metavar="fixes.json",
        default="fixes_report.json",
        help="Salva relatório das correções (default: fixes_report.json)",
    )

    args = parser.parse_args()

    if not GEMINI_OK:
        console.print(
            "[red]❌ GEMINI_API_KEY não configurada.[/red]\n"
            "Crie o arquivo [bold].env[/bold] com:\n"
            "  GEMINI_API_KEY=sua_chave_aqui\n"
            "Obtenha em: https://aistudio.google.com/app/apikey"
        )
        sys.exit(1)

    # Carrega relatório
    try:
        report = _load_report(args.report)
    except Exception as e:
        console.print(f"[red]❌ Erro ao ler relatório: {e}[/red]")
        sys.exit(1)

    # Filtra página específica
    if args.page:
        report = [r for r in report if Path(r["file"]).name == args.page]
        if not report:
            console.print(f"[red]❌ Página '{args.page}' não encontrada no relatório.[/red]")
            sys.exit(1)

    console.print(f"\n[bold]🔧 Auto-Fixer SEO — {len(report)} página(s) a processar[/bold]")
    if not args.dry_run:
        console.print(f"[dim]📁 Páginas corrigidas serão salvas em: {OUTPUT_DIR}[/dim]\n")

    results = []
    for page_data in report:
        result = fix_page(page_data, dry_run=args.dry_run)
        results.append(result)
        console.print()

    # ── Tabela resumo final ───────────────────────────────────────────────────
    if len(results) > 1:
        summary_table = Table(
            title="🏆 Resumo das Correções",
            box=box.DOUBLE_EDGE,
            header_style="bold white on dark_green",
        )
        summary_table.add_column("Página",       min_width=25)
        summary_table.add_column("Antes",        justify="center", width=8)
        summary_table.add_column("Depois",       justify="center", width=8)
        summary_table.add_column("Ganho",        justify="center", width=8)
        summary_table.add_column("Patches",      justify="center", width=9)

        for r in results:
            fname   = Path(r["file"]).name
            before  = r.get("score_before", "?")
            after   = r.get("score_after", "—")
            gain    = r.get("gain", None)
            patches = r.get("patches_applied", r.get("patches_generated", "?"))

            if gain is not None:
                g_str   = f"+{gain}" if gain >= 0 else str(gain)
                g_color = "green" if gain > 0 else "yellow"
            else:
                g_str, g_color = "—", "dim"

            summary_table.add_row(
                fname,
                str(before),
                f"[bold]{after}[/bold]" if after != "—" else "—",
                f"[{g_color}]{g_str}[/{g_color}]",
                str(patches),
            )

        console.print(summary_table)

    # ── Salva relatório de fixes ──────────────────────────────────────────────
    fix_report_path = Path(args.output_fix)
    fix_report_path.write_text(
        json.dumps(results, ensure_ascii=False, indent=2),
        encoding="utf-8"
    )
    console.print(f"[green]✅ Relatório de correções salvo em: {fix_report_path.resolve()}[/green]")
    console.print("\n[dim]Auto-Fixer concluído.[/dim]\n")


if __name__ == "__main__":
    main()
