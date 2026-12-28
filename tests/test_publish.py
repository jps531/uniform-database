"""Tests for scripts/publish/publish.py: keys, parsing, renditions, the export, the sweep, both stores, and whole publishes."""

import datetime as dt
import io
import json

import inventory
import publish
import pytest
from common import load_config
from helpers import REPO, art, assets_of, main, override_configs
from PIL import Image

NOW = dt.datetime(2026, 12, 16, 12, 0, tzinfo=dt.UTC)
REGISTRY = {
    "teams": {
        "Raleigh": {"mshs": True},
        "St. Andrew's": {"mshs": True},
        "Mississippi State": None,
    }
}
HELMETS = [
    "Marks/Football/Raleigh/Helmets Left/2017 Maroon/2017 Maroon Speed.png",
    "Marks/Football/Raleigh/Helmets Right/2017 Maroon/2017 Maroon Speed.png",
    "Marks/Football/Raleigh/Helmets Left/2017 Maroon/2017 Maroon Speedflex.png",
    "Marks/Football/Raleigh/Helmets Right/2017 Maroon/2017 Maroon Speedflex.png",
    "Marks/Football/St. Andrew's/Helmets Left/2020 Blue America/2020 Blue America Speedflex 12.png",
]
LOGOS = [
    "Marks/Logos/Raleigh/Logos Standard/Athletics Primary/Athletics Primary.png",
    "Marks/Logos/Raleigh/Logos Inverse/Athletics Primary/Athletics Primary.png",
    "Marks/Logos/Raleigh/Logos Standard/2019 Baseball Secondary A/2019 Baseball Secondary A.png",
]
OTHER = [
    "Marks/Football/Mississippi State/Helmets Left/2015 Maroon A/2015 Maroon A Speedflex.png",
    "Football/Raleigh/Helmets Front/2017 Maroon/2017 Maroon Speed.png",
]


@pytest.fixture
def words():
    """The export's view of the real football vocabulary."""
    return publish.football_words(REPO)


@pytest.fixture
def site(project):
    """A project with the small registry, drawn artwork and an inventory of it written by inventory.py."""
    override_configs(project, {"teams.yaml": REGISTRY})
    draw(project)
    write_inventory(project)
    return project


def draw(project, seed=0):
    """Draw every test file under the project's assets/, 600x400 of noise so each file differs."""
    for i, p in enumerate(HELMETS + LOGOS + OTHER):
        art(assets_of(project) / p, (600, 400), (500, 300), seed=seed * 100 + i)


def write_inventory(project):
    """Regenerate the project's assets/inventory.tsv from its artwork, as inventory.py does."""
    assets = assets_of(project)
    rows, _, _, _ = inventory.build(project, assets, set(), use_cache=False)
    (assets / inventory.INVENTORY).write_text(inventory.render(rows))


@pytest.fixture
def cli(monkeypatch):
    """A runner for publish.py's main(), fixed at NOW."""

    class Frozen(dt.datetime):
        """datetime with now() fixed at NOW."""

        @classmethod
        def now(cls, tz=None):
            """NOW, whatever the zone asked for."""
            return NOW

    monkeypatch.setattr(publish.dt, "datetime", Frozen)

    def go(project, store, *flags):
        """Run main() with --root, --store and `flags`; return stdout."""
        return main(monkeypatch, publish, "--root", str(project), "--store", str(store), *flags)

    return go


# ---------------------------------------------------------------- keys


def test_slug():
    """Lowercase; apostrophes and periods dropped; spaces to underscores; anything else dropped."""
    assert publish.slug("St. Andrew's") == "st_andrews"
    assert publish.slug("Texas A&M") == "texas_am"
    assert publish.slug("Co-Lin") == "colin"
    assert publish.slug("St. Andrew’s") == "st_andrews"
    assert publish.slug("2015 Maroon A") == "2015_maroon_a"


