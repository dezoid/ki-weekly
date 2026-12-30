#!/usr/bin/env python3
"""
ki-news – Wöchentlicher KI-News-Builder
=======================================
Holt RSS-/Atom-Feeds seriöser Quellen, filtert KI-relevante Artikel der
letzten N Tage (Standard: 7), sortiert sie in Rubriken und erzeugt eine
statische HTML-Seite mit Wochenrückblick.

Nur Python-Standardbibliothek, keine Abhängigkeiten.

Aufruf:
    python build.py [--tage 7] [--out index.html]
"""

import argparse
import datetime
import html
import json
import re
import sys
import urllib.request
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import quote

BASE = Path(__file__).resolve().parent
ATOM_NS = "{http://www.w3.org/2005/Atom}"
MEDIA_NS = "{http://search.yahoo.com/mrss/}"
DAY_DE = ["Mo.", "Di.", "Mi.", "Do.", "Fr.", "Sa.", "So."]
RUBRIK_COLORS = {
    "Sicherheit": "#f27d72",
    "EU-KI": "#6e9bfa",
    "Lokale LLMs": "#58c98e",
    "KI-Entwicklung": "#b58cff",
}

SECTIONS = [
    ("Sicherheit", "🔒"),
    ("EU-KI", "🇪🇺"),
    ("Lokale LLMs", "💻"),
    ("KI-Entwicklung", "🤖"),
]

# Nur Artikel, die KI-touchen (für Quellen ohne feste Rubrik)
AI_RE = re.compile(
    r"(k[üu]nstliche\s+intelligenz|\bKI\b|\bAI\b|artificial intelligence|"
    r"machine learning|deep learning|\bLLMs?\b|language model|"
    r"chatbot|chat[- ]bot|\bGPT\b|Claude|Gemini|Llama|Mistral|OpenAI|"
    r"Anthropic|Stability AI|Midjourney|Neural|Transformer|Diffusion|"
    r"generativ|genAI|foundation model|gro[ßt]e Sprachmodelle|"
    r"Textgenerator|KI-Modell|AI-Modell)",
    re.IGNORECASE,
)

SEC_RE = re.compile(
    r"(sicherheit|security|cyber|malware|ransomware|phishing|"
    r"vulnerabilit|vulnerab|CVE|zero[- ]day|data breach|"
    r"daten leak|datendiebstahl|hack(er)?s?\b|hackerangriff|"
    r"Angriff|attack|b[üu]rgenschutz|Adversarial)",
    re.IGNORECASE,
)

LOCAL_RE = re.compile(
    r"(ollama|llama[-.]cpp|llamafile|gguf|ggml|"
    r"local\s+(model|llm|ai|inference)|lokal(en)?\s+(modell|llm|ki|sprachmodell)|"
    r"on[- ]device|on-device|quant(isiert|isier|is(ation|ized))|"
    r"self[- ]hosted|vLLM|LM[- ]Studio|koboldcpp|exllama|"
    r"local\s+LLM|Open[- ]Weights?|open[- ]source\s+(model|weights))",
    re.IGNORECASE,
)

# Werbe-/Listen-Artikel, die keine echten KI-News sind
NOISE_RE = re.compile(r"^(heise-Angebot|Angebot:|Die jüngsten Themen)", re.IGNORECASE)

EU_RE = re.compile(
    r"(\bEU\b|European Union|European Commission|AI Act|"
    r"European AI|KI[- ]Akt|KI[- ]Gesetz|KI[- ]Strategie|"
    r"AI Watch|DSGVO|GDPR|Br[üu]ssel|Brussels|"
    r"digitale Strategie|digital strategy|AI Office)",
    re.IGNORECASE,
)


def to_utc(dt):
    """Alle Zeitstempel auf UTC normalisieren (aware)."""
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=datetime.timezone.utc)
    return dt.astimezone(datetime.timezone.utc)


