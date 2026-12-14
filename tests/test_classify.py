"""Tests for scripts/migration/classify.py: canvas provenance (RAW / OLD-STD / NEW-STD) and scale state (SCALED / UNSCALED)."""

import classify
import pytest
from helpers import art, blank, canvas_size, era, main, scaled, small_configs

VIEW = "Football/T/Helmets Front"


def row(n, where, content, how, flag="") -> str:
    """One count line, formatted as classify prints it."""
    return f"   {n:>4}  {where:<9} content {content:<12} {how}{flag}"


def test_near_uses_tolerance():
    """near() accepts sizes up to TOL apart on each axis, and no further."""
    assert classify.near((100, 100), (100 + classify.TOL, 100 - classify.TOL))
    assert not classify.near((100, 100), (100 + classify.TOL + 1, 100))


def test_classifies_the_canvas_a_file_sits_on(assets, cfg, monkeypatch):
    """Each file is labelled by the canvas it sits on: the current one, a previous one, or none at all."""
    cv = canvas_size(cfg, "football_helmet_face")
    old = classify.WAS["football_helmet_face"]
    a = tuple(era(cfg, "football-helmet-front", "A")["size"])
    b = tuple(era(cfg, "football-helmet-front", "B")["size"])
    d = assets / VIEW
    art(d / "new" / "h.png", cv, b)
    art(d / "new" / "h2.png", cv, b)
    art(d / "old" / "h.png", old, a)
    art(d / "raw" / "h.png", a)
    art(d / "odd" / "h.png", (100, 100), (50, 50))
    blank(d / "blank" / "h.png", (20, 20))
    art(d / "x" / ".hidden.png", cv, b)
    out = main(monkeypatch, classify, "Football")
    assert f"\nFootball  T / Helmets Front\n{row(2, 'NEW-STD', f'{b[0]}x{b[1]}', 'era B, no correction')}\n" in out
    assert row(1, "OLD-STD", f"{a[0]}x{a[1]}", "era A, no correction") in out
    assert row(1, "RAW", f"{a[0]}x{a[1]}", "era A, no correction") in out
    assert row(1, "? 100x100", "50x50", "NO ERA MATCH") in out
    assert row(1, "? 20x20", "0x0", "NO ERA MATCH") in out
    assert len([ln for ln in out.splitlines() if ln.startswith("   ")]) == 5


def test_flags_scale_state_against_a_scaled_profile(assets, cfg, monkeypatch):
    """In the helmet profiles — the only eras still carrying a scale — content reads SCALED or UNSCALED."""
    cv = canvas_size(cfg, "football_helmet_profile")
    a = era(cfg, "football-helmet-left", "A")
    post = scaled(a)
    d = assets / "Football/T/Helmets Left"
    art(d / "std" / "h.png", cv, post)
    art(d / "raw" / "h.png", tuple(a["size"]))
    out = main(monkeypatch, classify, "Football")
    assert row(1, "NEW-STD", f"{post[0]}x{post[1]}", "SCALED (era A)", "  <-- CANNOT RE-PAD") in out
    assert row(1, "RAW", f"{a['size'][0]}x{a['size'][1]}", f"UNSCALED (era A, needs x{a['scale']})") in out


def test_era_canvas_counts_as_new(assets, cfg, monkeypatch):
    """A file on an era's own canvas (soccer long sleeve) is NEW-STD, one on that canvas's old size OLD-STD."""
    ls = canvas_size(cfg, "soccer_jersey_ls")
    art(assets / "Soccer/MSU/Jerseys Front/k/j.png", ls, (10, 10))
    art(assets / "Soccer/MSU/Jerseys Front/o/j.png", classify.WAS["soccer_jersey_ls"], (11, 11))
    art(assets / "Soccer/MSU/Jerseys Front/r/j.png", (12, 12))
    out = main(monkeypatch, classify, "Soccer")
    assert row(1, "NEW-STD", "10x10", "NO ERA MATCH") in out
    assert row(1, "OLD-STD", "11x11", "NO ERA MATCH") in out
    assert row(1, "RAW", "12x12", "NO ERA MATCH") in out


def test_skips_paths_it_cannot_place(assets, monkeypatch):
    """Files with no slot directory, no known sport, or no assigned canvas are ignored."""
    art(assets / "Football/T/Loose/x.png", (5, 5))
    art(assets / "Curling/T/Jerseys Front/x.png", (5, 5))
    art(assets / "Football/T/Helmets Side/x.png", (5, 5))
    assert main(monkeypatch, classify).strip() == ""


