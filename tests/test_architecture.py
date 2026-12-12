import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPTS = Path(__file__).resolve().parents[1] / "skills/repo-architecture-flow/scripts"


class Architecture(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def invoke(self, script, *args, expected=0):
        proc = subprocess.run([sys.executable, "-B", SCRIPTS / script, *args],
                              cwd=self.root, capture_output=True, encoding="utf-8")
        self.assertEqual(proc.returncode, expected, proc.stdout + proc.stderr)
        return proc.stdout

    def test_scan(self):
        (self.root / "app.py").write_text(
            'class PricingEngine:\n    requests.get(url, headers={"Authorization": "Bearer FAKE"})\n'
            '    requests.post(url, json={"token": "FAKE"})\n    OpenAI(api_key="FAKE")\n', encoding="utf-8")
        (self.root / "db.json").write_text('{"url":"db://user:FAKE@server"}')
        (self.root / "secret.json").write_text('{"url":"FAKE"}')
        (self.root / "test_mock.py").write_text("class MockEngine: pass")
        output = self.invoke("collect_architecture_facts.py", "--json", "--max-items", "2")
        self.assertNotIn("FAKE", output)
        data = json.loads(output)
        self.assertEqual(data["stats"]["files_read"], 2)
        self.assertEqual(data["stats"]["sensitive_files"], 1)
        self.assertIn("PricingEngine", output)
        self.assertEqual(sum(data["truncated"].values()), 1)
        self.assertEqual(output.count("[REDACTED]"), 3)
        self.invoke("collect_architecture_facts.py", "--source-root", "absent", expected=1)

    def diagrams(self):
        nodes, edges, shapes, paths = [], [], [], []
        for i, label in enumerate(("Gateway", "Api", "查询", "Cache")):
            nodes.append(f'<mxCell id="n{i}" vertex="1" parent="1" value="{label}">'
                         f'<mxGeometry y="{i*80}" width="120" height="40"/></mxCell>')
            shapes.append(f'<g data-node="n{i}"><text y="{i*80+20}">{label}</text></g>')
            if i:
                edges.append(f'<mxCell id="e{i}" source="n{i-1}" target="n{i}" edge="1" '
                             'parent="1" style="edgeStyle=orthogonalEdgeStyle;"/>')
                paths.append(f'<path data-source="n{i-1}" data-target="n{i}" d="M60 {i*80-40} v40"/>')
        svg = '<svg viewBox="0 0 120 320">' + "".join(paths + shapes) + '</svg>'
        draw = ('<mxfile><diagram><mxGraphModel><root><mxCell id="0"/><mxCell id="1" parent="0"/>'
                + "".join(edges + nodes) + '</root></mxGraphModel></diagram></mxfile>')
        return svg, draw

    def check(self, svg, draw, expected=1, strict=True):
        (self.root / "a.svg").write_text(svg, encoding="utf-8")
        (self.root / "b.drawio").write_text(draw, encoding="utf-8")
        return self.invoke("validate_diagram.py", "--svg", "a.svg", "--drawio", "b.drawio",
                           *(["--strict"] if strict else []), expected=expected)

    def test_consistency(self):
        svg, draw = self.diagrams()
        self.check(svg, draw, 0)
        self.assertIn("Label mismatch", self.check(svg.replace("Cache", "Other"), draw, strict=False))
        self.assertIn("edge mismatch", self.check(svg.replace('data-target="n2"', 'data-target="n3"'), draw))
        self.assertIn("Duplicate", self.check(svg, draw.replace('id="n3"', 'id="n2"')))
        self.assertIn("endpoint", self.check(svg, draw.replace('target="n3"', 'target="absent"')))
        self.assertIn("overlap", self.check(svg, draw.replace('y="80"', 'y="0"')))
        self.assertIn("parse error", self.check("<svg>", draw))

    def test_crossing_warning(self):
        svg, draw = self.diagrams()
        svg = svg.replace('data-target="n1"', 'data-target="n2"')
        draw = draw.replace('target="n1"', 'target="n2"')
        self.assertIn("may cross", self.check(svg, draw, 0, strict=False))
        self.assertIn("Strict mode", self.check(svg, draw))
