"""
analyzers.py — Módulos de análise (sem dependência do Gemini)
"""

import re
import json as _json
from pathlib import Path
from urllib.parse import urljoin, urlparse
from bs4 import BeautifulSoup

from config import WEIGHTS, LIMITS, CONVERSION_SIGNALS, URGENCY_SIGNALS, SOCIAL_PROOF_SIGNALS


# ── Flesch Reading Ease (implementação própria, sem dependências extras) ───────

def _count_syllables(word: str) -> int:
    """Estimativa simplificada de sílabas para PT-BR."""
    word = word.lower().strip(".,;:!?\"'()")
    vowels = "aeiouáéíóúâêîôûãõàèìòùäëïöü"
    count = sum(1 for ch in word if ch in vowels)
    return max(1, count)


def flesch_pt(text: str) -> float:
    """
    Adaptação do índice Flesch para Português Brasileiro.
    Fórmula: 248.835 – 1.015 * (words/sentences) – 84.6 * (syllables/words)
    """
    sentences = max(1, len(re.split(r'[.!?]+', text)))
    words_list = [w for w in re.split(r'\s+', text) if w]
    words      = max(1, len(words_list))
    syllables  = sum(_count_syllables(w) for w in words_list)
    score = 248.835 - 1.015 * (words / sentences) - 84.6 * (syllables / words)
    return round(score, 2)


# ─────────────────────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────────────────────

def _score(value: float, max_score: int) -> int:
    """Clamp 0..max_score."""
    return max(0, min(max_score, int(round(value * max_score))))


def _load_soup(path: str) -> tuple[BeautifulSoup, str]:
    content = Path(path).read_text(encoding="utf-8", errors="ignore")
    return BeautifulSoup(content, "lxml"), content


# ─────────────────────────────────────────────────────────────────────────────
# 1. Meta Tags
# ─────────────────────────────────────────────────────────────────────────────

def analyze_meta_tags(soup: BeautifulSoup) -> dict:
    issues, tips = [], []
    score = 100.0

    title_tag = soup.find("title")
    title = title_tag.get_text(strip=True) if title_tag else ""
    desc_tag = soup.find("meta", attrs={"name": "description"})
    desc = desc_tag.get("content", "").strip() if desc_tag else ""
    charset = soup.find("meta", attrs={"charset": True})
    viewport = soup.find("meta", attrs={"name": "viewport"})
    lang = soup.find("html").get("lang", "") if soup.find("html") else ""
    favicon = soup.find("link", rel=lambda r: r and "icon" in str(r).lower())

    checks = []

    # Title
    if not title:
        issues.append("⛔ <title> ausente"); score -= 30
    elif len(title) < LIMITS["title_min"]:
        issues.append(f"⚠️  Title curto ({len(title)} chars — mín. {LIMITS['title_min']})"); score -= 10
        tips.append("Expanda o title para 30-60 caracteres com keyword principal.")
    elif len(title) > LIMITS["title_max"]:
        issues.append(f"⚠️  Title longo ({len(title)} chars — máx. {LIMITS['title_max']})"); score -= 5
        tips.append("Title truncado no SERP após 60 chars. Reduza.")
    else:
        checks.append(f"✅ Title OK ({len(title)} chars)")

    # Description
    if not desc:
        issues.append("⛔ Meta description ausente"); score -= 20
        tips.append("Adicione meta description de 120-160 chars para aumentar CTR.")
    elif len(desc) < LIMITS["desc_min"]:
        issues.append(f"⚠️  Description curta ({len(desc)} chars)"); score -= 8
    elif len(desc) > LIMITS["desc_max"]:
        issues.append(f"⚠️  Description longa ({len(desc)} chars)"); score -= 5
    else:
        checks.append(f"✅ Description OK ({len(desc)} chars)")

    if not charset:  issues.append("⛔ charset ausente"); score -= 10
    else:            checks.append("✅ charset declarado")

    if not viewport: issues.append("⛔ viewport ausente (Mobile-Unfriendly!)"); score -= 15
    else:            checks.append("✅ viewport declarado")

    if not lang:     issues.append("⚠️  lang ausente no <html>"); score -= 5
    else:            checks.append(f"✅ lang='{lang}'")

    if not favicon:  tips.append("Considere adicionar favicon para melhor branding.")
    else:            checks.append("✅ Favicon declarado")

    return {
        "module": "Meta Tags",
        "weight": WEIGHTS["meta_tags"],
        "raw_score": max(0.0, min(1.0, score / 100)),
        "title": title,
        "description": desc,
        "lang": lang,
        "checks": checks,
        "issues": issues,
        "tips": tips,
    }


