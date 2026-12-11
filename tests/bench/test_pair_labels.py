"""Acceptance test for co-change pair labels, R-023 (M6.7)."""
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def run_pairs(args):
    return subprocess.run([sys.executable, str(ROOT / "bench" / "pair_labels.py")] + args,
                          capture_output=True, text=True, check=False)


def population(rows):
    """Rows: (path_a, path_b, count, weight, linked) — linked means a direct IMPORTS edge."""
    return {"pairs": [{"a": a, "b": b, "count": c, "weight": w, "linked": linked}
                      for a, b, c, w, linked in rows]}


def test_population_and_sample_rules(tmp_path):
    """count<3, non-python and linked pairs are excluded; sample sorted by weight desc
    then path pair; the first 30 are taken from a larger population."""
    rows = []
    for i in range(35):
        rows.append((f"pkg/m{i:02d}.py", f"pkg/n{i:02d}.py", 5, 0.9 - i * 0.01, False))
    rows.append(("pkg/x.py", "pkg/y.py", 2, 1.0, False))       # count below 3: excluded
    rows.append(("pkg/x.py", "docs/y.md", 9, 1.0, False))       # non-python: excluded
    rows.append(("pkg/l1.py", "pkg/l2.py", 9, 1.0, True))       # direct IMPORTS link: excluded
    fixture = tmp_path / "pop.json"
    fixture.write_text(json.dumps(population(rows)))
    labels = tmp_path / "labels.csv"
    labels.write_text("a,b,count,weight,link_ab,link_ba,label,note\n")
    out = tmp_path / "report.txt"
    ev = tmp_path / "ev.txt"
    proc = run_pairs(["--population-fixture", str(fixture), "--labels", str(labels),
                      "--out", str(out), "--evidence", str(ev)])
    assert proc.returncode == 0, proc.stderr
    text = out.read_text()
    report = json.loads(text)
    assert report["population"] == 35
    sample = report["sample"]
    assert len(sample) == 30
    assert sample[0]["a"] == "pkg/m00.py"
    weights = [p["weight"] for p in sample]
    assert weights == sorted(weights, reverse=True)
    assert report["disposition"] == "PASS"
    assert all(p["count"] >= 3 for p in sample)
    assert not any(p["a"] == "pkg/l1.py" for p in sample)


def test_sorting_tiebreak_by_path_pair(tmp_path):
    rows = [("pkg/z.py", "pkg/a.py", 4, 0.5, False),
            ("pkg/b.py", "pkg/c.py", 4, 0.5, False)]
    rows += [(f"pkg/f{i}.py", f"pkg/g{i}.py", 4, 0.4, False) for i in range(29)]
    fixture = tmp_path / "pop.json"
    fixture.write_text(json.dumps(population(rows)))
    out = tmp_path / "report.txt"
    proc = run_pairs(["--population-fixture", str(fixture), "--labels", str(tmp_path / "l.csv"),
                      "--out", str(out), "--evidence", str(tmp_path / "ev.txt")])
    assert proc.returncode == 0, proc.stderr
    report = json.loads(out.read_text())
    # weight ties break by path pair with the lexicographically smaller path first
    first = report["sample"][0]
    assert (first["a"], first["b"]) == ("pkg/a.py", "pkg/z.py")


def test_adverse_below_30(tmp_path):
    rows = [(f"pkg/m{i}.py", f"pkg/n{i}.py", 5, 0.5, False) for i in range(29)]
    fixture = tmp_path / "pop.json"
    fixture.write_text(json.dumps(population(rows)))
    out = tmp_path / "report.txt"
    ev = tmp_path / "ev.txt"
    proc = run_pairs(["--population-fixture", str(fixture), "--labels", str(tmp_path / "l.csv"),
                      "--out", str(out), "--evidence", str(ev)])
    assert proc.returncode == 0, proc.stderr
    report = json.loads(out.read_text())
    assert report["population"] == 29
    assert report["disposition"] == "ADVERSE"
    assert len(report["sample"]) == 0  # the sample is not shrunk
    assert "ADVERSE" in ev.read_text()


def test_label_file_hash_in_report(tmp_path):
    rows = [(f"pkg/m{i}.py", f"pkg/n{i}.py", 5, 0.5, False) for i in range(31)]
    fixture = tmp_path / "pop.json"
    fixture.write_text(json.dumps(population(rows)))
    labels = tmp_path / "labels.csv"
    labels.write_text("a,b,count,weight,link_ab,link_ba,label,note\n")
    out = tmp_path / "report.txt"
    proc = run_pairs(["--population-fixture", str(fixture), "--labels", str(labels),
                      "--out", str(out), "--evidence", str(tmp_path / "ev.txt")])
    assert proc.returncode == 0, proc.stderr
    report = json.loads(out.read_text())
    import hashlib
    want = hashlib.sha256(labels.read_bytes()).hexdigest()
    assert report["labels_sha256"] == want
