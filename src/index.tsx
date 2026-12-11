import {
  ButtonItem,
  ConfirmModal,
  DialogButton,
  Dropdown,
  DropdownOption,
  Focusable,
  ModalRoot,
  PanelSection,
  PanelSectionRow,
  Router,
  SliderField,
  TextField,
  ToggleField,
  showModal,
  staticClasses,
} from "@decky/ui";
import { callable, definePlugin } from "@decky/api";
import { useEffect, useState } from "react";
import { MdMonitor } from "react-icons/md";

// ------------------------------------------------------------------ diagnostics (test build)
// Every action, dialog and call is written to ~/DeckGlass/Diagnose/diagnose.log, and a heartbeat
// goes to the backend every 0.5 s: if it stops, Steam's interface is blocked. Nothing here
// changes how DeckGlass works.
const diagEvent = callable<[string], boolean>("diag_event");
const diagBeat = callable<[number, number], boolean>("diag_beat");
const diagReport = callable<[], string>("diag_report");
const diagInfo = callable<[], { dir: string; last_report: string }>("diag_info");
const ev = (text: string) => {
  diagEvent(text).catch(() => {});
};
function traced<A extends unknown[], R>(name: string, fn: (...a: A) => Promise<R>): (...a: A) => Promise<R> {
  return async (...a: A) => {
    const t0 = performance.now();
    ev(`call ${name}(${JSON.stringify(a).slice(1, -1).slice(0, 160)})`);
    try {
      return await fn(...a);
    } finally {
      ev(`answer ${name} after ${Math.round(performance.now() - t0)} ms`);
    }
  };
}
const openDialog = (name: string, el: JSX.Element) => {
  ev(`open dialog: ${name}`);
  showModal(el);
};
function useDiag(name: string) {
  useEffect(() => {
    ev(`${name} shown`);
    return () => ev(`${name} closed`);
  }, []);
}

// ------------------------------------------------------------------ types & backend

type Preset = { key: string; label: string };
type Folder = { name: string; folders: Folder[]; presets: Preset[] };
type System = { id: string; label: string; w: number; h: number };
type ParamOption = { value: number; label: string };
type Param = {
  name: string;
  label: string;
  min: number;
  max: number;
  step: number;
  default: number;
  value: number;
  kind: "heading" | "choice" | "slider";
  options?: ParamOption[];
};

/** "-1 = Auto · 0 = NO · 1 = YES" */
const optionLegend = (opts: ParamOption[]) => opts.map((o) => `${o.value} = ${o.label}`).join(" · ");
const optionName = (p: Param) => p.options?.find((o) => Math.abs(o.value - p.value) < 1e-6)?.label;
type Settings = {
  enabled: boolean;
  preset: string | null;
  scale_mode: "system" | "manual";
  system: string;
  pixel_size: number;
  game_height: number;
  bilinear: boolean;
  only_in_game: boolean;
  state: string | null;
  is_oled: boolean;
  oled_defringe: boolean;
  last_error: string | null;
  app_id: string | null;
  app_name: string | null;
  profile_active: boolean;
  profile_count: number; // games with their own settings
  frame_generation_by: string[]; // Decky Smooth Frames / LS Deck generate frames in this game
};
type ApplyResult = { ok: boolean; error?: string; warning?: string | null; params: Param[] };

const getLibrary = traced("get_library", callable<[], Folder>("get_library"));
const getSystems = callable<[], System[]>("get_systems");
const getSettings = callable<[], Settings>("get_settings");
const getParams = traced("get_params", callable<[], Param[]>("get_params"));
const updateSettings = traced("update_settings", callable<[Partial<Settings>], ApplyResult>("update_settings"));
const resetParams = traced("reset_params", callable<[string], ApplyResult>("reset_params"));
const reapply = traced("reapply", callable<[], ApplyResult>("reapply"));
const setInGame = traced("set_in_game", callable<[boolean, string | null, string | null], ApplyResult>("set_in_game"));
const setProfile = traced("set_profile", callable<[boolean], ApplyResult>("set_profile"));
const removeAllProfiles = traced("remove_all_profiles", callable<[], ApplyResult>("remove_all_profiles"));
const getCustomDir = callable<[], string>("get_custom_dir");
const setParams = traced("set_params", callable<[string, Record<string, number>], ApplyResult>("set_params"));

