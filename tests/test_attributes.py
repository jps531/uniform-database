"""Tests for scripts/database/attributes.py: the approved list, reading labels, and what each game can be filtered by.

The load tests need a Postgres server (TEST_DATABASE_URL; see
conftest.database) and skip without one.
"""

import shutil

import attributes
import elements
import psycopg
import pytest
import yaml
from helpers import REPO, psycopg_connect, rows

MSU = "Mississippi State"
FILES = [
    f"Football/{MSU}/Helmets Front/2011 Maroon Matte A/2011 Maroon Matte A.png",
    f"Football/{MSU}/Helmets Front/2025 Black/2025 Black Speedflex.png",
    f"Football/{MSU}/Helmets Front/2004 White/2004 White Classic State.png",
    f"Football/{MSU}/Helmets Front/2004 White/2004 White Speedflex State.png",
    f"Football/{MSU}/Helmets Back/2004 White/2004 White Classic A 12.png",
    f"Football/{MSU}/Helmets Back/2004 White/2004 White Classic B 24.png",
    f"Football/{MSU}/Helmets Back/2004 White/2004 White Classic B 25.png",
    f"Football/{MSU}/Jerseys Front/2023 Maroon/2023 Maroon 1.png",
    f"Football/{MSU}/Jerseys Front/2023 Maroon/2023 Maroon 1 Liberty Bowl.png",
    f"Football/{MSU}/Pants Front/2023 White/2023 White.png",
    "Marks/Football/Alabama/Helmets Left/2020 Crimson/2020 Crimson.png",
]
HELMET = {"facemask_color": "black", "stripe": {"style": "bordered", "color": ["white", "maroon", "white"]}}


@pytest.fixture
def site(project):
    """A function that writes the inventory and these labels ({slot: {element: labels}}, Mississippi State football's), and returns the project. The real labels, of pieces it doesn't have, are left out."""
    shutil.rmtree(project / attributes.LABELS, ignore_errors=True)
    columns = (
        "path kind bytes sha256 width height mode dpi exif_orientation content_w content_h content_x content_y era"
    )
    path = project / "assets" / "inventory.tsv"
    path.parent.mkdir(exist_ok=True)
    lines = [f"{p}\tpng\t1\t{i:016d}\t100\t90\tRGBA\t300\t\t100\t90\t0\t0\tA" for i, p in enumerate(FILES)]
    path.write_text("\n".join(["\t".join(columns.split()), *lines]) + "\n")

    def write(slots, sport="football", file="football.yaml"):
        """Write one labels file."""
        folder = project / attributes.LABELS
        folder.mkdir(exist_ok=True)
        (folder / file).write_text(yaml.safe_dump({sport: {MSU: slots}}))
        return project

    return write


def read(root) -> dict:
    """The labels of a project, {(slot, element): rows}."""
    built = elements.build(root, root / elements.INVENTORY)
    found = attributes.load_labels(root, attributes.load_attributes(root), built)
    return {k[2:]: [r[:5] if r[5] is None else r for r in v] for k, v in found.items()}


def problems(root) -> list:
    """What is wrong with a project's labels, without the piece each line starts with."""
    with pytest.raises(attributes.Problems) as e:
        read(root)
    return [line.split(": ", 2)[-1] for line in e.value.lines]


def test_the_approved_list():
    """Groups become a yes/no and their parts; every slot has the shared ones; colors and patches come from their configs."""
    known = attributes.load_attributes(REPO)
    assert set(known) == {"helmet", "hat", "jersey", "pants", "shorts"}
    stripe, color = known["jersey"]["stripe"], known["jersey"]["stripe_color"]
    assert stripe["values"] == {"yes": "Yes", "no": "No"} and color["group"] == "stripe"
    assert color["many"] and color["order"] == "top to bottom" and known["helmet"]["facemask_color"]["order"] is None
    assert color["values"]["dark_gray"] == "Dark Gray" and color["values"]["powder"] == "Powder Blue"
    assert known["jersey"]["patch"]["values"]["Liberty Bowl"] == "Liberty Bowl"
    assert "NoName" not in known["jersey"]["patch"]["values"]
    assert "belt_color" in known["pants"] and "belt_color" not in known["shorts"]
    assert set(known["shorts"]) < set(known["pants"])
    for slot in known.values():
        assert {"trim_color", "pattern", "event", "manufacturer"} <= set(slot)
        for a in slot.values():
            assert a["label"] and ("none" in a["values"] or a["values"] == attributes.YES_NO)