def test_keys():
    """A key path slugs every segment and drops .png; the prefix adds 8 hex of the hash."""
    path = "Marks/Football/St. Andrew's/Helmets Left/2004 Maroon/2004 Maroon Speed.png"
    assert publish.key_path(path) == "marks/football/st_andrews/helmets_left/2004_maroon/2004_maroon_speed"
    assert publish.prefix_of(path, "1a2b3c4d5e6f7a8b") == (
        "archive/marks/football/st_andrews/helmets_left/2004_maroon/2004_maroon_speed/1a2b3c4d/"
    )


def test_collisions():
    """Paths slugging alike are reported together; unique ones are not."""
    assert publish.collisions(["A/Co-Lin.png", "A/CoLin.png", "A/Other.png"]) == [["A/Co-Lin.png", "A/CoLin.png"]]
    assert publish.collisions(["A/B.png"]) == []


def test_real_keys_are_unique():
    """No two files in the committed inventory share a key path."""
    from audit import read_inventory

    rows = read_inventory(REPO / "assets" / inventory.INVENTORY)
    assert publish.collisions(r["path"] for r in rows) == []


# ---------------------------------------------------------------- parsing


def test_select():
    """Only Marks/Football helmet sides and Marks/Logos of mshs teams, PNGs only."""
    rows = [{"path": p, "kind": "png"} for p in HELMETS + LOGOS + OTHER]
    rows += [
        {"path": "Marks/Football/Raleigh/Helmets Left/.generated", "kind": "marker"},
        {"path": "Marks/Football/Raleigh/Helmets Front/2017 Maroon/2017 Maroon Speed.png", "kind": "png"},
    ]
    helmets, logos = publish.select(rows, {"Raleigh": {"mshs": True}, "St. Andrew's": {"mshs": True}})
    assert [r["path"] for r in helmets] == HELMETS
    assert [r["path"] for r in logos] == LOGOS


def test_parse_design(words):
    """Year, colorway (longest first), finish, sequence and the modifier left over."""
    assert publish.parse_design("2011 Maroon Matte A", words) == {
        "year": 2011,
        "colorway": "Maroon",
        "finish": "Matte",
        "sequence": "A",
        "modifier": None,
    }
    d = publish.parse_design("2020 Vegas Gold America", words)
    assert (d["colorway"], d["modifier"]) == ("Vegas Gold", "America")
    assert publish.parse_design("2020 Plaid", words)["colorway"] is None


def test_parse_logo():
    """Year, program and role as codes, and sequence; a bad name exits."""
    cfg = load_config(REPO)
    assert publish.parse_logo("2019 Men's Basketball Secondary A", cfg) == {
        "year_start": 2019,
        "program": "mens_basketball",
        "role": "secondary",
        "sequence": "A",
    }
    assert publish.parse_logo("Athletics Primary", cfg)["year_start"] is None
    with pytest.raises(SystemExit, match="does not match"):
        publish.parse_logo("Athletics Alternate", cfg)


# ---------------------------------------------------------------- images


def png_bytes(size):
    """A PNG of `size`, opaque red."""
    buf = io.BytesIO()
    Image.new("RGBA", size, (200, 0, 0, 255)).save(buf, "PNG")
    return buf.getvalue()


def test_renditions():
    """The original as drawn; WebPs by longest side, never enlarged; 512 lossless."""
    data = png_bytes((1000, 400))
    out = publish.renditions(data)
    assert list(out) == [n for n, _, _ in publish.SIZES]
    assert out["original.png"] == data
    sizes = {n: Image.open(io.BytesIO(b)).size for n, b in out.items() if n != "original.png"}
    assert sizes == {
        "512.webp": (512, 205),
        "320.webp": (320, 128),
        "192.webp": (192, 77),
        "160.webp": (160, 64),
        "96.webp": (96, 38),
    }
    small = publish.renditions(png_bytes((200, 100)))
    assert Image.open(io.BytesIO(small["512.webp"])).size == (200, 100)
    assert Image.open(io.BytesIO(small["96.webp"])).size == (96, 48)
    lossless = Image.open(io.BytesIO(small["512.webp"])).convert("RGBA")
    assert lossless.getpixel((10, 10)) == (200, 0, 0, 255)