/** Whether a shader is on screen (gamescope recompiles it on every change). */
const effectLive = (s: Settings | null) =>
  !!s && s.enabled && !!s.preset && (s.app_id !== null || !s.only_in_game);

/** Applies a change. (Earlier versions showed a notice here; the panel now explains
 *  the compile pause with a fixed hint instead.) */
async function withNotice<T>(_live: boolean, _preset: string | null, fn: () => Promise<T>): Promise<T> {
  return fn();
}
type SaveState = { name: string; preset: string | null };
const getStates = callable<[], SaveState[]>("get_states");
const saveState = traced("save_state", callable<[string], ApplyResult>("save_state"));
const loadState = traced("load_state", callable<[string], ApplyResult>("load_state"));
const deleteState = traced("delete_state", callable<[string], ApplyResult>("delete_state"));
const getStatesDir = callable<[], string>("get_states_dir");

// The side panel listens here so dialogs can tell it to refresh.
const listeners = new Set<() => void>();
const notifyChanged = () => listeners.forEach((l) => l());



// ------------------------------------------------------------------ helpers

/** Folder names from the library root to the folder that holds `key`. */
function pathOf(root: Folder, key: string | null): string[] {
  if (!key) return [];
  const walk = (f: Folder, trail: string[]): string[] | null => {
    if (f.presets.some((p) => p.key === key)) return trail;
    for (const sub of f.folders) {
      const r = walk(sub, [...trail, sub.name]);
      if (r) return r;
    }
    return null;
  };
  return walk(root, []) ?? [];
}

function folderAt(root: Folder, path: string[]): Folder {
  let cur = root;
  for (const name of path) {
    const next = cur.folders.find((f) => f.name === name);
    if (!next) break;
    cur = next;
  }
  return cur;
}

function presetLabel(root: Folder | null, key: string | null): string {
  if (!root || !key) return "None selected";
  const p = folderAt(root, pathOf(root, key)).presets.find((x) => x.key === key);
  return p ? p.label : key.split("/").pop()!.replace(/\.slangp$/i, "");
}

const rowStyle = {
  display: "flex",
  justifyContent: "flex-start",
  textAlign: "left" as const,
  width: "100%",
  marginBottom: "4px",
  padding: "8px 12px",
  minWidth: 0,
};

const titleStyle = { fontWeight: "bold" as const, fontSize: "18px", marginBottom: "4px" };
const subtitleStyle = { fontSize: "13px", opacity: 0.7, marginBottom: "10px" };

// ------------------------------------------------------------------ shader browser

function Browser({
  root,
  current,
  live,
  closeModal,
}: {
  root: Folder;
  current: string | null;
  live: boolean;
  closeModal?: () => void;
}) {
  useDiag("dialog Choose Preset");
  const [path, setPath] = useState<string[]>(() => pathOf(root, current));
  const [customDir, setCustomDir] = useState<string>("~/DeckGlass/Custom_Shaders");
  useEffect(() => {
    getCustomDir().then(setCustomDir).catch(() => {});
  }, []);
  const folder = folderAt(root, path);

  const choose = async (key: string) => {
    ev(`choose preset ${key}`);
    closeModal?.();
    await withNotice(live, key, () => updateSettings({ preset: key, enabled: true }));
    notifyChanged();
  };

  return (
    <ModalRoot onCancel={closeModal} onEscKeypress={closeModal}>
      <div style={titleStyle}>Choose Preset</div>
      <div style={subtitleStyle}>{path.length ? path.join(" › ") : "All shaders"}</div>
      <Focusable style={{ maxHeight: "60vh", overflowY: "auto", display: "flex", flexDirection: "column" }}>
        {path.length > 0 && (
          <DialogButton style={rowStyle} onClick={() => setPath(path.slice(0, -1))}>
            ‹  Back
          </DialogButton>
        )}
        {folder.folders.map((f) => (
          <DialogButton key={"d" + f.name} style={rowStyle} onClick={() => { ev(`open folder ${[...path, f.name].join("/")}`); setPath([...path, f.name]); }}>
            📁  {f.name}
          </DialogButton>
        ))}
        {folder.presets.map((p) => (
          <DialogButton key={p.key} style={rowStyle} onClick={() => choose(p.key)}>
            {p.key === current ? "✓  " : ""}
            {p.label}
          </DialogButton>
        ))}
        {folder.folders.length === 0 && folder.presets.length === 0 && (
          <div style={{ opacity: 0.7, padding: "8px", wordBreak: "break-word" }}>
            {path.length === 1 && path[0] === "Custom_Shaders"
              ? `No presets yet. Copy slang presets (.slangp) with their folders to ${customDir} – for example an unpacked Retro Crisis release. Then reopen this dialog.`
              : "This folder is empty."}
          </div>
        )}
      </Focusable>
    </ModalRoot>
  );
}

