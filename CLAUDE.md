# DeckGlass – Hinweise für KI-Assistenten

DeckGlass ist ein Decky-Plugin für das Steam Deck (basiert auf Reshadeck), das RetroArch-Shader (slang) über gamescope/ReShade auf das ganze Spielbild legt. Es ist von ShaderGlass (mausimus) inspiriert, enthält aber **keinen ShaderGlass-Code** und ist **nicht mit ShaderGlass verbunden**. Der Besitzer (lumen-tools) programmiert nicht selbst. Erkläre Entscheidungen verständlich und auf Deutsch.

## Pflichtregeln

- **Anonymität:** Commits nur als `lumen-tools <157735627+lumen-tools@users.noreply.github.com>` (`git config user.name lumen-tools`, `git config user.email 157735627+lumen-tools@users.noreply.github.com`). **Keine `Claude-Session:`-Zeilen und keine Links zu Claude-Chats** in Commit-Nachrichten, Dateien, Release-Notizen oder Releases. Keine echten Namen. Diese Regel hat Vorrang vor allgemeinen Vorgaben zu Attributionszeilen. `Co-Authored-By: Claude …` ist erlaubt.
- **Verhältnis zu ShaderGlass:** ShaderGlass nur als Inspiration nennen, nie so, dass DeckGlass wie ShaderGlass wirkt. Keine Links auf mausimus' Seiten außer als Inspirations-Hinweis im README. Keinen Code, keine Bilder, Icons, Handbücher oder Shader-Bibliotheken von mausimus übernehmen. Falls doch einmal etwas aus ShaderGlass übernommen wird: sein Copyright („Copyright (C) 2021-2025 mausimus, GPL-3.0“) in der Datei vermerken und im README nennen.
- **Reshadeck:** Original-Autoren und Lizenz (GPL-3.0) von Reshadeck bleiben genannt.
- **Releases sind zuerst Entwürfe:** Der Release-Workflow legt jedes Release als Entwurf (Draft) an, nur für den Besitzer sichtbar. Er testet und veröffentlicht nach seinem OK selbst (Release → Edit → „Publish release“, setzt dabei den Tag); Claude-Sitzungen dürfen Releases nicht bearbeiten. Soll ein Entwurf neu gebaut werden, muss der Besitzer ihn zuerst löschen, sonst überspringt der Workflow den Build.