def strip_html(s: str) -> str:
    s = html.unescape(s or "")
    s = re.sub(r"<[^>]+>", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def _thumb_from_html(text: str):
    """Erste Bild-URL aus rohem HTML (description/content) ziehen."""
    m = re.search(r'<img[^>]+src=["\']([^"\']+)["\']', text or "")
    return html.unescape(m.group(1)) if m else None


def initials(source: str) -> str:
    out = ""
    for w in source.split():
        if w[:1].isalnum():
            out += w[0].upper()
        if len(out) >= 2:
            break
    return out or "KI"


def fallback_thumb(rubrik: str, source: str) -> str:
    """SVG-Thumbnail als Data-URI: Farbbalken der Rubrik + Initialen der Quelle."""
    color = RUBRIK_COLORS.get(rubrik, "#6e9bfa")
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" width="160" height="100">'
        '<defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1">'
        '<stop offset="0" stop-color="#182231"/>'
        f'<stop offset="1" stop-color="{color}" stop-opacity="0.30"/>'
        "</linearGradient></defs>"
        '<rect width="160" height="100" fill="url(#g)"/>'
        f'<rect x="0" y="90" width="160" height="10" fill="{color}" opacity="0.85"/>'
        f'<text x="80" y="60" text-anchor="middle" font-family="Segoe UI,Arial,sans-serif" '
        f'font-size="38" font-weight="700" fill="#eef2f8">{html.escape(initials(source))}</text>'
        "</svg>"
    )
    return "data:image/svg+xml," + quote(svg, safe="")


def parse_date(s):
    s = (s or "").strip()
    if not s:
        return None
    try:
        return datetime.datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        pass
    try:
        return parsedate_to_datetime(s)
    except (TypeError, ValueError):
        return None


