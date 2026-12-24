"""Sanity checks for the Photonic Wetware Core 3D model in biocpu/.

These run without a browser. They check that the page's files are wired
together, that CDN libraries are pinned, and that the exported glTF is a
well-formed binary with one node per part. PageFunctionTests also takes single
functions out of the page's scripts and runs them, which needs Node.js.
"""

import json
import re
import shutil
import struct
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent / "biocpu"

PARTS = [
    "tissue", "perfusion", "chamber", "lifesupport", "thermal", "window", "ring", "lens",
    "dichroic", "sensor", "relay", "crystal", "laser", "slm", "mea", "asic", "board",
]


def read(name):
    return (ROOT / name).read_text(encoding="utf-8")


def js_function(source, name):
    """The text of one function in app.js or scene.js: up to the closing brace at its own indent."""
    found = re.search(r"^( *)function %s\(.*?^\1\}\n" % re.escape(name), source, re.S | re.M)
    if found is None:
        raise AssertionError("the page's script has no function %s()" % name)
    return found.group(0)


def run_js(source, expression):
    """Run JavaScript in Node.js and return the value of the expression. Without Node.js the test fails, it is not skipped."""
    node = shutil.which("node")
    if node is None:
        raise AssertionError("this test runs the page's own functions and needs Node.js (`node`) on the PATH")
    script = "%s\nprocess.stdout.write(JSON.stringify(%s));" % (source, expression)
    done = subprocess.run([node, "-"], input=script, capture_output=True, encoding="utf-8", timeout=60)
    if done.returncode:
        raise AssertionError("Node.js stopped with an error:\n" + done.stderr)
    return json.loads(done.stdout)


class PageWiringTests(unittest.TestCase):
    def setUp(self):
        self.html = read("index.html")

    def test_is_a_page_fragment_with_a_title(self):
        head = self.html[:400].lower()
        self.assertIn("<title>photonic wetware core</title>", head)
        wrapper = re.search(r"<!doctype|<html[\s>]|<head[\s>]|<body[\s>]", self.html, re.I)
        self.assertIsNone(wrapper, "index.html must stay a fragment")

    def test_local_scripts_exist(self):
        sources = re.findall(r'<script src="([^"]+)"', self.html)
        local = [s for s in sources if not s.startswith("http")]
        self.assertEqual(local, ["data.js", "scene.js", "app.js"])
        for name in local:
            self.assertTrue((ROOT / name).is_file(), name)

    def test_cdn_scripts_are_allowed_hosts_and_pinned(self):
        remote = [s for s in re.findall(r'<script src="([^"]+)"', self.html) if s.startswith("http")]
        self.assertTrue(remote)
        for url in remote:
            self.assertRegex(url, r"^https://(cdnjs\.cloudflare\.com/ajax/libs/|cdn\.jsdelivr\.net/npm/)")
            self.assertRegex(url, r"\d+\.\d+\.\d+", url)
        self.assertEqual(len({re.search(r"0\.\d+\.\d+", u).group(0) for u in remote}), 1, "one three.js version")

    def test_every_tab_has_a_pane(self):
        for tab in ("parts", "run", "imprint", "power", "reality"):
            self.assertIn('id="tab-%s"' % tab, self.html)
            self.assertIn('id="pane-%s"' % tab, self.html)

    def test_dark_theme_is_defined_both_ways(self):
        self.assertIn('@media (prefers-color-scheme: dark)', self.html)
        self.assertIn(':root:not([data-theme="light"])', self.html)
        self.assertIn(':root[data-theme="dark"]', self.html)


