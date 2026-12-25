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

    # The part tags on a 390x844 phone, as the page measured them: the stage, the control pills, each tag's width, each dot's x and y.
    STAGE = {"clientWidth": 390, "clientHeight": 405}
    PILLS = {"x0": 16, "x1": 374, "y0": 363}
    TAG_WIDTHS = {
        "board": 102, "asic": 115, "thermal": 148, "mea": 115, "tissue": 102, "perfusion": 89, "chamber": 115, "window": 108, "ring": 115,
        "lens": 82, "dichroic": 128, "sensor": 115, "relay": 82, "crystal": 135, "laser": 115, "slm": 102, "lifesupport": 95,
    }
    VIEWS = {
        "assembled": {
            "asic": (304.5, 276.4), "mea": (223.3, 307.8), "tissue": (157.9, 278.1), "lens": (215.8, 271.7), "dichroic": (167.6, 216.7),
            "sensor": (273.8, 214.2), "crystal": (211.5, 151.4), "laser": (140.7, 180.2), "slm": (154.6, 107.9), "lifesupport": (93.1, 246.5),
        },
        "half exploded": {
            "board": (263.5, 358.3), "asic": (283.6, 304.7), "thermal": (139.0, 310.5), "mea": (217.7, 321.1), "tissue": (164.9, 288.2),
            "perfusion": (231.3, 282.7), "chamber": (184.8, 249.1), "window": (213.7, 280.4), "ring": (173.6, 243.5), "lens": (212.0, 253.8),
            "dichroic": (172.4, 201.1), "sensor": (278.3, 201.9), "relay": (216.8, 168.6), "crystal": (208.6, 124.7), "laser": (133.3, 148.5),
            "slm": (161.4, 75.3), "lifesupport": (85.1, 284.5),
        },
        "half exploded, turned round": {
            "board": (202.2, 232.7), "asic": (131.7, 257.0), "thermal": (246.4, 305.0), "mea": (206.7, 254.7), "tissue": (225.2, 277.8),
            "perfusion": (167.0, 259.4), "chamber": (175.7, 284.3), "window": (210.8, 223.3), "ring": (204.5, 256.5), "lens": (209.0, 207.0),
            "dichroic": (218.8, 201.7), "sensor": (163.4, 146.5), "relay": (185.8, 157.1), "crystal": (205.3, 108.3), "laser": (225.6, 201.7),
            "slm": (230.8, 87.9), "lifesupport": (291.6, 305.7),
        },
    }

    def setUp(self):
        self.app = read("app.js")
        self.html = read("index.html")
        self.scene = read("scene.js")

    def drawn_tags(self, cases):
        """Run app.js's placeLabels() on (view, selected part) pairs. Gives, per pair, where each shown tag is drawn: from x, to x, middle y."""
        # where the style sheet puts a tag: this far to the right of its dot, or to the left of it with the class "left"
        right = re.search(r"\.callout \.tag \{[^}]*\bleft: (\d+)px", self.html).group(1)
        left = re.search(r"\.callout\.left \.tag \{[^}]*\bright: (\d+)px", self.html).group(1)
        source = re.search(r"^  var TAG_LEAD = \d+;", self.app, re.M).group(0)
        source += "".join(js_function(self.app, name) for name in ("setHidden", "placeLabels", "settle", "spread", "covers"))
        source += """
          var hasScene = true, projected = [], headBox = {}, callouts, state, api;
          var stageEl = %s, ctlBox = %s, widths = %s;
          function moved(e) { return e.style.transform.match(/-?[\\d.]+/g).map(Number); }
          function draw(dots, selected) {
            var ids = Object.keys(dots), drawn = {};
            state = { labels: true, selected: selected };
            api = { projectAnchors: function () {
              return ids.map(function (id) { return { id: id, x: dots[id][0], y: dots[id][1], side: 1, quiet: false, on: true }; });
            } };
            callouts = {};
            ids.forEach(function (id) {
              var c = callouts[id] = { tag: { style: {}, offsetWidth: widths[id] }, w: 0 };
              c.root = { hidden: true, style: {}, classList: { toggle: function (name, on) { c[name] = on; } } };
            });
            placeLabels();
            ids.forEach(function (id) {
              var c = callouts[id];
              if (c.root.hidden) return;
              var dot = moved(c.root), by = moved(c.tag), x0 = dot[0] + by[0] + (c.left ? -%s - widths[id] : %s);
              drawn[id] = [x0, x0 + widths[id], dot[1] + by[1]];
            });
            return drawn;
          }""" % (json.dumps(self.STAGE), json.dumps(self.PILLS), json.dumps(self.TAG_WIDTHS), left, right)
        pairs = [(self.VIEWS[view], part) for view, part in cases]
        return run_js(source, "%s.map(function (p) { return draw(p[0], p[1]); })" % json.dumps(pairs))

    def test_a_shown_tag_names_its_own_part(self):
        cases = [(view, part) for view, dots in self.VIEWS.items() for part in [None, *dots]]
        for (view, selected), tags in zip(cases, self.drawn_tags(cases)):
            dots = self.VIEWS[view]
            with self.subTest(view=view, selected=selected):
                self.assertGreaterEqual(len(tags), 7, "the crowd must thin out, not vanish")
                for part, (x0, x1, y) in tags.items():
                    self.assertLessEqual(abs(y - dots[part][1]), 20.1, part + " is far from its own dot")
                    self.assertTrue(x0 > 0 and x1 < self.STAGE["clientWidth"], part + " is cut off at the edge of the stage")
                    on_pills = y + 6 > self.PILLS["y0"] and x0 < self.PILLS["x1"] and x1 > self.PILLS["x0"]
                    self.assertFalse(on_pills, part + " is on the control pills")
                    for other, (other_x0, other_x1, other_y) in tags.items():
                        if other == part:
                            continue
                        dot_x, dot_y = dots[other]
                        self.assertFalse(x0 < dot_x < x1 and abs(dot_y - y) < 11, "%s is on the dot of %s" % (part, other))
                        self.assertFalse(x0 < other_x1 and other_x0 < x1 and abs(other_y - y) < 22, "%s overlaps %s" % (part, other))

    def test_the_selected_part_keeps_its_tag_at_its_own_dot(self):
        cases = [(view, part) for view, dots in self.VIEWS.items() for part in dots]
        for (view, part), tags in zip(cases, self.drawn_tags(cases)):
            with self.subTest(view=view, selected=part):
                if (view, part) == ("half exploded", "board"):
                    self.assertNotIn(part, tags)  # it would lie on the control pills
                else:
                    self.assertIn(part, tags)
                    self.assertEqual(tags[part][2], self.VIEWS[view][part][1])

    def test_run_text_has_a_space_between_all_words(self):
        source = """
          var window = {};
          %s
          var D = window.PWC, RUN = D.RUN, T = {}, runBtns = [], scrub = element(), scrubbing = false, lastClock, lastValueText, capPage;
          RUN.steps.forEach(function (s) { T[s.id] = [s.t0, s.t1]; });
          var state = { tab: 'run', selected: null }, page, found = {};
          var api = { pageCount: 9, getPage: function () { return page; }, setSelected: function () {} };
          function element() {
            var kids = [];
            return {
              setAttribute: function () {},
              appendChild: function (k) { kids.push(k); },
              set textContent(t) { kids = [{ textContent: t }]; },
              get textContent() { return kids.map(function (k) { return k.textContent; }).join(''); },
            };
          }
          var document = {
            querySelector: function (s) { return found[s] || (found[s] = element()); },
            createElement: element,
            createTextNode: function (t) { return { textContent: t }; },
          };
          // the text on the Run tab while this memory page is read, t seconds into the cycle
          function shown(p, t) { page = p; state.t = t; syncRunUI(); return $('#tokens').textContent; }
        """ % read("data.js") + "".join(js_function(self.app, name) for name in ("$", "el", "applyFocus", "renderTokens", "syncRunUI"))
        texts, words = run_js(source, """[
          [shown(0, 0), shown(0, RUN.period - 0.1), shown(RUN.tokens.length - 1, RUN.period - 0.1)],
          [RUN.prompt].concat(RUN.tokens)
        ]""")
        # the full stop must not start a line, so the space before it is a no-break one
        self.assertEqual(texts, [words[0], " ".join(words[:2]), " ".join(words).replace(" .", "\u00a0.")])
        # the style sheet draws these spaces half a character wide
        self.assertRegex(self.html, r"\.tokens \{[^}]*\bword-spacing: -\.5ch;")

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
            var code, ended = false;
            handle({ url: url }, { writeHead: function (c) { code = c; }, end: function () { ended = true; } });
            return ended ? code : 'no end';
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
