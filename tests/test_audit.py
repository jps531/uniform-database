"""Tests for scripts/migration/audit.py: every check against small inventories on the real configs, and the real inventory."""

import audit
import inventory
import pytest
import yaml
from common import era_size, load_config, load_teams
from helpers import REPO, era, main
from standardize import placement

T = "Testers"
JF = f"Football/{T}/Jerseys Front/2020 Maroon/2020 Maroon 7.png"
JB = f"Football/{T}/Jerseys Back/2020 Maroon/2020 Maroon 7.png"
JI = f"Football/{T}/Jerseys Icon/2020 Maroon/2020 Maroon.png"
HF = f"Football/{T}/Helmets Front/2020 Maroon/2020 Maroon Speedflex.png"
HI = f"Football/{T}/Helmets Icon/2020 Maroon/2020 Maroon.png"
HL = f"Football/{T}/Helmets Left/2020 Maroon/2020 Maroon Speedflex.png"
ML = "Marks/" + HL
HAT = "Marks/Baseball/Rivals/Hats Front/Camo/Camo.png"
VJ = f"Volleyball/{T}/Jerseys Front/2020 White/2020 White.png"
FULL = f"Venues/Football/{T}/Fields Full/2020/2020 1.png"
CROP = f"Venues/Football/{T}/Fields Cropped/2020/2020 1.png"
BFULL = f"Venues/Baseball/{T}/Fields Full/2020.png"
BCROP = f"Venues/Baseball/{T}/Fields Cropped/2020.png"
HL_MARK = f"Football/{T}/Helmets Left/.generated"
CROP_MARK = f"Venues/Football/{T}/Fields Cropped/.generated"
BCROP_MARK = f"Venues/Baseball/{T}/Fields Cropped/.generated"


# The synthetic teams these tests draw, added to the real registry.
TEST_TEAMS = {"Testers": None, "Rivals": None}


def registry() -> dict:
    """The real team registry plus the synthetic teams."""
    teams = load_teams(REPO)
    teams.update({t: {"aliases": [], "mshs": False, "engine": True} for t in TEST_TEAMS})
    return teams


@pytest.fixture(autouse=True)
def project_registry(request):
    """In a test with a throwaway project, add the synthetic teams to the project's copy of configs/teams.yaml."""
    if "project" not in request.fixturenames:
        return
    path = request.getfixturevalue("project") / "configs" / "teams.yaml"
    data = yaml.safe_load(path.read_text())
    data["teams"].update(TEST_TEAMS)
    path.write_text(yaml.safe_dump(data, allow_unicode=True))


def png(cfg: dict, path: str, key: str, era_name: str, native: bool = False, **kw) -> dict:
    """An inventory row for a PNG that fits era `era_name` of profile `key` exactly: on its canvas, at its anchor."""
    e = era(cfg, key, era_name)
    w, h = era_size(e, post_scale=not native)
    sport, slot, vp = key.split("-")
    c = cfg["canvases"][e.get("canvas") or cfg["assignments"][sport][slot][vp]]
    if native:
        cw, ch, x, y = w, h, 0, 0
    elif c["fills"] == "pad":
        cw, ch = c["width"], c["height"]
        x, y = placement("top-center", e, cw, ch, w, h)
    else:
        cw, ch, x, y = c["width"], c["height"], 0, 0
    row = dict.fromkeys(inventory.COLUMNS, "")
    row.update(path=path, kind="png", bytes="10", sha256="0" * 16, width=str(cw), height=str(ch), mode="RGBA")
    row.update(dpi="300x300", content_w=str(w), content_h=str(h), content_x=str(x), content_y=str(y), era=era_name)
    row.update({k: str(v) for k, v in kw.items()})
    return row


def other(path: str, kind: str, **kw) -> dict:
    """An inventory row for a file that is not a PNG (marker, hidden, …)."""
    row = dict.fromkeys(inventory.COLUMNS, "")
    row.update(path=path, kind=kind, **kw)
    return row


