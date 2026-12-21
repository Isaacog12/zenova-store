"""Safety tests for reviewed Zenova Store package transactions."""
from __future__ import annotations

import subprocess
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from zenova_store.transactions import (
    PACKAGE_RE,
    _operations,
    execute_install,
    prepare_remove,
)


class TransactionSafetyTests(unittest.TestCase):
    def test_package_name_validation(self) -> None:
        self.assertTrue(PACKAGE_RE.fullmatch("zenova-hello"))
        self.assertFalse(PACKAGE_RE.fullmatch("../zenova-hello"))
        self.assertFalse(PACKAGE_RE.fullmatch("Zenova-Hello"))

    def test_operation_filter_keeps_transaction_lines(self) -> None:
        output = (
            "Reading package lists... Done\n"
            "Inst zenova-hello (0.1.0 local-deb)\n"
            "Conf zenova-hello (0.1.0 local-deb)\n"
            "Unrelated informational output\n"
        )
        self.assertEqual(
            _operations(output),
            [
                "Inst zenova-hello (0.1.0 local-deb)",
                "Conf zenova-hello (0.1.0 local-deb)",
            ],
        )

    @patch("zenova_store.transactions.subprocess.run")
    def test_remove_is_blocked_if_apt_proposes_other_packages(self, run) -> None:
        run.return_value = SimpleNamespace(
            returncode=0,
            stdout="Remv zenova-hello [0.1.0]\nRemv desktop-shell [2.0]\n",
            stderr="",
        )
        with self.assertRaisesRegex(RuntimeError, "other packages"):
            prepare_remove("zenova-hello")

    @patch("zenova_store.transactions.subprocess.run")
    def test_remove_plan_accepts_only_the_requested_package(self, run) -> None:
        output = "Remv zenova-hello [0.1.0]\n"
        run.return_value = SimpleNamespace(returncode=0, stdout=output, stderr="")
        self.assertEqual(prepare_remove("zenova-hello"), output)

    @patch("zenova_store.transactions.subprocess.run")
    def test_install_aborts_if_apt_plan_changed_after_approval(self, run) -> None:
        run.return_value = SimpleNamespace(
            returncode=0,
            stdout="Inst another-package (1.0 repository)\n",
            stderr="",
        )
        approved = "Inst zenova-hello (0.1.0 local-deb)\n"
        with self.assertRaisesRegex(RuntimeError, "plan changed"):
            execute_install("/tmp/test.deb", approved)
        self.assertEqual(run.call_count, 1)
        self.assertEqual(run.call_args.args[0][0], "apt-get")


if __name__ == "__main__":
    unittest.main()