# ─────────────────────────────────────────────────────────────────────────────
# 2. Estrutura de Headings
# ─────────────────────────────────────────────────────────────────────────────

def analyze_headings(soup: BeautifulSoup) -> dict:
    issues, tips, checks = [], [], []
    score = 100.0

    h1s = soup.find_all("h1")
    h2s = soup.find_all("h2")
    h3s = soup.find_all("h3")
    all_headings = [(int(h.name[1]), h.get_text(strip=True)) for h in
                    soup.find_all(["h1","h2","h3","h4","h5","h6"])]

    if len(h1s) == 0:
        issues.append("⛔ Nenhum H1 encontrado"); score -= 40
    elif len(h1s) > 1:
        issues.append(f"⚠️  Múltiplos H1 ({len(h1s)}) — prejudica autoridade"); score -= 20
        tips.append("Mantenha exatamente 1 H1 por página.")
    else:
        checks.append(f"✅ H1 único: '{h1s[0].get_text(strip=True)[:60]}'")

    if h2s:
        checks.append(f"✅ {len(h2s)} H2(s) encontrados")
    else:
        tips.append("Adicione H2s para estruturar seções e auxiliar indexação.")

    # Verificar saltos de nível
    prev = 0
    for level, text in all_headings:
        if prev and level > prev + 1:
            issues.append(f"⚠️  Salto de hierarquia: H{prev} → H{level} ('{text[:40]}')")
            score -= 5
        prev = level

    return {
        "module": "Estrutura de Headings",
        "weight": WEIGHTS["heading_struct"],
        "raw_score": max(0.0, min(1.0, score / 100)),
        "h1_count": len(h1s),
        "h2_count": len(h2s),
        "h3_count": len(h3s),
        "heading_tree": all_headings[:20],
        "checks": checks,
        "issues": issues,
        "tips": tips,
    }


# ─────────────────────────────────────────────────────────────────────────────
# 3. Qualidade de Conteúdo
# ─────────────────────────────────────────────────────────────────────────────

def analyze_content(soup: BeautifulSoup) -> dict:
    issues, tips, checks = [], [], []
    score = 100.0

    # Texto visível
    for tag in soup(["script", "style", "noscript"]):
        tag.decompose()
    visible_text = soup.get_text(separator=" ", strip=True)
    word_count   = len(visible_text.split())
    char_count   = len(visible_text)

    if char_count < LIMITS["min_text_length"]:
        issues.append(f"⚠️  Pouco texto visível ({char_count} chars)"); score -= 20
        tips.append("Landing pages com texto escasso têm menor autoridade semântica.")
    else:
        checks.append(f"✅ Texto visível: {word_count} palavras")

    # Legibilidade (Flesch-Kincaid adaptado para PT-BR)
    try:
        fk = flesch_pt(visible_text)
        if fk >= 60:
            checks.append(f"✅ Legibilidade Flesch: {fk:.1f} (fácil de ler)")
        elif fk >= 30:
            tips.append(f"Legibilidade média ({fk:.1f}). Simplifique frases longas.")
            score -= 5
        else:
            issues.append(f"⚠️  Texto difícil de ler (Flesch: {fk:.1f})"); score -= 10
    except Exception:
        fk = None

    # Sinais de conversão
    text_lower = visible_text.lower()
    found_conv = [s for s in CONVERSION_SIGNALS if s in text_lower]
    found_urg  = [s for s in URGENCY_SIGNALS   if s in text_lower]
    found_sp   = [s for s in SOCIAL_PROOF_SIGNALS if s in text_lower]

    if found_conv:
        checks.append(f"✅ {len(found_conv)} gatilhos de conversão detectados")
    else:
        tips.append("Adicione gatilhos de conversão (garantia, oferta, desconto…).")
        score -= 10

    if found_urg:
        checks.append(f"✅ {len(found_urg)} sinais de urgência detectados")
    else:
        tips.append("Adicione urgência (contador, vagas limitadas…).")
        score -= 5

    if found_sp:
        checks.append(f"✅ {len(found_sp)} sinais de prova social detectados")
    else:
        tips.append("Depoimentos e números de aprovados aumentam conversão.")
        score -= 5

    return {
        "module": "Qualidade de Conteúdo",
        "weight": WEIGHTS["content_quality"],
        "raw_score": max(0.0, min(1.0, score / 100)),
        "word_count": word_count,
        "char_count": char_count,
        "flesch_score": fk,
        "conversion_signals": found_conv,
        "urgency_signals": found_urg,
        "social_proof_signals": found_sp,
        "checks": checks,
        "issues": issues,
        "tips": tips,
    }