@pytest.fixture
def clean(cfg) -> list:
    """Rows for a small inventory that passes every check."""
    return [
        png(cfg, JF, "football-jersey-front", "D"),
        png(cfg, JB, "football-jersey-back", "D"),
        png(cfg, JI, "football-jersey-icon", "all"),
        png(cfg, HF, "football-helmet-front", "F"),
        png(cfg, HI, "football-helmet-icon", "all"),
        png(cfg, HL, "football-helmet-left", "F"),
        other(HL_MARK, "marker"),
        png(cfg, ML, "football-helmet-left", "F", native=True),
        png(cfg, HAT, "baseball-hat-front", "modern"),
        png(cfg, VJ, "volleyball-jersey-front", "ls"),
        png(cfg, FULL, "football-field-full", "all"),
        png(cfg, CROP, "football-field-cropped", "all"),
        other(CROP_MARK, "marker"),
        png(cfg, BFULL, "baseball-field-full", "all"),
        png(cfg, BCROP, "baseball-field-cropped", "all"),
        other(BCROP_MARK, "marker"),
        other("temp/Anything/x.png", "png", width="1", height="1", dpi="72x72", content_w="1", content_h="1"),
        other("temp/._x.png", "appledouble"),
    ]


def run(rows: list) -> list:
    """The audit's findings for `rows` against the real configs, as (check, path, detail) tuples."""
    return [(f.check, f.path, f.detail) for f in audit.audit(rows, REPO, load_config(REPO), registry())]


def checks(rows: list) -> set:
    """The set of (check, path) pairs the audit reports for `rows`."""
    return {(c, p) for c, p, _ in run(rows)}


def replace(rows: list, path: str, row) -> list:
    """`rows` with the row at `path` replaced by `row` (dropped when `row` is None)."""
    return [row if r["path"] == path else r for r in rows if r["path"] != path or row is not None]


def write(project, rows: list, name: str = "assets/inventory.tsv"):
    """Write `rows` as an inventory under the project, escaping cells as inventory.py does; returns its path."""
    path = project / name
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [inventory.HEADER] + ["\t".join(inventory.clean(r[c]) for c in inventory.COLUMNS) for r in rows]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


# ---------------------------------------------------------------- clean


def test_clean_inventory_has_no_findings(clean):
    """A consistent inventory, temp/ junk included, gives no findings at all."""
    assert run(clean) == []


def test_main_clean_exits_zero(project, clean, monkeypatch):
    """main() on a clean inventory prints only the totals line and exits 0."""
    write(project, clean)
    assert main(monkeypatch, audit).strip() == "0 errors, 0 warnings"


# ---------------------------------------------------------------- errors


def test_no_era(cfg, clean):
    """Content matching no era, blank content, and a PNG with no profile are era errors."""
    rows = replace(clean, JF, png(cfg, JF, "football-jersey-front", "D", content_w=1000, era="none"))
    rows = replace(rows, JB, png(cfg, JB, "football-jersey-back", "D", content_w="blank", content_h="", era="none"))
    odd = f"Football/{T}/Jerseys Side/2020 Maroon/2020 Maroon.png"
    rows += [
        png(cfg, odd, "football-jersey-front", "D", era=""),
        png(cfg, "Stray/x.png", "football-jersey-front", "D", era=""),
    ]
    found = run(rows)
    assert ("era", JF, "content 1000x2039 matches no era of football-jersey-front (post-scale)") in found
    assert ("era", JB, "fully transparent") in found
    assert ("era", odd, "no profile for this path (football-jersey-side)") in found
    assert ("era", "Stray/x.png", "PNG outside every artwork tree (no profile)") in found


def test_unrecognised_viewpoint_folder(cfg, clean):
    """A viewpoint folder whose first word is no slot has no profile."""
    odd = f"Football/{T}/Gloves Left/2020 Maroon/2020 Maroon.png"
    found = run([*clean, png(cfg, odd, "football-jersey-front", "D", era="")])
    assert ("era", odd, "no profile for this path (unrecognised viewpoint folder)") in found


def test_native_marks_match_pre_scale(cfg, clean):
    """A Marks helmet at post-scale size matches no era: marks are native."""
    rows = replace(clean, ML, png(cfg, ML, "football-helmet-left", "F", era="none"))
    assert ("era", ML) in checks(rows)


def test_not_on_canvas(cfg, clean):
    """A file on the slot canvas when its era has its own, and one on the wrong fill canvas, are canvas errors."""
    rows = replace(clean, VJ, png(cfg, VJ, "volleyball-jersey-front", "ls", width=2266, height=2743))
    rows = replace(rows, JI, png(cfg, JI, "football-jersey-icon", "all", width=751))
    found = run(rows)
    assert ("canvas", VJ, "2266x2743, expected 2787x2984 (era ls)") in found
    assert ("canvas", JI) in {(c, p) for c, p, _ in found}