def test_content_type():
    """By extension."""
    assert [publish.content_type(k) for k in ("a.png", "b.webp", "c.json")] == [
        "image/png",
        "image/webp",
        "application/json",
    ]


# ---------------------------------------------------------------- stores


def test_local_store(tmp_path):
    """Keys by prefix, get, put and delete; an absent folder or key is empty."""
    s = publish.LocalStore(tmp_path / "bucket")
    assert s.keys("") == set() and s.get("x") is None
    s.put("archive/a/1.png", b"1", publish.IMMUTABLE)
    s.put("other/b", b"2", publish.SHORT)
    assert s.keys("archive/") == {"archive/a/1.png"}
    assert s.get("archive/a/1.png") == b"1"
    s.delete("archive/a/1.png")
    s.delete("archive/a/1.png")
    assert s.keys("archive/") == set()


class FakeS3:
    """Just enough of a boto3 S3 client for R2Store: two-page listings, get, put and delete."""

    class exceptions:  # noqa: N801 (boto3's attribute name)
        """boto3 puts the client's error classes here."""

        class NoSuchKey(Exception):
            """A get of a key that isn't there."""

    def __init__(self):
        """An empty bucket and a record of puts."""
        self.objects, self.puts = {}, []

    def list_objects_v2(self, Bucket, Prefix, ContinuationToken=None):  # noqa: N803 (boto3's names)
        """One key per page, so listings page."""
        keys = sorted(k for k in self.objects if k.startswith(Prefix))
        start = int(ContinuationToken or 0)
        page = keys[start : start + 1]
        more = start + 1 < len(keys)
        return {"Contents": [{"Key": k} for k in page], "IsTruncated": more} | (
            {"NextContinuationToken": str(start + 1)} if more else {}
        )

    def get_object(self, Bucket, Key):  # noqa: N803
        """The object's body, or NoSuchKey."""
        if Key not in self.objects:
            raise self.exceptions.NoSuchKey()
        return {"Body": io.BytesIO(self.objects[Key])}

    def put_object(self, Bucket, Key, Body, ContentType, CacheControl):  # noqa: N803
        """Store it, recording the headers."""
        self.objects[Key] = Body
        self.puts.append((Key, ContentType, CacheControl))

    def delete_object(self, Bucket, Key):  # noqa: N803
        """Remove it."""
        self.objects.pop(Key, None)


def test_r2_store():
    """Listing follows every page; puts carry the media type and cache header; a missing get is None."""
    c = FakeS3()
    s = publish.R2Store(c, "b")
    assert s.keys("a/") == set()
    s.put("a/1.webp", b"1", publish.IMMUTABLE)
    s.put("a/2.json", b"2", publish.SHORT)
    s.put("z/3.png", b"3", publish.IMMUTABLE)
    assert s.keys("a/") == {"a/1.webp", "a/2.json"}
    assert c.puts[0] == ("a/1.webp", "image/webp", publish.IMMUTABLE)
    assert s.get("a/2.json") == b"2" and s.get("nope") is None
    s.delete("a/1.webp")
    assert s.keys("a/") == {"a/2.json"}


def test_r2_store_from_env():
    """Missing variables are named; with all four, a client for the account's endpoint."""
    with pytest.raises(SystemExit, match="R2_ACCOUNT_ID, R2_BUCKET"):
        publish.r2_store({"R2_ACCESS_KEY_ID": "k", "R2_SECRET_ACCESS_KEY": "s"})
    s = publish.r2_store(
        {"R2_ACCOUNT_ID": "acct", "R2_ACCESS_KEY_ID": "k", "R2_SECRET_ACCESS_KEY": "s", "R2_BUCKET": "b"}
    )
    assert s.bucket == "b"
    assert s.client.meta.endpoint_url == "https://acct.r2.cloudflarestorage.com"


