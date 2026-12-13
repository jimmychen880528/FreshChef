"""Batch 10：標準函式庫測試；不連 DB、網路或真實 Git repository。"""
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import check_repository as policy
from scripts import check_junit


class RepoPolicyTests(unittest.TestCase):
    def test_forbidden_paths(self):
        for p in (".env", "frontend/.env.local", "backend/.envrc", ".venv/bin/python",
                  ".local-data/source.csv", "instance/avatars/private.jpg", "frontend/dist/index.html",
                  "backend/__pycache__/test.pyc", "private.KEY", "backups/database.sql", "a.pgdump", ".vscode/settings.json"):
            self.assertTrue(policy.forbidden_path(p), p)
        for p in (".env.example", "frontend/package-lock.json", "uv.lock",
                  "backend/main.py", "database/seed.sql", "docs/original/schema.pdf"):
            self.assertFalse(policy.forbidden_path(p), p)

    def test_real_lockfiles(self):
        policy.check_uv_lock(policy.ROOT)
        policy.check_npm_lock(policy.ROOT)

    def test_fake_npm_lock_is_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "frontend").mkdir()
            shutil.copyfile(policy.ROOT / "frontend/package.json", root / "frontend/package.json")
            (root / "frontend/package-lock.json").write_text(json.dumps({"lockfileVersion": 3, "packages": {}}))
            with self.assertRaises(ValueError):
                policy.check_npm_lock(root)

    def test_npm_lock_manifest_drift(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "frontend").mkdir()
            shutil.copyfile(policy.ROOT / "frontend/package-lock.json", root / "frontend/package-lock.json")
            manifest = policy.load_json(policy.ROOT / "frontend/package.json")
            manifest["devDependencies"]["typescript"] = "0.0.0"
            (root / "frontend/package.json").write_text(json.dumps(manifest))
            with self.assertRaises(ValueError):
                policy.check_npm_lock(root)

    def test_uv_missing_packages(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            shutil.copyfile(policy.ROOT / "pyproject.toml", root / "pyproject.toml")
            (root / "uv.lock").write_text('version=1\nrequires-python=">=3.11"\npackage=[]\n')
            with self.assertRaises(ValueError):
                policy.check_uv_lock(root)

    def test_missing_required_file(self):
        with tempfile.TemporaryDirectory() as td:
            _, errors = policy.inspect(Path(td), True)
            self.assertTrue(errors)

    def test_no_git_and_strict_git(self):
        with patch.object(policy, "tracked_paths", return_value=None):
            _, errors = policy.inspect(policy.ROOT, True, False)
            self.assertEqual(errors, [])
            _, errors = policy.inspect(policy.ROOT, True, True)
            self.assertTrue(errors)

    def test_tracked_secret_and_untracked_locks(self):
        with patch.object(policy, "tracked_paths", return_value=["backend/main.py", ".env"]):
            _, errors = policy.inspect(policy.ROOT, True, True)
            self.assertEqual(len(errors), 3)
            self.assertTrue(any("禁止" in e for e in errors))
            self.assertTrue(all(".env" not in e for e in errors))

    @unittest.skipUnless(shutil.which("git"), "本機 Git 未安裝")
    def test_real_git_index_chinese_directory(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "期末專案"
            root.mkdir()
            subprocess.run(["git", "init", "-q", str(root)], check=True)
            (root / "正常.txt").write_text("test", encoding="utf-8")
            (root / ".env").write_text("synthetic", encoding="utf-8")
            subprocess.run(["git", "-C", str(root), "add", "正常.txt", ".env"], check=True)
            names = policy.tracked_paths(root)
            self.assertIn("正常.txt", names)
            self.assertIn(".env", names)
            self.assertTrue(any(policy.forbidden_path(n) for n in names))


class JunitTests(unittest.TestCase):
    def test_junit_counts_including_pg(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "report.xml"
            p.write_text('<testsuites><testsuite><testcase classname="test_pg_workflow" name="normal"/>'
                         '<testcase classname="test_pg_workflow" name="skip"><skipped/></testcase>'
                         '<testcase classname="test_api"><failure/></testcase>'
                         '<testcase classname="test_api"><error/></testcase>'
                         '<testcase classname="test_api"/></testsuite></testsuites>')
            self.assertEqual(check_junit.check(p), (5, 1, 1, 1, 1))

    def test_junit_empty_suites(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "report.xml"
            p.write_text("<testsuite/>")
            self.assertEqual(check_junit.check(p), (0, 0, 0, 0, 0))


if __name__ == "__main__":
    unittest.main()
