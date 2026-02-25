"""
slug-analyzer.py — Analisador de slugs sugestivos baseado em conteúdo e marketing digital
"""

import argparse
import sys
import json
from pathlib import Path
from bs4 import BeautifulSoup
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from config import GEMINI_API_KEY, GEMINI_MODEL
try:
    import google.generativeai as genai
    GEMINI_AVAILABLE = bool(GEMINI_API_KEY)
except ImportError:
    GEMINI_AVAILABLE = False

console = Console()

def extract_content(html_path: str) -> dict:
    """Extrai metadados e conteúdo principal para contextualizar a IA."""
    try:
        content = Path(html_path).read_text(encoding="utf-8", errors="ignore")
        soup = BeautifulSoup(content, "lxml")
        
        title_tag = soup.find("title")
        title = title_tag.get_text(strip=True) if title_tag else ""
        
        h1_tag = soup.find("h1")
        h1 = h1_tag.get_text(strip=True) if h1_tag else ""
        
        desc_tag = soup.find("meta", attrs={"name": "description"})
        desc = desc_tag.get("content", "").strip() if desc_tag else ""
        
        # Pega os primeiros 1000 caracteres de texto visível para capturar o tema
        for tag in soup(["script", "style", "noscript"]):
            tag.decompose()
        visible_text = soup.get_text(separator=" ", strip=True)[:1000]
        
        return {
            "file": html_path,
            "title": title,
            "h1": h1,
            "description": desc,
            "content_preview": visible_text
        }
    except Exception as e:
        console.print(f"[red]❌ Erro ao ler arquivo {html_path}: {e}[/red]")
        return {}

def get_slug_suggestions(data: dict) -> list:
    """Consulta o Gemini para sugerir slugs baseados no conteúdo."""
    if not GEMINI_AVAILABLE:
        return []

    prompt = f"""
Você é um especialista em SEO e Copywriting Estrutural (Marketing Digital).
Sua tarefa é analisar o conteúdo de uma Landing Page e sugerir 5 opções de SLUGS (URLs) otimizados.

## Dados da Página:
- Arquivo: {data.get('file')}
- Título (<title>): {data.get('title')}
- Título Principal (H1): {data.get('h1')}
- Meta Description: {data.get('description')}
- Resumo do Conteúdo: {data.get('content_preview')}

## Regras para os Slugs:
1. Devem ser curtos, porém descritivos.
2. Devem conter as palavras-chave principais do curso/oferta.
3. Use apenas letras minúsculas, números e hífens.
4. Remova "stop words" desnecessárias (artigos, preposições curtas) que não ajudam no SEO.
5. Devem ser amigáveis para o usuário (fáceis de ler e lembrar).
6. Foque no mercado brasileiro de educação e concursos.

## Formato de Resposta:
Retorne APENAS um JSON no seguinte formato:
[
  {{"slug": "exemplo-de-slug-1", "justificativa": "Breve explicação do porquê este slug é bom para SEO"}},
  ...
]
""".strip()

    try:
        genai.configure(api_key=GEMINI_API_KEY)
        model = genai.GenerativeModel(GEMINI_MODEL)
        
        response = model.generate_content(
            prompt,
            generation_config={
                "temperature": 0.3,
                "response_mime_type": "application/json",
            }
        )
        
        return json.loads(response.text)
    except Exception as e:
        console.print(f"[red]❌ Erro ao consultar Gemini: {e}[/red]")
        return []

def main():
    parser = argparse.ArgumentParser(description="Sugestor de Slugs SEO via Gemini AI")
    parser.add_argument("files", nargs="+", help="Arquivos HTML para analisar")
    args = parser.parse_args()

    if not GEMINI_AVAILABLE:
        console.print(Panel("[yellow]⚠️  Gemini API não configurada. Verifique seu arquivo .env[/yellow]"))
        sys.exit(1)

    console.rule("[bold cyan]Slug Analyzer — IA Optimization[/bold cyan]")

    for file_path in args.files:
        console.print(f"\n[bold]Analisando:[/bold] {file_path}")
        data = extract_content(file_path)
        
        if not data:
            continue
            
        with console.status("[cyan]Gerando sugestões estratégicas...[/cyan]"):
            suggestions = get_slug_suggestions(data)
            
        if not suggestions:
            console.print("[yellow]Nenhuma sugestão gerada.[/yellow]")
            continue

        table = Table(title=f"Sugestões de Slugs para: [bold white]{Path(file_path).name}[/bold white]")
        table.add_column("Slug Sugerido", style="green", no_wrap=True)
        table.add_column("Estratégia / Justificativa", style="dim")

        for item in suggestions:
            table.add_row(f"/{item['slug']}", item['justificativa'])

        console.print(table)
    
    console.print("\n[dim]Dica: Escolha o slug que melhor equilibra brevidade e clareza da oferta.[/dim]\n")

if __name__ == "__main__":
    main()
