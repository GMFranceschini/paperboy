"""The drop filters: predatory venues and the impact factor floor."""

import json

import pytest
import yaml

from paperboy.config import ConfigError, FiltersConfig, load_config
from paperboy.filters import (
    ExcludedIndex,
    main_titles,
    PaperFilter,
    PredatoryIndex,
    VenueIndex,
    summarise,
)

PROSE = "CRISPR genome editing and base editing in primary human cells and tissues."


DENYLIST = {
    "publishers": [
        {"name": "OMICS Publishing Group", "doi_prefix": "10.4172"},
        {
            "name": "World Academy of Science, Engineering and Technology",
            "titles": ["International Journal of Medical and Health Sciences"],
            "issns": ["1307-6892"],
        },
    ],
    "journals": [
        {"title": "Journal of Invented Results", "abbrev": "J Invent Res"},
    ],
}


@pytest.fixture
def index():
    return PredatoryIndex(DENYLIST)


def paper(**overrides):
    record = {
        "doi": "10.1038/s41586-024-00001-0",
        "title": "A real paper",
        "journal": "Nature",
        "journal_abbrev": "Nature",
        "issn": "0028-0836",
        "impact_factor": 50.5,
        "is_preprint": False,
    }
    record.update(overrides)
    return record


# ---------------------------------------------------------------- denylist


def test_matches_on_doi_prefix(index):
    assert "10.4172" in index.match(doi="10.4172/2157-7013.1000123")


def test_doi_prefix_match_ignores_case_and_space(index):
    assert index.match(doi="  10.4172/ABC.999  ")


def test_matches_on_title_abbrev_and_issn(index):
    assert index.match(journal="journal of invented results")
    assert index.match(abbrev="J. Invent. Res.")
    assert index.match(issn="1307-6892")


def test_leaves_legitimate_venues_alone(index):
    assert index.match(doi="10.1038/s41586-024-00001-0", journal="Nature") is None
    # A near miss on the prefix is not a match: 10.41720 is someone else.
    assert index.match(doi="10.41720/x.1") is None


def test_missing_file_disables_the_filter(tmp_path):
    loaded = PredatoryIndex.load(tmp_path / "absent.json")
    assert loaded.is_empty
    assert loaded.match(doi="10.4172/x.1") is None


def test_broken_file_fails_open(tmp_path, caplog):
    path = tmp_path / "predatory.json"
    path.write_text("{not json")
    loaded = PredatoryIndex.load(path)
    assert loaded.is_empty
    assert "not valid JSON" in caplog.text


def test_shipped_denylist_parses_and_names_every_publisher():
    from paperboy.paths import PREDATORY_FILE

    doc = json.loads(PREDATORY_FILE.read_text())
    assert doc["publishers"], "the shipped list should not be empty"
    for entry in doc["publishers"]:
        assert entry.get("name"), entry
        # Every row must be matchable on something, or it is decoration.
        assert entry.get("doi_prefix") or entry.get("titles") or entry.get("issns"), entry
    loaded = PredatoryIndex(doc)
    assert not loaded.is_empty


# ---------------------------------------------------------------- IF floor


def test_floor_drops_a_known_low_impact_factor():
    pf = PaperFilter(FiltersConfig(min_impact_factor=3.0), PredatoryIndex(), ExcludedIndex())
    why = pf.reject(paper(journal="PLoS One", impact_factor=2.9))
    assert why is not None
    assert why.rule == "impact_floor"
    assert "2.9" in why.detail


def test_floor_keeps_a_paper_exactly_at_the_floor():
    pf = PaperFilter(FiltersConfig(min_impact_factor=3.0), PredatoryIndex(), ExcludedIndex())
    assert pf.reject(paper(impact_factor=3.0)) is None


def test_floor_keeps_preprints():
    """A preprint has no impact factor; the floor must not read that as zero."""
    pf = PaperFilter(FiltersConfig(min_impact_factor=3.0), PredatoryIndex(), ExcludedIndex())
    assert pf.reject(paper(is_preprint=True, journal=None, impact_factor=None)) is None


def test_floor_keeps_journals_absent_from_the_table():
    """An unlisted journal has no figure on record, which is not a low one."""
    pf = PaperFilter(FiltersConfig(min_impact_factor=3.0), PredatoryIndex(), ExcludedIndex())
    assert pf.reject(paper(journal="Journal of Small But Real Things", impact_factor=None)) is None