class ContentTests(unittest.TestCase):
    def setUp(self):
        self.data = read("data.js")
        self.scene = read("scene.js")

    def test_every_part_has_copy_and_geometry(self):
        for part in PARTS:
            self.assertIn("id: '%s'" % part, self.data, "copy for " + part)
            self.assertIn("part('%s'" % part, self.scene, "geometry for " + part)

    def test_status_tags_are_from_the_three_levels(self):
        tags = set(re.findall(r"status: '(\w+)'", self.data))
        self.assertTrue(tags)
        self.assertLessEqual(tags, {"demonstrated", "emerging", "speculative"})

    def test_run_steps_tile_the_cycle(self):
        steps = [(float(a), float(b)) for a, b in re.findall(r"t0: ([\d.]+), t1: ([\d.]+)", self.data)]
        period = float(re.search(r"period: ([\d.]+)", self.data).group(1))
        self.assertEqual(steps[0][0], 0.0)
        self.assertEqual(steps[-1][1], period)
        for (_, end), (start, _) in zip(steps, steps[1:]):
            self.assertEqual(end, start)

    def test_sources_are_https_links(self):
        links = re.findall(r"u: '([^']+)'", self.data)
        self.assertGreaterEqual(len(links), 15)
        for link in links:
            self.assertTrue(link.startswith("https://"), link)


class FilesFitTogetherTests(unittest.TestCase):
    """app.js, scene.js, index.html, data.js and the README are edited separately; these keep them in step."""

    def setUp(self):
        self.app = read("app.js")
        self.scene = read("scene.js")
        self.html = read("index.html")
        self.data = read("data.js")
        self.readme = " ".join(read("README.md").split())

    def test_every_api_member_app_uses_is_in_the_scene_and_in_the_stub(self):
        used = set(re.findall(r"\bapi\.([A-Za-z]+)", self.app))
        self.assertGreaterEqual(len(used), 20)
        scene_api = self.scene[self.scene.index("var api = {"):]
        stub = re.search(r"function stubScene\(\) \{.*?\n  \}\n", self.app, re.S).group(0)
        for name in sorted(used):
            self.assertRegex(scene_api, r"\b%s:" % name, "scene.js api is missing " + name)
            self.assertRegex(stub, r"\b%s:" % name, "the no-3D stub in app.js is missing " + name)

    def test_classes_app_sets_are_styled(self):
        self.assertIn("classList.add('nogl')", self.app)
        self.assertIn("' today'", self.app)
        self.assertIn("el('span', 'note'", self.app)
        for selector in (".app.nogl ", ".callout.today .tag", ".callout.quiet .tag", ".dotrow .note"):
            self.assertIn(selector, self.html, selector)

    def test_power_rows_add_up_to_the_totals_in_the_copy(self):
        rows = [(float(p), m) for p, m in re.findall(r"peak: ([\d.e-]+), mode: '(\w+)'", self.data)]
        self.assertEqual(len(rows), 12)
        self.assertAlmostEqual(sum(p for p, _ in rows), 65, delta=0.5)
        self.assertAlmostEqual(sum(p for p, m in rows if m == "const"), 47, delta=0.5)
        self.assertIn("about 65 W", self.data)
        self.assertIn("About 47 W", self.data)

    def test_imprint_note_matches_the_step_lengths(self):
        durations = [int(d) for d in re.findall(r"\bdur: (\d+)", self.data)]
        self.assertEqual(len(durations), 7)
        self.assertIn("%d to %d s" % (min(durations), max(durations)), self.data)

    def test_the_repository_readme_leads_here(self):
        readme = (ROOT.parent / "README.md").read_text(encoding="utf-8")
        self.assertIn("(biocpu/README.md)", readme)
        self.assertIn("node biocpu/tools/serve.cjs", readme)

    def test_readme_and_data_share_the_headline_numbers(self):
        for phrase in (
            "20 to 100 times", "14 to 100", "2 to 10", "about 50 W", "about 65 W", "8 to 59", "about 400 cells",
            "40 to 87%", "14 to 26 fJ", "16 nJ", "0.01 TB/cm³", "0.2 TB/cm³", "1 to 12 TB/cm³", "10,000 years",
            "months to years", "0.3 to 0.4 mm", "about 10 million neurons", "532 nm", "5 billionths",
        ):
            self.assertIn(phrase, self.readme, "README: " + phrase)
            self.assertIn(phrase, " ".join(self.data.split()), "data.js: " + phrase)