def test_no_canvas_assigned(project, clean, monkeypatch):
    """A profile with no canvas assigned to its viewpoint is a canvas error."""
    cfg = load_config(project)
    del cfg["assignments"]["football"]["jersey"]["front"]
    found = {(f.check, f.path, f.detail) for f in audit.audit(clean, project, cfg)}
    assert ("canvas", JF, "football-jersey-front has no canvas assigned") in found


def test_dpi(cfg, clean):
    """A PNG not tagged 300x300 is a dpi error."""
    rows = replace(clean, JF, png(cfg, JF, "football-jersey-front", "D", dpi="untagged"))
    assert run(rows) == [("dpi", JF, "dpi untagged")]


def test_kinds(clean):
    """Placeholders, AppleDouble files and unreadable PNGs anywhere, and hidden or other files in a tree, are errors."""
    rows = [
        *clean,
        other(f"Football/{T}/Jerseys Front/2020 Maroon/.x.png.icloud", "icloud-evicted"),
        other(f"Football/{T}/._x.png", "appledouble"),
        other(f"Football/{T}/broken.png", "error", width="OSError: bad"),
        other(f"Football/{T}/.hidden", "hidden"),
        other(f"Football/{T}/notes.txt", "other"),
        other(f"Football/{T}/odd.png", "mystery"),
    ]
    found = run(rows)
    assert ("kinds", f"Football/{T}/broken.png", "would not open: OSError: bad") in found
    assert ("kinds", f"Football/{T}/._x.png", "appledouble") in found
    assert {p for c, p, _ in found if c == "kinds"} == {r["path"] for r in rows[len(clean) :]}


def test_helmet_provenance(cfg, clean):
    """A generated helmet without its Marks source, and a tracked team's Marks helmet without a copy, are errors."""
    lone = f"Football/{T}/Helmets Left/2021 White/2021 White Speedflex.png"
    mark = f"Marks/Football/{T}/Helmets Left/2022 Gray/2022 Gray Speedflex.png"
    untracked = "Marks/Football/Rivals/Helmets Left/2022 Gray/2022 Gray Speedflex.png"
    rows = [
        *clean,
        png(cfg, lone, "football-helmet-left", "F"),
        png(cfg, mark, "football-helmet-left", "F", native=True),
        png(cfg, untracked, "football-helmet-left", "F", native=True),
    ]
    found = checks(rows)
    assert ("provenance", lone) in found and ("provenance", mark) in found
    assert ("provenance", untracked) not in found


def test_venue_provenance(cfg, clean):
    """A source view without its derived copy, and a derived view without its source, are errors."""
    rows = replace(clean, CROP, None)
    rows = replace(rows, BFULL, None)
    found = run(rows)
    assert ("provenance", FULL, f"source with no derived copy {CROP!r}") in found
    assert ("provenance", BCROP, f"derived view with no source {BFULL!r}") in found


def test_markers(cfg, clean):
    """A generated folder without a marker, and a marker in an authored folder, are errors; an empty generated folder may hold one."""
    rows = replace(clean, HL_MARK, None)
    rows += [
        other(f"Football/{T}/Jerseys Front/.generated", "marker"),
        other(f"Football/{T}/Helmets Right/.generated", "marker"),
        other(f"Football/{T}/Helmets Right/2020 Maroon/.generated", "marker"),
        other(".generated", "marker"),
        other(f"Football/{T}/Gloves Left/.generated", "marker"),
    ]
    found = run(rows)
    assert ("provenance", f"Football/{T}/Helmets Left", "generated folder with no .generated marker") in found
    bad = {p for c, p, d in found if c == "provenance" and d.startswith("marker")}
    assert bad == {
        f"Football/{T}/Jerseys Front/.generated",
        f"Football/{T}/Helmets Right/2020 Maroon/.generated",
        f"Football/{T}/Gloves Left/.generated",
        ".generated",
    }


def test_marker_in_odd_folder_name(clean):
    """A marker in a non-canonical copy of a generated folder ("Helmets Left STD") is not allowed."""
    m = f"Football/{T}/Helmets Left STD/.generated"
    assert ("provenance", m) in checks([*clean, other(m, "marker")])


