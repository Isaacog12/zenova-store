import { Extension } from 'resource:///org/gnome/shell/extensions/extension.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import St from 'gi://St';
import GLib from 'gi://GLib';
import Pango from 'gi://Pango';

export default class ZenovaDesktopWidgets extends Extension {
    enable() {
        this.settings = this.getSettings();
        this.widget = new St.BoxLayout({
            vertical: true,
            style_class: 'zenova-desktop-widgets',
            reactive: false,
            can_focus: false,
            track_hover: false,
        });
        this.clock = new St.Label({ style_class: 'zenova-widget-clock' });
        this.date = new St.Label({ style_class: 'zenova-widget-date' });
        this.note = new St.Label({ style_class: 'zenova-widget-note' });
        this.note.clutter_text.line_wrap = true;
        this.note.clutter_text.line_wrap_mode = Pango.WrapMode.WORD_CHAR;
        this.widget.add_child(this.clock);
        this.widget.add_child(this.date);
        this.widget.add_child(this.note);
        Main.layoutManager._backgroundGroup.add_child(this.widget);
        this._signals = [
            this.settings.connect('changed', () => this._refresh()),
            Main.layoutManager.connect('monitors-changed', () => this._position()),
        ];
        this._timer = GLib.timeout_add_seconds(GLib.PRIORITY_DEFAULT, 1, () => {
            this._refresh();
            return GLib.SOURCE_CONTINUE;
        });
        this._refresh();
    }

    _refresh() {
        const now = new Date();
        this.clock.text = now.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
        this.date.text = now.toLocaleDateString([], { weekday: 'long', month: 'long', day: 'numeric' });
        this.note.text = this.settings.get_string('note-text');
        this.clock.visible = this.settings.get_boolean('show-clock');
        this.date.visible = this.settings.get_boolean('show-date');
        this.note.visible = this.settings.get_boolean('show-notes') && this.note.text.length > 0;
        this.widget.visible = this.clock.visible || this.date.visible || this.note.visible;
        this._position();
    }

    _position() {
        if (!this.widget || !Main.layoutManager.primaryMonitor)
            return;
        const monitor = Main.layoutManager.primaryMonitor;
        const preferred = this.settings.get_string('position');
        const right = preferred.endsWith('right');
        const bottom = preferred.startsWith('bottom');
        const [minW, natW] = this.widget.get_preferred_width(-1);
        const [minH, natH] = this.widget.get_preferred_height(-1);
        const x = right ? monitor.x + monitor.width - natW - 36 : monitor.x + 36;
        const y = bottom ? monitor.y + monitor.height - natH - 72 : monitor.y + 54;
        this.widget.set_position(Math.max(monitor.x + 12, x), Math.max(monitor.y + 12, y));
    }

    disable() {
        if (this._timer) {
            GLib.Source.remove(this._timer);
            this._timer = 0;
        }
        for (const id of this._signals ?? [])
            this.settings.disconnect(id);
        this._signals = [];
        this.widget?.destroy();
        this.widget = null;
        this.settings = null;
    }
}