// ------------------------------------------------------------------ system picker

/** Pixel size with at most one decimal (same rule as the converter). */
const nicePixelSize = (exact: number) => Math.max(1, Math.floor(exact * 10 + 0.5) / 10);
const factorFor = (s: System, lines: number) =>
  nicePixelSize(s.w ? Math.min(1280 / s.w, lines / s.h) : lines / s.h);
const fmt = (f: number) => `${Math.round(f * 100) / 100}×`;
const systemLabel = (s: System) => {
  const res = s.w ? ` (${s.w}×${s.h})` : "";
  const a = factorFor(s, 720);
  const b = factorFor(s, 800);
  const px = Math.abs(a - b) < 0.005 ? fmt(a) : `720p ${fmt(a)} · 800p ${fmt(b)}`;
  return `${s.label}${res} · ${px}`;
};

function SystemPicker({
  systems,
  current,
  live,
  preset,
  closeModal,
}: {
  systems: System[];
  current: string;
  live: boolean;
  preset: string | null;
  closeModal?: () => void;
}) {
  useDiag("dialog Choose System");
  const choose = async (id: string) => {
    ev(`choose system ${id}`);
    closeModal?.();
    await withNotice(live, preset, () => updateSettings({ scale_mode: "system", system: id }));
    notifyChanged();
  };
  return (
    <ModalRoot onCancel={closeModal} onEscKeypress={closeModal}>
      <div style={titleStyle}>Choose System</div>
      <div style={subtitleStyle}>The pixel size follows from the height of the game picture (720 or 800 lines)</div>
      <Focusable style={{ maxHeight: "60vh", overflowY: "auto", display: "flex", flexDirection: "column" }}>
        {systems.map((s) => (
          <DialogButton key={s.id} style={rowStyle} onClick={() => choose(s.id)}>
            {s.id === current ? "✓  " : ""}
            {systemLabel(s)}
          </DialogButton>
        ))}
      </Focusable>
    </ModalRoot>
  );
}

// ------------------------------------------------------------------ save states

const slug = (s: string) =>
  s
    .toLowerCase()
    .replace(/[^a-z0-9.]+/g, "-")
    .replace(/^-+|-+$/g, "");

/** e.g. "retro-crisis-ps2-dirty-1.5x" */
function suggestName(settings: Settings, label: string, systems: System[]): string {
  const lib = settings.preset ? settings.preset.split("/")[0] : "";
  let px: number | null = null;
  if (settings.scale_mode === "manual") px = settings.pixel_size;
  else {
    const s = systems.find((x) => x.id === settings.system);
    if (s) px = factorFor(s, settings.game_height === 800 ? 800 : 720);
  }
  const parts = [slug(lib), slug(label)];
  if (px) parts.push(`${Math.round(px * 100) / 100}x`);
  return parts.filter(Boolean).join("-");
}