def test_naming(cfg, clean):
    """Wrong file prefix, yearless element, non-canonical viewpoint folder and unexpected depth are naming errors."""
    prefix = f"Football/{T}/Jerseys Front/2020 Maroon/2020 Maroonish.png"
    yearless = f"Football/{T}/Jerseys Front/Maroon/Maroon.png"
    std = f"Football/{T}/Jerseys Front STD/2020 Maroon/2020 Maroon.png"
    deep = f"Football/{T}/Jerseys Front/2020 Maroon/old/2020 Maroon.png"
    flat = f"Football/{T}/Jerseys Front/2020 Maroon.png"
    rows = [*clean, *(png(cfg, p, "football-jersey-front", "D") for p in (prefix, yearless, std, deep, flat))]
    found = run(rows)
    assert ("naming", prefix, "file name does not start with its element folder '2020 Maroon'") in found
    assert ("naming", yearless, "element 'Maroon' does not start with a 4-digit year") in found
    assert ("naming", std, "viewpoint folder is not named 'Jerseys Front'") in found
    assert ("naming", deep, "unexpected depth") in found and ("naming", flat, "unexpected depth") in found


def test_form_in_element_folder(cfg, clean):
    """A form token in an element folder is a naming error, in a Marks tree and a sport tree alike."""
    shell = f"Marks/Football/{T}/Helmets Right/2004 Navy Speedflex/2004 Navy Speedflex.png"
    jersey = f"Football/{T}/Jerseys Front/2020 Maroon Classic/2020 Maroon Classic.png"
    rows = [
        *clean,
        png(cfg, shell, "football-helmet-right", "F", native=True),
        png(cfg, jersey, "football-jersey-front", "D"),
    ]
    found = run(rows)
    assert (
        "naming",
        shell,
        "element folder '2004 Navy Speedflex' names the form 'Speedflex': it belongs in the file name",
    ) in found
    assert any(c == "naming" and p == jersey and "names the form 'Classic'" in d for c, p, d in found)
    assert not [f for f in run(clean) if f[0] == "naming"]


def test_unknown_word_in_a_file_name(cfg, clean):
    """A misspelled shell is a naming error; sequence letters, numbers and a jersey's surname are not."""
    typo = f"Marks/Football/{T}/Helmets Right/2022 Gray/2022 Gray Speedlfex.png"
    seq = f"Marks/Football/{T}/Helmets Right/2022 Gray/2022 Gray Speedflex A 12.png"
    surname = f"Football/{T}/Jerseys Front/2020 Maroon/2020 Maroon 1 Jones.png"
    rows = [
        *clean,
        png(cfg, typo, "football-helmet-right", "F", native=True),
        png(cfg, seq, "football-helmet-right", "F", native=True),
        png(cfg, surname, "football-jersey-front", "D"),
    ]
    found = run(rows)
    assert (
        "naming",
        typo,
        "'Speedlfex' is not a token, number or sequence letter: a misspelling, or a token to add",
    ) in found
    assert not [f for f in found if f[0] == "naming" and f[1] in (seq, surname)]


def test_two_sequence_letters_in_a_row(cfg, clean):
    """Two letters side by side are a naming error; a letter after the number and another after a patch are not."""
    typo = f"Marks/Football/{T}/Helmets Right/2000 White/2000 White Speedflex C D 26.png"
    variant = f"Football/{T}/Jerseys Front/2024 Gold/2024 Gold 34 A NCAA B.png"
    rows = [
        *clean,
        png(cfg, typo, "football-helmet-right", "F", native=True),
        png(cfg, variant, "football-jersey-front", "D"),
    ]
    found = run(rows)
    assert ("naming", typo, "'C D': two sequence letters in a row, where a name takes one (a typo?)") in found
    assert not [f for f in found if f[0] == "naming" and f[1] == variant]


def test_adjacent_letters():
    """Tokens are set aside first, so a capital inside a patch is never a letter."""
    tokens = ["Beef O Bradys Bowl", "Speedflex", "NCAA"]
    assert audit.adjacent_letters("2000 White Speedflex C D 26", "2000 White", tokens) == ["C D"]
    assert audit.adjacent_letters("2024 Gold 34 A NCAA B", "2024 Gold", tokens) == []
    assert audit.adjacent_letters("2009 Maroon A Beef O Bradys Bowl", "2009 Maroon", tokens) == []
    assert audit.adjacent_letters("2009 Maroon A O B", "2009 Maroon", tokens) == ["A O", "O B"]


def test_unknown_words():
    """Tokens, the number and single capitals are known; anything else is returned in order."""
    tokens = ["Speedflex", "Speed", "NCAA"]
    assert audit.unknown_words("2022 Gray Speedflex A 12 NCAA", "2022 Gray", tokens) == []
    assert audit.unknown_words("2022 Gray Speedlfex Grad", "2022 Gray", tokens) == ["Speedlfex", "Grad"]