def test_labels_become_rows(site):
    """Several colors keep their order, two stripes stay apart, `none` covers a whole group, and a variation has its own."""
    found = read(
        site(
            {
                "helmet": {"2025 Black": HELMET | {"pattern": "none", "logo": "yes"}},
                "jersey": {
                    "2023 Maroon": {
                        "name_on_back": True,
                        "stripe": [{"location": "sleeve", "color": "white"}, {"location": "side"}],
                        "with": {"NoName": {"name_on_back": False}},
                    }
                },
                "pants": {"2023 White": {"stripe": "none", "logo": False}},
            }
        )
    )
    assert found[("helmet", "2025 Black")] == [
        ("facemask_color", "black", None, 1, 1),
        ("logo", "yes", None, 1, 1),
        ("pattern", "none", None, 1, 1),
        ("stripe", "yes", None, 1, 1),
        ("stripe_color", "white", None, 1, 1),
        ("stripe_color", "maroon", None, 1, 2),
        ("stripe_color", "white", None, 1, 3),
        ("stripe_style", "bordered", None, 1, 1),
    ]
    assert found[("jersey", "2023 Maroon")] == [
        ("name_on_back", "yes", None, 1, 1),
        ("stripe", "yes", None, 1, 1),
        ("stripe_color", "white", None, 1, 1),
        ("stripe_location", "sleeve", None, 1, 1),
        ("stripe_location", "side", None, 2, 1),
        ("name_on_back", "no", "NoName", 1, 1),
    ]
    assert found[("pants", "2023 White")] == [
        ("logo", "no", None, 1, 1),
        ("logo_name", "none", None, 1, 1),
        ("logo_type", "none", None, 1, 1),
        ("stripe", "no", None, 1, 1),
        ("stripe_location", "none", None, 1, 1),
        ("stripe_style", "none", None, 1, 1),
        ("stripe_color", "none", None, 1, 1),
    ]


@pytest.mark.parametrize(
    "labels, said",
    [
        ({"facemask_color": "blakc"}, "facemask_color: 'blakc' is not an approved value"),
        ({"facemask_color": ["black", "white"]}, "facemask_color takes one value, not ['black', 'white']."),
        ({"trim_color": ["none", "white"]}, "trim_color takes colors or `none`, not both"),
        ({"trim_color": []}, "trim_color takes"),
        ({"bill_color": "black"}, "'bill_color' is not an attribute of its slot"),
        ({"stripe_color": "black"}, "'stripe_color' is not an attribute of its slot"),
        ({"stripe": {"length": "long"}}, "stripe has no 'length': only location, style, width, end, color."),
        ({"stripe": "black"}, "stripe is `yes`, `none`, or its location, style, width, end, color."),
        ({"logo": {"name": "Flying M", "m_color": "white"}}, "logo has a m_color only where its name is M-State."),
        ({"logo": {"outline": "single", "gap_color": "white"}}, "logo has a gap_color only where its outline is gap."),
        ({"stripe": []}, "stripe is `yes`, `none`, or its"),
        ({"stripe": [{}]}, "stripe is `yes`, `none`, or its"),
        ({"with": {"Nonesuch": {}}}, "'Nonesuch' is not a patch or variation of football."),
        ({"with": {"Matte": {}}}, "'Matte' is not a patch or variation of football."),
    ],
)
def test_a_label_that_is_not_approved_is_refused(site, labels, said):
    """Each says what is wrong."""
    (line,) = problems(site({"helmet": {"2025 Black": labels}}))
    assert line.startswith(said)


def test_a_part_that_cannot_apply_is_none(site):
    """A logo that isn't the M-State has no M color, and so on down; one whose name isn't labeled isn't guessed at."""
    logo = {"name": "M-State", "outline": "single", "outline_color": "gray"}
    found = read(site({"helmet": {"2025 Black": {"logo": [logo, {"name": "Flying M"}, {"location": "back"}]}}}))
    rows = found[("helmet", "2025 Black")]
    assert [r for r in rows if r[3] == 1] == [
        ("logo", "yes", None, 1, 1),
        ("logo_gap_color", "none", None, 1, 1),
        ("logo_name", "M-State", None, 1, 1),
        ("logo_outline", "single", None, 1, 1),
        ("logo_outline_color", "gray", None, 1, 1),
    ]
    parts = ("style", "m_color", "banner_color", "outline", "gap_color", "outline_color")
    assert [r for r in rows if r[3] == 2] == [
        *((f"logo_{part}", "none", None, 2, 1) for part in parts),
        ("logo_name", "Flying M", None, 2, 1),
    ]
    assert [r for r in rows if r[3] == 3] == [("logo_location", "back", None, 3, 1)]


VARIED = {
    "facemask_color": "white",
    "back_bumper_style": [{"value": "Blank", "versions": ["A"]}, {"value": "Bulldogs", "versions": ["B"]}],
    "front_bumper_style": [
        {"value": "State", "versions": ["Classic State"]},
        {"value": "State, outlined", "versions": ["Speedflex State"]},
    ],
    "sticker": [{"name": "American flag"}, {"name": "SEC, pennant", "versions": ["B"]}],
}