# ─────────────────────────────────────────────────────────────────────────────
# 4. Performance / Peso da Página
# ─────────────────────────────────────────────────────────────────────────────

def analyze_performance(soup: BeautifulSoup, raw_html: str) -> dict:
    issues, tips, checks = [], [], []
    score = 100.0

    html_kb = len(raw_html.encode("utf-8")) / 1024

    if html_kb > LIMITS["html_size_bad_kb"]:
        issues.append(f"⛔ HTML muito pesado ({html_kb:.1f} KB)"); score -= 30
    elif html_kb > LIMITS["html_size_warn_kb"]:
        issues.append(f"⚠️  HTML grande ({html_kb:.1f} KB — considere minificar)"); score -= 10
    else:
        checks.append(f"✅ Tamanho HTML: {html_kb:.1f} KB")

    # Scripts bloqueantes no <head>
    head = soup.find("head") or BeautifulSoup("", "lxml")
    blocking = [s for s in head.find_all("script", src=True)
                if not s.get("async") and not s.get("defer")]
    if len(blocking) > LIMITS["blocking_scripts_warn"]:
        issues.append(f"⚠️  {len(blocking)} scripts bloqueantes no <head>"); score -= 15
        tips.append("Use async/defer em scripts externos para não bloquear o render.")
    elif blocking:
        tips.append(f"{len(blocking)} script(s) no head sem async/defer.")
    else:
        checks.append("✅ Sem scripts bloqueantes no <head>")

    # Inline CSS excessivo
    inline_styles = soup.find_all("style")
    if len(inline_styles) > 3:
        tips.append(f"{len(inline_styles)} blocos <style> inline. Prefira CSS externo.")
    else:
        checks.append(f"✅ {len(inline_styles)} bloco(s) <style> inline (ok)")

    # Preconnect / Preload
    preconnects = soup.find_all("link", rel="preconnect")
    if preconnects:
        checks.append(f"✅ {len(preconnects)} preconnect(s) declarados")
    else:
        tips.append("Adicione <link rel='preconnect'> para CDNs de fontes/JS.")

    # Lazy-load em imagens
    imgs = soup.find_all("img")
    lazy = [i for i in imgs if i.get("loading") == "lazy"]
    if imgs and not lazy:
        tips.append("Adicione loading='lazy' nas imagens fora do viewport inicial.")
    elif lazy:
        checks.append(f"✅ {len(lazy)}/{len(imgs)} imagens com lazy-load")

    return {
        "module": "Performance HTML",
        "weight": WEIGHTS["performance"],
        "raw_score": max(0.0, min(1.0, score / 100)),
        "html_kb": round(html_kb, 2),
        "blocking_scripts": len(blocking),
        "inline_style_blocks": len(inline_styles),
        "preconnects": len(preconnects),
        "total_images": len(imgs),
        "lazy_images": len(lazy),
        "checks": checks,
        "issues": issues,
        "tips": tips,
    }


# ─────────────────────────────────────────────────────────────────────────────
# 5. Crawlability / Links
# ─────────────────────────────────────────────────────────────────────────────

