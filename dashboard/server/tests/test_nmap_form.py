"""nmap form: public and private targets, small CIDR, no flag/shell injection, argv list, open-port parser."""
import os, sys, tempfile, unittest
from pathlib import Path

os.environ.setdefault("OPSAT_VAULT", tempfile.mkdtemp())
os.environ.setdefault("OPSAT_STATE", tempfile.mkdtemp())
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from opsatd import runner  # noqa
runner.MANIFEST = Path(__file__).resolve().parents[2] / "tools" / "manifest.json"


class NmapFormTest(unittest.TestCase):
    def tool(self):
        return runner._tool("nmap")

    def test_runnable_with_three_inputs_and_guidance(self):
        pub = runner._public(self.tool(), {})
        self.assertTrue(pub["runnable"])
        self.assertEqual([i["name"] for i in pub["inputs"]], ["target", "profile", "ports"])
        self.assertTrue(pub["when"] and pub["results"])

    def test_public_and_private_targets_are_accepted(self):
        for good, expected in [
            ("127.0.0.1", "127.0.0.1"),
            ("192.168.1.10", "192.168.1.10"),
            ("8.8.8.8", "8.8.8.8"),
            ("1.1.1.1", "1.1.1.1"),
            ("100.64.0.5", "100.64.0.5"),
            ("scanme.nmap.org", "scanme.nmap.org"),
            ("localhost", "localhost"),
            ("::1", "::1"),
            ("2001:db8::1", "2001:db8::1"),
            ("192.168.1.0/24", "192.168.1.0/24"),
            ("10.0.0.0/32", "10.0.0.0/32"),
            ("2001:db8::/120", "2001:db8::/120"),
        ]:
            with self.subTest(good=good):
                self.assertEqual(runner._validate(self.tool(), {"target": good})["target"], expected)

    def test_flags_metacharacters_and_huge_ranges_are_rejected(self):
        for bad in [
            "", "a b", "127.0.0.1; id", "8.8.8.8|id", "host$(id)", "host`id`",
            "-oN/tmp/x", "-Pn", "--script=foo", "scanme.nmap.org;id",
            "10.0.0.0/16", "10.0.0.0/8", "0.0.0.0/0", "2001:db8::/64", "2001:db8::/32",
            "not_a_host", "*", "1.2.3.4/33",
        ]:
            with self.subTest(bad=bad), self.assertRaises(runner.RunError):
                runner._validate(self.tool(), {"target": bad})

    def test_ports_and_profile_validated(self):
        for bad in ["0", "70000", "80;id", "22,,80", "1-2-3", "x", "9" * 70]:
            with self.subTest(bad=bad), self.assertRaises(runner.RunError):
                runner._validate(self.tool(), {"target": "127.0.0.1", "ports": bad})
        with self.assertRaises(runner.RunError):
            runner._validate(self.tool(), {"target": "127.0.0.1", "profile": "-A"})
        ok = runner._validate(self.tool(), {"target": "127.0.0.1", "ports": "22,80,1000-2000"})
        self.assertEqual(ok["ports"], "22,80,1000-2000")

    def test_argv_is_a_list_with_target_as_one_element(self):
        runner._which = lambda b: "/usr/bin/" + b
        t = self.tool()
        a = runner._argv(t, runner._validate(t, {"target": "scanme.nmap.org", "profile": "quick"}), "/w")[0]
        self.assertEqual(a[0], "/usr/bin/nmap")
        self.assertEqual(a[-2:], ["--top-ports=100", "scanme.nmap.org"])
        self.assertNotIn("-p", a)
        self.assertTrue(all(isinstance(x, str) for x in a))
        a = runner._argv(t, runner._validate(t, {"target": "8.8.8.8", "profile": "quick", "ports": "22,80"}), "/w")[0]
        self.assertEqual(a[-4:], ["-T4", "-p", "22,80", "8.8.8.8"])
        self.assertNotIn("--top-ports=100", a)
        # CIDR stays a single argv element; no shell string is built
        a = runner._argv(t, runner._validate(t, {"target": "192.168.1.0/24", "profile": "quick", "ports": "22"}), "/w")[0]
        self.assertEqual(a[-1], "192.168.1.0/24")
        self.assertFalse(any(" " in x and x != x for x in a))

    def test_parser_lists_only_open_ports(self):
        out = "PORT   STATE SERVICE VERSION\n22/tcp open  ssh     OpenSSH 9.2\n80/tcp closed http\n443/tcp open https\n"
        p = runner._p_nmap(out, "/w")
        self.assertEqual(p["sections"][0]["rows"], [["22/tcp", "ssh", "OpenSSH 9.2"], ["443/tcp", "https", ""]])
        self.assertEqual(runner._p_nmap("nothing", "/w")["sections"], [])


if __name__ == "__main__":
    unittest.main()