def test_what_differs_by_version_names_its_drawings(site, capsys):
    """Each value has the drawings it is true of; the drawings with none of a group say so."""
    root = site(
        {"helmet": {"2004 White": VARIED | {"pride_sticker": {"shape": "Bone", "color": "white", "versions": ["B"]}}}}
    )
    found = {}
    for key, value, _, item, _, *paths in read(root)[("helmet", "2004 White")]:
        names = tuple(p.rsplit("2004 White ", 1)[1].removesuffix(".png") for p in paths[0]) if paths else "all"
        found.setdefault(key, []).append((value, item, names))
    backs = ("Classic B 24", "Classic B 25")
    assert found["back_bumper_style"] == [("Blank", 1, ("Classic A 12",)), ("Bulldogs", 2, backs)]
    assert found["front_bumper_style"] == [
        ("State", 1, ("Classic State",)),
        ("State, outlined", 2, ("Speedflex State",)),
    ]
    assert found["sticker"] == [("yes", 1, "all")]
    assert found["sticker_name"] == [("American flag", 1, "all"), ("SEC, pennant", 2, backs)]
    assert found["pride_sticker"] == [("yes", 1, backs), ("no", 2, ("Classic A 12",))]
    assert found["pride_sticker_shape"] == [("Bone", 1, backs), ("none", 2, ("Classic A 12",))]
    assert attributes.main(["check", "--root", str(root)]) == 0
    assert "1 with something that differs between versions" in capsys.readouterr().out


@pytest.mark.parametrize(
    "labels, said",
    [
        ({"sticker": {"name": "Orange Bowl", "versions": ["C"]}}, "sticker: nothing is drawn as version 'C'."),
        ({"sticker": {"name": "Orange Bowl", "versions": []}}, "sticker: nothing is drawn as version []."),
        ({"back_bumper_style": [{"value": "Blank", "versions": ["A"]}]}, "back_bumper_style: no value for B Classic."),
        (
            {"back_bumper_style": [{"value": "Blank", "versions": ["A", "B"]}, {"value": "Dawgs", "versions": ["B"]}]},
            "back_bumper_style: ['B'] already has a value.",
        ),
        ({"back_bumper_style": [{"value": "Blank"}]}, "back_bumper_style, where versions differ, is a list of"),
        ({"back_bumper_style": [{"value": "X", "versions": ["A", "B"]}]}, "back_bumper_style: 'X' is not an approved"),
    ],
)
def test_versions_are_checked(site, labels, said):
    """Each is one that is drawn, and each drawing has one value."""
    (line,) = problems(site({"helmet": {"2004 White": labels}}))
    assert line.startswith(said)


def test_the_finish_in_a_name_is_kept_to(site):
    """A helmet named Matte can't be labeled gloss."""
    matte = "2011 Maroon Matte A"
    assert problems(site({"helmet": {matte: {"helmet_finish": "gloss"}}})) == [
        "its name says Matte, but it is labeled gloss."
    ]
    assert read(site({"helmet": {matte: {"helmet_finish": "matte"}}}))


def test_problems_are_listed_together(site, capsys):
    """A piece not in the inventory, and one labeled in two files, stop the load with everything else."""
    root = site({"helmet": {"2099 Black": {}, "2025 Black": {"event": "Nothing"}}})
    site({"helmet": {"2025 Black": {}}}, file="more.yaml")
    assert problems(root) == [
        "event: 'Nothing' is not an approved value. If it is right, add it to configs/attributes.yaml.",
        "no such piece in the inventory.",
        "labeled twice.",
    ]
    assert attributes.main(["check", "--root", str(root)]) == 1
    assert "3 problem(s):" in capsys.readouterr().out


def test_check_counts_what_is_labeled(site, capsys):
    """An opponent's helmet from Marks isn't one of the pieces to label."""
    assert attributes.main(["check", "--root", str(site({"helmet": {"2025 Black": HELMET}}))]) == 0
    out = capsys.readouterr().out
    assert "1 of 5 pieces labeled." in out and "football: 1 of 5" in out


def run(root, *flags) -> int:
    """attributes.main load."""
    return attributes.main(["load", "--root", str(root), *flags])