def test_form_in():
    """Whole words only, longest form first."""
    forms = {"Speed", "Speedflex", "Vest"}
    assert audit.form_in("2004 Navy Speedflex", forms) == "Speedflex"
    assert audit.form_in("2004 Navy Speed", forms) == "Speed"
    assert audit.form_in("2004 Speedy Navy", forms) is None
    assert audit.form_in("2020 Vestige", forms) is None


def test_yearless_hats_and_flat_venues_pass(cfg, clean):
    """Marks hats need no year and baseball venues sit directly in their viewpoint folder; neither is a naming error."""
    assert not [f for f in run(clean) if f[0] == "naming"]


def test_numbering(cfg, clean):
    """Numbered and unnumbered files in one set are an error; a sequence letter or form token separates sets."""
    d = f"Football/{T}/Jerseys Front/2020 Maroon"
    rows = [*clean, png(cfg, f"{d}/2020 Maroon.png", "football-jersey-front", "D")]
    assert ("numbering", d, "1 numbered, 1 unnumbered") in run(rows)
    h = f"Football/{T}/Helmets Front/2020 Maroon"
    rows = [
        *clean,
        png(cfg, f"{h}/2020 Maroon Speedflex A.png", "football-helmet-front", "F"),
        png(cfg, f"{h}/2020 Maroon Speedflex A 7.png", "football-helmet-front", "F"),
        png(cfg, f"{h}/2020 Maroon Riddell 7.png", "football-helmet-front", "F"),
    ]
    found = [f for f in run(rows) if f[0] == "numbering"]
    assert found == [("numbering", h, "1 numbered, 1 unnumbered (form Speedflex, sequence A)")]


def test_numbers_across_viewpoints(cfg, clean):
    """A number in the back but not the front is a warning; an unnumbered viewpoint is not compared."""
    extra = f"Football/{T}/Jerseys Back/2020 Maroon/2020 Maroon 03.png"
    found = run([*clean, png(cfg, extra, "football-jersey-back", "D")])
    assert found == [("numbers", f"Football/{T}/Jerseys Front/2020 Maroon", "lacks 03")]
    rows = replace(clean, JF, png(cfg, JF.replace(" 7.png", ".png"), "football-jersey-front", "D"))
    assert run(rows) == []


# ---------------------------------------------------------------- warnings


def test_icons(cfg, clean):
    """An element with no icon and an icon with no element are warnings; a numbered icon covers its element."""
    rows = [
        *clean,
        png(cfg, f"Football/{T}/Jerseys Front/2021 White/2021 White.png", "football-jersey-front", "D"),
        png(cfg, f"Football/{T}/Jerseys Icon/2022 Gray/2022 Gray.png", "football-jersey-icon", "all"),
        png(cfg, f"Football/{T}/Pants Front/2020 Maroon/2020 Maroon.png", "football-pants-front", "all"),
        png(cfg, f"Football/{T}/Pants Icon/2020 Maroon 7/2020 Maroon 7.png", "football-pants-icon", "all"),
    ]
    found = [f for f in run(rows) if f[0] == "icons"]
    assert found == [
        ("icons", f"Football/{T}/Jerseys/2021 White", "element with no icon"),
        ("icons", f"Football/{T}/Jerseys Icon/2022 Gray", "icon with no element"),
    ]


def test_a_helmet_with_only_generated_views_is_an_element(cfg, clean):
    """A helmet drawn only as generated Left/Right views is still an element: its icon covers it, and the missing front/back is its own warning."""
    rows = replace(clean, HF, None)
    found = run(rows)
    assert not [f for f in found if f[0] == "icons"]
    assert ("views", f"Football/{T}/Helmets/2020 Maroon", "generated side views only: no front or back") in found


def test_a_helmet_with_only_generated_views_and_no_icon(cfg, clean):
    """A helmet with only generated Left/Right views and no icon is an element with no icon."""
    rows = replace(replace(clean, HF, None), HI, None)
    assert ("icons", f"Football/{T}/Helmets/2020 Maroon", "element with no icon") in run(rows)