def test_zero_floor_drops_nothing():
    pf = PaperFilter(FiltersConfig(min_impact_factor=0.0), PredatoryIndex(), ExcludedIndex())
    assert pf.reject(paper(impact_factor=0.4)) is None
    assert not pf.active


def test_predatory_wins_over_the_floor(index):
    """A predatory venue is reported as such even when it also fails the floor."""
    pf = PaperFilter(FiltersConfig(min_impact_factor=3.0), index, ExcludedIndex())
    why = pf.reject(paper(doi="10.4172/x.1", impact_factor=1.0))
    assert why.rule == "predatory"


# ---------------------------------------------------------------- splitting


def test_split_partitions_and_counts(index):
    pf = PaperFilter(FiltersConfig(min_impact_factor=3.0), index, ExcludedIndex())
    records = [
        paper(),
        paper(doi="10.4172/a.1"),
        paper(journal="PLoS One", impact_factor=2.9),
        paper(is_preprint=True, impact_factor=None),
    ]
    kept, dropped = pf.split(records)
    assert len(kept) == 2
    assert summarise(dropped) == {"predatory": 1, "impact_floor": 1}


def test_filter_is_inactive_when_nothing_is_configured():
    pf = PaperFilter(
        FiltersConfig(min_impact_factor=0.0, exclude_predatory=False, exclude_venues=False),
        PredatoryIndex(),
        ExcludedIndex(),
    )
    assert not pf.active


def test_exclude_predatory_off_ignores_the_denylist(index):
    pf = PaperFilter(
        FiltersConfig(min_impact_factor=0.0, exclude_predatory=False), index, ExcludedIndex()
    )
    assert pf.reject(paper(doi="10.4172/x.1")) is None


# ---------------------------------------------------------------- config


def base_document(**filters):
    return {
        "topics": [{"name": "Genome editing", "weight": 1.0, "prose": PROSE, "pubmed": ""}],
        "filters": filters,
    }


def write_config(tmp_path, **filters):
    path = tmp_path / "interests.yaml"
    path.write_text(yaml.safe_dump(base_document(**filters)), encoding="utf-8")
    return path


def test_config_reads_the_filters_block(tmp_path):
    cfg = load_config(write_config(tmp_path, min_impact_factor=3, exclude_predatory=False))
    assert cfg.filters.min_impact_factor == 3.0
    assert cfg.filters.exclude_predatory is False


def test_config_defaults_to_no_floor(tmp_path):
    cfg = load_config(write_config(tmp_path))
    assert cfg.filters.min_impact_factor == 0.0
    assert cfg.filters.exclude_predatory is True


def test_config_rejects_a_negative_floor(tmp_path):
    with pytest.raises(ConfigError, match="cannot be negative"):
        load_config(write_config(tmp_path, min_impact_factor=-1))


def test_config_rejects_a_non_numeric_floor(tmp_path):
    with pytest.raises(ConfigError, match="must be a number"):
        load_config(write_config(tmp_path, min_impact_factor="high"))


def test_config_warns_when_the_floor_exceeds_the_cap(tmp_path, caplog):
    path = tmp_path / "interests.yaml"
    document = base_document(min_impact_factor=200)
    document["scoring"] = {"impact_factor_cap": 60.0}
    path.write_text(yaml.safe_dump(document), encoding="utf-8")
    load_config(path)
    assert "drops every journal paper" in caplog.text


def test_shipped_example_sets_the_floor_and_the_denylist():
    from paperboy.paths import INTERESTS_EXAMPLE

    cfg = load_config(INTERESTS_EXAMPLE)
    assert cfg.filters.min_impact_factor == 3.0
    assert cfg.filters.exclude_predatory is True


# ---------------------------------------------------------------- stored papers

from datetime import timedelta  # noqa: E402

from paperboy import db  # noqa: E402
from paperboy.config import EmbeddingConfig, Scoring, StorageConfig, Topic, Config  # noqa: E402
from paperboy.pipeline import purge_filtered, today_utc  # noqa: E402

from test_db import make  # noqa: E402


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_FILE", tmp_path / "test.db")
    return tmp_path


def pipeline_config(**filters):
    return Config(
        topics=(Topic("Hi-C", 1.0, "Chromosome conformation capture.", ""),),
        scoring=Scoring(),
        embedding=EmbeddingConfig(backend="hashing"),
        storage=StorageConfig(vacuum=False),
        filters=FiltersConfig(**filters),
    )