def test_sport_flag_supplies_missing_sport(assets, cfg, monkeypatch):
    """--sport classifies temp/{Team}/{View} trees that carry no sport segment, and without it they're skipped."""
    b = era(cfg, "football-helmet-front", "B")["size"]
    art(assets / "temp/T/Helmets Front/x/h.png", b)
    assert main(monkeypatch, classify, "temp").strip() == ""
    out = main(monkeypatch, classify, "temp", "--sport", "Football")
    assert "\ntemp  T / Helmets Front\n" in out
    assert row(1, "RAW", f"{b[0]}x{b[1]}", "era B, no correction") in out


def test_finds_root_from_a_subdirectory(project, assets, cfg, monkeypatch):
    """Run from below the project root, classify still finds the config and resolves targets from the root."""
    b = era(cfg, "football-helmet-front", "B")["size"]
    art(assets / VIEW / "x/h.png", b)
    sub = project / "deep" / "er"
    sub.mkdir(parents=True)
    monkeypatch.chdir(sub)
    out = main(monkeypatch, classify, "Football")
    assert row(1, "RAW", f"{b[0]}x{b[1]}", "era B, no correction") in out


@pytest.mark.parametrize("args", [(), (".",)])
def test_default_target_is_the_whole_artwork_root(assets, cfg, monkeypatch, args):
    """With no path, or '.', the whole artwork root (assets/) is classified."""
    b = era(cfg, "football-helmet-front", "B")["size"]
    art(assets / VIEW / "x/h.png", b)
    assert "\n.  T / Helmets Front\n" in main(monkeypatch, classify, *args)


def test_fill_canvas_cannot_tell_source_from_output(assets, cfg, monkeypatch):
    """Raw source on a `fills: fill` canvas (canvas = content) is FILL, not NEW-STD; the content signal still applies."""
    sleeve = canvas_size(cfg, "football_jersey_sleeve")
    art(assets / "Football/T/Jerseys Left/x/s.png", sleeve)
    art(assets / "Venues/Football/T/Fields Full/2020/f.png", canvas_size(cfg, "football_field_full"), (10, 10))
    out = main(monkeypatch, classify, "Football", "Venues")
    assert row(1, "FILL", f"{sleeve[0]}x{sleeve[1]}", "era all, no correction") in out
    assert row(1, "FILL", "10x10", "NO ERA MATCH") in out
    assert "NEW-STD" not in out


def test_era_match_is_the_closest_within_tolerance(assets, cfg, monkeypatch):
    """Content within tolerance of two eras matches the nearer one (jersey back D 1414 over E 1406), not the last listed."""
    d = era(cfg, "football-jersey-back", "D")["size"]
    e = era(cfg, "football-jersey-back", "E")["size"]
    content = (d[0] - 3, d[1])
    assert abs(content[0] - e[0]) <= cfg["tolerance"]
    art(assets / "Football/T/Jerseys Back/x/j.png", content)
    out = main(monkeypatch, classify, "Football")
    assert row(1, "RAW", f"{content[0]}x{content[1]}", "era D, no correction") in out


def test_era_tolerance_comes_from_config(project, assets, monkeypatch):
    """Era matching uses the config's `tolerance`, not a constant: 3px off fails at tolerance 1."""
    cfg = small_configs(project, lambda c: c.update(tolerance=1))
    b = era(cfg, "football-helmet-front", "B")["size"]
    art(assets / VIEW / "x/h.png", (b[0] + 3, b[1]))
    out = main(monkeypatch, classify, "Football")
    assert row(1, "RAW", f"{b[0] + 3}x{b[1]}", "NO ERA MATCH") in out


def test_std_sibling_reads_as_its_slot_and_viewpoint(assets, cfg, monkeypatch):
    """A "… STD" folder is parsed as `pad` parses it: Helmets Front STD is the helmet front, not a viewpoint "std"."""
    b = era(cfg, "football-helmet-front", "B")["size"]
    art(assets / f"{VIEW} STD" / "x" / "h.png", canvas_size(cfg, "football_helmet_face"), b)
    out = main(monkeypatch, classify, "Football")
    assert "\nFootball  T / Helmets Front STD\n" in out
    assert row(1, "NEW-STD", f"{b[0]}x{b[1]}", "era B, no correction") in out


def test_root_flag_from_outside_the_project(project, assets, cfg, tmp_path, monkeypatch):
    """--root classifies a project from anywhere; without it, outside a project, classify exits."""
    b = era(cfg, "football-helmet-front", "B")["size"]
    art(assets / VIEW / "x/h.png", b)
    monkeypatch.chdir(tmp_path)
    assert "T / Helmets Front" in main(monkeypatch, classify, "Football", "--root", str(project))
    with pytest.raises(SystemExit, match="No configs/canvas_definitions.yaml"):
        main(monkeypatch, classify, "Football")
