"""
config.py — Configurações do Landing Page SEO Analyzer
"""

import os
from dotenv import load_dotenv

load_dotenv()

# ── Gemini API ────────────────────────────────────────────────────────────────
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL   = "gemini-2.5-pro"

# ── Pesos dos módulos de pontuação (total = 100) ──────────────────────────────
WEIGHTS = {
    "meta_tags":       15,   # Title, description, charset, viewport…
    "heading_struct":  10,   # H1 único, hierarquia H2-H6
    "content_quality": 15,   # Texto visível, densidade keyword, legibilidade
    "performance":     15,   # Tamanho HTML, scripts bloqueantes, lazy-load
    "crawlability":    15,   # Links internos/externos, anchors, canonical
    "schema_markup":   10,   # JSON-LD, Open Graph, Twitter Card
    "images":          10,   # Alt text, dimensões, lazy-load
    "robots_signals":   5,   # robots meta, noindex, nofollow
    "cta_conversion":   5,   # CTAs identificados, urgency cues, social proof
}

# ── Thresholds ────────────────────────────────────────────────────────────────
LIMITS = {
    "title_min": 30,
    "title_max": 60,
    "desc_min":  120,
    "desc_max":  160,
    "html_size_warn_kb": 150,   # aviso acima disso
    "html_size_bad_kb":  500,   # penalidade acima disso
    "blocking_scripts_warn": 3,
    "images_without_alt_max": 2,
    "min_text_length": 300,
    "keyword_density_min": 0.5,
    "keyword_density_max": 3.0,
}

# ── Classificação final ───────────────────────────────────────────────────────
RATING_LABELS = {
    (90, 101): ("🚀 Excelente",  "green"),
    (75,  90): ("✅ Bom",        "cyan"),
    (55,  75): ("⚠️  Regular",   "yellow"),
    (0,   55): ("❌ Crítico",    "red"),
}

# ── Sinais de landing page de alta conversão ─────────────────────────────────
CONVERSION_SIGNALS = [
    "garantia", "desconto", "oferta", "prazo", "exclusiv",
    "bônus", "bonus", "grátis", "gratis", "acesso imediato",
    "vitalícia", "vitalicia", "compra segura", "7 dias",
    "whatsapp", "depoimento", "aprovado", "aprovados",
]

URGENCY_SIGNALS = [
    "oferta válida", "últimas vagas", "encerra", "expira",
    "countdown", "timer", "pulse-bar", "urgency",
]

SOCIAL_PROOF_SIGNALS = [
    "alunos aprovados", "depoimento", "avaliação", "estrela",
    "★", "⭐", "mil aprovados", "100 mil",
]