def stored(**overrides):
    """A stored paper record, matching the columns purge_filtered reads."""
    record = make(overrides.pop("ext_id", "1"))
    record.update(overrides)
    return record


def test_purge_removes_papers_the_floor_now_rejects(store):
    with db.session() as conn:
        db.upsert_papers(
            conn,
            [
                stored(ext_id="keep", journal="Nature", impact_factor=50.5),
                stored(ext_id="drop", journal="PLoS One", impact_factor=2.9),
            ],
        )
    cfg = pipeline_config(min_impact_factor=3.0, exclude_predatory=False, exclude_venues=False)
    with db.session() as conn:
        counts = purge_filtered(conn, cfg)
        remaining = [r["ext_id"] for r in conn.execute("SELECT ext_id FROM papers")]
    assert counts == {"impact_floor": 1}
    assert remaining == ["keep"]


def test_purge_keeps_a_saved_paper(store):
    """Starring a paper outlasts a filter added afterwards."""
    with db.session() as conn:
        db.upsert_papers(conn, [stored(ext_id="starred", journal="PLoS One", impact_factor=2.9)])
        paper_id = conn.execute("SELECT id FROM papers").fetchone()["id"]
        db.set_saved(conn, paper_id, True)
    cfg = pipeline_config(min_impact_factor=3.0, exclude_predatory=False, exclude_venues=False)
    with db.session() as conn:
        assert purge_filtered(conn, cfg) == {}
        assert conn.execute("SELECT COUNT(*) AS n FROM papers").fetchone()["n"] == 1


def test_purge_removes_a_predatory_venue_added_later(store):
    with db.session() as conn:
        db.upsert_papers(
            conn,
            [
                stored(ext_id="ok", doi="10.1038/real"),
                stored(ext_id="bad", doi="10.4172/fake.1"),
            ],
        )
    cfg = pipeline_config(min_impact_factor=0.0, exclude_predatory=True, exclude_venues=False)
    with db.session() as conn:
        counts = purge_filtered(
            conn, cfg, PaperFilter(cfg.filters, PredatoryIndex(DENYLIST), ExcludedIndex())
        )
        remaining = [r["ext_id"] for r in conn.execute("SELECT ext_id FROM papers")]
    assert counts == {"predatory": 1}
    assert remaining == ["ok"]


def test_purge_does_nothing_when_no_filter_is_active(store):
    with db.session() as conn:
        db.upsert_papers(conn, [stored(ext_id="1", journal="PLoS One", impact_factor=2.9)])
    cfg = pipeline_config(min_impact_factor=0.0, exclude_predatory=False, exclude_venues=False)
    with db.session() as conn:
        assert purge_filtered(conn, cfg) == {}
        assert conn.execute("SELECT COUNT(*) AS n FROM papers").fetchone()["n"] == 1


def test_purge_keeps_preprints_and_unlisted_journals(store):
    with db.session() as conn:
        db.upsert_papers(
            conn,
            [
                make("pre", preprint=True),
                stored(ext_id="unlisted", journal="Journal of Real Work", impact_factor=None),
            ],
        )
    cfg = pipeline_config(min_impact_factor=3.0, exclude_predatory=False, exclude_venues=False)
    with db.session() as conn:
        assert purge_filtered(conn, cfg) == {}
        assert conn.execute("SELECT COUNT(*) AS n FROM papers").fetchone()["n"] == 2


# ---------------------------------------------------------------- end to end


def fetched(ext_id, journal, abbrev, issn=None, doi=None, preprint=False):
    """A record shaped like one coming back from a source fetcher."""
    today = today_utc().isoformat()
    return {
        "source": "biorxiv" if preprint else "pubmed",
        "ext_id": ext_id,
        "doi": doi,
        "title": f"Chromatin loops in {journal or 'a preprint'}",
        "abstract": "Hi-C contact maps and loop extrusion by cohesin and CTCF.",
        "journal": journal,
        "journal_abbrev": abbrev,
        "issn": issn,
        "authors": ["Doe J"],
        "author_count": 1,
        "url": f"https://example.org/{ext_id}",
        "is_preprint": preprint,
        "published_on": today,
        "pub_date": today,
    }