def analyze_crawlability(soup: BeautifulSoup, base_url: str = "") -> dict:
    issues, tips, checks = [], [], []
    score = 100.0

    all_links = soup.find_all("a", href=True)
    hrefs      = [a["href"].strip() for a in all_links]

    internal   = [h for h in hrefs if h.startswith("#") or (base_url and h.startswith(base_url))]
    external   = [h for h in hrefs if h.startswith("http") and not (base_url and h.startswith(base_url))]
    anchor     = [h for h in hrefs if h.startswith("#")]
    notext     = [a for a in all_links if not a.get_text(strip=True)]

    if not anchor:
        tips.append("Links âncora (#secao) melhoram navegação na página.")
    else:
        checks.append(f"✅ {len(anchor)} links âncora internos")

    if external:
        checks.append(f"✅ {len(external)} links externos detectados")
        nofollow_ext = [a for a in all_links
                        if a.get("href","").startswith("http")
                        and "nofollow" in str(a.get("rel",""))]
        if nofollow_ext:
            checks.append(f"  ↳ {len(nofollow_ext)} com rel=nofollow")
    
    if notext:
        issues.append(f"⚠️  {len(notext)} link(s) sem texto âncora descritivo")
        score -= min(20, len(notext) * 4)
        tips.append("Links sem texto prejudicam acessibilidade e SEO.")

    canonical = soup.find("link", rel="canonical")
    if canonical:
        checks.append(f"✅ Canonical: {canonical.get('href','')[:60]}")
    else:
        tips.append("Adicione <link rel='canonical'> para evitar conteúdo duplicado.")
        score -= 5

    return {
        "module": "Crawlability / Links",
        "weight": WEIGHTS["crawlability"],
        "raw_score": max(0.0, min(1.0, score / 100)),
        "total_links": len(all_links),
        "anchor_links": len(anchor),
        "external_links": len(external),
        "links_no_text": len(notext),
        "has_canonical": bool(canonical),
        "checks": checks,
        "issues": issues,
        "tips": tips,
    }


# ─────────────────────────────────────────────────────────────────────────────
# 6. Schema / Open Graph / Twitter Card
# ─────────────────────────────────────────────────────────────────────────────

def analyze_schema(soup: BeautifulSoup) -> dict:
    issues, tips, checks = [], [], []
    score = 0.0   # começa do zero — precisa ganhar pontos

    # JSON-LD
    json_ld_tags = soup.find_all("script", type="application/ld+json")
    if json_ld_tags:
        checks.append(f"✅ {len(json_ld_tags)} bloco(s) JSON-LD encontrados")
        score += 40
        for tag in json_ld_tags:
            try:
                data = _json.loads(tag.string or "")
                t = data.get("@type", "?")
                checks.append(f"  ↳ Tipo: {t}")
            except Exception:
                issues.append("⚠️  JSON-LD com JSON inválido")
    else:
        issues.append("⛔ Sem JSON-LD (Schema.org) — estrutura não indexável pelo rich snippet")
        tips.append("Adicione JSON-LD do tipo Course, Product ou FAQPage.")

    # Open Graph
    og_title = soup.find("meta", property="og:title")
    og_desc  = soup.find("meta", property="og:description")
    og_image = soup.find("meta", property="og:image")
    og_url   = soup.find("meta", property="og:url")

    og_count = sum(bool(x) for x in [og_title, og_desc, og_image, og_url])
    if og_count == 4:
        checks.append("✅ Open Graph completo (title, description, image, url)")
        score += 35
    elif og_count > 0:
        checks.append(f"⚠️  Open Graph parcial ({og_count}/4 tags)")
        tips.append("Complete todas as tags OG para compartilhamentos ricos nas redes.")
        score += 15
    else:
        issues.append("⛔ Sem Open Graph — previews de link sem metadados")
        tips.append("Adicione og:title, og:description, og:image, og:url.")

    # Twitter Card
    tw_card = soup.find("meta", attrs={"name": "twitter:card"})
    if tw_card:
        checks.append(f"✅ Twitter Card: {tw_card.get('content','')}")
        score += 25
    else:
        tips.append("Adicione <meta name='twitter:card' content='summary_large_image'>.")

    return {
        "module": "Schema / OG / Twitter Card",
        "weight": WEIGHTS["schema_markup"],
        "raw_score": max(0.0, min(1.0, score / 100)),
        "json_ld_blocks": len(json_ld_tags),
        "og_tags": og_count,
        "twitter_card": bool(tw_card),
        "checks": checks,
        "issues": issues,
        "tips": tips,
    }


