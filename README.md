# ki-news – Wöchentlicher KI-News-Digest

Statische Webseite mit KI-News der letzten Woche, gesammelt aus seriösen Quellen
(Heise, Golem, tagesschau, arXiv, Hugging Face Blog, EU-Kommission Press Corner).

## Online (Netlify)
Die Seite läuft als statische `index.html` im Repo-Root und ist unter
https://ki-weekly.netlify.app erreichbar. Netlify ist per GitHub-Integration
mit dem Repo verbunden und deployt bei jedem Push automatisch neu.

Der Inhalt wird **automatisch** alle 2 Stunden von einem lokalen
Windows-Aufgabenplaner-Job („KI-News-Update“, Skript `update.ps1`) aktualisiert:
er holt die aktuellen Artikel, baut `index.html` neu und pusht zu GitHub,
nur wenn sich der Inhalt wirklich ändert. Die GitHub-Action
`.github/workflows/weekly.yml` liegt als Fallback im Repo (läuft erst,
sobald Runner verfügbar sind).

## Rubriken
- **Sicherheit** – Cyberangriffe, Schwachstellen (CVEs), Malware, Privacy
- **EU-KI** – AI Act, KI-Strategie, EU-Pressemitteilungen
- **Lokale LLMs** – Ollama, llama.cpp, GGUF, On-Device, Quantisierung
- **KI-Entwicklung** – allgemeine KI-News + Forschungspreprints (arXiv)

Zusätzlich ein automatischer **Wochenrückblick** mit den wichtigsten Meldungen.
Die Rubriken enthalten täglich neue Artikel, innerhalb der Rubrik nach Tag
gruppiert; jede Karte hat ein Thumbnail (echtes Bild aus dem Feed oder eine
generierte Platzhalter-Grafik in der Rubrik-Farbe).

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