def test_anchor_and_near_miss(cfg, clean):
    """Content off its anchor and content within tolerance but not exact are warnings, grouped by profile and era."""
    e = era(cfg, "football-jersey-front", "D")
    w, h = e["size"]
    rows = replace(clean, JF, png(cfg, JF, "football-jersey-front", "D", content_w=w - 1, content_y=1))
    found = run(rows)
    assert ("near-miss", JF, f"content {w - 1}x{h}, era D {w}x{h}") in found
    assert ("anchor", JF) in {(c, p) for c, p, _ in found}
    findings = audit.audit(rows, REPO, cfg, registry())
    assert {f.check: f.group for f in findings} == {
        "near-miss": "football-jersey-front era D -1x+0",
        "anchor": "football-jersey-front era D +0,+1",
    }
    assert f"      1  football-jersey-front era D -1x+0   e.g. {JF}" in audit.report(findings, show_all=False)


def test_anchor_within_one_pixel(cfg, clean):
    """Content 1px off centre horizontally is still at its anchor."""
    x = int(clean[0]["content_x"]) + 1
    assert run(replace(clean, JF, png(cfg, JF, "football-jersey-front", "D", content_x=x))) == []


def test_mode_psd_and_outside(cfg, clean):
    """Non-RGBA PNGs, PSDs in a tree and non-PNG files outside the trees are warnings."""
    rows = replace(clean, FULL, png(cfg, FULL, "football-field-full", "all", mode="RGB"))
    rows += [other(f"Football/{T}/source.psd", "psd"), other("notes.txt", "other")]
    found = run(rows)
    assert ("mode", FULL, "mode RGB") in found
    assert ("non-png", f"Football/{T}/source.psd", "PSD in an artwork tree") in found
    assert ("non-png", "notes.txt", "other outside every artwork tree") in found


def test_stale_era_column(cfg, clean):
    """An era column the configs no longer give is a stale warning."""
    rows = replace(clean, JF, png(cfg, JF, "football-jersey-front", "D", era="E"))
    assert run(rows) == [("stale", JF, "inventory says 'E', configs give 'D'")]
    rows = replace(clean, JF, png(cfg, JF, "football-jersey-front", "D", era=""))
    assert run(rows) == [("stale", JF, "inventory says '(blank)', configs give 'D'")]


# ---------------------------------------------------------------- the command


def test_errors_exit_one(project, cfg, clean, monkeypatch, capsys):
    """Any error exits 1 after the report, which ends with the totals."""
    write(project, replace(clean, JF, png(cfg, JF, "football-jersey-front", "D", dpi="72x72")))
    with pytest.raises(SystemExit) as e:
        main(monkeypatch, audit)
    assert e.value.code == 1
    out = capsys.readouterr().out
    assert "ERROR dpi: DPI not 300x300 (1)" in out and out.rstrip().endswith("1 errors, 0 warnings")


def test_warnings_exit_zero_unless_asked(project, cfg, clean, monkeypatch, capsys):
    """Warnings alone exit 0; --warnings-as-errors makes them exit 1."""
    write(project, replace(clean, FULL, png(cfg, FULL, "football-field-full", "all", mode="RGB")))
    assert main(monkeypatch, audit).rstrip().endswith("0 errors, 1 warnings")
    with pytest.raises(SystemExit) as e:
        main(monkeypatch, audit, "--warnings-as-errors")
    assert e.value.code == 1


def test_inventory_option(project, cfg, clean, monkeypatch):
    """--inventory reads another file, relative to the project root, and handles escaped cells."""
    odd = f"Football/{T}/Jerseys Front/2020 Maroon/2020 Maroon\t7.png"
    write(project, [*clean, png(cfg, odd, "football-jersey-front", "D", dpi="72x72")], "elsewhere/inv.tsv")
    with pytest.raises(SystemExit):
        main(monkeypatch, audit, "--inventory", "elsewhere/inv.tsv")
    assert audit.unclean("a\\tb\\nc\\rd\\\\e\\") == "a\tb\nc\rd\\e\\"


def test_truncation_and_all(project, cfg, clean, monkeypatch, capsys):
    """Over 20 findings in a check print the first 20 and a count; --all prints every one."""
    extra = [
        png(
            cfg,
            f"Football/{T}/Jerseys Front/{2000 + i} Gray/{2000 + i} Gray.png",
            "football-jersey-front",
            "D",
            mode="P",
        )
        for i in range(25)
    ]
    write(project, [*clean, *extra])
    out = main(monkeypatch, audit)
    assert "… and 5 more (--all lists every one)" in out
    out = main(monkeypatch, audit, "--all")
    assert "more (--all" not in out and "2024 Gray/2024 Gray.png   mode P" in out


