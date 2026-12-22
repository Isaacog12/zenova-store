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

def read(path):
    try: return path.read_text().strip()
    except OSError: return ""

def health(directory):
    for kind in ("energy", "charge"):
        full, design = read(directory / f"{kind}_full"), read(directory / f"{kind}_full_design")
        if full.isdigit() and design.isdigit() and int(design): return round(100 * int(full) / int(design))
    return None

def report():
    lines = []
    for d in sorted(Path(os.environ.get("ZENOVA_POWER_SUPPLY_DIR", "/sys/class/power_supply")).glob("*")):
        if read(d / "type") == "Battery":
            h = health(d)
            lines.append(f"{d.name}: {read(d / 'capacity')}% ({read(d / 'status')}). Health: {str(h) + '%' if h else 'not reported'}")
    top = subprocess.run(["ps", "-eo", "%cpu,comm", "--sort=-%cpu"], capture_output=True, text=True).stdout.splitlines()[1:8]
    return "\n".join(lines or ["No battery found."]) + "\n\nBusiest apps (average CPU %)\n" + "\n".join(top)

def build(Gtk, GLib, win, body):
    info = label(Gtk); body.append(info)
    def refresh():
        info.set_label(report()); return True
    refresh(); GLib.timeout_add_seconds(10, refresh)
    status = label(Gtk)
    def profile(name):
        if not shutil.which("powerprofilesctl"):
            status.set_label("Power profiles are not available. Install power-profiles-daemon."); return
        r = subprocess.run(["powerprofilesctl", "set", name], capture_output=True, text=True)
        status.set_label(f"Profile: {name}" if r.returncode == 0 else r.stderr.strip())
    button(Gtk, body, "Use power saver", lambda: profile("power-saver"))
    button(Gtk, body, "Use balanced", lambda: profile("balanced"))
    body.append(status)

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
    return window("name.zenova.Battery", "Battery and Power", build)
