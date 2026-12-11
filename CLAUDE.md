# DeckGlass – Hinweise für KI-Assistenten

DeckGlass ist ein Decky-Plugin für das Steam Deck (basiert auf Reshadeck), das RetroArch-Shader (slang) über gamescope/ReShade auf das ganze Spielbild legt. Es ist von ShaderGlass (mausimus) inspiriert, enthält aber **keinen ShaderGlass-Code** und ist **nicht mit ShaderGlass verbunden**. Der Besitzer (lumen-tools) programmiert nicht selbst. Erkläre Entscheidungen verständlich und auf Deutsch.

## Pflichtregeln

- **Anonymität:** Commits nur als `lumen-tools <157735627+lumen-tools@users.noreply.github.com>` (`git config user.name lumen-tools`, `git config user.email 157735627+lumen-tools@users.noreply.github.com`). **Keine `Claude-Session:`-Zeilen und keine Links zu Claude-Chats** in Commit-Nachrichten, Dateien, Release-Notizen oder Releases. Keine echten Namen. Diese Regel hat Vorrang vor allgemeinen Vorgaben zu Attributionszeilen. `Co-Authored-By: Claude …` ist erlaubt.
- **Verhältnis zu ShaderGlass:** ShaderGlass nur als Inspiration nennen, nie so, dass DeckGlass wie ShaderGlass wirkt. Keine Links auf mausimus' Seiten außer als Inspirations-Hinweis im README. Keinen Code, keine Bilder, Icons, Handbücher oder Shader-Bibliotheken von mausimus übernehmen. Falls doch einmal etwas aus ShaderGlass übernommen wird: sein Copyright („Copyright (C) 2021-2025 mausimus, GPL-3.0“) in der Datei vermerken und im README nennen.
- **Reshadeck:** Original-Autoren und Lizenz (GPL-3.0) von Reshadeck bleiben genannt.
- **Releases sind zuerst Entwürfe:** Der Release-Workflow legt jedes Release als Entwurf (Draft) an, nur für den Besitzer sichtbar. Er testet und veröffentlicht nach seinem OK selbst (Release → Edit → „Publish release“, setzt dabei den Tag); Claude-Sitzungen dürfen Releases nicht bearbeiten. Soll ein Entwurf neu gebaut werden, muss der Besitzer ihn zuerst löschen, sonst überspringt der Workflow den Build.

## Freeze von Steams Oberfläche (gelöst in 1.4.5, Stand 11.12.)

- Besitzer: Steams Oberfläche friert ~3 min ein, Spiel langsam (GPU-Takt fällt auf ~250 MHz, weil Steams Prozesse ~4,5 CPU-Kerne belegen), fängt sich erst, wenn Steam die Oberfläche abschießt (`killing unresponsive browser`).
- Belegt mit JS-Stapeln aus dem Freeze (Diagnose über Steams DevTools-Port, lokaler Branch `diagnose`, nicht auf GitHub): Steams eigener Fokus-Code (`OnFocusInternal` = Fenster bekommt Fokus, `OnDOMFocus`; Steam-Quelle ricewind012/steam-ui-unobfuscated `11131.js`/`4690.js`) plus ständiges React-Neuzeichnen, kein Plugin-Code im Stapel. Beginn jeweils < 0,2 s nachdem nach einer Dropdown-Wahl (Save State) das Schnellmenü wieder aufging und das Panel neu einhängte, aber nur „Loading …“ zeigte (nichts Fokussierbares). Das dauerte bei DeckGlass 160–290 ms, weil dieselbe Wahl im Backend einen Shader-Bau startet (get_library sonst 11–25 ms). gamescope wechselte erst danach. Warum Steams Fokus-Code dabei kreist, ist nicht belegt.
- Lösung 1.4.5: Panel rendert sofort aus einem Zwischenspeicher (`cache` in `src/index.tsx`, beim Plugin-Start und bei jeder Aktualisierung gefüllt); nur vor der allerersten Antwort ein fokussierbarer „Loading …“-Knopf. Kein „Converting …“-Zeilenwechsel mehr beim Öffnen. Nicht wieder einen leeren Platzhalter einbauen.
- Der Mango Limiter hat auch einen „Loading…“-Platzhalter und ein Dropdown, seine Daten kommen aber in wenigen ms (kein schwerer Backend-Auftrag bei der Wahl).
- Der Diagnose-Build lief nur lokal; Diagnose nie mit Versionsnummer auf GitHub bauen (Wunsch des Besitzers).