function SaveDialog({
  initial,
  existing,
  closeModal,
}: {
  initial: string;
  existing: string[];
  closeModal?: () => void;
}) {
  useDiag("dialog Save State");
  const [name, setName] = useState(initial);
  const [error, setError] = useState<string | null>(null);
  const trimmed = name.trim();
  const replaces = existing.some((n) => n === trimmed);
  const save = async () => {
    const r = await saveState(trimmed);
    if (!r.ok) {
      setError(r.error ?? "Could not save");
      return;
    }
    closeModal?.();
    notifyChanged();
  };
  return (
    <ModalRoot onCancel={closeModal} onEscKeypress={closeModal}>
      <div style={titleStyle}>Save State</div>
      <div style={subtitleStyle}>Stores the shader, source resolution and all parameters under a name.</div>
      <TextField label="Name" value={name} onChange={(e) => setName(e.target.value)} />
      {replaces && (
        <div style={{ fontSize: "13px", opacity: 0.8, marginTop: "6px" }}>
          A save state with this name exists and will be replaced.
        </div>
      )}
      {error && <div style={{ color: "#ff7070", fontSize: "13px", marginTop: "6px" }}>{error}</div>}
      <Focusable style={{ display: "flex", gap: "8px", marginTop: "12px" }}>
        <DialogButton disabled={!trimmed} onClick={save}>
          {replaces ? "Replace" : "Save"}
        </DialogButton>
        <DialogButton onClick={() => closeModal?.()}>Cancel</DialogButton>
      </Focusable>
    </ModalRoot>
  );
}

// ------------------------------------------------------------------ parameter dialog