# ─────────────────────────────────────────────────────────────────────────────
# 7. Imagens
# ─────────────────────────────────────────────────────────────────────────────

def analyze_images(soup: BeautifulSoup) -> dict:
    issues, tips, checks = [], [], []
    score = 100.0

    imgs = soup.find_all("img")
    total = len(imgs)
    no_alt  = [i for i in imgs if not i.get("alt")]
    empty_alt = [i for i in imgs if i.get("alt") == ""]
    lazy    = [i for i in imgs if i.get("loading") == "lazy"]

    if total == 0:
        checks.append("ℹ️  Nenhuma imagem <img> encontrada")
    else:
        checks.append(f"✅ {total} imagem(ns) encontrada(s)")

        if no_alt:
            issues.append(f"⛔ {len(no_alt)} imagem(ns) sem atributo alt")
            score -= min(40, len(no_alt) * 8)
            tips.append("Alt text é crucial para acessibilidade e indexação de imagens.")
        elif empty_alt:
            tips.append(f"{len(empty_alt)} imagem(ns) com alt vazio (ok se decorativas).")
        else:
            checks.append("✅ Todas as imagens têm alt text")

        pct_lazy = len(lazy) / total * 100
        if pct_lazy < 50 and total > 3:
            tips.append(f"Apenas {len(lazy)}/{total} imagens com lazy-load.")
        elif lazy:
            checks.append(f"✅ {len(lazy)}/{total} imagens com loading='lazy'")

    # WebP / modernos formatos
    webp_imgs = [i for i in imgs if ".webp" in i.get("src","").lower()]
    if webp_imgs:
        checks.append(f"✅ {len(webp_imgs)} imagem(ns) em WebP")
    else:
        tips.append("Converta imagens para WebP para reduzir peso e melhorar Core Web Vitals.")

    return {
        "module": "Imagens",
        "weight": WEIGHTS["images"],
        "raw_score": max(0.0, min(1.0, score / 100)),
        "total": total,
        "no_alt": len(no_alt),
        "lazy": len(lazy),
        "webp": len(webp_imgs),
        "checks": checks,
        "issues": issues,
        "tips": tips,
    }


# ─────────────────────────────────────────────────────────────────────────────
# 8. Sinais de Robots
# ─────────────────────────────────────────────────────────────────────────────

def analyze_robots_signals(soup: BeautifulSoup) -> dict:
    issues, tips, checks = [], [], []
    score = 100.0

    robots_meta = soup.find("meta", attrs={"name": re.compile(r"robots", re.I)})
    if robots_meta:
        content = robots_meta.get("content", "").lower()
        if "noindex" in content:
            issues.append("⛔ NOINDEX detectado — página não será indexada!"); score -= 60
        elif "nofollow" in content:
            issues.append("⛔ NOFOLLOW detectado — links não passam PageRank"); score -= 30
        else:
            checks.append(f"✅ Robots meta: {content}")
    else:
        checks.append("✅ Sem meta robots restritivo (indexável por padrão)")

    # X-Robots-Tag (se tiver comentário/ header simulado no HTML)
    # Verificar se há iframe com src de outros domínios (possível sandbox)
    iframes = soup.find_all("iframe")
    if iframes:
        checks.append(f"ℹ️  {len(iframes)} iframe(s) (vídeos/embeds)")
        yt_iframes = [f for f in iframes if "youtube" in f.get("src","").lower()]
        if yt_iframes:
            checks.append(f"  ↳ {len(yt_iframes)} embed(s) YouTube")

    # Script de analytics (GTM, GA, Pixel)
    scripts_text = " ".join(s.string or "" for s in soup.find_all("script"))
    has_gtm   = "GTM-" in scripts_text or "googletagmanager" in scripts_text
    has_ga    = "gtag(" in scripts_text or "analytics.js" in scripts_text
    has_pixel = "fbq(" in scripts_text or "facebook" in scripts_text.lower()

    tracking = []
    if has_gtm:   tracking.append("GTM")
    if has_ga:    tracking.append("GA")
    if has_pixel: tracking.append("Facebook Pixel")

    if tracking:
        checks.append(f"✅ Tracking detectado: {', '.join(tracking)}")
    else:
        tips.append("Sem tracking detectado. Adicione GTM ou GA4 para mensuração.")

    return {
        "module": "Sinais de Robots / Tracking",
        "weight": WEIGHTS["robots_signals"],
        "raw_score": max(0.0, min(1.0, score / 100)),
        "has_noindex": bool(robots_meta and "noindex" in robots_meta.get("content","").lower()),
        "iframes": len(iframes),
        "tracking": tracking,
        "checks": checks,
        "issues": issues,
        "tips": tips,
    }