def test_run_fetch_never_stores_a_rejected_paper(store, monkeypatch):
    """The floor and the denylist both act before anything reaches the database."""
    from paperboy import pipeline

    records = [
        fetched("high", "Nature", "Nature", "0028-0836"),
        fetched("low", "PLoS One", "PLoS One"),
        fetched("predatory", "Some Open Journal", None, doi="10.4172/soj.1"),
        fetched("preprint", None, None, preprint=True),
    ]
    monkeypatch.setattr(pipeline, "fetch_pubmed", lambda *a, **k: list(records))
    monkeypatch.setattr(pipeline, "fetch_biorxiv", lambda *a, **k: [])

    cfg = pipeline_config(min_impact_factor=3.0, exclude_predatory=True, exclude_venues=False)
    paper_filter = PaperFilter(cfg.filters, PredatoryIndex(DENYLIST), ExcludedIndex())
    summary = pipeline.run_fetch(config=cfg, paper_filter=paper_filter)

    assert summary["fetched"] == 4
    assert summary["kept"] == 2
    assert summary["filtered_out"] == {"impact_floor": 1, "predatory": 1}
    with db.session() as conn:
        rows = sorted(r["ext_id"] for r in conn.execute("SELECT ext_id FROM papers"))
    assert rows == ["high", "preprint"]


# ---------------------------------------------------------------- excluded venues


@pytest.fixture
def shipped_excluded():
    return ExcludedIndex.load()


def test_shipped_list_excludes_the_whole_mdpi_group(shipped_excluded):
    """Any 10.3390 DOI, whichever MDPI journal it is."""
    for doi, journal in (
        ("10.3390/ijms25010001", "International journal of molecular sciences"),
        ("10.3390/cancers16020300", "Cancers"),
        ("10.3390/genes15010042", "Genes"),
        ("10.3390/epigenomes8010003", "Epigenomes"),
        ("10.3390/ani14010001", "Animals : an open access journal from MDPI"),
    ):
        assert shipped_excluded.match(doi=doi, journal=journal), journal


def test_shipped_list_excludes_scientific_reports(shipped_excluded):
    assert shipped_excluded.match(journal="Scientific reports")
    assert shipped_excluded.match(abbrev="Sci Rep")
    assert shipped_excluded.match(issn="2045-2322")


def test_excluding_scientific_reports_spares_the_rest_of_nature_portfolio(shipped_excluded):
    """10.1038 is shared, so the prefix must never be the rule that matches."""
    for doi, journal in (
        ("10.1038/s41586-024-07000-0", "Nature"),
        ("10.1038/s41588-024-01600-5", "Nature genetics"),
        ("10.1038/s41592-024-02100-4", "Nature methods"),
        ("10.1038/s41467-024-45000-1", "Nature communications"),
    ):
        assert shipped_excluded.match(doi=doi, journal=journal) is None, journal


def test_titles_shared_with_other_publishers_are_not_matched_by_name(shipped_excluded):
    """'Biology' and 'Cells' are MDPI titles, but not only MDPI titles.

    Matching the group by DOI prefix is what keeps a same-named journal from
    another publisher out of the net.
    """
    for journal in ("Biology", "Cells", "Genes", "Life", "Current oncology"):
        assert shipped_excluded.match(journal=journal, doi="10.1016/j.x.2024.01.001") is None


def test_excluded_rule_is_reported_separately_from_predatory(index):
    """The two lists mean different things, so a drop says which one it was."""
    pf = PaperFilter(
        FiltersConfig(min_impact_factor=3.0), index, ExcludedIndex.load()
    )
    predatory = pf.reject(paper(doi="10.4172/x.1"))
    excluded = pf.reject(paper(doi="10.3390/ijms1", journal="Int J Mol Sci", impact_factor=None))
    assert predatory.rule == "predatory"
    assert excluded.rule == "excluded"
    assert "MDPI" in excluded.detail


def test_exclude_venues_off_keeps_them(shipped_excluded):
    pf = PaperFilter(
        FiltersConfig(min_impact_factor=0.0, exclude_venues=False),
        PredatoryIndex(),
        shipped_excluded,
    )
    assert pf.reject(paper(doi="10.3390/ijms1")) is None
    assert pf.reject(paper(journal="Scientific reports", impact_factor=3.8)) is None


