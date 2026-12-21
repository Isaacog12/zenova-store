import sys, tempfile, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
for slug in ("data-saver", "battery", "recovery"):
    sys.path.insert(0, str(ROOT / f"zenova-{slug}-app/usr/lib/zenova-{slug}"))
import zenova_battery, zenova_data_saver, zenova_recovery

class AppTests(unittest.TestCase):
    def test_data_accounting_across_reboot(self):
        a = zenova_data_saver.account
        s = a({}, {"wlan0": 500}, "b1", "d")
        s = a(s, {"wlan0": 800}, "b1", "d")
        s = a(s, {"wlan0": 100}, "b2", "d")
        self.assertEqual(s["days"]["d"], 400)

    def test_battery_health(self):
        with tempfile.TemporaryDirectory() as t:
            Path(t, "energy_full").write_text("80")
            Path(t, "energy_full_design").write_text("100")
            self.assertEqual(zenova_battery.health(Path(t)), 80)

    def test_rescue_copies_outside_home_only(self):
        with tempfile.TemporaryDirectory() as h, tempfile.TemporaryDirectory() as d:
            Path(h, "Documents").mkdir(); Path(h, "Documents/a").write_text("x")
            self.assertEqual((zenova_recovery.rescue(h, d) / "Documents/a").read_text(), "x")
            with self.assertRaises(ValueError):
                zenova_recovery.rescue(h, h)