# ─────────────────────────────────────────────────────────────────────────────
# 9. CTAs e Conversão
# ─────────────────────────────────────────────────────────────────────────────

def analyze_cta(soup: BeautifulSoup) -> dict:
    issues, tips, checks = [], [], []
    score = 0.0

    # Botões e links CTA
    buttons = soup.find_all("button")
    cta_links = [a for a in soup.find_all("a", href=True)
                 if any(kw in a.get_text(strip=True).lower()
                        for kw in ["agora", "garantir", "comprar", "entrar", "acessar",
                                   "quero", "começar", "contratar", "assinar"])]

    total_cta = len(buttons) + len(cta_links)
    if total_cta >= 3:
        checks.append(f"✅ {total_cta} CTAs identificados (bom para conversão)")
        score += 40
    elif total_cta >= 1:
        checks.append(f"⚠️  {total_cta} CTA(s) — considere mais call-to-actions")
        score += 20
        tips.append("Landing pages de alta conversão têm CTAs em múltiplas seções.")
    else:
        issues.append("⛔ Nenhum CTA identificado"); 
        tips.append("Adicione botões CTA claros e visíveis.")

    # Urgência
    page_text = soup.get_text(separator=" ").lower()
    urg_found = [s for s in URGENCY_SIGNALS if s in page_text]
    if urg_found:
        checks.append(f"✅ Urgência: {', '.join(urg_found[:3])}")
        score += 30
    else:
        tips.append("Adicione elementos de urgência (countdown, vagas limitadas).")
        score += 5

    # Prova social
    sp_found = [s for s in SOCIAL_PROOF_SIGNALS if s in page_text]
    if sp_found:
        checks.append(f"✅ Prova social detectada ({len(sp_found)} sinais)")
        score += 30
    else:
        tips.append("Adicione depoimentos, números de alunos aprovados.")
        score += 5

    # WhatsApp / suporte
    wa_links = [a for a in soup.find_all("a", href=True) if "wa.me" in a.get("href","") or "whatsapp" in a.get("href","").lower()]
    if wa_links:
        checks.append(f"✅ {len(wa_links)} link(s) WhatsApp — canal de suporte")
        score += min(10, len(wa_links) * 5)

    return {
        "module": "CTAs e Conversão",
        "weight": WEIGHTS["cta_conversion"],
        "raw_score": max(0.0, min(1.0, score / 100)),
        "total_cta": total_cta,
        "whatsapp_links": len(wa_links) if 'wa_links' in dir() else 0,
        "urgency_signals": urg_found,
        "social_proof_signals": sp_found,
        "checks": checks,
        "issues": issues,
        "tips": tips,
    }


# ─────────────────────────────────────────────────────────────────────────────
# Orquestrador
# ─────────────────────────────────────────────────────────────────────────────

def run_all_analyzers(path: str, base_url: str = "") -> dict:
    soup, raw_html = _load_soup(path)

    modules = [
        analyze_meta_tags(soup),
        analyze_headings(soup),
        analyze_content(BeautifulSoup(raw_html, "lxml")),
        analyze_performance(soup, raw_html),
        analyze_crawlability(soup, base_url),
        analyze_schema(soup),
        analyze_images(soup),
        analyze_robots_signals(soup),
        analyze_cta(BeautifulSoup(raw_html, "lxml")),
    ]

    # Pontuação final ponderada
    total_weight = sum(m["weight"] for m in modules)
    weighted_score = sum(m["raw_score"] * m["weight"] for m in modules)
    final_score = round((weighted_score / total_weight) * 100, 1)

    return {
        "file": path,
        "final_score": final_score,
        "modules": modules,
    }