def test_scientific_reports_clears_the_floor_but_is_still_excluded(shipped_excluded):
    """IF 3.8 passes a floor of 3: the exclusion is doing the work, not the floor."""
    pf = PaperFilter(FiltersConfig(min_impact_factor=3.0), PredatoryIndex(), shipped_excluded)
    why = pf.reject(paper(journal="Scientific reports", journal_abbrev="Sci Rep",
                          issn="2045-2322", impact_factor=3.8))
    assert why.rule == "excluded"


def test_shipped_excluded_file_parses_and_every_row_is_matchable():
    from paperboy.paths import EXCLUDED_FILE

    doc = json.loads(EXCLUDED_FILE.read_text())
    for entry in doc.get("publishers") or []:
        assert entry.get("name"), entry
        assert entry.get("doi_prefix") or entry.get("titles") or entry.get("issns"), entry
    for entry in doc.get("journals") or []:
        assert entry.get("title"), entry
    assert not ExcludedIndex(doc).is_empty


def test_the_two_lists_load_from_different_files():
    assert PredatoryIndex.default_path().name == "predatory.json"
    assert ExcludedIndex.default_path().name == "excluded.json"
    assert issubclass(PredatoryIndex, VenueIndex)
    assert issubclass(ExcludedIndex, VenueIndex)


def test_config_reads_the_venue_switch(tmp_path):
    cfg = load_config(write_config(tmp_path, exclude_venues=False))
    assert cfg.filters.exclude_venues is False


def test_shipped_example_excludes_venues():
    from paperboy.paths import INTERESTS_EXAMPLE

    assert load_config(INTERESTS_EXAMPLE).filters.exclude_venues is True


def test_run_fetch_drops_mdpi_and_scientific_reports(store, monkeypatch):
    from paperboy import pipeline

    records = [
        fetched("nature", "Nature", "Nature", "0028-0836", doi="10.1038/s41586-1"),
        fetched("ijms", "International journal of molecular sciences", "Int J Mol Sci",
                doi="10.3390/ijms25010001"),
        fetched("cancers", "Cancers", "Cancers", doi="10.3390/cancers16020300"),
        fetched("scirep", "Scientific reports", "Sci Rep", "2045-2322",
                doi="10.1038/s41598-024-50000-0"),
    ]
    monkeypatch.setattr(pipeline, "fetch_pubmed", lambda *a, **k: list(records))
    monkeypatch.setattr(pipeline, "fetch_biorxiv", lambda *a, **k: [])

    cfg = pipeline_config(min_impact_factor=3.0, exclude_predatory=True, exclude_venues=True)
    summary = pipeline.run_fetch(
        config=cfg, paper_filter=PaperFilter(cfg.filters, PredatoryIndex(), ExcludedIndex.load())
    )

    assert summary["filtered_out"] == {"excluded": 3}
    with db.session() as conn:
        rows = [r["ext_id"] for r in conn.execute("SELECT ext_id FROM papers")]
    assert rows == ["nature"]


# ---------------------------------------------------------------- title terms


def test_main_title_strips_place_of_publication():
    """NLM appends the publisher's city and country in brackets."""
    assert main_titles("Advanced science (Weinheim, Baden-Wurttemberg, Germany)") == [
        "Advanced science"
    ]
    assert main_titles("Traffic (Copenhagen, Denmark)") == ["Traffic"]


def test_main_title_strips_the_owning_society():
    """Everything after ' : ' names the society, not the journal."""
    assert main_titles(
        "Modern pathology : an official journal of the United States and "
        "Canadian Academy of Pathology, Inc"
    ) == ["Modern pathology"]


def test_main_title_keeps_every_transliterated_alternate():
    assert main_titles("Zhonghua bing li xue za zhi = Chinese journal of pathology") == [
        "Zhonghua bing li xue za zhi",
        "Chinese journal of pathology",
    ]


def test_main_title_of_nothing_is_nothing():
    assert main_titles(None) == []
    assert main_titles("") == []


def test_terms_drop_national_journals(shipped_excluded):
    for journal in (
        "Iranian journal of pathology",
        "Chinese medical journal",
        "Turkish journal of pharmaceutical sciences",
        "Italian journal of pediatrics",
        "Brazilian journal of otorhinolaryngology",
        "The Canadian journal of urology",
        "Polish journal of pathology : official journal of the Polish Society of Pathologists",
        "Indian journal of clinical biochemistry : IJCB",
        "German medical science",
    ):
        assert shipped_excluded.match(journal=journal), journal


