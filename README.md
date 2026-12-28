# ki-news – Wöchentlicher KI-News-Digest

Statische Webseite mit KI-News der letzten Woche, gesammelt aus seriösen Quellen
(Heise, Golem, tagesschau, arXiv, Hugging Face Blog, EU-Kommission Press Corner).

## Online (GitHub Pages)
Die Seite läuft als statische `index.html` im Repo-Root. Die Datei wird
**automatisch** von der GitHub-Action `.github/workflows/weekly.yml` jeden
Montag um 04:30 UTC neu gebaut und hochgeladen (manuell startbar unter
„Run workflow“). In den Repo-Settings muss **Pages → Deploy from a branch →
main / root** aktiviert sein.

## Rubriken
- **Sicherheit** – Cyberangriffe, Schwachstellen (CVEs), Malware, Privacy
- **EU-KI** – AI Act, KI-Strategie, EU-Pressemitteilungen
- **Lokale LLMs** – Ollama, llama.cpp, GGUF, On-Device, Quantisierung
- **KI-Entwicklung** – allgemeine KI-News + Forschungspreprints (arXiv)

Zusätzlich ein automatischer **Wochenrückblick** mit den wichtigsten Meldungen.

## Lokal ausführen
```powershell
python build.py            # letzte 7 Tage -> index.html
python build.py --tage 14  # z. B. zwei Wochen
```
Das Skript braucht nur die Python-Standardbibliothek – keine Abhängigkeiten.
Nicht erreichbare Quellen werden im Footer vermerkt und beim nächsten Lauf
erneut versucht.

## Quellen anpassen
`sources.json` – jede Quelle hat `name`, `url`, `lang`, optional eine feste
`section`. Quellen ohne feste Rubrik werden per Schlüsselwort-Filter auf
KI-Relevanz geprüft und zugeordnet.