def test_load(site, database, capsys):
    """Needs the pieces first; a dry run writes nothing; a rerun leaves the same; a label removed is gone; the database refuses what isn't approved."""
    root = site(
        {"helmet": {"2025 Black": HELMET}, "jersey": {"2023 Maroon": {"with": {"NoName": {"name_on_back": "no"}}}}}
    )
    assert run(root, "--apply") == 1 and "Run elements.py load --apply first" in capsys.readouterr().out
    assert elements.main(["load", "--root", str(root), "--apply"]) == 0
    everything = "SELECT attribute, value, token_id IS NOT NULL, position FROM element_attributes ORDER BY id"
    assert run(root) == 0 and rows(database, everything) == []
    for _ in range(2):
        assert run(root, "--apply") == 0
        assert rows(database, everything) == [
            ("facemask_color", "black", False, 1),
            ("stripe", "yes", False, 1),
            ("stripe_color", "white", False, 1),
            ("stripe_color", "maroon", False, 2),
            ("stripe_color", "white", False, 3),
            ("stripe_style", "bordered", False, 1),
            ("name_on_back", "no", True, 1),
        ]
    with psycopg_connect(database) as conn:
        for slot, attribute, value in (
            ("helmet", "facemask_color", "blakc"),
            ("helmet", "bill_color", "black"),
            ("hat", "bill_color", "black"),
        ):
            with pytest.raises(psycopg.errors.ForeignKeyViolation):
                conn.execute(
                    "INSERT INTO element_attributes (element_id, slot, attribute, value, item) "
                    "SELECT id, %s, %s, %s, 9 FROM elements WHERE name = '2025 Black'",
                    (slot, attribute, value),
                )
    assert run(site({"helmet": {"2025 Black": {"facemask_color": "white"}}}), "--apply") == 0
    assert rows(database, everything) == [("facemask_color", "white", False, 1)]


def test_what_a_game_can_be_filtered_by(site, database):
    """A game has its pieces' attributes; a variation worn that day replaces its group of them; a patch worn is one; a keeper's are its own."""
    root = site(
        {
            "helmet": {"2025 Black": HELMET},
            "jersey": {
                "2023 Maroon": {
                    "name_on_back": "yes",
                    "stripe": [{"location": "sleeve", "color": "white"}, {"location": "side", "color": "gold"}],
                    "with": {"NoName": {"name_on_back": "no", "stripe": {"location": "hem"}}},
                }
            },
        }
    )
    assert elements.main(["load", "--root", str(root), "--apply"]) == 0
    assert run(root, "--apply") == 0
    with psycopg_connect(database) as conn:
        program, team = conn.execute(
            "SELECT p.id, p.team_id FROM programs p JOIN teams t ON t.id = p.team_id WHERE t.name = %s", (MSU,)
        ).fetchone()

        def add(sql, *params):
            """Insert a row, returning its id."""
            return conn.execute(sql + " RETURNING id", params).fetchone()[0]

        def combination(*names):
            """A combination of these elements."""
            c = add("INSERT INTO combinations (program_id) VALUES (%s)", program)
            conn.execute(
                "INSERT INTO combination_elements SELECT %s, slot, id FROM elements WHERE program_id = %s AND name = ANY(%s)",
                (c, program, list(names)),
            )
            return c

        both, helmet = combination("2025 Black", "2023 Maroon"), combination("2025 Black")
        days = []
        for day in (1, 2):
            g = add("INSERT INTO games (sport, played_on, source) VALUES ('football', %s, 'manual')", f"2023-09-0{day}")
            days.append(
                add(
                    "INSERT INTO appearances (game_id, team_id, side, combination_id) VALUES (%s, %s, 'home', %s)",
                    g, team, both,
                )
            )  # fmt: skip
        conn.execute(
            "INSERT INTO appearance_keepers (appearance_id, combination_id) VALUES (%s, %s)", (days[0], helmet)
        )
        conn.execute(
            "INSERT INTO appearance_tokens (appearance_id, slot, token_id) "
            "SELECT %s, 'jersey', id FROM tokens WHERE sport = 'football' AND token IN ('NoName', 'Liberty Bowl')",
            (days[1],),
        )

    def worn(day, keeper=False, slot="jersey"):
        """What can be filtered on one day's kit in one slot."""
        return rows(
            database,
            "SELECT attribute, value, item, position FROM appearance_attributes "
            f"WHERE appearance_id = {days[day]} AND keeper = {keeper} AND slot = '{slot}' ORDER BY 1, 3, 4",
        )

    assert worn(0) == [
        ("name_on_back", "yes", 1, 1),
        ("stripe", "yes", 1, 1),
        ("stripe_color", "white", 1, 1),
        ("stripe_color", "gold", 2, 1),
        ("stripe_location", "sleeve", 1, 1),
        ("stripe_location", "side", 2, 1),
    ]
    assert worn(1) == [
        ("name_on_back", "no", 1, 1),
        ("patch", "Liberty Bowl", 0, 1),
        ("stripe", "yes", 1, 1),
        ("stripe_location", "hem", 1, 1),
    ]
    assert len(worn(0, True, "helmet")) == 6 and worn(0, True) == [] and len(worn(1, slot="helmet")) == 6