def test_summarised_groups(project, cfg, clean, monkeypatch):
    """Anchor and near-miss print one line per group with an example, over 20 groups a count, and --all every file."""
    rows = list(clean)
    for i in range(22):
        p = f"Football/{T}/Jerseys Front/{2000 + i} Gray/{2000 + i} Gray.png"
        rows.append(png(cfg, p, "football-jersey-front", "D", content_y=i % 2, content_x=0 if i < 2 else i + 100))
    write(project, rows)
    out = main(monkeypatch, audit)
    assert "football-jersey-front era D -" in out and "   e.g. Football/" in out
    assert "more groups (--all lists every file)" in out
    out = main(monkeypatch, audit, "--all")
    assert "content at (0,1)" in out


def test_missing_inventory(project, monkeypatch):
    """A missing inventory exits with a message saying how to make one."""
    with pytest.raises(SystemExit, match="No inventory at .*inventory.py"):
        main(monkeypatch, audit)


def test_wrong_header(project, monkeypatch):
    """An inventory with another header exits asking for it to be regenerated."""
    (project / "assets" / "inventory.tsv").write_text("path\tkind\n")
    with pytest.raises(SystemExit, match="another header"):
        main(monkeypatch, audit)


# ---------------------------------------------------------------- the real inventory


def test_real_inventory_has_no_errors():
    """The committed assets/inventory.tsv fits the current configs: CI's guard that a config change still fits every real file."""
    rows = audit.read_inventory(REPO / "assets" / inventory.INVENTORY)
    findings = audit.audit(rows, REPO, load_config(REPO))
    errors = [f for f in findings if audit.LEVEL[f.check] == "ERROR"]
    assert errors == [], "\n".join(audit.report(errors, show_all=True))


def test_malformed_row(project, monkeypatch):
    """A row with the wrong number of cells exits naming its line."""
    (project / "assets" / "inventory.tsv").write_text(inventory.HEADER + "\nFootball/x.png\tpng\n")
    with pytest.raises(SystemExit, match="line 2: 2 cells"):
        main(monkeypatch, audit)


# ---------------------------------------------------------------- teams


def test_teams_not_in_registry(cfg, clean):
    """A team folder not in the registry is a teams error, once per folder; an alias names its team; temp/ is ignored."""
    hat = "Marks/Baseball/Coastal/Hats Front/Teal/Teal.png"
    rows = [
        *clean,
        png(cfg, HL.replace(T, "Nobody"), "football-helmet-left", "F"),
        png(cfg, JF.replace(T, "Nobody"), "football-jersey-front", "D"),
        png(cfg, hat, "baseball-hat-front", "modern"),
        other("Football/Nobody", "other"),
    ]
    found = [f for f in run(rows) if f[0] == "teams"]
    assert found == [
        ("teams", "Football/Nobody", "'Nobody' is not in configs/teams.yaml"),
        (
            "teams",
            "Marks/Baseball/Coastal",
            "'Coastal' is not in configs/teams.yaml: an alias of 'Coastal Carolina', rename it with rename_team.py",
        ),
    ]


def test_registry_read_from_the_project(project, clean):
    """Without an explicit registry, audit() reads the project's configs/teams.yaml (here with the test teams added)."""
    assert audit.audit(clean, project, load_config(project)) == []


# ---------------------------------------------------------------- logos and graphics

LOGO = f"Marks/Logos/{T}/Logos Standard/Athletics Primary/Athletics Primary.png"
EGG = "Graphics/Egg Bowl/1986 First Half.png"


def flat(path: str, w: int, h: int, **kw) -> dict:
    """An inventory row for a PNG with no era: a logo or a graphic, `w`x`h`, content inside it."""
    row = other(path, "png", width=str(w), height=str(h), mode="RGBA", dpi="300x300", bytes="1", sha256="0" * 16)
    row.update(content_w=str(w - 20), content_h=str(h - 20), content_x="10", content_y="10")
    row.update({k: str(v) for k, v in kw.items()})
    return row


def test_logos_and_graphics_pass(clean):
    """Well-formed logos (with year and sequence) and Egg Bowl graphics give no findings."""
    rows = [
        *clean,
        flat(LOGO, 1000, 1000),
        flat(
            f"Marks/Logos/{T}/Logos Inverse/2009 Men's Basketball Secondary B/2009 Men's Basketball Secondary B.png",
            1000,
            1000,
        ),
        flat(EGG, 1286, 2034),
        flat("Graphics/Egg Bowl/1969.png", 1286, 2034),
        other("Graphics/Egg Bowl/Template.psd", "psd"),
    ]
    assert run(rows) == [("non-png", "Graphics/Egg Bowl/Template.psd", "PSD in an artwork tree")]