class PageFunctionTests(unittest.TestCase):
    """Single functions of the page, run in Node.js with small stand-ins for the browser."""

    # The part tags on a 390x844 phone, as the page measured them: part, dot x, dot y, tag on the left, tag from x, to x.
    STAGE_HEIGHT = 405
    PILLS = {"x0": 16, "x1": 374, "y0": 363}
    VIEWS = {
        "assembled": [
            ("asic", 304.5, 276.4, True, 167.5, 282.5), ("mea", 223.3, 307.8, False, 245.3, 360.3),
            ("tissue", 157.9, 278.1, True, 33.9, 135.9), ("lens", 215.8, 271.7, False, 237.8, 319.8),
            ("dichroic", 167.6, 216.7, True, 17.6, 145.6), ("sensor", 273.8, 214.2, True, 136.8, 251.8),
            ("crystal", 211.5, 151.4, False, 233.5, 368.5), ("laser", 140.7, 180.2, False, 162.7, 277.7),
            ("slm", 154.6, 107.9, True, 30.6, 132.6), ("lifesupport", 93.1, 246.5, False, 115.1, 210.1),
        ],
        "half exploded": [
            ("board", 263.5, 358.3, True, 139.5, 241.5), ("asic", 283.6, 304.7, True, 146.6, 261.6),
            ("thermal", 139.0, 310.5, False, 161.0, 309.0), ("mea", 217.7, 321.1, False, 239.7, 354.7),
            ("tissue", 164.9, 288.2, True, 40.9, 142.9), ("perfusion", 231.3, 282.7, False, 253.3, 342.3),
            ("chamber", 184.8, 249.1, True, 47.8, 162.8), ("window", 213.7, 280.4, False, 235.7, 343.7),
            ("ring", 173.6, 243.5, True, 36.6, 151.6), ("lens", 212.0, 253.8, False, 234.0, 316.0),
            ("dichroic", 172.4, 201.1, True, 22.4, 150.4), ("sensor", 278.3, 201.9, True, 141.3, 256.3),
            ("relay", 216.8, 168.6, False, 238.8, 320.8), ("crystal", 208.6, 124.7, False, 230.6, 365.6),
            ("laser", 133.3, 148.5, False, 155.3, 270.3), ("slm", 161.4, 75.3, True, 37.4, 139.4),
            ("lifesupport", 85.1, 284.5, False, 107.1, 202.1),
        ],
        "half exploded, turned round": [
            ("board", 202.2, 232.7, False, 224.2, 326.2), ("asic", 131.7, 257.0, False, 153.7, 268.7),
            ("thermal", 246.4, 305.0, True, 76.4, 224.4), ("mea", 206.7, 254.7, False, 228.7, 343.7),
            ("tissue", 225.2, 277.8, False, 247.2, 349.2), ("perfusion", 167.0, 259.4, True, 56.0, 145.0),
            ("chamber", 175.7, 284.3, True, 38.7, 153.7), ("window", 210.8, 223.3, False, 232.8, 340.8),
            ("ring", 204.5, 256.5, False, 226.5, 341.5), ("lens", 209.0, 207.0, False, 231.0, 313.0),
            ("dichroic", 218.8, 201.7, False, 240.8, 368.8), ("sensor", 163.4, 146.5, True, 26.4, 141.4),
            ("relay", 185.8, 157.1, True, 81.8, 163.8), ("crystal", 205.3, 108.3, False, 227.3, 362.3),
            ("laser", 225.6, 201.7, False, 247.6, 362.6), ("slm", 230.8, 87.9, False, 252.8, 354.8),
            ("lifesupport", 291.6, 305.7, True, 174.6, 269.6),
        ],
    }

    def setUp(self):
        self.app = read("app.js")
        self.scene = read("scene.js")

    def spread(self, views):
        """Run app.js's spread() on (tags, selected part) pairs. Gives, per pair, each shown part's tag height on the stage."""
        source = "".join(js_function(self.app, name) for name in ("setHidden", "spread", "covers"))
        source += """
          var ctlBox = %s;
          function place(view) {
            var tags = view[0].map(function (r) {
              var c = { root: { hidden: false }, tag: { style: {} } };
              return { id: r[0], x: r[1], y: r[2], left: r[3], x0: r[4], x1: r[5], c: c, dx: 0, sel: r[0] === view[1], py: 0, shown: false };
            });
            spread(tags, %d);
            var at = {};
            tags.forEach(function (t) { if (!t.c.root.hidden) at[t.id] = t.py; });
            return at;
          }""" % (json.dumps(self.PILLS), self.STAGE_HEIGHT)
        return run_js(source, "%s.map(place)" % json.dumps(views))

    def on_the_pills(self, y, x0, x1):
        return y + 6 > self.PILLS["y0"] and x0 < self.PILLS["x1"] and x1 > self.PILLS["x0"]

    def test_a_shown_tag_names_its_own_part(self):
        cases = [(name, part) for name, tags in self.VIEWS.items() for part in [None] + [t[0] for t in tags]]
        for (name, selected), at in zip(cases, self.spread([(self.VIEWS[name], part) for name, part in cases])):
            with self.subTest(view=name, selected=selected):
                shown = [t for t in self.VIEWS[name] if t[0] in at]
                self.assertGreaterEqual(len(shown), 7, "the crowd must thin out, not vanish")
                for part, _, y, _, x0, x1 in shown:
                    self.assertLessEqual(abs(at[part] - y), 20, part + " is far from its own dot")
                    self.assertFalse(self.on_the_pills(at[part], x0, x1), part + " is on the control pills")
                    for other, dot_x, dot_y, _, other_x0, other_x1 in shown:
                        if other == part:
                            continue
                        self.assertFalse(x0 < dot_x < x1 and abs(dot_y - at[part]) < 11, "%s is on the dot of %s" % (part, other))
                        self.assertFalse(x0 < other_x1 and other_x0 < x1 and abs(at[other] - at[part]) < 22, "%s overlaps %s" % (part, other))

    def test_the_selected_part_keeps_its_tag_at_its_own_dot(self):
        cases = [(name, tag) for name, tags in self.VIEWS.items() for tag in tags]
        for (name, (part, _, y, _, x0, x1)), at in zip(cases, self.spread([(self.VIEWS[name], tag[0]) for name, tag in cases])):
            with self.subTest(view=name, selected=part):
                self.assertEqual(at.get(part), None if self.on_the_pills(y, x0, x1) else y)

    def test_run_text_has_a_space_between_all_words(self):
        source = """
          var window = {};
          %s
          var RUN = window.PWC.RUN, kids = [];
          var box = {
            appendChild: function (k) { kids.push(k); },
            set textContent(v) { kids = []; },
            get textContent() { return kids.map(function (k) { return k.textContent; }).join(''); },
          };
          var document = {
            querySelector: function () { return box; },
            createElement: function () { return {}; },
            createTextNode: function (t) { return { textContent: t }; },
          };
          function shown(n) { renderTokens(n); return box.textContent; }
        """ % read("data.js") + "".join(js_function(self.app, name) for name in ("$", "el", "renderTokens"))
        texts, words = run_js(source, "[[0, 1, RUN.tokens.length].map(shown), [RUN.prompt].concat(RUN.tokens)]")
        self.assertEqual(texts, [words[0], " ".join(words[:2]), " ".join(words)])

    def test_a_restored_webgl_context_gets_its_background_and_reflections_back(self):
        source = """
          var on = {}, clear = null, container = {};
          var dom = { addEventListener: function (name, f) { on[name] = f; } };
          var renderer = { setClearColor: function (c) { clear = c.rgb; } };
          var scene = { environment: 'lost with the context' };
          function getComputedStyle() { return { backgroundColor: 'rgb(255, 0, 51)' }; }
          var THREE = {
            Color: function () { this.setRGB = function (r, g, b) { this.rgb = [r, g, b]; }; },
            RoomEnvironment: function () {},
            PMREMGenerator: function () {
              this.fromScene = function () { return { texture: 'built again' }; };
              this.dispose = function () {};
            },
          };
        """ + js_function(self.scene, "readStage") + js_function(self.scene, "buildReflections")
        source += re.search(r"^    dom\.addEventListener\('webglcontextrestored'.*?^    \}\);\n", self.scene, re.S | re.M).group(0)
        source += "on.webglcontextrestored();"
        self.assertEqual(run_js(source, "[clear, scene.environment]"), [[1, 0, 0.2], "built again"])

    def test_the_teacher_model_stays_above_the_read_out_imager(self):
        rest = float(re.search(r"teacher\.position\.set\(20, (\d+), -2\)", self.scene).group(1))
        imager = json.loads(re.search(r"part\('sensor', (\[.*?\])\)", self.scene).group(1))
        source = """
          function vec(x, y, z) {
            return {
              x: x, y: y, z: z,
              copy: function (v) { this.x = v.x; this.y = v.y; this.z = v.z; return this; },
              addScaledVector: function (v, s) { this.x += v.x * s; this.y += v.y * s; this.z += v.z * s; return this; },
            };
          }
          var explode = 0, rods = [], teacher = { position: vec(20, %f, -2) };
          var parts = { sensor: { position: vec(0, 0, 0), userData: { home: vec(0, 0, 0), ex: vec(%f, %f, %f) } } };
          function gap(t) { explode = t; applyExplode(); return teacher.position.y - parts.sensor.position.y; }
        """ % (rest, *imager) + js_function(self.scene, "applyExplode")
        gaps = run_js(source, "[0, 0.25, 0.5, 0.75, 1].map(gap)")
        self.assertEqual(gaps[0], rest)
        # the imager rises too; the teacher model must not end up behind it
        self.assertEqual(min(gaps), rest)

    def test_the_preview_server_answers_a_malformed_address(self):
        source = """
          var handle, http = require('http');
          http.createServer = function (f) { handle = f; return { listen: function () {} }; };
          require(%s);
          function status(url) {
            var code;
            handle({ url: url }, { writeHead: function (c) { code = c; }, end: function () {} });
            return code;
          }
        """ % json.dumps(str(ROOT / "tools" / "serve.cjs"))
        self.assertEqual(run_js(source, "['/%', '/%zz', '/'].map(status)"), [400, 400, 200])