# ---------------------------------------------------------------- the export and the sweep


def test_stamp_keeps_updated_at_of_unchanged_entries():
    """An unchanged entry keeps its time; a changed or new one gets now."""
    old = {
        "helmet_designs": [{"key": "a", "x": 1, "updated_at": "then"}, {"key": "b", "x": 1, "updated_at": "then"}],
        "logos": [],
    }
    new = {"version": 1, "helmet_designs": [{"key": "a", "x": 1}, {"key": "b", "x": 2}, {"key": "c"}], "logos": []}
    out = publish.stamp(new, old, "now")
    assert [e["updated_at"] for e in out["helmet_designs"]] == ["then", "now", "now"]
    assert list(out)[:2] == ["version", "generated_at"] and out["generated_at"] == "now"
    assert (
        publish.stamp({"version": 1, "helmet_designs": [{"key": "a"}], "logos": []}, None, "t")["helmet_designs"][0][
            "updated_at"
        ]
        == "t"
    )


def venue(**fields) -> dict:
    """A registry venue as common.load_venues gives it, with `fields`."""
    blank = dict.fromkeys(("key", "city", "state", "latitude", "longitude", "opened", "closed"))
    return {**blank, "home": [], "aliases": [], "former_names": [], **fields}


def test_build_venues():
    """Only venues with a key, by key, under the name to show, with former names' dates as ISO strings; coordinates are needed."""
    place = {"city": "Troy", "state": "AL", "latitude": 31.8, "longitude": -85.9}
    names = [{"name": "Old Field", "first": None, "last": dt.date(2003, 8, 31)}]
    built = publish.build_venues(
        {
            "Zed Field": venue(key="zed", **place),
            "Unshared Park": venue(city="Troy"),
            "Memorial Stadium (AL)": venue(key="memorial", opened=1950, former_names=names, **place),
        }
    )
    assert built["version"] == 1 and [v["key"] for v in built["venues"]] == ["memorial", "zed"]
    assert built["venues"][0] == {
        "key": "memorial", "name": "Memorial Stadium", **place, "opened": 1950, "closed": None,
        "former_names": [{"name": "Old Field", "first": None, "last": "2003-08-31"}],
    }  # fmt: skip
    with pytest.raises(SystemExit, match="'Zed Field' has a `key`.*needs a city, state and coordinates"):
        publish.build_venues({"Zed Field": venue(key="zed", city="Troy")})


def test_sweep():
    """Unreferenced prefixes wait 90 days, then every size goes; referenced ones leave the state; exports and pictures.py's pictures are kept."""
    today = dt.date(2026, 12, 16)
    stored = {
        "archive/a/11111111/original.png",
        "archive/a/11111111/96.webp",
        "archive/b/22222222/original.png",
        "archive/c/33333333/original.png",
        "archive/d/44444444/original.png",
        "archive/composed/football/raleigh/full/0123456789abcdef/1600.webp",
        "archive/export/v1/football.json",
        "archive/state/unreferenced.json",
    }
    state = {
        "archive/a/11111111/": "2026-09-17",
        "archive/b/22222222/": "2026-09-18",
        "archive/d/44444444/": "2026-01-01",
    }
    delete, new = publish.sweep(stored, {"archive/d/44444444/"}, state, today)
    assert delete == ["archive/a/11111111/96.webp", "archive/a/11111111/original.png"]
    assert new == {"archive/b/22222222/": "2026-09-18", "archive/c/33333333/": "2026-12-16"}


# ---------------------------------------------------------------- whole publishes


def test_dry_run_writes_nothing(site, tmp_path, cli):
    """A dry run plans every file and writes nothing."""
    out = cli(site, tmp_path / "bucket")
    assert "8 files (5 helmet views, 3 logos); 8 to upload, 0 already there." in out
    assert "Export archive/export/v1/football.json: 2 helmet designs, 3 logos." in out
    assert "DRY RUN" in out
    assert not (tmp_path / "bucket").exists()


