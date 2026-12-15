"""Filters that drop a paper outright, rather than ranking it low.

Three of them:

  * a **predatory venue** denylist, read from `config/predatory.json`
  * an **excluded venue** list, read from `config/excluded.json`
  * an **impact factor floor**, `filters.min_impact_factor`

All three run after scoring and before storage, so a rejected paper never
reaches the database. They are deliberately separate from scoring: a low score
says "probably not for you today", while these say "not wanted at all".

The two venue lists use the same matching code and mean different things, and
that is why they are two files. `predatory.json` is a claim of fact: every
publisher in it appeared on Beall's list, on Cabells, or in a regulator's
findings. `excluded.json` is a claim of taste, and accuses nobody of anything.
Collapsing them would make the shipped file accuse a publisher of fraud
because a reader found its output noisy.

The floor only ever compares a KNOWN impact factor. A preprint has none by
definition, and a journal absent from `config/journals.json` has none on
record, which is not the same as having a low one: the shipped table covers
252 journals out of several thousand. Treating an absent figure as a failing
one would throw away most of the corpus, so both cases are kept.
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from typing import Any, Iterable

from .config import FiltersConfig
from .paths import EXCLUDED_FILE, PREDATORY_FILE
from .scoring.impact import normalise_issn, normalise_title

log = logging.getLogger(__name__)

_PARENTHETICAL = re.compile(r"\([^)]*\)")
_SUBTITLE = re.compile(r"\s:\s")


def main_titles(journal: str | None) -> list[str]:
    """The journal's own name(s), with NLM's additions stripped off.

    A term rule ("drop anything Iranian") has to read the main title and
    nothing else, because MEDLINE pads a journal title with two things that a
    word match would misread:

      * the publisher's city and country, in brackets -
        "Advanced Science (Weinheim, Baden-Wurttemberg, Germany)" is a
        German-published journal, not a German national one;
      * the owning society, after a colon -
        "Modern Pathology : an official journal of the United States and
        Canadian Academy of Pathology" is not a Canadian national journal.

    Both would be caught by a naive search for "germany" or "canadian", and
    both are good journals. So: drop anything in brackets, drop everything
    after " : ", and keep what is left.

    NLM also gives transliterated titles with their English name after an "="
    ("Zhonghua bing li xue za zhi = Chinese Journal of Pathology"). Those
    alternates are real titles of the same journal, so each is returned and
    each is tested.
    """
    if not journal:
        return []
    text = _PARENTHETICAL.sub(" ", str(journal))
    text = _SUBTITLE.split(text)[0]
    return [part for part in (p.strip() for p in text.split("=")) if part]


@dataclass(frozen=True)
class Rejection:
    """Why one paper was dropped. Carried into the log and the run summary."""

    rule: str        # "predatory" | "excluded" | "impact_floor"
    detail: str      # what matched, in words


class VenueIndex:
    """Matches a paper against a list of publishers and journals.

    A paper matches when any one of its identifiers does: the DOI's publisher
    prefix, the journal title, its ISO abbreviation, or its ISSN. The DOI
    prefix is the most reliable of the four, because a publisher keeps it
    across renames of the journals underneath it, and because journal names
    are not unique - "Biology", "Cells" and "Genes" are each used by more than
    one publisher, so a title rule can take an innocent journal with it.

    A prefix is not always usable, though. 10.1038 covers the whole of Nature
    Portfolio, so excluding one title published under it has to be done by
    title and ISSN instead.

    The same class loads both `predatory.json` and `excluded.json`: the files
    share a schema and differ only in what listing something there asserts.
    """

    #: Named in log lines and error messages, so the reader can tell which
    #: file a rule came from.
    label = "venue list"

    def __init__(self, doc: dict[str, Any] | None = None):
        self._prefixes: dict[str, str] = {}
        self._titles: dict[str, str] = {}
        self._issns: dict[str, str] = {}
        self._terms: dict[str, str] = {}
        self._term_exceptions: set[str] = set()

        doc = doc or {}
        for entry in doc.get("publishers") or []:
            if not isinstance(entry, dict):
                continue
            name = str(entry.get("name") or "").strip() or "an unnamed publisher"
            prefix = str(entry.get("doi_prefix") or "").strip()
            if prefix:
                self._prefixes[prefix] = name
            for title in entry.get("titles") or []:
                norm = normalise_title(title if isinstance(title, str) else None)
                if norm:
                    self._titles[norm] = name
            for issn in entry.get("issns") or []:
                norm = normalise_issn(issn if isinstance(issn, str) else None)
                if norm:
                    self._issns[norm] = name

        # Whole-word rules against the main title, for families of journals
        # too numerous and too changeable to list one by one.
        for entry in doc.get("title_terms") or []:
            if isinstance(entry, str):
                term, note = entry, ""
            elif isinstance(entry, dict):
                term, note = str(entry.get("term") or ""), str(entry.get("note") or "")
            else:
                continue
            term = term.strip().lower()
            if term:
                self._terms[term] = note

        for raw in doc.get("title_term_exceptions") or []:
            norm = normalise_title(raw if isinstance(raw, str) else None)
            if norm:
                self._term_exceptions.add(norm)

        for entry in doc.get("journals") or []:
            if not isinstance(entry, dict):
                continue
            title = str(entry.get("title") or "").strip()
            if not title:
                continue
            for key in (title, entry.get("abbrev")):
                norm = normalise_title(key if isinstance(key, str) else None)
                if norm:
                    self._titles.setdefault(norm, title)
            raw = entry.get("issn")
            for issn in raw if isinstance(raw, list) else [raw]:
                norm = normalise_issn(issn if isinstance(issn, str) else None)
                if norm:
                    self._issns.setdefault(norm, title)

    def __len__(self) -> int:
        named = (
            set(self._prefixes.values())
            | set(self._titles.values())
            | set(self._issns.values())
        )
        return len(named) + len(self._terms)

    @property
    def is_empty(self) -> bool:
        return not (self._prefixes or self._titles or self._issns or self._terms)

    @classmethod
    def load(cls, path=None) -> "VenueIndex":
        path = path or cls.default_path()
        if not path.exists():
            log.info("No %s at %s; that filter is off.", cls.label, path)
            return cls()
        try:
            doc = json.loads(path.read_text())
        except json.JSONDecodeError as exc:
            # A broken denylist must not silently become an empty one, so say
            # so loudly. It still fails open: dropping nothing is the safer
            # failure, because the alternative is dropping the wrong papers.
            log.error("%s is not valid JSON (%s); that filter is off.", path, exc)
            return cls()
        if not isinstance(doc, dict):
            log.error("%s must hold a JSON object; that filter is off.", path)
            return cls()
        return cls(doc)

    @classmethod
    def default_path(cls):
        return PREDATORY_FILE

    def match(
        self,
        *,
        doi: str | None = None,
        journal: str | None = None,
        abbrev: str | None = None,
        issn: str | None = None,
    ) -> str | None:
        """The matching rule, in words, or None when the paper is acceptable."""
        if doi:
            prefix = str(doi).strip().lower().split("/", 1)[0]
            name = self._prefixes.get(prefix)
            if name:
                return f"DOI prefix {prefix} ({name})"

        for candidate in (journal, abbrev):
            name = self._titles.get(normalise_title(candidate))
            if name:
                return f"journal '{str(candidate).strip()}' ({name})"

        norm_issn = normalise_issn(issn)
        if norm_issn:
            name = self._issns.get(norm_issn)
            if name:
                return f"ISSN {norm_issn} ({name})"

        if self._terms:
            matched = self._match_term(journal)
            if matched:
                return matched
        return None

    def _match_term(self, journal: str | None) -> str | None:
        """A whole-word term rule against the journal's own name.

        Whole words only: "indian" must not fire on "Indiana", and a rule is
        never a substring search. See main_titles for what counts as the name.
        """
        for title in main_titles(journal):
            if normalise_title(title) in self._term_exceptions:
                continue
            words = set(re.findall(r"[a-z]+", title.lower()))
            for term, note in self._terms.items():
                if term in words:
                    reason = f"'{term}' in the title '{title}'"
                    return f"{reason} ({note})" if note else reason
        return None


class PredatoryIndex(VenueIndex):
    """`config/predatory.json`: publishers with documented predatory conduct."""

    label = "predatory venue list"

    @classmethod
    def default_path(cls):
        return PREDATORY_FILE


class ExcludedIndex(VenueIndex):
    """`config/excluded.json`: venues the reader has chosen not to read.

    No claim about quality or conduct is made by anything in this file.
    """

    label = "excluded venue list"

    @classmethod
    def default_path(cls):
        return EXCLUDED_FILE


class PaperFilter:
    """Applies every drop filter to scored records."""

    def __init__(
        self,
        filters: FiltersConfig,
        predatory: VenueIndex | None = None,
        excluded: VenueIndex | None = None,
    ):
        self.filters = filters
        self.predatory = (
            predatory if predatory is not None
            else (PredatoryIndex.load() if filters.exclude_predatory else PredatoryIndex())
        )
        self.excluded = (
            excluded if excluded is not None
            else (ExcludedIndex.load() if filters.exclude_venues else ExcludedIndex())
        )

    @property
    def active(self) -> bool:
        return bool(
            self.filters.min_impact_factor > 0
            or (self.filters.exclude_predatory and not self.predatory.is_empty)
            or (self.filters.exclude_venues and not self.excluded.is_empty)
        )

    def reject(self, record: dict[str, Any]) -> Rejection | None:
        """Why this record should be dropped, or None to keep it.

        `record` is a scored paper record or a database row: anything with
        doi, journal, journal_abbrev, issn, impact_factor and is_preprint.
        """
        if self.filters.exclude_predatory:
            matched = self.predatory.match(
                doi=record.get("doi"),
                journal=record.get("journal"),
                abbrev=record.get("journal_abbrev"),
                issn=record.get("issn"),
            )
            if matched:
                return Rejection("predatory", matched)

        if self.filters.exclude_venues:
            matched = self.excluded.match(
                doi=record.get("doi"),
                journal=record.get("journal"),
                abbrev=record.get("journal_abbrev"),
                issn=record.get("issn"),
            )
            if matched:
                return Rejection("excluded", matched)

        floor = self.filters.min_impact_factor
        if floor > 0 and not record.get("is_preprint"):
            # Only a figure we actually have. None means "not in the journal
            # table", which is an absence of evidence, not evidence of a weak
            # journal; see this module's docstring.
            raw = record.get("impact_factor")
            if raw is not None:
                try:
                    found = float(raw)
                except (TypeError, ValueError):
                    found = None
                if found is not None and found < floor:
                    return Rejection(
                        "impact_floor",
                        f"{record.get('journal') or 'journal'} has IF {found:g}, "
                        f"below the floor of {floor:g}",
                    )
        return None

    def split(
        self, records: Iterable[dict[str, Any]]
    ) -> tuple[list[dict[str, Any]], list[tuple[dict[str, Any], Rejection]]]:
        """Partition records into (kept, [(dropped, why), ...])."""
        kept: list[dict[str, Any]] = []
        dropped: list[tuple[dict[str, Any], Rejection]] = []
        for record in records:
            why = self.reject(record)
            if why is None:
                kept.append(record)
            else:
                dropped.append((record, why))
        return kept, dropped


def summarise(dropped: list[tuple[dict[str, Any], Rejection]]) -> dict[str, int]:
    """Count drops per rule, for the run summary."""
    counts: dict[str, int] = {}
    for _, why in dropped:
        counts[why.rule] = counts.get(why.rule, 0) + 1
    return counts


def log_drops(dropped: list[tuple[dict[str, Any], Rejection]], sample: int = 20) -> None:
    """Log what was dropped and why.

    Every drop is logged at debug level, and the first few at info, because a
    filter that removes papers invisibly is a filter nobody can audit. A
    mis-typed DOI prefix in the denylist shows up here before it shows up as a
    digest that is quietly missing a journal.
    """
    for index, (record, why) in enumerate(dropped):
        message = "Dropped %r (%s): %s"
        args = (str(record.get("title") or "")[:90], why.rule, why.detail)
        if index < sample:
            log.info(message, *args)
        else:
            log.debug(message, *args)