function ParamDialog({
  preset,
  title,
  live,
  closeModal,
}: {
  preset: string;
  title: string;
  live: boolean;
  closeModal?: () => void;
}) {
  useDiag("dialog Parameters");
  const [params, setParamsState] = useState<Param[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  // changes are collected and applied together: every apply makes gamescope recompile
  const [pending, setPending] = useState<Record<string, number>>({});
  const dirty = Object.keys(pending).length > 0;

  useEffect(() => {
    getParams().then(setParamsState);
  }, []);

  const handle = (r: ApplyResult) => {
    setError(r.ok ? r.warning ?? null : r.error ?? "Unknown error");
    notifyChanged();
  };

  const onChange = (p: Param, v: number) => {
    ev(`slider ${p.name} ${v}`);
    setParamsState((ps) => (ps ?? []).map((x) => (x.name === p.name ? { ...x, value: v } : x)));
    setPending((pd) => ({ ...pd, [p.name]: v }));
  };

  const apply = async () => {
    if (!dirty) return;
    const values = pending;
    setPending({});
    handle(await withNotice(live, preset, () => setParams(preset, values)));
  };

  const close = async () => {
    closeModal?.();
    await apply();
  };

  return (
    <ModalRoot onCancel={close} onEscKeypress={close}>
      <div style={titleStyle}>Parameters</div>
      <div style={subtitleStyle}>{title}</div>
      <div style={{ fontSize: "12px", opacity: 0.7, marginBottom: "8px" }}>
        Changes are applied when you press Apply or Close.
      </div>
      {error && <div style={{ color: "#ff7070", fontSize: "13px", marginBottom: "8px" }}>{error}</div>}
      <Focusable style={{ maxHeight: "50vh", overflowY: "auto" }}>
        {params === null && <div>Loading …</div>}
        {params !== null && params.length === 0 && <div>This preset has no parameters.</div>}
        {(params ?? []).map((p) =>
          p.kind === "heading" ? (
            <div key={p.name} style={{ marginTop: "12px", fontWeight: "bold", opacity: 0.8 }}>
              {p.label}
            </div>
          ) : (
            <SliderField
              key={p.name}
              label={p.options && optionName(p) ? `${p.label}: ${optionName(p)}` : p.label}
              description={p.options ? optionLegend(p.options) : undefined}
              min={p.min}
              max={p.max}
              step={p.step > 0 ? p.step : (p.max - p.min) / 100}
              value={p.value}
              showValue
              editableValue
              onChange={(v) => onChange(p, v)}
            />
          )
        )}
      </Focusable>
      {/* fixed bar below the list, so Apply stays visible however long the list is */}
      <Focusable
        style={{
          display: "flex",
          gap: "8px",
          marginTop: "10px",
          paddingTop: "10px",
          borderTop: "1px solid rgba(255,255,255,0.15)",
        }}
      >
        <DialogButton disabled={!dirty} onClick={apply}>
          {dirty ? `Apply (${Object.keys(pending).length})` : "Apply"}
        </DialogButton>
        <DialogButton
          disabled={!params || params.length === 0}
          onClick={async () => {
            setPending({});
            handle(await withNotice(live, preset, () => resetParams(preset)));
            setParamsState(await getParams());
          }}
        >
          Reset all
        </DialogButton>
        <DialogButton onClick={close}>Close</DialogButton>
      </Focusable>
    </ModalRoot>
  );
}

// ------------------------------------------------------------------ side panel

function Content() {
  const [library, setLibrary] = useState<Folder | null>(null);
  const [systems, setSystems] = useState<System[]>([]);
  const [settings, setSettings] = useState<Settings | null>(null);
  const [states, setStates] = useState<SaveState[]>([]);
  const [statesDir, setStatesDir] = useState("~/DeckGlass/Save_States");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [px, setPx] = useState<number | null>(null); // manual pixel size being edited

  const run = async (fn: () => Promise<ApplyResult>) => {
    setBusy(true);
    try {
      const r = await fn();
      setError(r.ok ? r.warning ?? null : r.error ?? "Unknown error");
    } catch (e) {
      setError(String(e));
    } finally {
      setBusy(false);
    }
  };

  const refresh = async () => {
    const [st, sv] = await Promise.all([getSettings(), getStates()]);
    setSettings(st);
    setStates(sv);
    setError(st.last_error);
  };

  useEffect(() => {
    ev("panel shown");
    return () => ev("panel closed");
  }, []);

  useEffect(() => {
    (async () => {
      const [l, s] = await Promise.all([getLibrary(), getSystems()]);
      setLibrary(l);
      setSystems(s);
      getStatesDir()
        .then((d) => setStatesDir(d.replace(/^\/home\/[^/]+/, "~")))
        .catch(() => {});
      await refresh();
      await run(() => reapply());
    })();
    const l = () => {
      refresh();
    };
    listeners.add(l);
    // the other plugins may switch frame generation on or off while the panel is open
    const poll = setInterval(async () => {
      try {
        const st = await getSettings();
        setSettings((prev) =>
          prev && (prev.frame_generation_by ?? []).join() !== (st.frame_generation_by ?? []).join()
            ? { ...prev, frame_generation_by: st.frame_generation_by }
            : prev,
        );
      } catch {
        /* next time */
      }
    }, 3000);
    return () => {
      listeners.delete(l);
      clearInterval(poll);
    };
  }, []);

  const change = async (c: Partial<Settings>) => {
    ev(`change ${JSON.stringify(c)}`);
    const next = settings ? { ...settings, ...c } : null;
    setSettings(next);
    // only "Only in games" and OLED defringe change nothing on a running shader's code path
    const recompiles = effectLive(next) && !("only_in_game" in c && Object.keys(c).length === 1);
    await run(() => withNotice(recompiles, next?.preset ?? null, () => updateSettings(c)));
    await refresh();
  };

  const modeOptions: DropdownOption[] = [
    { data: "system", label: "Presets" },
    { data: "manual", label: "Manual" },
  ];


  if (!settings || !library) {
    return (
      <PanelSection>
        <PanelSectionRow>Loading …</PanelSectionRow>
      </PanelSection>
    );
  }

  const label = presetLabel(library, settings.preset);
  const where = settings.preset ? pathOf(library, settings.preset).join(" › ") : "";

  return (
    <>
      <PanelSection>
        <PanelSectionRow>
          <ToggleField
            label="Enable shader"
            checked={settings.enabled}
            disabled={!settings.preset}
            onChange={(v) => change({ enabled: v })}
          />
        </PanelSectionRow>
        {settings.enabled && (settings.frame_generation_by ?? []).length > 0 && (
          <PanelSectionRow>
            <div style={{ fontSize: "12px", color: "#d6a01d" }}>
              {settings.frame_generation_by.join(" and ")} also generates frames in this game. Both work together, but the shader
              then runs on every generated frame too and costs extra GPU time. If the game stutters, turn one of them off.
            </div>
          </PanelSectionRow>
        )}
        <PanelSectionRow>
          <div style={{ fontSize: "11px", opacity: 0.6 }}>
            Turning the shader on/off or choosing another preset pauses the picture for a moment. Parameters apply live.
          </div>
        </PanelSectionRow>
        <PanelSectionRow>
          <ToggleField
            label="Only in games"
            description="Keep the Steam menus unshaded"
            checked={settings.only_in_game}
            onChange={(v) => change({ only_in_game: v })}
          />
        </PanelSectionRow>
        {settings.is_oled && (
          <PanelSectionRow>
            <ToggleField
              label="OLED defringe"
              description="Reduces colour fringing on the Deck OLED screen"
              checked={settings.oled_defringe}
              onChange={(v) => change({ oled_defringe: v })}
            />
          </PanelSectionRow>
        )}
        {busy && (
          <PanelSectionRow>
            <div style={{ fontSize: "12px", opacity: 0.8 }}>Converting shader …</div>
          </PanelSectionRow>
        )}
        {error && (
          <PanelSectionRow>
            <div style={{ fontSize: "12px", color: "#ff7070", wordBreak: "break-word" }}>{error}</div>
          </PanelSectionRow>
        )}
      </PanelSection>

      {(settings.app_id || settings.profile_count > 0) && (
        <PanelSection title="Game Profile">
          {settings.app_id && (
          <PanelSectionRow>
            <ToggleField
              label="Per-game settings"
              description={
                settings.profile_active
                  ? `Only applies to ${settings.app_name ?? "this game"}`
                  : `Turn on to give ${settings.app_name ?? "this game"} its own settings`
              }
              checked={settings.profile_active}
              onChange={async (v) => {
                ev(`toggle Per-game settings -> ${v}`);
                await run(() => withNotice(effectLive(settings), settings.preset, () => setProfile(v)));
                await refresh();
              }}
            />
          </PanelSectionRow>
          )}
          {settings.profile_count > 0 && (
            <PanelSectionRow>
              <ButtonItem
                layout="below"
                onClick={() =>
                  openDialog("Remove all game profiles",
                    <ConfirmModal
                      strTitle="Remove all game profiles?"
                      strDescription={`${settings.profile_count} ${settings.profile_count === 1 ? "game has its" : "games have their"} own settings. After removing them, every game uses the global settings.`}
                      strOKButtonText="Remove"
                      onOK={async () => {
                        await run(() => removeAllProfiles());
                        await refresh();
                      }}
                    />
                  )
                }
              >
                Remove all game profiles ({settings.profile_count})
              </ButtonItem>
            </PanelSectionRow>
          )}
        </PanelSection>
      )}

      <PanelSection title="Shader">
        <PanelSectionRow>
          <div style={{ fontSize: "14px" }}>
            <div style={{ fontWeight: "bold", wordBreak: "break-word" }}>{label}</div>
            {where && <div style={{ fontSize: "12px", opacity: 0.7, wordBreak: "break-word" }}>{where}</div>}
          </div>
        </PanelSectionRow>
        <PanelSectionRow>
          <ButtonItem
            layout="below"
            onClick={async () => {
              ev("click Choose Preset");
              // re-scan so presets copied into the Custom folder show up right away
              const fresh = await getLibrary().catch(() => library);
              setLibrary(fresh);
              // choosing a preset turns the shader on, so it is on screen in a game or globally
              openDialog("Choose Preset",
                <Browser root={fresh} current={settings.preset} live={!!settings.app_id || !settings.only_in_game} />
              );
            }}
          >
            Choose Preset …
          </ButtonItem>
        </PanelSectionRow>
        <PanelSectionRow>
          <ButtonItem
            layout="below"
            disabled={!settings.preset}
            onClick={() =>
              settings.preset &&
              openDialog("Parameters", <ParamDialog preset={settings.preset} title={label} live={effectLive(settings)} />)
            }
          >
            Parameters …
          </ButtonItem>
        </PanelSectionRow>

      </PanelSection>

      <PanelSection title="Save States">
        <PanelSectionRow>
          <Dropdown
            menuLabel="Save state"
            strDefaultLabel={states.length ? "Not saved" : "No save states yet"}
            rgOptions={states.map((s) => ({ data: s.name, label: s.name }))}
            selectedOption={settings.state}
            disabled={!states.length}
            onChange={async (o) => {
              ev(`choose save state ${o.data}`);
              const target = states.find((s) => s.name === o.data)?.preset ?? null;
              await run(() =>
                withNotice(!!settings.app_id || !settings.only_in_game, target, () => loadState(o.data))
              );
              await refresh();
            }}
          />
        </PanelSectionRow>
        <PanelSectionRow>
          <ButtonItem
            layout="below"
            disabled={!settings.preset}
            onClick={() =>
              openDialog("Save State",
                <SaveDialog
                  initial={settings.state ?? suggestName(settings, label, systems)}
                  existing={states.map((s) => s.name)}
                />
              )
            }
          >
            Save as …
          </ButtonItem>
        </PanelSectionRow>
        {settings.state && (
          <PanelSectionRow>
            <ButtonItem
              layout="below"
              onClick={() => {
                const name = settings.state!;
                openDialog("Delete save state",
                  <ConfirmModal
                    strTitle="Delete save state"
                    strDescription={`Delete "${name}"? The current settings stay as they are.`}
                    strOKButtonText="Delete"
                    onOK={async () => {
                      await run(() => deleteState(name));
                      await refresh();
                    }}
                  />
                );
              }}
            >
              Delete "{settings.state}"
            </ButtonItem>
          </PanelSectionRow>
        )}
        <PanelSectionRow>
          <div style={{ fontSize: "12px", opacity: 0.7 }}>
            Parameters reset when you choose another shader or save state. Save a state to keep them.
          </div>
        </PanelSectionRow>
        <PanelSectionRow>
          <div style={{ fontSize: "12px", opacity: 0.7, wordBreak: "break-all" }}>
            Each save state is a file in {statesDir} – copy them to back up or share.
          </div>
        </PanelSectionRow>
      </PanelSection>

      <PanelSection title="Source Resolution">
        <PanelSectionRow>
          <ToggleField
            label="Bilinear filtering"
            description="Smooths the game image before the shader – usually looks closer to RetroArch"
            checked={settings.bilinear}
            onChange={(v) => change({ bilinear: v })}
          />
        </PanelSectionRow>
        <PanelSectionRow>
          <Dropdown
            menuLabel="Source Resolution"
            rgOptions={modeOptions}
            selectedOption={settings.scale_mode}
            onChange={(o) => {
              if (o.data === "system") {
                // go straight to the list of systems
                openDialog("Choose System", <SystemPicker systems={systems} current={settings.system} live={effectLive(settings)} preset={settings.preset} />);
              } else {
                change({ scale_mode: o.data });
              }
            }}
          />
        </PanelSectionRow>
        {settings.scale_mode === "system" && (
          <PanelSectionRow>
            <ButtonItem
              layout="below"
              onClick={() => openDialog("Choose System", <SystemPicker systems={systems} current={settings.system} live={effectLive(settings)} preset={settings.preset} />)}
            >
              {(() => {
                const s = systems.find((x) => x.id === settings.system);
                return s ? systemLabel(s) : "Choose System …";
              })()}
            </ButtonItem>
          </PanelSectionRow>
        )}
        {settings.scale_mode === "system" && (
          <PanelSectionRow>
            <Dropdown
              menuLabel="Pixel size values"
              rgOptions={[
                { data: 720, label: "720p" },
                { data: 800, label: "800p" },
              ]}
              selectedOption={settings.game_height === 800 ? 800 : 720}
              onChange={(o) => change({ game_height: o.data })}
            />
          </PanelSectionRow>
        )}
        {settings.scale_mode === "system" && (
          <PanelSectionRow>
            <div style={{ fontSize: "12px", opacity: 0.7 }}>
              Try both options and see what looks better for each game/shader
            </div>
          </PanelSectionRow>
        )}
        {settings.scale_mode === "manual" && (
          <>
          <PanelSectionRow>
            <SliderField
              label="Pixel size"
              description="Screen pixels per original pixel"
              min={1}
              max={8}
              step={0.01}
              value={px ?? settings.pixel_size}
              showValue
              editableValue
              onChange={(v) => {
                ev(`slider Pixel size ${v}`);
                setPx(v);
              }}
            />
          </PanelSectionRow>
          {px !== null && Math.abs(px - settings.pixel_size) > 1e-6 && (
            <PanelSectionRow>
              <ButtonItem
                layout="below"
                onClick={async () => {
                  const v = px;
                  setPx(null);
                  await change({ pixel_size: v });
                }}
              >
                Apply pixel size {Math.round(px * 100) / 100}×
              </ButtonItem>
            </PanelSectionRow>
          )}
          </>
        )}
      </PanelSection>
      <DiagSection />
    </>
  );
}

function DiagSection() {
  const [info, setInfo] = useState<{ dir: string; last_report: string } | null>(null);
  const [saving, setSaving] = useState(false);
  useEffect(() => {
    diagInfo().then(setInfo).catch(() => {});
  }, []);
  const home = (p: string) => p.replace(/^\/home\/[^/]+/, "~");
  return (
    <PanelSection title="Diagnostics (test build)">
      <PanelSectionRow>
        <div style={{ fontSize: "12px", opacity: 0.8, wordBreak: "break-word" }}>
          After a freeze a report is saved by itself in {info ? home(info.dir) : "~/DeckGlass/Diagnose"}.
          {info?.last_report ? ` Last report: ${home(info.last_report).split("/").pop()}` : ""}
        </div>
      </PanelSectionRow>
      <PanelSectionRow>
        <ButtonItem
          layout="below"
          disabled={saving}
          onClick={async () => {
            setSaving(true);
            try {
              const path = await diagReport();
              setInfo((i) => (i ? { ...i, last_report: path } : { dir: "", last_report: path }));
            } finally {
              setSaving(false);
            }
          }}
        >
          {saving ? "Saving report …" : "Save report now"}
        </ButtonItem>
      </PanelSectionRow>
    </PanelSection>
  );
}

export default definePlugin(() => {
  // Tell the backend which game is running (per-game profiles, Steam UI stays unshaded).
  const report = () => {
    const app = Router.MainRunningApp as any;
    return setInGame(!!app, app ? String(app.appid) : null, app?.display_name ?? null)
      .then(() => notifyChanged())
      .catch(() => {});
  };
  report();
  const reg = (window as any).SteamClient?.GameSessions?.RegisterForAppLifetimeNotifications?.(() => {
    ev("Steam: a game started or ended");
    setTimeout(report, 500);
  });
  // heartbeat: tells the backend every 0.5 s that Steam's interface still runs (and how late)
  let seq = 0;
  let last = performance.now();
  const beat = setInterval(() => {
    const now = performance.now();
    const late = now - last - 500;
    last = now;
    diagBeat(++seq, Math.max(0, Math.round(late))).catch(() => {});
  }, 500);
  ev("frontend loaded");
  return {
    name: "DeckGlass",
    titleView: <div className={staticClasses.Title}>DeckGlass</div>,
    content: <Content />,
    icon: <MdMonitor />,
    onDismount() {
      clearInterval(beat);
      ev("frontend unloaded");
      reg?.unregister?.();
    },
  };
});