def test_publish_then_republish(site, tmp_path, cli):
    """--apply uploads every size and the export; a second run uploads nothing and keeps updated_at."""
    bucket = tmp_path / "bucket"
    out = cli(site, bucket, "--apply")
    assert "Published." in out
    store = publish.LocalStore(bucket)
    keys = store.keys("archive/")
    assert len([k for k in keys if k.endswith("original.png")]) == 8
    assert len([k for k in keys if k.endswith(".webp")]) == 8 * 5
    export = json.loads(store.get("archive/export/v1/football.json"))
    assert export["version"] == 1 and export["generated_at"] == "2026-12-16T12:00:00+00:00"
    assert [t["team"] for t in export["teams"]] == ["Raleigh", "St. Andrew's"]
    assert export["teams"][1] == {"team": "St. Andrew's", "slug": "st_andrews", "mshs": True, "level": "high_school"}
    raleigh, standrews = export["helmet_designs"]
    assert raleigh["key"] == "Raleigh/2017 Maroon" and [s["shell"] for s in raleigh["shells"]] == ["speed", "speedflex"]
    speed = raleigh["shells"][0]
    assert speed["number"] is None and speed["left"]["file"] == HELMETS[0]
    assert speed["left"]["prefix"].startswith(
        "archive/marks/football/raleigh/helmets_left/2017_maroon/2017_maroon_speed/"
    )
    assert keys >= {speed["left"]["prefix"] + n for n, _, _ in publish.SIZES}
    one = standrews["shells"][0]
    assert (standrews["colorway"], standrews["modifier"]) == ("Blue", "America")
    assert (one["shell"], one["number"], one["right"]) == ("speedflex", "12", None)
    logos = {lg["key"]: lg for lg in export["logos"]}
    assert set(logos) == {
        "Raleigh/2019 Baseball Secondary A/standard",
        "Raleigh/Athletics Primary/inverse",
        "Raleigh/Athletics Primary/standard",
    }
    assert logos["Raleigh/2019 Baseball Secondary A/standard"]["program"] == "baseball"
    assert json.loads(store.get(publish.STATE)) == {}

    again = cli(site, bucket, "--apply")
    assert "0 to upload, 8 already there." in again
    assert json.loads(store.get("archive/export/v1/football.json"))["helmet_designs"] == export["helmet_designs"]


def test_stadium_export(site, tmp_path, cli):
    """The stadiums are written beside the football export; a rename keeps the key, and a dropped key stops the run."""
    bucket, registry = tmp_path / "bucket", site / "configs" / "venues.yaml"
    store = publish.LocalStore(bucket)

    def stadiums() -> dict:
        """The published stadiums, by key."""
        return {v["key"]: v for v in json.loads(store.get("archive/export/v1/venues.json"))["venues"]}

    assert "Export archive/export/v1/venues.json: 4 stadiums." in cli(site, bucket, "--apply")
    first = stadiums()
    renasant = first["renasant_stadium"]
    assert (renasant["name"], renasant["city"], renasant["updated_at"]) == (
        "Renasant Stadium", "Hattiesburg", "2026-12-16T12:00:00+00:00",
    )  # fmt: skip
    assert renasant["former_names"] == [{"name": "M. M. Roberts Stadium", "first": None, "last": "2025-12-31"}]
    text = registry.read_text()
    registry.write_text(text.replace("  Renasant Stadium:\n", "  Newer Stadium:\n"))
    cli(site, bucket, "--apply")
    assert {**stadiums()["renasant_stadium"], "name": "Renasant Stadium"} == renasant
    registry.write_text(text.replace("    key: renasant_stadium\n", ""))
    with pytest.raises(SystemExit, match="permanent; put back in configs/venues.yaml: renasant_stadium"):
        cli(site, bucket, "--apply")


