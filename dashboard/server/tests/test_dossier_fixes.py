"""Missing vault folders on create, and case-note body round-trip.

Run from dashboard/server:
  python3 -m unittest tests.test_dossier_fixes
"""
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("OPSAT_VAULT", tempfile.mkdtemp())
os.environ.setdefault("OPSAT_STATE", tempfile.mkdtemp())
os.environ.setdefault("OPSAT_ROOT", str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient  # noqa: E402

from opsatd import app as appmod, cases, config, vault  # noqa: E402


def _git_init(root: Path) -> None:
    subprocess.run(["git", "init", "-q", "-b", "main"], cwd=root, check=True)
    subprocess.run(["git", "-C", str(root), "config", "commit.gpgsign", "false"], check=True)


class FolderCreateTest(unittest.TestCase):
    def setUp(self):
        self._vault = config.VAULT
        self._state = config.STATE
        self.root = Path(tempfile.mkdtemp())
        self.state = Path(tempfile.mkdtemp())
        os.chmod(self.root, 0o750)
        config.VAULT = self.root
        config.STATE = self.state
        _git_init(self.root)
        tpl = self.root / "_templates"
        tpl.mkdir()
        (tpl / "Lead.md").write_text("# {{title}}\n\nLead dated {{date}}\n", "utf-8")
        (tpl / "Organisation.md").write_text("# {{title}}\n\nOrg\n", "utf-8")

    def tearDown(self):
        config.VAULT = self._vault
        config.STATE = self._state
        shutil.rmtree(self.root, ignore_errors=True)
        shutil.rmtree(self.state, ignore_errors=True)

    def test_create_lead_and_org_when_folder_missing(self):
        self.assertFalse((self.root / "Leads").exists())
        self.assertFalse((self.root / "Organisationen").exists())
        old = os.umask(0o077)
        try:
            lead = vault.create("leads", "Harbour Lead", "Lead.md")
            org = vault.create("organisationen", "Acme GmbH")
        finally:
            os.umask(old)
        self.assertEqual(lead["path"], "Leads/Harbour Lead.md")
        text = (self.root / "Leads" / "Harbour Lead.md").read_text("utf-8")
        self.assertIn("# Harbour Lead\n", text)
        self.assertIn("Lead dated ", text)
        self.assertEqual((self.root / "Organisationen" / "Acme GmbH.md").read_text("utf-8"),
                         "# Acme GmbH\n\nOrg\n")
        for folder in ("Leads", "Organisationen"):
            st = (self.root / folder).stat()
            self.assertEqual(stat.S_IMODE(st.st_mode), stat.S_IMODE(self.root.stat().st_mode), folder)
            self.assertEqual((st.st_uid, st.st_gid), (self.root.stat().st_uid, self.root.stat().st_gid), folder)
            self.assertFalse((self.root / folder).is_symlink())
        log = subprocess.run(["git", "-C", str(self.root), "log", "--oneline"], capture_output=True, text=True, check=True)
        self.assertIn("Leads/Harbour Lead.md", log.stdout + subprocess.run(
            ["git", "-C", str(self.root), "ls-files"], capture_output=True, text=True, check=True).stdout)

    def test_existing_folder_mode_is_left_alone(self):
        leads = self.root / "Leads"
        leads.mkdir(mode=0o755)
        os.chmod(leads, 0o755)
        vault.create("leads", "Second", "Lead.md")
        self.assertEqual(stat.S_IMODE(leads.stat().st_mode), 0o755)

    def test_symlink_and_traversal_do_not_escape_the_vault(self):
        outside = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, outside, True)
        (self.root / "Leads").symlink_to(outside, target_is_directory=True)
        with self.assertRaises(vault.VaultError):
            vault.create("leads", "Sneaky", "Lead.md")
        self.assertFalse((outside / "Sneaky.md").exists())
        escape = self.root.parent / "opsat-escape-b832"
        self.addCleanup(shutil.rmtree, escape, True)
        with self.assertRaises(vault.VaultError):
            vault.update(f"../{escape.name}/x.md", "pwned\n", None)
        self.assertFalse(escape.exists())

    def test_missing_vault_root_is_not_created(self):
        missing = self.root / "no-such-vault"
        config.VAULT = missing
        vault.ensure_type_folders()
        self.assertFalse(missing.exists())
        with self.assertRaises(vault.VaultError):
            vault.create("leads", "Nowhere", "Lead.md")
        self.assertFalse(missing.exists())

    def test_startup_creates_standard_folders_with_vault_mode(self):
        os.chmod(self.root, 0o750)
        old = os.umask(0o077)
        try:
            vault.ensure_type_folders()
        finally:
            os.umask(old)
        for name in ("Personen", "Organisationen", "Leads", "Cases", "Quellen", "Medien"):
            d = self.root / name
            self.assertTrue(d.is_dir(), name)
            self.assertFalse(d.is_symlink(), name)
            self.assertEqual(stat.S_IMODE(d.stat().st_mode), 0o750, name)
        self.assertFalse((self.root / "_templates").joinpath("nope").exists())
        vault.ensure_type_folders()


