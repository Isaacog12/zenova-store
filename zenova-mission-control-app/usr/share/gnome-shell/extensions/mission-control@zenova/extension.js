import { Extension } from 'resource:///org/gnome/shell/extensions/extension.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import Meta from 'gi://Meta';
import Shell from 'gi://Shell';

export default class ZenovaMissionControlExtension extends Extension {
    enable() {
        this.settings = this.getSettings();
        Main.wm.addKeybinding(
            'show-overview',
            this.settings,
            Meta.KeyBindingFlags.NONE,
            Shell.ActionMode.NORMAL,
            () => Main.overview.show()
        );
    }

    disable() {
        Main.wm.removeKeybinding('show-overview');
        this.settings = null;
    }
}