def test_progress_lines(site, tmp_path, cli, monkeypatch):
    """--apply prints a progress line every PROGRESS files and after the last; a run with nothing to upload prints none."""
    monkeypatch.setattr(publish, "PROGRESS", 3)
    out = cli(site, tmp_path / "bucket", "--apply")
    lines = [ln for ln in out.splitlines() if ln.startswith("Uploaded")]
    assert lines == ["Uploaded 3 of 8 files.", "Uploaded 6 of 8 files.", "Uploaded 8 of 8 files."]
    assert out.index("Uploaded 8 of 8") < out.index("Published.")
    again = cli(site, tmp_path / "bucket", "--apply")
    assert "Uploaded" not in again


def test_redrawn_file_is_swept_after_90_days(site, tmp_path, cli, monkeypatch):
    """A redrawn file gets a new prefix; the old one waits 90 days, then goes."""
    bucket = tmp_path / "bucket"
    cli(site, bucket, "--apply")
    store = publish.LocalStore(bucket)
    before = store.keys("archive/marks/")
    draw(site, seed=1)
    write_inventory(site)
    out = cli(site, bucket, "--apply")
    assert "8 to upload" in out and "8 images unreferenced" in out
    state = json.loads(store.get(publish.STATE))
    assert len(state) == 8 and set(state.values()) == {"2026-12-16"}
    assert before <= store.keys("archive/marks/")

    later = NOW + dt.timedelta(days=90)
    monkeypatch.setattr(publish.dt.datetime, "now", classmethod(lambda cls, tz=None: later))
    out = cli(site, bucket, "--apply")
    assert f"Sweep: {8 * len(publish.SIZES)} keys to delete" in out
    assert not before & store.keys("archive/marks/")
    assert json.loads(store.get(publish.STATE)) == {}


def test_other_exports_keep_their_images(site, tmp_path, cli):
    """An image another export points to is not swept."""
    bucket = tmp_path / "bucket"
    store = publish.LocalStore(bucket)
    store.put("archive/x/55555555/original.png", b"x", publish.IMMUTABLE)
    other = {"logos": [{"prefix": "archive/x/55555555/"}], "helmet_designs": []}
    store.put("archive/export/v1/baseball.json", json.dumps(other).encode(), publish.SHORT)
    store.put("archive/export/v1/notes.txt", b"ignored", publish.SHORT)
    out = cli(site, bucket, "--apply")
    assert "0 images unreferenced" in out


def test_stale_inventory_stops_before_writing(site, tmp_path, cli, capsys):
    """A file changed or missing since the inventory stops the run, naming it."""
    (assets_of(site) / HELMETS[0]).write_bytes(png_bytes((10, 10)))
    (assets_of(site) / LOGOS[0]).unlink()
    with pytest.raises(SystemExit, match="2 files can't be published"):
        cli(site, tmp_path / "bucket", "--apply")
    text = capsys.readouterr().out
    assert "differs from the inventory" in text and "missing" in text
    assert not (tmp_path / "bucket").exists()


def test_key_collision_stops(project, tmp_path, cli):
    """Two files whose keys collide stop the run."""
    override_configs(project, {"teams.yaml": {"teams": {"Co-Lin": {"mshs": True}, "CoLin": {"mshs": True}}}})
    for team in ("Co-Lin", "CoLin"):
        art(assets_of(project) / f"Marks/Logos/{team}/Logos Standard/Athletics Primary/Athletics Primary.png", (50, 50))
    write_inventory(project)
    with pytest.raises(SystemExit, match="Paths with the same key"):
        cli(project, tmp_path / "bucket")


def test_main_without_a_store_needs_r2(site, monkeypatch):
    """Without --store, the R2 variables are required."""
    for k in publish.R2_ENV:
        monkeypatch.delenv(k, raising=False)
    with pytest.raises(SystemExit, match="Set R2_ACCOUNT_ID"):
        main(monkeypatch, publish, "--root", str(site))
