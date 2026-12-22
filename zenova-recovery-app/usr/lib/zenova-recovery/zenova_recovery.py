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

def output(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True, env={**os.environ, "LC_ALL": "C"})
    return r.returncode, (r.stdout + r.stderr).strip()

def rescue(home, destination):
    target = Path(destination) / ("zenova-rescue-" + time.strftime("%Y%m%d-%H%M%S"))
    if target.resolve().is_relative_to(Path(home).resolve()):
        raise ValueError("Choose a folder outside your home folder, such as a USB drive.")
    target.mkdir()
    for name in ("Documents", "Pictures", "Desktop", "Downloads", "Music", "Videos"):
        if (Path(home) / name).is_dir():
            shutil.copytree(Path(home) / name, target / name, symlinks=True)
    return target

def build(Gtk, GLib, win, body):
    status = label(Gtk, "Check first. Repair changes installed packages. This app does not repair startup (boot) problems.")
    buttons = []
    def run(work):
        for b in buttons: b.set_sensitive(False)
        status.set_label("Working…")
        def done(text):
            status.set_label(text[-4000:]); [b.set_sensitive(True) for b in buttons]; return False
        def go():
            try: text = work()
            except Exception as e: text = f"Failed: {e}"
            GLib.idle_add(done, text)
        threading.Thread(target=go, daemon=True).start()
    def check():
        audit = output(["dpkg", "--audit"])[1] or "No half-installed packages."
        return audit + "\n\nRepair would:\n" + output(["apt-get", "-s", "--no-remove", "-f", "install"])[1]
    def repair():
        code, text = output(["pkexec", "dpkg", "--configure", "-a"])
        if code: return "Repair stopped.\n" + text
        code, text = output(["pkexec", "apt-get", "-y", "--no-remove", "-f", "install"])
        return ("Repair finished.\n" if code == 0 else "Repair failed.\n") + text
    def choose():
        dialog = Gtk.FileDialog(title="Choose a USB drive or backup folder")
        def picked(d, result):
            try: folder = d.select_folder_finish(result).get_path()
            except GLib.Error: return
            run(lambda: f"Files copied to {rescue(Path.home(), folder)}")
        dialog.select_folder(win, None, picked)
    buttons.append(button(Gtk, body, "Check packages", lambda: run(check)))
    buttons.append(button(Gtk, body, "Repair packages", lambda: run(repair)))
    buttons.append(button(Gtk, body, "Copy my files to a drive", choose))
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
    return window("name.zenova.Recovery", "Recovery", build)