def test_terms_reach_a_transliterated_english_alternate(shipped_excluded):
    why = shipped_excluded.match(
        journal="Zhonghua bing li xue za zhi = Chinese journal of pathology"
    )
    assert why and "chinese" in why


def test_terms_ignore_the_place_of_publication(shipped_excluded):
    """A journal published in Germany is not a German national journal."""
    for journal in (
        "Advanced science (Weinheim, Baden-Wurttemberg, Germany)",
        "Small (Weinheim an der Bergstrasse, Germany)",
        "Brain pathology (Zurich, Switzerland)",
        "Lung cancer (Amsterdam, Netherlands)",
        "Clinics (Sao Paulo, Brazil)",
        "Contemporary oncology (Poznan, Poland)",
        "Journal of chemotherapy (Florence, Italy)",
    ):
        assert shipped_excluded.match(journal=journal) is None, journal


def test_terms_ignore_the_owning_society(shipped_excluded):
    """A society with national members does not make the journal national."""
    for journal in (
        "Modern pathology : an official journal of the United States and "
        "Canadian Academy of Pathology, Inc",
        "Neuropathology : official journal of the Japanese Society of Neuropathology",
        "Gastric cancer : official journal of the International Gastric Cancer "
        "Association and the Japanese Gastric Cancer Association",
        "Neurological sciences : official journal of the Italian Neurological Society",
    ):
        assert shipped_excluded.match(journal=journal) is None, journal


def test_broad_and_regional_terms_are_kept(shipped_excluded):
    """American, European, British, Asian and African name journals worth reading."""
    for journal in (
        "The American journal of human genetics",
        "American journal of cancer research",
        "European heart journal",
        "European journal of medicinal chemistry",
        "British journal of haematology",
        "British journal of cancer",
        "Asian Pacific journal of cancer prevention : APJCP",
        "African journal of paediatric surgery : AJPS",
    ):
        assert shipped_excluded.match(journal=journal) is None, journal


def test_national_is_not_a_term(shipped_excluded):
    """It would take PNAS and the JNCI with it."""
    for journal in (
        "Proceedings of the National Academy of Sciences of the United States of America",
        "Journal of the National Cancer Institute",
        "National Science Review",
    ):
        assert shipped_excluded.match(journal=journal) is None, journal


def test_terms_match_whole_words_only(shipped_excluded):
    """A term is never a substring search."""
    assert shipped_excluded.match(journal="Indiana journal of medicine") is None
    assert shipped_excluded.match(journal="Chinatown health survey") is None
    assert shipped_excluded.match(journal="Germanium and other semiconductors") is None
    assert shipped_excluded.match(journal="Iranology quarterly") is None


def test_an_exception_spares_one_title():
    index = ExcludedIndex(
        {
            "title_terms": [{"term": "chinese", "note": "national journal"}],
            "title_term_exceptions": ["Chinese Medical Journal"],
        }
    )
    assert index.match(journal="Chinese medical journal") is None
    assert index.match(journal="Chinese journal of pathology")


def test_terms_alone_make_the_index_active():
    index = ExcludedIndex({"title_terms": ["iranian"]})
    assert not index.is_empty
    assert index.match(journal="Iranian journal of pathology")


def test_a_bare_string_term_works_as_well_as_a_mapping():
    index = ExcludedIndex({"title_terms": ["iranian", {"term": "turkish", "note": "n"}]})
    assert index.match(journal="Iranian journal of x")
    assert "(n)" in index.match(journal="Turkish journal of y")


#: Journals in the impact table that a term rule removes on purpose. Anything
#: not listed here must survive, so a term added later cannot quietly take a
#: curated journal with it. Scientific Reports is absent because its own
#: explicit rule excludes it, not a term.
TERM_CASUALTIES = {"Science China Life Sciences"}


def test_only_known_impact_table_journals_are_caught_by_a_term(shipped_excluded):
    """A term must not remove a curated journal unless that is a decision.

    Science China Life Sciences, IF 9.1, is a national journal caught by the
    country noun "china". Dropping it is the point of the rule, and recording
    it here is what keeps the next term from doing the same thing by accident.
    """
    from paperboy.paths import JOURNALS_FILE

    caught = set()
    for entry in json.loads(JOURNALS_FILE.read_text())["journals"]:
        for name in (entry["title"], entry.get("abbrev")):
            why = shipped_excluded.match(journal=name)
            if why is not None and "in the title" in why:
                caught.add(entry["title"])
    assert caught == TERM_CASUALTIES


