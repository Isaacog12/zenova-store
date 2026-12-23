import Clutter from 'gi://Clutter';
import GLib from 'gi://GLib';
import Gio from 'gi://Gio';
import Soup from 'gi://Soup?version=3.0';
import St from 'gi://St';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import {UnlockDialog} from 'resource:///org/gnome/shell/ui/unlockDialog.js';
import {Extension, InjectionManager} from 'resource:///org/gnome/shell/extensions/extension.js';

const WEATHER_URL = 'https://api.open-meteo.com/v1/forecast?latitude=9.06&longitude=7.49&current=temperature_2m,weather_code';

function sky(code) {
    if (code === 0) return 'Clear';
    if (code <= 3) return 'Cloudy';
    if (code <= 48) return 'Fog';
    if (code >= 95) return 'Thunderstorm';
    return 'Rain';
}

function battery() {
    for (const name of ['BAT0', 'BAT1']) {
        try {
            const [, bytes] = GLib.file_get_contents(`/sys/class/power_supply/${name}/capacity`);
            return `${new TextDecoder().decode(bytes).trim()}%`;
        } catch {}
    }
    return null;
}

function card(title, value, detail) {
    const box = new St.BoxLayout({style_class: 'zenova-widget', orientation: Clutter.Orientation.VERTICAL});
    const add = (text, style) => {
        const label = new St.Label({text, style_class: style});
        box.add_child(label);
        return label;
    };
    add(title, 'zenova-widget-title');
    box.value = add(value, 'zenova-widget-value');
    box.detail = add(detail, 'zenova-widget-title');
    return box;
}

export default class ZenovaLockscreen extends Extension {
    enable() {
        this._cancel = new Gio.Cancellable();
        this._session = new Soup.Session({timeout: 10});
        this._injections = new InjectionManager();
        const extension = this;
        this._injections.overrideMethod(UnlockDialog.prototype, '_updateBackgroundEffects',
            original => function (...args) {
                original.apply(this, args);
                extension._style(this);
            });
        if (Main.screenShield?._dialog)
            this._style(Main.screenShield._dialog);
    }

    _style(dialog) {
        for (const widget of dialog._backgroundGroup ?? [])
            widget.get_effect('blur')?.set({radius: 0, brightness: 0.85});
        const clock = dialog._clock;
        if (!clock || this._row)
            return;
        clock.set_child_at_index(clock._date, 0);
        clock._hint?.hide();
        clock.translation_y = -Math.round(global.stage.height * 0.16);
        this._clock = clock;
        this._row = new St.BoxLayout({style_class: 'zenova-widgets', x_align: Clutter.ActorAlign.CENTER});
        const now = GLib.DateTime.new_now_local();
        this._row.add_child(card(now.format('%B').toUpperCase(), now.format('%e').trim(), now.format('%A')));
        const level = battery();
        if (level)
            this._row.add_child(card('BATTERY', level, 'This laptop'));
        const weather = card('ABUJA', '–', 'Weather');
        this._row.add_child(weather);
        this._row.connect('destroy', () => (this._row = null));
        clock.add_child(this._row);
        this._loadWeather(weather);
    }

    _loadWeather(widget) {
        const row = this._row;
        const message = Soup.Message.new('GET', WEATHER_URL);
        this._session.send_and_read_async(message, GLib.PRIORITY_DEFAULT, this._cancel, (session, result) => {
            try {
                const bytes = session.send_and_read_finish(result);
                const {current} = JSON.parse(new TextDecoder().decode(bytes.get_data()));
                if (this._row !== row || !current)
                    return;
                widget.value.text = `${Math.round(current.temperature_2m)}°`;
                widget.detail.text = sky(current.weather_code);
            } catch {}
        });
    }

    disable() {
        this._cancel?.cancel();
        this._injections?.clear();
        this._row?.destroy();
        if (this._clock && Main.screenShield?._dialog?._clock === this._clock) {
            this._clock.translation_y = 0;
            this._clock._hint?.show();
        }
        this._row = this._clock = this._session = this._injections = this._cancel = null;
    }
}
