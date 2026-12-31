import json
import subprocess
import unittest
from types import SimpleNamespace
from unittest.mock import patch
import offline_windows as guard

def row(family, index, state="Connected"):
    return {"family": family, "index": index, "state": state}

def loop(family, index):
    return {"family": family, "index": index}

def report(rows, loops):
    return {"interfaces": rows, "loopback": loops}

class LoopbackPolicy(unittest.TestCase):
    def test_dynamic_dual_stack_loopback(self):
        self.assertTrue(guard._disconnected_report(report(
            [row("IPv4", 200), row("IPv6", 200)],
            [loop("IPv4", 200), loop("IPv6", 200)])))
    def test_distinct_family_indices(self):
        self.assertTrue(guard._disconnected_report(report(
            [row("IPv4", 23), row("IPv6", 47)],
            [loop("IPv4", 23), loop("IPv6", 47)])))
    def test_nonloopback_index_one_blocked(self):
        self.assertFalse(guard._disconnected_report(report(
            [row("IPv4", 200), row("IPv4", 1)], [loop("IPv4", 200)])))
    def test_family_collision_blocked(self):
        self.assertFalse(guard._disconnected_report(report(
            [row("IPv4", 200), row("IPv6", 200)], [loop("IPv4", 200)])))
    def test_disconnected_adapter_allowed(self):
        self.assertTrue(guard._disconnected_report(report(
            [row("IPv4", 200), row("IPv4", 7, "Disconnected")], [loop("IPv4", 200)])))
    def test_unknown_state_blocked(self):
        self.assertFalse(guard._disconnected_report(report(
            [row("IPv4", 200, "Unknown")], [loop("IPv4", 200)])))
    def test_missing_loopback_blocked(self):
        self.assertFalse(guard._disconnected_report(report([row("IPv4", 200)], [])))
    def test_missing_inventory_blocked(self):
        self.assertFalse(guard._disconnected_report(report([], [])))
    def test_conflicting_snapshot_blocked(self):
        self.assertFalse(guard._disconnected_report(report([row("IPv4", 200)], [loop("IPv4", 201)])))
    def test_duplicate_rows_blocked(self):
        self.assertFalse(guard._disconnected_report(report(
            [row("IPv4", 200), row("IPv4", 200)], [loop("IPv4", 200)])))
    def test_duplicate_loopback_blocked(self):
        self.assertFalse(guard._disconnected_report(report(
            [row("IPv4", 200)], [loop("IPv4", 200), loop("IPv4", 200)])))
    def test_bad_schema_blocked(self):
        for bad in (None, {}, {"interfaces": {}, "loopback": []}, report([row("IPv4", True)], [loop("IPv4", 1)])):
            with self.subTest(bad=bad): self.assertFalse(guard._disconnected_report(bad))
    def test_query_failures_closed(self):
        good=report([row("IPv4", 200)], [loop("IPv4", 200)])
        outcomes=[
            SimpleNamespace(returncode=0,stdout=json.dumps(good),stderr=""),
            SimpleNamespace(returncode=1,stdout=json.dumps(good),stderr=""),
            SimpleNamespace(returncode=0,stdout=json.dumps(good),stderr="warning"),
            SimpleNamespace(returncode=0,stdout="",stderr=""),
            SimpleNamespace(returncode=0,stdout="{",stderr=""),
            subprocess.TimeoutExpired("powershell",20), OSError("query failed")]
        with patch.object(guard.sys, "platform", "win32"), patch.object(guard.subprocess, "CREATE_NO_WINDOW", 0, create=True):
            for i,result in enumerate(outcomes):
                kwargs={"side_effect": result} if isinstance(result,Exception) else {"return_value": result}
                with self.subTest(i=i), patch.object(guard.subprocess,"run",**kwargs):
                    if i==0: guard.assert_disconnected()
                    else:
                        with self.assertRaises(RuntimeError): guard.assert_disconnected()

if __name__ == "__main__":
    unittest.main()