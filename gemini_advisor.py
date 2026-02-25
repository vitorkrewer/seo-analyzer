"""
gemini_advisor.py — Integração com a API Gemini para análise contextual com IA
"""

import json
from config import GEMINI_API_KEY, GEMINI_MODEL

try:
    import google.generativeai as genai
    GEMINI_AVAILABLE = bool(GEMINI_API_KEY)
except ImportError:
    GEMINI_AVAILABLE = False


def _build_prompt(analysis: dict) -> str:
    """Monta o prompt com o resumo da análise para o Gemini."""
    file_name = analysis.get("file", "página")
    score = analysis.get("final_score", 0)

    # Coleta issues e tips de todos os módulos
    all_issues = []
    all_tips   = []
    module_summary = []

    for m in analysis.get("modules", []):
        mod_score = round(m["raw_score"] * 100, 1)
        module_summary.append(f"- {m['module']}: {mod_score}/100")
        all_issues.extend(m.get("issues", []))
        all_tips.extend(m.get("tips", []))

    issues_text = "\n".join(all_issues[:15]) if all_issues else "Nenhum crítico"
    tips_text   = "\n".join(all_tips[:10])   if all_tips   else "Nenhuma"

    prompt = f"""
Você é um especialista em SEO, marketing de performance e otimização de landing pages para o mercado brasileiro de educação online.

Analise o relatório técnico abaixo de uma landing page chamada "{file_name}" com pontuação SEO de {score}/100.

## Pontuação por módulo:
{chr(10).join(module_summary)}

## Problemas detectados:
{issues_text}

## Sugestões técnicas detectadas:
{tips_text}

## Sua tarefa:
1. **Diagnóstico Executivo** (3-4 frases): explique o que esses dados significam na prática para o ranqueamento e conversão desta landing page.
2. **Top 5 Ações Prioritárias**: lista ordenada por impacto (alta/média/baixa prioridade) com implementação prática.
3. **Análise de Atratividade para Crawlers**: como os spiders do Google enxergam esta página? O que deve ser melhorado para facilitar a indexação?
4. **Insights de Conversão**: analise os gatilhos de conversão presentes (urgência, prova social, CTAs) e sugira melhorias específicas para essa audiência.
5. **Score Estimado no Google PageSpeed**: com base nos dados de performance, qual seria a faixa provável de pontuação no PageSpeed Insights (Mobile)?

Responda em Português Brasileiro, de forma clara e acionável. Use formatação Markdown com emojis.
""".strip()

    return prompt


def get_gemini_insights(analysis: dict) -> str:
    """Consulta a API Gemini e retorna a análise contextual como string."""

    if not GEMINI_AVAILABLE:
        return (
            "⚠️  **Gemini não configurado.**\n"
            "Defina `GEMINI_API_KEY` no arquivo `.env` para obter análise com IA.\n"
            "Crie o arquivo `.env` na pasta `seo_analyzer/` com:\n"
            "```\nGEMINI_API_KEY=sua_chave_aqui\n```\n"
            "Obtenha sua chave em: https://aistudio.google.com/app/apikey"
        )

    try:
        genai.configure(api_key=GEMINI_API_KEY)
        model  = genai.GenerativeModel(GEMINI_MODEL)
        prompt = _build_prompt(analysis)

        response = model.generate_content(
            prompt,
            generation_config={
                "temperature": 0.4,
                "max_output_tokens": 2048,
            }
        )
        return response.text

    except Exception as e:
        return f"❌ Erro ao consultar Gemini: {e}\nVerifique sua GEMINI_API_KEY."