def fetch(url: str) -> bytes:
    req = urllib.request.Request(
        url, headers={"User-Agent": "ki-news/1.0 (weekly digest builder)"}
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read()


def parse_feed(raw: bytes, source_name: str):
    """Parst RSS 2.0 und Atom (ET handhabt die XML-Declarierung/Encoding selbst)."""
    root = ET.fromstring(raw)
    out = []

    entries = root.findall(ATOM_NS + "entry")
    if entries:  # Atom
        for e in entries:
            title = strip_html(e.findtext(ATOM_NS + "title") or "")
            link = None
            for l in e.findall(ATOM_NS + "link"):
                if l.get("rel") in (None, "alternate"):
                    link = l.get("href")
                    break
            if not link:
                link = (e.findtext(ATOM_NS + "id") or "").strip()
            date = parse_date(e.findtext(ATOM_NS + "published") or e.findtext(ATOM_NS + "updated"))
            summary = ""
            thumb = None
            c = e.find(ATOM_NS + "content")
            if c is not None:
                summary = strip_html(c.text or "")
                thumb = _thumb_from_html(html.unescape(c.text or ""))
            if not thumb:
                s = e.findtext(ATOM_NS + "summary") or ""
                if not summary:
                    summary = strip_html(s)
                thumb = _thumb_from_html(html.unescape(s))
            if not thumb:  # media:thumbnail / media:content aus dem RSS-Bild-Standard
                for el in e.iter():
                    if el.tag in (MEDIA_NS + "thumbnail", MEDIA_NS + "content") and el.get("url"):
                        thumb = el.get("url")
                        break
            out.append({"title": title, "link": link, "date": date,
                        "summary": summary, "source": source_name, "thumb": thumb})
    else:  # RSS 2.0
        for item in root.findall("./channel/item"):
            title = strip_html(item.findtext("title") or "")
            # Google-News-Titel hängen den Publisher an: "Titel - Reuters" -> abtrennen
            title = re.sub(r"\s+[-–]\s+Reuters\s*$", "", title)
            link = (item.findtext("link") or "").strip()
            date = parse_date(item.findtext("pubDate"))
            summary = strip_html(item.findtext("description") or "")
            # HN-Feed: Link-Posts haben nur "Comments" als Beschreibung -> leer lassen
            if summary.strip().lower() == "comments":
                summary = ""
            thumb = None
            for enc in item.findall("enclosure"):
                if "image" in (enc.get("type") or ""):
                    thumb = enc.get("url")
                    break
            if not thumb:
                thumb = _thumb_from_html(item.findtext("description") or "")
            out.append({"title": title, "link": link, "date": date,
                        "summary": summary, "source": source_name, "thumb": thumb})
    return out


def classify(item, source):
    """Liefert Rubrik oder None (-> Artikel wird verworfen)."""
    text = f"{item['title']} {item['summary']}"
    if NOISE_RE.search(item["title"]):
        return None
    if source.get("section"):
        # Bei allgemeinen Quellen mit fester Rubrik (z. B. EU-Kommission)
        # trotzdem nur KI-relevante Items durchlassen.
        if source.get("require_ai") and not AI_RE.search(text):
            return None
        # Optionaler Quelle-Filter: nur Items, die auf "require" matchen
        req = source.get("require")
        if req and not re.search(req, text, re.IGNORECASE):
            return None
        return source["section"]
    if not AI_RE.search(text):
        return None
    if SEC_RE.search(text):
        return "Sicherheit"
    if EU_RE.search(text):
        return "EU-KI"
    if LOCAL_RE.search(text):
        return "Lokale LLMs"
    return "KI-Entwicklung"


def build(days: int, out_path: Path):
    sources = json.loads((BASE / "sources.json").read_text(encoding="utf-8"))["sources"]
    now = datetime.datetime.now(datetime.timezone.utc)
    cutoff = now - datetime.timedelta(days=days)

    collected, errors, stats = [], [], {}
    for src in sources:
        try:
            text = fetch(src["url"])
            items = parse_feed(text, src["name"])
            kept = 0
            for it in items:
                if it["date"] and to_utc(it["date"]) < cutoff:
                    continue  # zu alt
                if it["date"] is None and src.get("section"):
                    kept += 0  # unbekannte Datum bei Fix-Rubriken: droppen
                    continue
                rubrik = classify(it, src)
                if rubrik is None:
                    continue
                it["rubrik"] = rubrik
                it["lang"] = src.get("lang", "")
                collected.append(it)
                kept += 1
            stats[src["name"]] = f"{len(items)} Einträge, {kept} relevant"
        except Exception as e:
            errors.append(f"{src['name']}: {type(e).__name__}: {e}")
            stats[src["name"]] = f"FEHLER: {e}"

    # Deduplizierung nach Link
    seen, unique = set(), []
    for it in collected:
        key = (it["link"] or it["title"]).lower().rstrip("/")
        if key in seen:
            continue
        seen.add(key)
        unique.append(it)

    # Deduplizierung ähnlicher Titel: gleiche Meldung aus mehreren Quellen
    # (z. B. Heise + Golem + Spiegel) -> nur der erste (neueste kommt später in der Sortierung).
    def title_sig(s):
        return set(re.sub(r"[^a-zäöüß0-9]+", " ", s.lower()).split()) - {"reuters"}

    deduped, sigs = [], []
    # Neuere Artikel zuerst, damit bei Dubletten der aktuellere Standing bleibt
    for it in sorted(unique, key=lambda i: i["date"] or datetime.datetime.min.replace(tzinfo=datetime.timezone.utc), reverse=True):
        w = title_sig(it["title"])
        if not w:
            deduped.append(it)
            continue
        if any(len(w & s) / len(w | s) >= 0.7 for s in sigs):
            continue
        sigs.append(w)
        deduped.append(it)
    unique = deduped

    # Sortierung: neueste zuerst, pro Rubrik max. 14, pro Quelle optional max. max_per_source
    caps = {s["name"]: s["max_per_source"] for s in sources if s.get("max_per_source")}
    sections_html, per_section = {}, {}
    for name, icon in SECTIONS:
        pool, used = [], {}
        for it in sorted(unique, key=lambda i: i["date"] or cutoff, reverse=True):
            if it["rubrik"] != name:
                continue
            cap = caps.get(it["source"], 14)
            n = used.get(it["source"], 0)
            if n >= cap:
                continue
            pool.append(it)
            used[it["source"]] = n + 1
            if len(pool) >= 14:
                break
        per_section[name] = pool

    # Wochenrückblick: Highlights aus vertrauenswürdigen News-Quellen, sonst beliebige
    news_sources = {"Heise online", "Golem.de", "tagesschau"}
    highlights = [i for i in unique if i["source"] in news_sources][:8]
    if len(highlights) < 5:
        highlights += [i for i in unique if i not in highlights][:8 - len(highlights)]

    period_start = (now - datetime.timedelta(days=days)).date()
    period_end = now.date()
    date_fmt = "%d.%m.%Y"

    parts = []
    sec_ids = ["r-sec", "r-eu", "r-local", "r-dev"]
    stats_html = "".join(
        f'<span class="stat s-{["sec", "eu", "local", "dev"][i]}"><b>{len(per_section[name])}</b> '
        f'{html.escape(["Sicherheit", "EU-KI", "Lokale LLMs", "KI-Entwicklung"][i])}</span>'
        for i, (name, icon) in enumerate(SECTIONS)
    )
    parts.append(f"""<!doctype html>
<html lang="de">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>KI-Wochenrückblick – {period_start.strftime(date_fmt)} bis {period_end.strftime(date_fmt)}</title>
<style>
  :root {{
    --bg: #0b0f17; --panel: #131a26; --panel-hi: #182231;
    --line: #24304a; --line-hi: #33436b;
    --text: #eef2f8; --muted: #93a1b8; --dim: #8b99b5;
    --accent: #6e9bfa; --glow: rgba(110,155,250,.14);
    --c-sec: #f27d72; --c-eu: #6e9bfa; --c-local: #58c98e; --c-dev: #b58cff;
    --g-sec: rgba(242,125,114,.16); --g-eu: rgba(110,155,250,.16);
    --g-local: rgba(88,201,142,.16); --g-dev: rgba(181,140,255,.16);
  }}
  * {{ box-sizing: border-box; }}
  html {{ scroll-behavior: smooth; }}
  body {{ margin: 0; background: var(--bg); color: var(--text);
         font-family: "Inter", "Fira Sans", "Segoe UI", system-ui, -apple-system, sans-serif;
         line-height: 1.6; -webkit-font-smoothing: antialiased; }}
  .wrap {{ max-width: 960px; margin: 0 auto; padding: 0 20px 56px; }}

  /* Sticky-Navigation */
  .nav {{ position: sticky; top: 0; z-index: 20; display: flex; flex-wrap: wrap;
    gap: 6px; padding: 12px 0 10px; margin-bottom: 4px;
    background: rgba(11,15,23,.86); backdrop-filter: blur(14px);
    -webkit-backdrop-filter: blur(14px);
    border-bottom: 1px solid var(--line); }}
  .nav a {{ display: inline-flex; align-items: center; gap: 7px;
    padding: 7px 14px; border-radius: 999px; border: 1px solid var(--line);
    background: var(--panel); color: var(--muted); font-size: .84rem; font-weight: 600;
    text-decoration: none; transition: color .18s ease, border-color .18s ease,
    background .18s ease; }}
  .nav a:hover {{ color: var(--text); border-color: var(--line-hi); background: var(--panel-hi); }}
  .nav a .nchip {{ font-size: .9rem; }}
  .rubrik-head {{ scroll-margin-top: 68px; }}

  /* Hero */
  .hero {{ position: relative; padding: 44px 0 30px; margin-bottom: 26px;
          background:
            radial-gradient(600px 300px at 85% -10%, var(--glow), transparent 70%),
            radial-gradient(500px 260px at 10% 110%, rgba(181,140,255,.10), transparent 70%);
          border-bottom: 1px solid var(--line); }}
  .hero .kicker {{ display: inline-flex; align-items: center; gap: 10px;
    color: var(--muted); font-size: .8rem; letter-spacing: .12em;
    text-transform: uppercase; margin-bottom: 10px; }}
  .hero .kicker .dot {{ width: 8px; height: 8px; border-radius: 50%;
    background: var(--accent); box-shadow: 0 0 10px var(--accent); }}
  .hero h1 {{ margin: 0 0 10px; font-size: clamp(1.7rem, 4vw, 2.4rem);
    font-weight: 700; letter-spacing: -.02em; color: var(--text); }}
  .hero h1::after {{ content: ""; display: block; width: 74px; height: 4px;
    margin-top: 8px; border-radius: 2px;
    background: linear-gradient(90deg, var(--accent), var(--c-dev)); }}
  .hero .period {{ display: inline-flex; gap: 8px; align-items: baseline;
    background: var(--panel); border: 1px solid var(--line-hi);
    border-radius: 999px; padding: 8px 18px; font-size: .92rem; color: var(--muted); }}
  .hero .period strong {{ color: var(--text); font-weight: 600; }}
  .hero .created {{ margin-left: 12px; color: var(--dim); font-size: .8rem; }}
  .hero .stats {{ display: flex; flex-wrap: wrap; gap: 8px; margin-top: 16px; }}
  .hero .stat {{ display: inline-flex; align-items: center; gap: 8px;
    padding: 7px 14px; border-radius: 12px; border: 1px solid var(--line);
    background: var(--panel); font-size: .86rem; color: var(--muted); }}
  .hero .stat b {{ color: var(--text); font-size: 1.02rem; font-weight: 700; }}
  .hero .stat.s-sec   {{ border-color: var(--c-sec);   background: var(--g-sec); }}
  .hero .stat.s-eu    {{ border-color: var(--c-eu);    background: var(--g-eu); }}
  .hero .stat.s-local {{ border-color: var(--c-local); background: var(--g-local); }}
  .hero .stat.s-dev   {{ border-color: var(--c-dev);   background: var(--g-dev); }}

  /* Wochenrückblick */
  .summary {{ background: linear-gradient(180deg, var(--panel-hi), var(--panel));
    border: 1px solid var(--line-hi); border-radius: 16px;
    padding: 20px 24px; margin-bottom: 34px;
    box-shadow: 0 10px 40px rgba(0,0,0,.35); }}
  .summary h2 {{ display: flex; align-items: center; gap: 10px;
    margin: 0 0 6px; font-size: 1.02rem; letter-spacing: -.01em; }}
  .summary .tag {{ background: var(--glow); border: 1px solid var(--line-hi);
    color: var(--accent); border-radius: 999px; padding: 3px 10px;
    font-size: .72rem; letter-spacing: .08em; text-transform: uppercase; }}
  .summary .hint {{ margin: 0 0 14px; color: var(--muted); font-size: .88rem; }}
  .summary ol {{ margin: 0; padding: 0; list-style: none; counter-reset: hl; }}
  .summary li {{ counter-increment: hl; display: flex; gap: 14px;
    padding: 10px 0; border-top: 1px dashed var(--line); }}
  .summary li::before {{ content: counter(hl); flex: 0 0 26px; height: 26px;
    display: grid; place-items: center; border-radius: 8px;
    background: var(--panel); border: 1px solid var(--line-hi);
    color: var(--accent); font-size: .78rem; font-weight: 700; }}
  .summary li a {{ color: var(--text); text-decoration: none; font-weight: 600; }}
  .summary li a:hover {{ color: var(--accent); }}
  .summary .src {{ color: var(--dim); font-size: .78rem; white-space: nowrap; }}
  .summary .lead {{ margin: 3px 0 0; color: var(--muted); font-size: .85rem; }}

  /* Rubriken */
  .rubrik-head {{ display: flex; align-items: center; gap: 12px;
    margin: 34px 0 14px; padding-left: 2px; }}
  .rubrik-head .chip {{ width: 38px; height: 38px; display: grid; place-items: center;
    border-radius: 12px; font-size: 1.15rem;
    background: var(--panel); border: 1px solid var(--line-hi);
    box-shadow: 0 4px 14px rgba(0,0,0,.3); }}
  .rubrik-head h2 {{ margin: 0; font-size: 1.18rem; font-weight: 700; letter-spacing: -.01em; }}
  .rubrik-head .count {{ padding: 3px 10px; border-radius: 999px;
    font-size: .74rem; font-weight: 600; color: var(--muted);
    background: var(--panel); border: 1px solid var(--line); }}
  .rubrik-head .bar {{ flex: 1; height: 1px; background: var(--line); }}
  .rubrik-head.s-sec .chip {{ border-color: var(--c-sec);   box-shadow: 0 4px 14px rgba(0,0,0,.3), 0 0 14px var(--g-sec); background: var(--g-sec); }}
  .rubrik-head.s-eu  .chip {{ border-color: var(--c-eu);    box-shadow: 0 4px 14px rgba(0,0,0,.3), 0 0 14px var(--g-eu);  background: var(--g-eu); }}
  .rubrik-head.s-local .chip {{ border-color: var(--c-local); box-shadow: 0 4px 14px rgba(0,0,0,.3), 0 0 14px var(--g-local); background: var(--g-local); }}
  .rubrik-head.s-dev .chip {{ border-color: var(--c-dev);   box-shadow: 0 4px 14px rgba(0,0,0,.3), 0 0 14px var(--g-dev);  background: var(--g-dev); }}

  /* Tages-Kopfzeilen (täglich neue Artikel) */
  .dayhead {{ display: flex; align-items: baseline; gap: 10px; margin: 16px 0 8px; }}
  .dayhead .d {{ font-size: .78rem; letter-spacing: .09em; text-transform: uppercase;
    font-weight: 700; color: var(--muted); white-space: nowrap; }}
  .dayhead .n {{ font-size: .72rem; color: var(--dim); padding: 2px 8px; border-radius: 999px;
    background: var(--panel); border: 1px solid var(--line); white-space: nowrap; }}
  .dayhead::after {{ content: ""; flex: 1; height: 1px; background: var(--line); }}

  /* Artikel-Karten */
  article.card {{ background: var(--panel); border: 1px solid var(--line);
    border-left: 3px solid transparent;
    border-radius: 14px; padding: 15px 18px; margin-bottom: 10px;
    display: flex; gap: 14px; align-items: flex-start;
    transition: transform .18s ease, border-color .18s ease, box-shadow .18s ease; }}
  article.card:hover {{ transform: translateY(-2px); border-color: var(--line-hi);
    box-shadow: 0 12px 30px rgba(0,0,0,.4); background: var(--panel-hi); }}
  article.card .thumb {{ flex: 0 0 92px; width: 92px; height: 60px; object-fit: cover;
    border-radius: 8px; border: 1px solid var(--line); margin-top: 2px; }}
  @media (max-width: 640px) {{ article.card {{ gap: 10px; }} article.card .thumb {{ flex-basis: 76px; width: 76px; height: 52px; }} }}
  article.card.a-sec   {{ border-left-color: var(--c-sec); }}
  article.card.a-eu    {{ border-left-color: var(--c-eu); }}
  article.card.a-local {{ border-left-color: var(--c-local); }}
  article.card.a-dev   {{ border-left-color: var(--c-dev); }}
  /* Kicker-Label über der Schlagzeile (editorial) */
  article.card .kicker {{ display: inline-flex; align-items: center; gap: 7px;
    font-size: .68rem; letter-spacing: .11em; text-transform: uppercase; font-weight: 700;
    margin: 0 0 6px; color: var(--dim); }}
  article.card .kicker::before {{ content: ""; width: 16px; height: 2px; border-radius: 1px;
    background: currentColor; }}
  article.card.a-sec   .kicker {{ color: var(--c-sec); }}
  article.card.a-eu    .kicker {{ color: var(--c-eu); }}
  article.card.a-local .kicker {{ color: var(--c-local); }}
  article.card.a-dev   .kicker {{ color: var(--c-dev); }}
  article.card h3 {{ margin: 0 0 8px; font-size: 1.08rem; font-weight: 700;
    letter-spacing: -.015em; line-height: 1.35; }}
  article.card h3 a {{ color: var(--text); text-decoration: none; }}
  article.card h3 a:hover {{ color: var(--accent); }}
  /* Magazine-Meta-Zeile */
  .meta {{ color: var(--dim); font-size: .8rem; letter-spacing: .02em; }}
  .lead {{ margin: 8px 0 0; color: #b9c4d4; font-size: .89rem; }}
  .empty {{ color: var(--dim); font-size: .88rem; margin: 4px 0; }}

  /* Footer */
  footer {{ margin-top: 40px; border-top: 1px solid var(--line); padding-top: 18px;
    color: var(--muted); font-size: .84rem; }}
  footer h3 {{ font-size: .8rem; letter-spacing: .1em; text-transform: uppercase;
    color: var(--dim); margin: 0 0 10px; }}
  footer ul {{ margin: 0; padding: 0; list-style: none;
    display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: 8px; }}
  footer li {{ background: var(--panel); border: 1px solid var(--line);
    border-radius: 10px; padding: 8px 12px; }}
  footer .st {{ color: var(--dim); display: inline-flex; align-items: center; gap: 6px; }}
  footer .dot-ok  {{ width: 7px; height: 7px; border-radius: 50%;
    background: var(--c-local); box-shadow: 0 0 8px var(--g-local); }}
  footer .dot-bad {{ width: 7px; height: 7px; border-radius: 50%;
    background: var(--c-sec);  box-shadow: 0 0 8px var(--g-sec); }}
  footer .note {{ margin-top: 14px; color: var(--dim); font-size: .8rem; }}
  .backtop {{ display: inline-flex; align-items: center; gap: 6px; margin-top: 14px;
    padding: 8px 16px; border-radius: 999px; border: 1px solid var(--line-hi);
    background: var(--panel); color: var(--muted); font-size: .84rem; font-weight: 600;
    text-decoration: none; }}
  .backtop:hover {{ color: var(--text); background: var(--panel-hi); }}
  code {{ background: var(--panel); border: 1px solid var(--line); border-radius: 4px; padding: 1px 5px; }}
  @media (max-width: 640px) {{ .wrap {{ padding: 0 14px 40px; }} .hero {{ padding: 30px 0 20px; }} }}
</style>
</head>
<body>
<div class="wrap" id="top">
<div class="hero">
  <div class="kicker"><span class="dot"></span> KI-News · Wochenschau + täglich neue Artikel</div>
  <h1>KI-Wochenrückblick</h1>
  <div class="period"><strong>{period_start.strftime(date_fmt)}</strong> – <strong>{period_end.strftime(date_fmt)}</strong></div>
  <span class="created">erstellt {now.strftime("%d.%m.%Y %H:%M")} UTC</span>
  <div class="stats">{stats_html}</div>
</div>
<nav class="nav">
  <a href="#top">▲ Übersicht</a>
  {"".join(f'<a href="#{sec_ids[i]}"><span class="nchip">{icon}</span>{html.escape(name)}</a>' for i, (name, icon) in enumerate(SECTIONS))}
  <a href="#quellen">▼ Quellen</a>
</nav>
""")

    # Wochenrückblick-Block
    parts.append('<section class="summary"><h2>Wochenrückblick '
                 '<span class="tag">Das Wichtigste in Kürze</span></h2>')
    parts.append('<p class="hint">Die großen und wichtigsten Ankündigungen der Woche. '
                 'Täglich neue Artikel, nach Quelle und Tag sortiert, '
                 'findest du in den Rubriken darunter:</p><ol>')
    for it in highlights[:8]:
        lead = strip_html(it["summary"])[:220]
        parts.append(
            f'<li><div><a href="{html.escape(it["link"])}">{html.escape(it["title"])}</a>'
            f'<span class="src"> · {html.escape(it["source"])}</span>'
            + (f'<p class="lead">{html.escape(lead)}…</p>' if lead else "")
            + "</div></li>"
        )
    parts.append("</ol></section>")

    # Rubriken – täglich neue Artikel, innerhalb der Rubrik nach Tag gruppiert
    sec_cls = ["s-sec", "s-eu", "s-local", "s-dev"]
    for i, (name, icon) in enumerate(SECTIONS):
        items = per_section[name]
        parts.append(
            f'<div class="rubrik-head {sec_cls[i]}" id="{sec_ids[i]}"><span class="chip">{icon}</span>'
            f'<h2>{html.escape(name)}</h2>'
            f'<span class="count">{len(items)} Artikel</span><span class="bar"></span></div>'
        )
        if not items:
            parts.append('<p class="empty">Keine passenden Artikel in diesem Zeitraum.</p>')
            continue
        day_counts = {}
        for it in items:
            d = it["date"].astimezone(datetime.timezone.utc).date() if it["date"] else None
            day_counts[d] = day_counts.get(d, 0) + 1
        cur_day = object()  # Sentinel: erste Tages-Kopfzeile erzwingen
        for it in items:
            d = it["date"].astimezone(datetime.timezone.utc).date() if it["date"] else None
            if d != cur_day:
                cur_day = d
                label = f'{DAY_DE[d.weekday()]}, {d.strftime("%d.%m.%Y")}' if d else "Ältere Meldungen"
                parts.append(
                    f'<div class="dayhead"><span class="d">{label}</span>'
                    f'<span class="n">{day_counts[d]} neue</span></div>')
            lead = strip_html(it["summary"])[:300]
            datum = it["date"].strftime("%d.%m.%Y") if it["date"] else "–"
            thumb_url = it.get("thumb") or fallback_thumb(name, it["source"])
            parts.append(
                f'<article class="card a-{sec_cls[i]}">'
                f'<img class="thumb" src="{html.escape(thumb_url)}" alt="" loading="lazy">'
                f'<div class="kicker">{html.escape(name)}</div>'
                f'<h3><a href="{html.escape(it["link"])}">'
                f'{html.escape(it["title"])}</a></h3>'
                f'<div class="meta">{html.escape(it["source"])} · {datum}'
                + (f' · {html.escape(it["lang"].upper())}' if it.get("lang") else "")
                + "</div>"
                + (f'<p class="lead">{html.escape(lead)}{"…" if len(strip_html(it["summary"])) > 300 else ""}</p>'
                   if lead else "")
                + "</article>"
            )

    # Quellen-Footer
    parts.append('<footer id="quellen"><h3>Quellen &amp; Abruf-Status</h3><ul>')
    for src in sources:
        st = stats.get(src["name"], "?")
        dot = '<span class="dot-ok"></span>' if re.match(r"[1-9]", st) else '<span class="dot-bad"></span>'
        parts.append(f"<li>{html.escape(src['name'])} – "
                     f"{html.escape(src.get('note', ''))} – "
                     f"<span class='st'>{dot}{html.escape(st)}</span></li>")
    if errors:
        parts.append(f"<li>Hinweis: {len(errors)} Quelle(n) nicht erreichbar "
                     f"bei diesem Lauf – beim nächsten Lauf wird erneut versucht.</li>")
    parts.append('</ul><a class="backtop" href="#top">▲ Nach oben</a>'
                 "<p class='note'>Erzeugt von <code>build.py</code> – "
                 "nur Standardbibliothek, keine externen Abhängigkeiten.</p></footer>")
    parts.append("</div></body></html>")

    out_path.write_text("\n".join(parts), encoding="utf-8")
    total = sum(len(v) for v in per_section.values())
    print(f"Fertig: {out_path}")
    print(f"  Zeitraum: {period_start} bis {period_end} ({days} Tage)")
    print(f"  Artikel: {total} gesamt | " + " | ".join(f"{n}: {len(per_section[n])}" for n, _ in SECTIONS))
    for e in errors:
        print(f"  WARNUNG {e}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--tage", type=int, default=7, help="Zeitraum in Tagen (Default 7)")
    ap.add_argument("--out", default=str(BASE / "index.html"), help="Zieldatei der HTML-Seite")
    args = ap.parse_args()
    build(args.tage, Path(args.out))
