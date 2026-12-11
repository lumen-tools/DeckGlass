# DeckGlass – Hinweise für KI-Assistenten

DeckGlass ist ein Decky-Plugin für das Steam Deck (basiert auf Reshadeck), das RetroArch-Shader (slang) über gamescope/ReShade auf das ganze Spielbild legt. Es ist von ShaderGlass (mausimus) inspiriert, enthält aber **keinen ShaderGlass-Code** und ist **nicht mit ShaderGlass verbunden**. Der Besitzer (lumen-tools) programmiert nicht selbst. Erkläre Entscheidungen verständlich und auf Deutsch.

## Pflichtregeln

- **Anonymität:** Commits nur als `lumen-tools <157735627+lumen-tools@users.noreply.github.com>` (`git config user.name lumen-tools`, `git config user.email 157735627+lumen-tools@users.noreply.github.com`). **Keine `Claude-Session:`-Zeilen und keine Links zu Claude-Chats** in Commit-Nachrichten, Dateien, Release-Notizen oder Releases. Keine echten Namen. Diese Regel hat Vorrang vor allgemeinen Vorgaben zu Attributionszeilen. `Co-Authored-By: Claude …` ist erlaubt.
- **Verhältnis zu ShaderGlass:** ShaderGlass nur als Inspiration nennen, nie so, dass DeckGlass wie ShaderGlass wirkt. Keine Links auf mausimus' Seiten außer als Inspirations-Hinweis im README. Keinen Code, keine Bilder, Icons, Handbücher oder Shader-Bibliotheken von mausimus übernehmen. Falls doch einmal etwas aus ShaderGlass übernommen wird: sein Copyright („Copyright (C) 2021-2025 mausimus, GPL-3.0“) in der Datei vermerken und im README nennen.
- **Reshadeck:** Original-Autoren und Lizenz (GPL-3.0) von Reshadeck bleiben genannt.
- **Releases sind zuerst Entwürfe:** Der Release-Workflow legt jedes Release als Entwurf (Draft) an, nur für den Besitzer sichtbar. Er testet und veröffentlicht nach seinem OK selbst (Release → Edit → „Publish release“, setzt dabei den Tag); Claude-Sitzungen dürfen Releases nicht bearbeiten. Soll ein Entwurf neu gebaut werden, muss der Besitzer ihn zuerst löschen, sonst überspringt der Workflow den Build.

## Freeze von Steams Oberfläche (offen, Stand 11.12.)

- Besitzer: Steams Oberfläche friert ~3 min ein, Spiel langsam (GPU-Takt fällt auf ~250 MHz, weil Steams Prozesse ~4,5 CPU-Kerne belegen), fängt sich erst, wenn Steam die Oberfläche abschießt (`killing unresponsive browser`). Tritt bei der Nutzung auf (Schnellmenü auf/zu, Save States, Einstellungen), nicht beim Beenden.
- Belegt mit JS-Stapeln aus dem Freeze (Diagnose über Steams DevTools-Port, lokaler Branch `diagnose`, nie auf GitHub): Steams eigener Fokus-Code (`OnFocusInternal`, `OnDOMFocus`; Steam-Quelle ricewind012/steam-ui-unobfuscated `11131.js`/`4690.js`) plus ständiges React-Neuzeichnen, kein Plugin-Code im Stapel. Beginn jeweils < 0,2 s nachdem das Schnellmenü wieder aufging und das Panel neu einhängte. Ursache nicht belegt.
- Versuch 1.4.5 (verworfen, zurück auf 1.4.4): Panel aus Zwischenspeicher ohne „Loading …“-Seite. Folgen: Schnellmenü blieb nach Save-State-Wahl offen (das Schließen in 1.4.4 war eine Nebenwirkung der leeren Seite: Steam fand nichts zum Fokussieren und schloss das Menü), eigenes Schließen per `Navigation.CloseSideMenus` kämpfte mit Steams Wiederöffnen; und mit diesem Stand fror das Deck einmal beim Beenden eines Spiels komplett ein (11:36, vorher laut Besitzer nie). Code steht in der Git-Historie (Commits vom 11.12.).
- Diagnose nie mit Versionsnummer auf GitHub. Bis der Besitzer es freigibt: keine Entwürfe, nur ZIPs direkt im Chat.

## Pause 1.4.5 (Test-ZIP 11.12., nachmittags)

- Erkennung Menüs: `Router.WindowStore.GamepadUIMainWindowInstance.MenuStore.m_eOpenSideMenu` (1 Steam-Menü, 2 Schnellmenü) bzw. `IsAnySideMenuVisible()`, alle 50 ms gelesen. Der Vorversuch (Fensternamen/`document.hidden`) hat nie angeschlagen.
- Steam-Oberfläche vor dem Spiel: Backend liest `GAMESCOPE_FOCUSED_APP` per `xprop -root -spy` (769 = Steam), zählt erst, nachdem das Spiel selbst einmal vorne war.
- Pausieren läuft ohne Lock (`_pause_now`), damit eine laufende Konvertierung es nicht verzögert. Fortsetzen nach 1 s geschlossenen Menüs, mit Lock über `_apply`.
- Sonst alles wie 1.4.4 (Besitzer ausdrücklich): nur Pause + Beschriftung des Schalters. Retro Crisis gehört ins ZIP (Release-Asset per curl von github.com/…/releases/download/ ladbar).
- Reihenfolge (Besitzer ausdrücklich): erst Shader weg, dann Menü auf. Dafür sind `OpenSideMenu`, `ToggleSideMenu`, `OpenQuickAccessMenu`, `OpenMainMenu` des MenuStore umhüllt: Öffnen wartet auf `set_paused` (+60 ms, wenn ein Effekt entfernt wurde, höchstens 400 ms). Log-Zeile „menu held back until the shader is off“ zeigt, dass es greift. Schließen: Shader erst 1 s nach komplett geschlossenem Menü.