def test_country_nouns_catch_journals_no_adjective_would(shipped_excluded):
    """Not every national journal says "Chinese"; some say "China"."""
    for journal in (
        "Science China. Life sciences",
        "Journal of obstetrics and gynaecology of India",
        "Hong Kong medical journal",
    ):
        assert shipped_excluded.match(journal=journal), journal


def test_country_nouns_still_ignore_the_place_of_publication(shipped_excluded):
    """The whole reason matching nouns is safe: brackets are stripped first."""
    for journal in (
        "Advanced science (Weinheim, Baden-Wurttemberg, Germany)",
        "Traffic (Copenhagen, Denmark)",
        "Lung cancer (Amsterdam, Netherlands)",
        "GigaByte (Hong Kong, China)",
        "Plants (Basel, Switzerland)",
        "Medicina (Kaunas, Lithuania)",
    ):
        assert shipped_excluded.match(journal=journal) is None, journal


def test_ambiguous_country_nouns_are_not_terms():
    """Words that are also ordinary words, or other places."""
    from paperboy.paths import EXCLUDED_FILE

    terms = {
        (t if isinstance(t, str) else t["term"]).lower()
        for t in json.loads(EXCLUDED_FILE.read_text())["title_terms"]
    }
    for risky in ("turkey", "wales", "scotland", "jordan", "georgia", "chad", "guinea"):
        assert risky not in terms, risky


def test_shipped_terms_exclude_none_of_the_broad_adjectives():
    from paperboy.paths import EXCLUDED_FILE

    terms = {
        (t if isinstance(t, str) else t["term"]).lower()
        for t in json.loads(EXCLUDED_FILE.read_text())["title_terms"]
    }
    for kept in ("american", "european", "british", "asian", "african", "national"):
        assert kept not in terms, kept


# ---------------------------------------------------------------- society journals

#: Journals that must never be filtered out, whatever the term list grows into.
#: Learned societies and their journals are the real exceptions: the society's
#: name is national or regional far more often than the journal is, and in a
#: stored title it sits after the " : " that main_titles throws away. Each
#: entry is spelled as PubMed stores it, subtitle included, because that
#: subtitle is exactly where a term rule goes wrong.
SOCIETY_JOURNALS = (
    # EMBO
    "The EMBO journal",
    "EMBO reports",
    "EMBO molecular medicine",
    "Molecular systems biology",
    # AACR
    "Cancer research",
    "Clinical cancer research : an official journal of the American Association "
    "for Cancer Research",
    "Cancer discovery",
    "Molecular cancer therapeutics",
    "Cancer epidemiology, biomarkers & prevention : a publication of the American "
    "Association for Cancer Research",
    # EACR and the European societies
    "European journal of cancer",
    "Molecular oncology",
    "Annals of oncology : official journal of the European Society for Medical Oncology",
    "European heart journal",
    "The FEBS journal",
    # NEJM, and the other general medical journals
    "The New England journal of medicine",
    "NEJM evidence",
    "JAMA",
    "BMJ",
    "The Lancet",
    # National bodies whose journals are anything but parochial
    "Proceedings of the National Academy of Sciences of the United States of America",
    "Journal of the National Cancer Institute",
    "Journal of clinical oncology : official journal of the American Society of "
    "Clinical Oncology",
    "The American journal of human genetics",
    "British journal of cancer",
    "British journal of haematology",
)


@pytest.mark.parametrize("journal", SOCIETY_JOURNALS)
def test_society_journals_are_never_filtered(journal):
    """The acceptance test for the venue filters.

    These survive for three separate reasons, and each is load-bearing: the
    society's name is stripped with the subtitle, "american"/"european"/
    "british"/"national" are not terms, and neither is "england".
    """
    pf = PaperFilter(FiltersConfig(min_impact_factor=3.0))
    assert pf.excluded.match(journal=journal) is None
    assert pf.predatory.match(journal=journal) is None


def test_england_and_britain_are_not_terms():
    """Adding either would drop the New England Journal of Medicine."""
    from paperboy.paths import EXCLUDED_FILE

    terms = {
        (t if isinstance(t, str) else t["term"]).lower()
        for t in json.loads(EXCLUDED_FILE.read_text())["title_terms"]
    }
    for kept in ("england", "britain", "america", "europe", "usa"):
        assert kept not in terms, kept