class GlbTests(unittest.TestCase):
    def setUp(self):
        self.blob = (ROOT / "photonic-wetware-core.glb").read_bytes()

    def test_header_and_json_chunk(self):
        magic, version, length = struct.unpack_from("<4sII", self.blob, 0)
        self.assertEqual(magic, b"glTF")
        self.assertEqual(version, 2)
        self.assertEqual(length, len(self.blob))
        chunk_len, chunk_type = struct.unpack_from("<I4s", self.blob, 12)
        self.assertEqual(chunk_type, b"JSON")
        gltf = json.loads(self.blob[20:20 + chunk_len])
        self.assertEqual(gltf["asset"]["version"], "2.0")

    def test_one_node_per_part(self):
        chunk_len = struct.unpack_from("<I", self.blob, 12)[0]
        gltf = json.loads(self.blob[20:20 + chunk_len])
        names = {n.get("name") for n in gltf["nodes"]}
        for part in PARTS + ["light_paths", "PhotonicWetwareCore"]:
            self.assertIn(part, names)

    def test_model_is_true_size_in_metres(self):
        chunk_len = struct.unpack_from("<I", self.blob, 12)[0]
        gltf = json.loads(self.blob[20:20 + chunk_len])
        root = next(n for n in gltf["nodes"] if n.get("name") == "PhotonicWetwareCore")
        # millimetre geometry under a 0.001 root scale (stored as a scale or a matrix)
        scale = root.get("scale") or [root["matrix"][0], root["matrix"][5], root["matrix"][10]]
        self.assertEqual([round(v, 6) for v in scale], [0.001, 0.001, 0.001])
        spans = [a["max"][0] - a["min"][0] for a in gltf["accessors"] if "max" in a and len(a["max"]) == 3]
        self.assertTrue(any(abs(s - 46.0) < 0.01 for s in spans), "the 46 mm carrier board should be present")


if __name__ == "__main__":
    unittest.main()
