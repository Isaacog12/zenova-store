import json, os, shutil, subprocess, sys, threading, time
from pathlib import Path

def window(app_id, title, build):
    import gi
    gi.require_version("Gtk", "4.0"); gi.require_version("Adw", "1")
    from gi.repository import Adw, GLib, Gtk
    def activate(app):
        win = Adw.ApplicationWindow(application=app, title=title, default_width=620, default_height=560)
        box = Gtk.Box(orientation=1)
        box.append(Adw.HeaderBar())
        body = Gtk.Box(orientation=1, spacing=10, margin_top=14, margin_bottom=14, margin_start=14, margin_end=14)
        scroll = Gtk.ScrolledWindow(vexpand=True); scroll.set_child(body); box.append(scroll)
        win.set_content(box); build(Gtk, GLib, win, body); win.present()
    app = Adw.Application(application_id=app_id)
    mac_style(app)
    app.connect("activate", activate)
    return app.run(None)

def label(Gtk, text=""):
    return Gtk.Label(label=text, xalign=0, wrap=True, selectable=False)

def button(Gtk, body, text, action):
    b = Gtk.Button(label=text, halign=Gtk.Align.START)
    b.connect("clicked", lambda *_: action()); body.append(b); return b

HOME = Path.home()
STATE = HOME / ".local/share/zenova-data-saver/usage.json"
CAP = HOME / ".config/zenova-data-saver/cap.json"

def load(path, default):
    try: return json.loads(path.read_text())
    except (OSError, ValueError): return default

def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix(".part"); part.write_text(json.dumps(value)); part.replace(path)

def counters():
    out = {}
    for n in Path("/sys/class/net").iterdir():
        if (n / "device").exists():
            out[n.name] = sum(int((n / "statistics" / f).read_text()) for f in ("rx_bytes", "tx_bytes"))
    return out

def account(state, now, boot, day):
    last, new_boot = state.get("last"), state.get("boot") != boot
    used = 0
    if last is not None:
        for name, value in now.items():
            before = 0 if new_boot else last.get(name, value)
            used += value - before if value >= before else value
    days = state.get("days", {}); days[day] = days.get(day, 0) + used
    return {"last": now, "boot": boot, "days": days, "warned": state.get("warned", "")}

def month_total(state):
    return sum(v for d, v in state.get("days", {}).items() if d.startswith(time.strftime("%Y-%m")))

def monitor():
    import fcntl
    STATE.parent.mkdir(parents=True, exist_ok=True)
    lock = open(STATE.parent / "lock", "w")
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    boot = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
    while True:
        state = account(load(STATE, {}), counters(), boot, time.strftime("%Y-%m-%d"))
        cap, total = load(CAP, 0), month_total(state)
        for level in (100, 80):
            mark = f"{time.strftime('%Y-%m')}:{level}:{cap}"
            if cap and total >= cap * 1e6 * level / 100:
                if state["warned"] != mark:
                    subprocess.run(["notify-send", "Data Saver", f"You have used {level}% of your monthly limit."])
                    state["warned"] = mark
                break
        save(STATE, state); time.sleep(60)

def build(Gtk, GLib, win, body):
    info = label(Gtk); body.append(info)
    body.append(label(Gtk, "Monthly limit in MB (0 means no limit)"))
    spin = Gtk.SpinButton.new_with_range(0, 1000000, 500); spin.set_value(load(CAP, 0))
    spin.connect("value-changed", lambda s: save(CAP, s.get_value_as_int())); body.append(spin)
    def refresh():
        state = load(STATE, {})
        days = sorted(state.get("days", {}).items(), reverse=True)[:14]
        info.set_label(f"This month: {month_total(state)/1e6:.1f} MB\n" + "\n".join(f"{d}   {v/1e6:.1f} MB" for d, v in days)
                       + "\nCounts all Wi-Fi and cable traffic since setup. Your provider's figure may differ.")
        return True
    refresh(); GLib.timeout_add_seconds(30, refresh)
    try: subprocess.Popen([sys.argv[0], "--monitor"], start_new_session=True, stderr=subprocess.DEVNULL)
    except OSError: pass

def mac_style(app):
    def load(_app):
        from gi.repository import Gdk, Gtk
        display = Gdk.Display.get_default()
        Gtk.Settings.get_for_display(display).set_property("gtk-decoration-layout", "close,minimize,maximize:")
        css = Gtk.CssProvider()
        css.load_from_data(b"""
headerbar { min-height: 46px; box-shadow: none; background: mix(@window_bg_color, @window_fg_color, 0.05); border-bottom: 1px solid alpha(@window_fg_color, 0.12); }
windowcontrols > button { min-width: 12px; min-height: 12px; padding: 0; margin: 0 1px; }
windowcontrols > button > image { min-width: 12px; min-height: 12px; padding: 0; border-radius: 6px; color: transparent; -gtk-icon-size: 8px; }
windowcontrols > button.close > image { background: #ff5f57; }
windowcontrols > button.minimize > image { background: #febc2e; }
windowcontrols > button.maximize > image { background: #28c840; }
windowcontrols:hover > button > image { color: rgba(0,0,0,0.6); }
window { font-family: Inter, sans-serif; }
button:not(.circular) { border-radius: 7px; }
entry { border-radius: 8px; }
button.suggested-action { background: #007aff; color: white; }
list, .boxed-list { border-radius: 10px; }
""")
        Gtk.StyleContext.add_provider_for_display(display, css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
    app.connect("startup", load)

def main():
    if "--monitor" in sys.argv:
        try: monitor()
        except BlockingIOError: return 0
    return window("name.zenova.DataSaver", "Data Saver", build)