class CaseBodyTest(unittest.TestCase):
    def setUp(self):
        self._vault = config.VAULT
        self._state = config.STATE
        self._hosts = set(config.ALLOWED_HOSTS)
        self.root = Path(tempfile.mkdtemp())
        self.state = Path(tempfile.mkdtemp())
        config.VAULT = self.root
        config.STATE = self.state
        config.ALLOWED_HOSTS = set(self._hosts) | {"testserver"}
        _git_init(self.root)
        (self.root / "Personen").mkdir()
        (self.root / "Personen" / "Alpha.md").write_text("---\nstatus: draft\n---\n# Alpha\n", "utf-8")
        subprocess.run(["git", "-C", str(self.root), "add", "--", "Personen/Alpha.md"], check=True)
        subprocess.run(["git", "-C", str(self.root), "-c", "user.name=OPSAT", "-c", "user.email=opsat@osint.local",
                        "commit", "-q", "-m", "seed"], check=True)

    def tearDown(self):
        config.VAULT = self._vault
        config.STATE = self._state
        config.ALLOWED_HOSTS = self._hosts
        shutil.rmtree(self.root, ignore_errors=True)
        shutil.rmtree(self.state, ignore_errors=True)

    def test_case_create_makes_cases_folder_and_body_round_trips(self):
        self.assertFalse((self.root / "Cases").exists())
        os.chmod(self.root, 0o700)
        created = cases.create("Operation Test", "person", "aktiv")
        path = created["path"]
        self.assertEqual(path, "Cases/Operation Test.md")
        self.assertEqual(stat.S_IMODE((self.root / "Cases").stat().st_mode), 0o700)
        original = (self.root / path).read_text("utf-8")
        self.assertIn("type: person\n", original)
        self.assertIn("## Overview\n", original)
        self.assertIn("## Notes\n", original)
        cases.assign_entity("Personen/Alpha.md", path)
        entity_before = (self.root / "Personen" / "Alpha.md").read_bytes()

        # Metadata-only save keeps the body and the entity link.
        meta = cases.update(path, title="Op: Renamed", lage="ruhend", status="reviewed")
        self.assertEqual((meta["title"], meta["lage"], meta["status"]), ("Op: Renamed", "ruhend", "reviewed"))
        after_meta = (self.root / path).read_text("utf-8")
        self.assertIn("## Overview\n", after_meta)
        self.assertIn("## Notes\n", after_meta)
        self.assertIn("type: person\n", after_meta)
        self.assertIn("status: reviewed\n", after_meta)
        self.assertEqual((self.root / "Personen" / "Alpha.md").read_bytes(), entity_before)

        body = "# Op: Renamed\n\n## Overview\n\nHarbour watch.\n\n## Notes\n\nCall sign Kite.\n"
        etag = vault.read(path)["etag"]
        saved = cases.update(path, body=body, base_etag=etag)
        self.assertTrue(saved["changed"])
        self.assertEqual(saved["path"], path)
        stored = (self.root / path).read_text("utf-8")
        self.assertIn("title: \"Op: Renamed\"\n", stored)
        self.assertIn("type: person\n", stored)
        self.assertIn("lage: ruhend\n", stored)
        self.assertRegex(stored, r"created: \d{4}-\d{2}-\d{2}\n")
        self.assertTrue(stored.endswith(body))
        # A reviewed case edited in the body follows the same draft reset as other notes.
        self.assertIn("status: draft\n", stored)
        self.assertEqual((self.root / "Personen" / "Alpha.md").read_bytes(), entity_before)
        self.assertEqual(cases.entities(path)[0]["case"], path)

        again = vault.read(path)
        self.assertEqual(again["etag"], saved["etag"])
        self.assertIn("Harbour watch.", again["content"])
        self.assertIn("Call sign Kite.", again["content"])
        with self.assertRaises(vault.VaultError) as cm:
            cases.update(path, body=body + "more\n", base_etag="deadbeefdeadbeef")
        self.assertEqual(cm.exception.status, 409)
        self.assertEqual((self.root / path).read_text("utf-8"), stored)

        # Same save path as any other note.
        edited = again["content"].replace("Call sign Kite.", "Call sign Kite. Updated.")
        via_note = vault.update(path, edited, again["etag"], "OPSAT: case notes")
        self.assertTrue(via_note["changed"])
        self.assertIn("Call sign Kite. Updated.", vault.read(path)["content"])
        log = subprocess.run(["git", "-C", str(self.root), "log", "--format=%s"], capture_output=True, text=True, check=True)
        self.assertTrue(any("Operation Test.md" in line for line in log.stdout.splitlines()))

    def test_api_case_body_round_trip(self):
        (self.root / "_templates").mkdir()
        (self.root / "_templates" / "Lead.md").write_text("# {{title}}\n\nLead\n", "utf-8")
        with TestClient(appmod.app) as client:
            self.assertTrue((self.root / "Leads").is_dir())
            shutil.rmtree(self.root / "Leads")
            made = client.post("/api/v1/dossiers", headers={"X-OPSAT": "1"},
                               json={"group": "leads", "title": "Harbour Lead", "template": "Lead.md"})
            self.assertEqual(made.status_code, 200, made.text)
            self.assertTrue((self.root / "Leads" / "Harbour Lead.md").is_file())
            self.assertEqual(stat.S_IMODE((self.root / "Leads").stat().st_mode), stat.S_IMODE(self.root.stat().st_mode))

            blocked = client.put("/api/v1/cases", json={"path": "Cases/X.md", "body": "nope\n"})
            self.assertEqual(blocked.status_code, 403)

            created = client.post("/api/v1/cases", headers={"X-OPSAT": "1"},
                                  json={"title": "Operation Test", "type": "organisation", "lage": "aktiv"})
            self.assertEqual(created.status_code, 200, created.text)
            path = created.json()["path"]
            read = client.get("/api/v1/dossiers/read", params={"path": path})
            self.assertEqual(read.status_code, 200, read.text)
            etag = read.json()["etag"]
            self.assertIn("## Overview", read.json()["content"])
            body = "# Operation Test\n\n## Overview\n\nHarbour watch.\n\n## Notes\n\nCall sign Kite.\n"
            saved = client.put("/api/v1/cases", headers={"X-OPSAT": "1"},
                               json={"path": path, "title": "Operation Test", "lage": "aktiv", "status": "draft",
                                     "body": body, "etag": etag})
            self.assertEqual(saved.status_code, 200, saved.text)
            self.assertTrue(saved.json()["changed"])
            again = client.get("/api/v1/dossiers/read", params={"path": path})
            self.assertIn("Harbour watch.", again.json()["content"])
            self.assertIn("Call sign Kite.", again.json()["content"])
            self.assertIn("type: organisation", again.json()["content"])
            self.assertEqual(again.json()["etag"], saved.json()["etag"])

            full = again.json()["content"].replace("Call sign Kite.", "Call sign Kite. Via dossiers.")
            via = client.put("/api/v1/dossiers", headers={"X-OPSAT": "1"},
                             json={"path": path, "content": full, "etag": again.json()["etag"],
                                   "message": "OPSAT: case notes"})
            self.assertEqual(via.status_code, 200, via.text)
            final = client.get("/api/v1/dossiers/read", params={"path": path})
            self.assertIn("Call sign Kite. Via dossiers.", final.json()["content"])
            self.assertIn("type: organisation", final.json()["content"])

            clash = client.put("/api/v1/cases", headers={"X-OPSAT": "1"},
                               json={"path": path, "body": body + "nope\n", "etag": "deadbeefdeadbeef"})
            self.assertEqual(clash.status_code, 409)


if __name__ == "__main__":
    unittest.main()