def test_logo_findings(clean):
    """Canvas, blank content, depth, view folder, element grammar, file name, DPI and team are all checked."""
    base = f"Marks/Logos/{T}"
    rows = [
        *clean,
        flat(LOGO, 999, 1000, dpi="72x72"),
        flat(f"{base}/Logos Standard/Athletics Primary B/Athletics Primary B.png", 1000, 1000, content_w="blank"),
        flat(f"{base}/Logos Standard/Athletics Primary.png", 1000, 1000),
        flat(f"{base}/Logos Dark/Athletics Primary/Athletics Primary.png", 1000, 1000),
        flat(f"{base}/Logos/Athletics Primary/Athletics Primary.png", 1000, 1000),
        flat(f"{base}/Logos Standard/Hockey Primary/Hockey Primary.png", 1000, 1000),
        flat(f"{base}/Logos Standard/Athletics Secondary/Athletics Secondary 2.png", 1000, 1000),
        flat("Marks/Logos/Nobody/Logos Standard/Athletics Primary/Athletics Primary.png", 1000, 1000),
    ]
    found = set(run(rows))
    assert ("logos", LOGO, "999x1000, expected 1000x1000 (logo)") in found
    assert ("dpi", LOGO, "dpi 72x72") in found
    assert ("logos", f"{base}/Logos Standard/Athletics Primary B/Athletics Primary B.png", "fully transparent") in found
    assert (
        "logos",
        f"{base}/Logos Standard/Athletics Primary.png",
        "unexpected depth: Marks/Logos/{Team}/Logos {View}/{element}/{element}.png",
    ) in found
    for view in ("Dark", ""):
        p = f"{base}/Logos{' ' + view if view else ''}/Athletics Primary/Athletics Primary.png"
        assert ("logos", p, f"view folder {p.split('/')[3]!r} is not 'Logos' and one of Standard, Inverse") in found
    assert (
        "logos",
        f"{base}/Logos Standard/Hockey Primary/Hockey Primary.png",
        "element 'Hockey Primary' is not [{year}] {program} {role} [{sequence}]",
    ) in found
    assert (
        "logos",
        f"{base}/Logos Standard/Athletics Secondary/Athletics Secondary 2.png",
        "file name is not its element folder's, 'Athletics Secondary'",
    ) in found
    assert ("teams", "Marks/Logos/Nobody", "'Nobody' is not in configs/teams.yaml") in found
    assert not {c for c, *_ in found} & {"era", "naming", "stale", "anchor"}


def test_graphic_findings(clean):
    """A graphic off its canvas, blank, misnamed, in an unknown set or at the wrong depth is a graphics error."""
    rows = [
        *clean,
        flat(EGG, 1287, 2035),
        flat("Graphics/Egg Bowl/1987.png", 1286, 2034, content_w="blank"),
        flat("Graphics/Egg Bowl/69 Egg Bowl.png", 1286, 2034),
        flat("Graphics/Apple Cup/2020.png", 1286, 2034),
        flat("Graphics/2020.png", 1286, 2034),
    ]
    found = set(run(rows))
    assert found == {
        ("graphics", EGG, "1287x2035, expected 1286x2034 (egg_bowl)"),
        ("graphics", "Graphics/Egg Bowl/1987.png", "fully transparent"),
        (
            "graphics",
            "Graphics/Egg Bowl/69 Egg Bowl.png",
            "name '69 Egg Bowl' does not match '\\\\d{4}( (First|Second) Half)?'",
        ),
        ("graphics", "Graphics/Apple Cup/2020.png", "no graphics set 'Apple Cup' in canvas_definitions.yaml"),
        ("graphics", "Graphics/2020.png", "unexpected depth: Graphics/{Set}/{name}.png"),
    }


def test_no_graphics_section(project, clean):
    """A config with no `graphics` section knows no sets."""
    cfg = load_config(project)
    del cfg["graphics"]
    found = {(f.check, f.detail) for f in audit.audit([*clean, flat(EGG, 1286, 2034)], project, cfg)}
    assert found == {("graphics", "no graphics set 'Egg Bowl' in canvas_definitions.yaml")}
