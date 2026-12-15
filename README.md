<p align="center">
  <img src="assets/banner.png" alt="Paperboy — a local literature radar for biological research" width="880">
</p>

# Paperboy

A local literature radar for biological research. It fetches new papers every
day, scores them against your interests, and gives you the top 10 for the day,
the week and the month.

Everything runs on your machine. No account, no API key, no data leaves the
Mac except the queries sent to PubMed and bioRxiv.

> **This repository is AI-coded.** Paperboy was written by Claude Opus 5, directed
> and reviewed by its author. Read it before you rely on it.

---

## What it does

1. **Fetches** new papers once a day from PubMed, bioRxiv and medRxiv.
2. **Scores** each one on topic relevance and journal impact.
3. **Ranks** them into three digests: day, week and month, each reaching a
   few days further back so nothing is missed at the edge.
4. **Serves** them at `http://127.0.0.1:8713`, where you can also edit your topics.

---

## Quickstart

Four steps. Everything else in this file is detail you can come back for.

### 1. Install

Needs **Python 3.12**, on **macOS** or **Linux**. `Paperboy.app` is Mac-only.
About 150 MB of disk.

```bash
git clone https://github.com/GMFranceschini/paperboy.git
cd paperboy
scripts/install.sh
```

> On macOS, keep the folder out of `~/Desktop`, `~/Documents` and `~/Downloads`.
> macOS blocks background jobs from reading those, and the daily fetch then
> fails. `~/Paperboy` is a good home.

### 2. Fill the database

It starts empty, so there is nothing to rank until you fetch.

```bash
bin/paperboy fetch --backfill 7
```

### 3. Set your topics

**This is the step that decides whether Paperboy is useful to you.** The five
topics in `config/interests.yaml` are an example, not a default worth keeping.

```bash
bin/paperboy serve      # then open http://127.0.0.1:8713 and press Topics
```

Describe each topic in a sentence or two of plain prose, the way you would to a
colleague — that text is what abstracts are matched against, and rich wording
beats keywords. Press **Save & rescore**. If you edit the file by hand instead,
run `bin/paperboy rescore` afterwards.

Full guidance: [Setting your topics](#setting-your-topics).

### 4. Keep it current

```bash
scripts/install_schedule.sh       # fetch every day at 07:00
scripts/build_app.sh --desktop    # a double-clickable Paperboy.app (macOS)
```

Then **double-click `Paperboy.app`** whenever you want to read: it starts the
server, opens the page and exits, leaving the server running in the background.

### Day to day

The page has three digest tabs — **Day**, **Week**, **Month** — plus a
**Saved** tab, a search box over everything stored, and the **Topics** editor.
Press **☆ Save** on a paper to keep it: a saved paper is never pruned.

```bash
bin/paperboy serve                    # the web UI
bin/paperboy top week --limit 20      # or read it in the terminal
bin/paperboy search "loop extrusion"  # search every stored paper
bin/paperboy saved                    # the ones you starred
bin/paperboy status                   # is the server running?
bin/paperboy stop                     # stop it
bin/paperboy doctor                   # health check
```

---

# Full documentation

- [Install](#install) — requirements, the installer, doing it by hand
- [Coming from Loki](#coming-from-loki) — move your topics across, start fresh
- [The app](#the-app) — `Paperboy.app`, rebuilding it, why it exits straight away
- [Daily use](#daily-use) — every command, and the daily schedule
- [Setting your topics](#setting-your-topics) — how to write prose that matches
- [How ranking works](#how-ranking-works) — relevance, tags, impact, windows
- [Saving and searching](#saving-and-searching) — the star and the search box
- [Keeping the database small](#keeping-the-database-small) — retention and pruning
- [Tuning it](#tuning-it) — symptom-to-setting table
- [Privacy and network access](#privacy-and-network-access) — what leaves the Mac
- [Where the data comes from](#where-the-data-comes-from) — sources and terms
- [Layout](#layout) · [API](#api) · [Tests](#tests) ·
  [Troubleshooting](#troubleshooting) · [Adding more sources](#adding-more-sources) ·
  [Licence](#licence)

---

## Install

### What you need

| | |
|---|---|
| **Python 3.12** | Pinned in `.python-version`. 3.13 is not supported yet: `pyproject.toml` caps it. |
| **macOS or Linux** | `scripts/install_schedule.sh` installs the daily fetch as a `launchd` agent on macOS and as a systemd user timer on Linux. On any other system it exits with a message and installs nothing. |
| **macOS, for the app** | `Paperboy.app` and `scripts/build_app.sh` are Mac-only. Everything else, including the command line and the web UI, is portable. |
| **~150 MB disk** | 30 MB embedding model, plus the SQLite database. Pruning holds it near 50 MB; see [Keeping the database small](#keeping-the-database-small). |
| **Network** | Only to reach PubMed and bioRxiv. Everything else is local. |

[uv](https://docs.astral.sh/uv/) is optional but recommended; the installer
falls back to `python3.12 -m venv` when uv is absent.

### Set it up

```bash
git clone https://github.com/GMFranceschini/paperboy.git
cd paperboy
scripts/install.sh
```

That creates `.venv`, installs the dependencies, runs the test suite and then
`bin/paperboy doctor`. The first run downloads the embedding model, which is why it
takes a minute. After that Paperboy works offline apart from the fetching itself.

The installer is safe to rerun and takes two optional flags:

```bash
scripts/install.sh --schedule   # also install the daily 07:00 fetch
scripts/install.sh --app        # also build Paperboy.app onto the Desktop
```

### Do it by hand instead

```bash
uv venv --python 3.12 .venv
uv pip install -e ".[dev]"      # or: .venv/bin/pip install -e ".[dev]"
bin/paperboy doctor
```

### First run

The database starts empty, so fill it before expecting a digest:

```bash
bin/paperboy fetch --backfill 7     # the last week; 30 also works, it just takes longer
bin/paperboy top week               # see it in the terminal
bin/paperboy serve                  # or open http://127.0.0.1:8713
```

Then **set your topics** — this is the step that decides whether Paperboy is useful
to you. The five shipped in `config/interests.yaml` are an example, not a
default worth keeping. See [Setting your topics](#setting-your-topics).

Finally, if you want it to keep itself current:

```bash
scripts/install_schedule.sh     # daily at 07:00
scripts/build_app.sh --desktop  # the double-clickable launcher (macOS)
```

### Where to put the folder

On macOS, keep it out of `~/Desktop`, `~/Documents` and `~/Downloads`. macOS
privacy protection blocks background jobs from reading those, and the daily
fetch then fails with `Operation not permitted`. `~/Paperboy` is a good home.
Linux has no equivalent restriction.

---

## Coming from Loki

Paperboy was called Loki in its first version. The package, the command, the
database file, the app bundle and the scheduled job all have different names
now.

**Nothing migrates itself.** No code looks for the old names, and none will be
added. Treat it as a fresh install that inherits one file.

The file is `config/interests.yaml`. Your topics are the part you wrote and the
part that decides whether any of this is useful. Everything else — the stored
papers, the scores, the background vector — is derived, and a week of fetching
rebuilds it.

```bash
# 1. Shut the old install down.
cd ~/Loki
bin/loki stop
scripts/install_schedule.sh --remove

# 2. Clone the new one and carry your topics across.
git clone https://github.com/GMFranceschini/paperboy.git ~/Paperboy
cp config/interests.yaml ~/Paperboy/config/interests.yaml

# 3. Set it up.
cd ~/Paperboy
scripts/install.sh
bin/paperboy fetch --backfill 7
scripts/install_schedule.sh
scripts/build_app.sh --apps
```

Three things need your hand afterwards:

- **Trash the old `Loki.app`.** macOS protects app bundles on the Desktop, so
  the build script will not always remove one for you. Find it in
  `/Applications`, on the Desktop, or in the old project folder, and drag it to
  the Trash. Left in place it still starts a server on port 8713 from a project
  that no longer exists.
- **`LOKI_*` environment variables are gone.** If your shell profile sets
  `LOKI_ROOT`, `LOKI_DATA`, `LOKI_PORT` or `LOKI_ALLOWED_HOSTS`, rename them to
  `PAPERBOY_*`. They are not read under the old names, and a stale `LOKI_DATA`
  points at nothing.
- **Delete `~/Loki` once the new install works.** Keep it until then: it holds
  the only copy of your old database, and `bin/paperboy stats` is how you
  confirm you no longer need it.

> **Starred papers do not come across.** There is no export, and the star lives
> in the database. If you have papers saved, run `bin/loki saved` in the old
> install first and keep the list somewhere, then star them again once the new
> one has fetched. Check before you delete the old folder.

---

## The app

`Paperboy.app` is a thin launcher around `bin/paperboy serve`. Double-clicking it:

1. Opens the page if Paperboy is already running, and does nothing else.
2. Otherwise starts the server detached, then opens your browser once it is up.
3. Exits immediately either way.

```bash
bin/paperboy status    # is the server running?
bin/paperboy stop      # stop it
```

Drag it from `/Applications` to the Dock to keep it there.

The daily fetch is separate and runs whether the server is up or not, so your
digests stay current even with everything closed.

> **Why the launcher exits straight away.** A shell script has no Cocoa event
> loop. If it stayed in the foreground it would hold a Dock slot, never answer
> the system's Apple Events, and get marked *not responding* — and macOS would
> then try to re-activate that stuck instance instead of launching, so clicking
> the icon would do nothing at all. Exiting immediately avoids the whole class
> of problem.

> **Replacing an installed copy.** macOS protects existing app bundles, and the
> Desktop on top of that, so the build script cannot overwrite one from a
> terminal. Drag the old `Paperboy.app` to the Trash in Finder first, then rerun
> `scripts/build_app.sh --desktop`.

Rebuild or reinstall it with:

```bash
scripts/build_app.sh              # rebuild in the project folder
scripts/build_app.sh --desktop    # and put a copy on the Desktop
scripts/build_app.sh --apps       # and put a copy in /Applications
```

Installing a copy removes the one in the project folder and registers the
installed one with LaunchServices, so exactly one `Paperboy.app` exists and the
launcher can find it. Keep both and macOS has two bundles claiming the same
identifier, which is enough to make the app disappear from Spotlight.

> **If you move the `~/Paperboy` folder, rerun `scripts/build_app.sh --desktop`.**
> The launcher holds the absolute path to the project, so a moved folder leaves
> the old app pointing nowhere. It will tell you so in a dialog rather than
> failing silently.

Problems starting up are written to `data/logs/app.log` and shown in a dialog,
since an app launched from Finder has nowhere else to report them.

## Daily use

```bash
bin/paperboy serve                  # web UI at http://127.0.0.1:8713
bin/paperboy top day                # today's top 10 in the terminal
bin/paperboy top week --limit 20    # top 20 for the last 7 days
bin/paperboy top month --json       # machine-readable
bin/paperboy fetch                  # fetch now (the schedule does this for you)
bin/paperboy fetch --backfill 14    # fill in the last two weeks
bin/paperboy search "loop extrusion"  # full-text search over everything stored
bin/paperboy search cohesin --order date --limit 5
bin/paperboy saved                  # the papers you starred
bin/paperboy status                 # is the server running?
bin/paperboy stop                   # stop the server
bin/paperboy prune                  # drop history older than the digests reach
bin/paperboy stats                  # what is stored
bin/paperboy doctor                 # health check
```

### The daily schedule

```bash
scripts/install_schedule.sh                     # fetch every day at 07:00
scripts/install_schedule.sh 6 30                # move it to 06:30
scripts/install_schedule.sh --remove            # turn it off
```

One script, two schedulers. It reads `uname` and installs a `launchd` agent on
macOS, or a systemd user timer on Linux. On any other system it prints the
command to schedule yourself and installs nothing.

Each run covers the last 3 days, because PubMed keeps indexing papers for a
while after they appear. Re-seen papers are updated, never duplicated. A run
takes about two minutes.

#### macOS

The job is a `launchd` agent at `~/Library/LaunchAgents/com.paperboy.daily.plist`.

```bash
launchctl list | grep com.paperboy.daily                 # is it registered
launchctl kickstart -p gui/$(id -u)/com.paperboy.daily   # run it right now
tail -f data/logs/launchd.err.log                        # watch it work
```

If the Mac is asleep at 07:00, launchd runs the job when it wakes.

> **Keep this folder out of `~/Desktop`, `~/Documents` and `~/Downloads`.**
> macOS privacy protection blocks background jobs from reading those folders,
> and the daily fetch fails with `Operation not permitted`. That is why Paperboy
> lives in `~/Paperboy`.

#### Linux

The job is a systemd user timer. The script writes two units into
`~/.config/systemd/user/`, then enables the timer.

```bash
systemctl --user list-timers paperboy-fetch.timer      # when does it run next
systemctl --user start --no-block paperboy-fetch.service   # run it right now
journalctl --user -u paperboy-fetch.service            # what happened
tail -f data/logs/paperboy.log                         # watch it work
```

Use `--no-block` to run it now. Without that flag, `systemctl --user start`
waits for the fetch to finish, which takes about two minutes and looks like a
hang.

The units are `Type=oneshot`, with `Persistent=true` on the timer. That is the
launchd behaviour: a run missed while the machine was off happens at the next
boot.

`systemctl --user` jobs only run while you are logged in. To let the timer fire
when you are not:

```bash
loginctl enable-linger "$USER"
```

<details>
<summary>The two units, if you would rather write them by hand</summary>

`~/.config/systemd/user/paperboy-fetch.service`

```ini
[Unit]
Description=Paperboy daily literature fetch

[Service]
Type=oneshot
WorkingDirectory=/path/to/paperboy
ExecStart=/path/to/paperboy/bin/paperboy fetch --backfill 3 --log-file
TimeoutStartSec=30min
Nice=10
IOSchedulingClass=idle
```

`~/.config/systemd/user/paperboy-fetch.timer`

```ini
[Unit]
Description=Run the Paperboy fetch daily

[Timer]
OnCalendar=*-*-* 07:00:00
Persistent=true

[Install]
WantedBy=timers.target
```

```bash
systemctl --user daemon-reload
systemctl --user enable --now paperboy-fetch.timer
```

</details>

#### No launchd, no systemd

Schedule the fetch with whatever your system has. A cron entry for 07:00:

```cron
0 7 * * * cd /path/to/paperboy && bin/paperboy fetch --backfill 3 --log-file
```

---

## Setting your topics

This is the part that decides what you see. Two ways to edit it:

**In the web UI** — press **Topics**, or go to
`http://127.0.0.1:8713/#topics`. Edit, then press **Save & rescore**. Your
changes are written to `config/interests.yaml` and every stored paper is
rescored immediately.

**In the file** — edit `config/interests.yaml` directly, then run
`bin/paperboy rescore`. The UI and the file are the same thing; editing one shows
up in the other. The previous version is kept as `interests.yaml.bak`.

Each topic has four parts:

| Field | What it does |
|---|---|
| `name` | The tag shown on each paper. It also counts towards matching, so keep it about the same subject as the description. |
| `weight` | Relative importance. A topic at `0.5` needs roughly twice the similarity of a topic at `1.0` to rank equally. |
| `prose` | **The important one.** One to three sentences describing the topic in natural language. This is what abstracts are compared against. |
| `pubmed` | A PubMed query that pre-filters what gets downloaded. Optional. |

### Write the prose like you would describe it to a colleague

Relevance is semantic, not keyword matching. Full sentences work much better
than a list of terms, because the comparison is between meanings.

```yaml
# Good — rich, specific, reads like a description
prose: >
  CRISPR-Cas genome editing, base editing and prime editing. Delivery of
  editors into primary human cells and in vivo tissues. Editing efficiency,
  specificity, off-target effects and therapeutic correction of mutations.

# Weak — too sparse to match against
prose: "CRISPR, editing, Cas9"
```

### The PubMed query is a filter, not the ranking

`pubmed` only decides what gets **downloaded**; `prose` decides what gets
**ranked**. Keep the query broad. If it is too narrow, good papers never reach
the scorer.

Preprints work differently: bioRxiv and medRxiv have no keyword search, so Paperboy
downloads everything posted each day and lets relevance do the filtering. New
topics therefore work on preprints straight away, but only reach PubMed once
you give them a query and run a fetch.

### Keep the name and the description about the same thing

The name is what you see on a paper; the description is what papers are
matched against. If you rename a topic but leave the old description, every
tag becomes wrong — the label says one thing and the matching does another.
`topic_name_weight` (0.35) blends the name into the matching to soften this,
but it cannot rescue a description about a different subject. Rename and
rewrite together.

### After adding a topic

Saving rescores what is already stored. To pull in older papers that match a
new topic, run a backfill:

```bash
bin/paperboy fetch --backfill 30
```

---

## How ranking works

Each paper gets a score from 0 to 1:

```
score = 0.7 × relevance  +  0.3 × impact
```

Both weights live under `scoring:` in `config/interests.yaml`, and the
**Topics** dialog has a **Score balance** slider for them: drag towards *topic
match* to follow the subject wherever it is published, or towards *impact
factor* to favour the bigger journals. The two always sum to 1, so the slider
sets one number, not two that could disagree. Moving it rescores every stored
paper, because a score only means something against one balance.

Preprints have no impact factor and take a flat value, so leaning towards
impact pushes them down the list.

### Relevance

The title and abstract are embedded locally with a small static model
(`model2vec`, 256 dimensions) and compared against your topic prose by cosine
similarity.

Before comparing, Paperboy subtracts a **background vector**: the mean embedding of
recent literature. This matters more than it sounds. Any two life-science
abstracts are quite similar to each other — they share vocabulary, structure
and hedging — so without this step a paper on knee surgery scores nearly as
high against genome-editing prose as a real genome-editing paper does. On the
test corpus, subtracting the background dropped an off-topic seismology
abstract from 0.28 to 0.09 while on-topic papers stayed near 0.45.

The background is seeded from `config/background.npy` and re-estimated from
your own corpus as it grows. When it changes, every stored paper is rescored
automatically, so all scores stay on one scale.

The result is squashed from `[sim_floor, sim_ceiling]` onto 0–1. Raise
`sim_floor` to be stricter. Papers below `min_relevance` are stored but never
shown.

### Tags

Tags are the topic labels on each paper. A paper can carry several, or none.

- A topic is tagged only when its similarity clears `tag_min_sim` (0.20).
- Further topics are tagged when they reach `tag_relative` (0.80) of the best
  one, up to `max_tags` (3). Set `tag_relative: 1.0` for exactly one tag.
- A paper that matches nothing confidently is shown as **no clear topic**. It
  is still ranked; it is simply not labelled, which is more honest than
  attaching the least-bad topic.

Tags are chosen by **raw** similarity while ranking uses the **weighted**
similarity. So lowering a topic's weight pushes its papers down the list
without renaming what they are about.

### Impact

The journal's impact factor, looked up in `config/journals.json` by title, ISO
abbreviation or ISSN, then log-compressed:

```
impact = log(1 + IF) / log(1 + cap)      # cap defaults to 60
```

Log compression means the gap between IF 2 and IF 10 counts for more than the
gap between IF 50 and IF 90 — which is the right shape, since the difference
between a minor and a solid journal matters more than between two famous ones.

- **Preprints** have no impact factor, so they take a flat `preprint_impact`
  (0.33, about an IF of 6). Raise it to favour preprints, lower it to bury them.
- **Journals not in the table** score `unknown_journal_impact` (0.20).

> **About the impact factors.** `config/journals.json` holds 252 hand-curated
> approximate values for major biology and biomedical journals. Impact factors
> are not available from any free API, and this is not licensed JCR data. The
> numbers are approximate and drift year to year. Treat them as a prestige
> prior, not a measurement. Correct or extend the file freely — add a row, fix
> a number — then run `bin/paperboy rescore`.

### What gets thrown away

Retractions, errata, corrigenda, editorials, comments and similar notices are
dropped at parse time. They carry a journal's full prestige but no science, so
a retraction notice in a high-impact journal would otherwise outrank real work.

Journal front matter goes the same way: News & Views, commentaries,
correspondence and book reviews. PubMed types most of these as plain journal
articles, so the publication type cannot be used. What gives them away is that
PubMed holds no abstract for them, while a research paper always has one. Any
PubMed record without an abstract is therefore dropped.

The abstract is also the text relevance is measured on, so a paper without one
is ranked on its journal alone. That is how a one-page News & Views in a strong
journal used to reach the top of a digest.

Only an entirely missing abstract counts. A short abstract is kept: a Cell
Press Preview does carry two or three sentences about someone else's paper, but
so do some genuine short reports, and an uncertain case is better kept than
lost.

### Filters

Scoring decides how interesting a paper is. Filters decide whether it belongs
here at all. A filtered paper is dropped at fetch time and never stored, so a
filter is a stronger statement than a low score:

```yaml
filters:
  min_impact_factor: 3.0
  exclude_predatory: true
  exclude_venues: true
```

Change either and run `bin/paperboy rescore`. That applies the new rule to
papers already on disk and deletes the ones it now rejects, because a filter
that only looks forward leaves the digest showing what it was written to
remove. **Starred papers are kept regardless** — saving one said it matters,
and a rule added afterwards does not undo that.

#### The impact factor floor

`min_impact_factor` drops journal papers below the given impact factor, and `0`
switches it off. It is a narrower rule than it looks, and deliberately so:
**only a known impact factor is compared.**

| What the paper is | Impact factor on record | What the floor does |
|---|---|---|
| In `config/journals.json`, below the floor | yes | dropped |
| In `config/journals.json`, at or above | yes | kept |
| A journal absent from the table | none | **kept** |
| A preprint | none by definition | **kept** |

An absent figure is an absence of evidence, not evidence of a weak journal. The
shipped table lists 252 journals out of several thousand, and preprints have no
impact factor at all, so reading "no figure" as "fails the floor" would throw
away most of what Paperboy fetches — on a typical corpus, around 96% of it.

The practical consequence is that the floor starts out almost inert: a floor of
3 matches only six rows in the shipped table. To make it bite, add the journals
you actually read to `config/journals.json`. Every row you add is a journal the
floor can then judge.

#### Predatory venues

`exclude_predatory` drops papers from the publishers listed in
`config/predatory.json`, matched on **DOI prefix**, journal title, ISO
abbreviation or ISSN. The DOI prefix is the most reliable of the four, because
a publisher keeps it across renames of the journals underneath it.

> **About this list.** It is a short, hand-curated starting point, not a
> register. There is no free, authoritative, current list of predatory
> journals: Beall's list has been offline since 2017 and Cabells' Predatory
> Reports is licensed. Every publisher in the shipped file appeared on Beall's
> list, on Cabells, or in a regulator's findings, and every DOI prefix was
> checked against the Crossref prefix API so it names the publisher it claims
> to. Review it before you trust it. "Predatory" is a judgement, not a
> measurement.

Expect it to catch very little. PubMed does not index most of these publishers,
and bioRxiv and medRxiv have no journal to match, so the filter is a guard
against the day a delisted title does slip into MEDLINE rather than a sieve
that runs hot. Nothing in the shipped file is a comment on journals that are
merely high-volume or unfashionable — add those to the `journals` list yourself
if you want them gone.

Every drop is logged with the rule that caused it, under `data/logs`, so a
mis-typed DOI prefix shows up as a log line rather than as a digest that is
quietly missing a journal.

#### Venues you have ruled out

`exclude_venues` drops papers from `config/excluded.json`, which has the same
schema and the same matching as the predatory list and means something quite
different. **`predatory.json` is a claim of fact** — every publisher in it
appeared on Beall's list, on Cabells, or in a regulator's findings.
**`excluded.json` is a claim of taste**, and accuses nobody of anything: a
venue is in it because you would rather not read it. The two are separate
files so that a shipped file named "predatory" never ends up accusing a
publisher of fraud because a reader found its output noisy.

It ships excluding:

| Venue | Matched on | Why that key |
|---|---|---|
| **The MDPI group** (~450 journals) | DOI prefix `10.3390` | The title list is long and changes, and several MDPI titles — *Biology*, *Cells*, *Genes*, *Life*, *Diagnostics*, *Current Oncology* — are names other publishers use too, so a title rule would take innocent journals with it. |
| **Scientific Reports** | Title, abbreviation and ISSN `2045-2322` | Its DOI prefix `10.1038` belongs to the whole of Nature Portfolio. Excluding the prefix would also remove *Nature*, *Nature Genetics*, *Nature Methods* and *Nature Communications*. |

Scientific Reports is Nature Portfolio, not MDPI, and at IF 3.8 it clears a
floor of 3 comfortably — so the exclusion is what removes it, not the floor.

**National journals** are handled by `title_terms`, a whole-word rule for
families too numerous to list. 239 terms: the nationality adjectives
(`chinese`, `iranian`, `turkish`, `german`) and the country nouns (`china`,
`iran`, `india`, `oman`) alike. The nouns are not redundant — *Science China
Life Sciences* and the *Journal of Obstetrics and Gynaecology of India* are
national journals that no adjective would catch.

The rule reads the **main title only**, which is the whole trick. NLM pads a
journal title with two things a word match would misread:

| Stored title | Why a naive match fails |
|---|---|
| `Advanced Science (Weinheim, Baden-Wurttemberg, Germany)` | Published in Germany. IF 14.3. Not a German national journal. |
| `Modern Pathology : ... United States and Canadian Academy of Pathology` | A society with Canadian members owns it. |

So anything in brackets goes, everything after `" : "` goes, and what is left
is the journal's own name. Stripping the brackets is also what makes matching
a bare country noun safe: `germany` never reaches the word test for *Advanced
Science*, because it sits in the place of publication. Transliterated titles carry their English name after
an `=`, and each alternate is tested, which is what catches
`Zhonghua bing li xue za zhi = Chinese Journal of Pathology`. Matching is on
whole words, so `indian` never fires on `Indiana`.

Deliberately **not** terms:

- `american`, `european` and `british` — each names a few journals worth
  reading (*American Journal of Human Genetics*, *European Heart Journal*,
  *British Journal of Cancer*).
- `asian` and `african` — continents, not countries.
- `national` — it would drop *PNAS* and the *Journal of the National Cancer
  Institute*.
- A few country nouns that are also ordinary words or shared place names —
  `turkey` (the bird, in veterinary titles), `wales` (New South Wales),
  `scotland`, `jordan`, `georgia`, `chad`, `guinea`. Those countries' journals
  are covered by the nationality adjective instead.

To keep one national journal you do read, add its title to
`title_term_exceptions`; it is matched exactly and spared.

A test pins the exact set of `config/journals.json` journals that a term
removes — currently just *Science China Life Sciences*, IF 9.1. A term added
later that catches another curated journal fails that test rather than quietly
taking it.

**Society journals need no exception.** EMBO, AACR, EACR, NEJM, ASCO, ESMO,
the FEBS and Lancet titles, PNAS and the JNCI are all retained as they stand,
for three separate reasons that each carry weight: a society's name sits after
the `" : "` the main-title rule discards, `american`/`european`/`british`/
`national` are not terms, and neither is `england`. A society's name is
national or regional far more often than its journal is — "an official journal
of the American Association for Cancer Research" is *Clinical Cancer Research*
— so the test suite pins a list of them and fails if a new term ever reaches
one.

Set `exclude_venues: false` to ignore the file without emptying it.

### The digest windows

Each window **ends at the reference date** and reaches `window_padding_days`
(10) further back than its nominal length, because a paper worth reading now
was often posted or indexed a few days earlier, and journals backdate:

| Tab | Base | Padding | Actual span |
|---|---|---|---|
| Day | 1 day | 5 | 6 days |
| Week | 7 days | 10 | 17 days |
| Month | 30 days | 10 | 40 days |

The padding only reaches backwards. Nothing is published after the reference
date, so extending a window forwards would be asking for papers from the
future: it can only ever match a record whose date is wrong.

`window_padding_days` takes either one number for every window, or a figure
per window when you want the day list held tighter than the month:

```yaml
scoring:
  window_padding_days: 10      # every window

scoring:
  window_padding_days:         # or one at a time
    day: 5
    week: 10
    month: 10
```

An unnamed window falls back to `default:` if you give one, and to 0 otherwise.
Set a window to 0 for a strict calendar window.

The windows stay nested, so anything in the day list also appears in the week
and month lists. Per-window padding could break that — a heavily padded day
against an unpadded week would cross — so a wider window is pulled back to its
neighbour's start rather than allowed to sit inside it.

### Preprint and published version of the same paper

When a preprint later appears as a journal article with the same DOI, the
preprint record is removed so the digest shows one entry, not two.

---

## Saving and searching

The three digest tabs answer *what should I read now*. These two answer
*what do I have*.

### Save a paper

Press **☆ Save** on any paper. It then appears in the **Saved** tab, newest
first, and the tab shows a count.

A saved paper is kept on two counts that matter:

- **Pruning never deletes it.** Saving is therefore how a paper outlives the
  window it was found in. Everything else older than the retention cutoff goes.
- **It is listed whatever its score.** No relevance floor and no date window
  apply to the Saved tab. It is there because you put it there.

A later fetch that re-reads the same paper updates its metadata and leaves the
star alone.

```bash
bin/paperboy saved                  # list them, newest save first
bin/paperboy saved --json           # machine-readable
```

### Search everything stored

The search box in the top bar covers the **title and abstract of every stored
paper** — the whole database, not the current window, with no relevance floor.
A paper too far down to reach a digest is still findable here.

- **A word fragment matches what it starts.** `methylat` finds methylation,
  methylated and methylate.
- **More words narrow the result.** They are ANDed.
- **Quote a phrase** to keep it together: `"loop extrusion"`.
- Order the results by score, by best text match, or by date.

```bash
bin/paperboy search "loop extrusion"
bin/paperboy search cohesin --order match --limit 5
bin/paperboy search methylation --saved     # only among your saved papers
```

The index is SQLite FTS5, stored beside the papers. It holds no second copy of
the abstracts — it indexes the table in place — and it is built once, the first
time a database that predates it is opened.

---

## Keeping the database small

Paperboy stores roughly **430 new papers a day**, about 1.8 MB. A digest only ever
reaches back the month window plus its padding — 39 days with the shipped
settings — so everything older is kept but never shown again. Left alone the
database would grow by about **0.7 GB a year** and never shrink.

So a prune runs automatically at the end of every fetch:

- Papers published before the retention cutoff are deleted.
- The fetch-run log is trimmed to its newest `keep_runs` rows.
- Log files past `max_log_bytes` are cut back to their most recent half.
  The scheduler appends to its log on every run and never rotates it.
- The freed pages are returned to the filesystem. SQLite does not shrink a
  file on its own, so without this the space is reused but never given back.

```yaml
storage:
  retention_days: 60      # 0 keeps everything, as Paperboy did before
  keep_runs: 200
  max_log_bytes: 5000000
  vacuum: true
```

At 60 days the database settles near **50 MB** instead of growing without
limit.

> **The retention can never cut into a digest.** Whatever `retention_days`
> says, the cutoff is clamped to the deepest window reach, so a paper the
> month list could still show is never deleted. Ask for 5 days and you get 39,
> and Paperboy says so. The headroom above that — 21 days by default — is what
> lets you set the **As of** date back a few weeks and still see full lists.

> **Saved papers are never pruned**, however old they get. If you want to keep
> a paper, press the star; see [Saving and searching](#saving-and-searching).

Run it yourself at any time:

```bash
bin/paperboy prune --dry-run           # report what would go, delete nothing
bin/paperboy prune                     # prune now
bin/paperboy prune --older-than 90     # just this once, keep 90 days
```

To keep everything forever, set `retention_days: 0`. The file will grow
indefinitely, which is a reasonable choice if you want the archive and have
the disk; `bin/paperboy stats` will tell you how large it has become.

---

## Tuning it

Everything below is in `config/interests.yaml`.

| Symptom | What to change |
|---|---|
| Too many loosely related papers | Raise `sim_floor` (0.10 → 0.15) or `min_relevance`. |
| Famous journals crowd out the rest | Slide **Score balance** towards topic match, in **Topics**. |
| Too few high-profile papers | Slide **Score balance** towards impact factor, or raise `impact_factor_cap`. |
| Preprints dominate | Lower `preprint_impact` (0.33 → 0.20). |
| You want preprints first | Raise `preprint_impact` (0.33 → 0.50). |
| One topic swamps the others | Lower its `weight`. |
| A topic returns nothing from PubMed | Its `pubmed` query is too narrow. |
| Tags look wrong or arbitrary | The topic's description probably describes something other than its name. Rewrite them together. |
| Too many papers tagged with everything | Raise `tag_relative` towards 1.0, or raise `tag_min_sim`. |
| Too many papers show "no clear topic" | Lower `tag_min_sim` (0.20 → 0.15). |
| Day list is too wide or too narrow | Change `window_padding_days`, which can be set per window. |
| Weak journals keep appearing | Raise `min_impact_factor`, and add those journals to `config/journals.json` so the floor can see them. |
| A journal you trust disappeared | It is below `min_impact_factor`, or on one of the two venue lists. Check `data/logs`: every drop is logged with the rule that caused it. |
| You want MDPI or Scientific Reports back | Remove the row from `config/excluded.json`, or set `exclude_venues: false`. |
| A national journal you do read vanished | Add its exact title to `title_term_exceptions` in `config/excluded.json`. |

After any change: `bin/paperboy rescore` (or **Save & rescore** in the UI).
A rescore also re-applies the filters, so it can delete papers as well as
re-rank them. Starred papers are never deleted.

---

## Privacy and network access

Paperboy is a local program. It has no account, no telemetry and no cloud component.

**What leaves your Mac.** Only the queries themselves: your PubMed search
strings go to NCBI, and bioRxiv/medRxiv are asked for each day's postings. Your
topic prose, your database and your reading are never uploaded. Scoring,
and tagging all run locally — the embedding model is downloaded
once and then used offline, and no language model is called at any point.

**Your contact details.** `sources.pubmed.contact_email` is blank by default
and Paperboy sends a generic User-Agent. NCBI asks heavy users for an address so
they can get in touch; fill it in only if you want to be identifiable to them.

**The server listens on loopback only.** `bin/paperboy serve` binds `127.0.0.1`, so
nothing outside the machine can connect. Loopback alone is not a boundary that
browsers respect, though, so two further checks are enforced on every request:

- **Host header.** A request addressed to anything but a loopback name is
  refused with `421`. This defeats DNS rebinding, where a name the attacker
  controls resolves to `127.0.0.1` and their page becomes same-origin with Paperboy.
- **Origin header.** A `POST`, `PUT`, `PATCH` or `DELETE` carrying a foreign
  `Origin` is refused with `403`. A cross-site `POST` needs no preflight, so
  without this any page you had open could trigger a fetch or rewrite your topics.

To reach Paperboy by another name on purpose — a reverse proxy, a container, another
machine on your LAN — name it explicitly, and remember the API has no
authentication of its own:

```bash
PAPERBOY_ALLOWED_HOSTS=paperboy.lan bin/paperboy serve --host 0.0.0.0
```

**The API is unauthenticated.** That is deliberate and safe while it is bound to
loopback. Do not expose it to a network you do not trust.

---

## Where the data comes from

| Source | What Paperboy asks for | Terms |
|---|---|---|
| **PubMed** (NCBI E-utilities) | Title, abstract, journal, authors, DOI for records matching your queries | Public domain records. NCBI asks for ≤3 requests/second without an API key, 10 with one; Paperboy rate-limits itself to stay under both. |
| **bioRxiv / medRxiv** | Everything posted in the date range | Free API. Preprint abstracts are posted by their authors, usually under a Creative Commons licence. |

Abstracts are stored in your local `data/paperboy.db` and shown to you, which is
ordinary personal research use. They stay on your machine: `data/` is
git-ignored, so cloning or publishing this repository never carries anyone's
abstracts with it. If you redistribute a database, the abstracts in it are
still the publishers' and authors' material, not yours.

`config/journals.json` holds 252 approximate impact factors, hand-curated for
ranking. Individual impact factors are facts, not anyone's copyright, but the
file is deliberately not a copy of a licensed JCR dataset and must not be
treated as one. It is a prestige prior, nothing more.

The embedding model, `minishlab/potion-base-8M`, is downloaded from Hugging Face
at first use under its own licence. It is not redistributed here.

All Python dependencies are MIT or BSD licensed. The icon in `assets/icon.svg`
and the banner in `assets/banner.svg` were drawn for this project: plain
geometric shapes, containing no third-party, stock or emoji artwork.

---

## Layout

```
~/Paperboy/
├── Paperboy.app              double-clickable launcher (generated; removed
│                             once you install a copy, so only one bundle exists)
├── assets/                   icon and banner artwork
├── assets/icon.svg           the app icon; everything else is generated from it
├── assets/banner.svg         the README banner; banner.png is rendered from it
├── bin/paperboy              the command you run
├── config/
│   ├── interests.yaml        your topics and all scoring settings
│   ├── journals.json         journal → impact factor table (editable)
│   ├── predatory.json        publishers with documented predatory conduct
│   ├── excluded.json         venues you have ruled out (editable)
│   └── background.npy        seed background vector
├── data/
│   ├── paperboy.db           SQLite: every paper and score
│   └── logs/                 fetch logs, including the scheduled runs
├── paperboy/                 the Python package
│   ├── sources/              PubMed and bioRxiv fetchers
│   ├── scoring/              embeddings, impact lookup, combination
│   ├── pipeline.py           fetch → score → store
│   ├── server.py             the JSON API
│   └── cli.py                the command line
├── web/                      the single-page UI
├── scripts/
│   ├── install.sh            one-command setup from a fresh clone
│   ├── install_schedule.sh   the daily job: launchd or a systemd timer
│   ├── build_app.sh          builds Paperboy.app
│   ├── make_icon.sh          rebuilds icon.png and paperboy.icns from icon.svg
│   └── svg2png.swift         the fallback SVG rasteriser make_icon.sh uses
└── tests/                    204 tests: bin/paperboy is not needed, use pytest
```

Your data is just a SQLite file. Query it directly whenever you want:

```bash
sqlite3 data/paperboy.db \
  "SELECT score, journal, title FROM papers ORDER BY score DESC LIMIT 10;"
```

---

## API

| Endpoint | Purpose |
|---|---|
| `GET /api/digests?date=&limit=` | All three windows in one call |
| `GET /api/digest?window=day\|week\|month` | One window |
| `GET /api/topics` · `PUT /api/topics` | Read and save the topic profile and the score balance |
| `GET /api/search?q=&order=&limit=&offset=` | Full-text search; `order` is `score`, `match` or `date` |
| `GET /api/saved` · `POST /api/papers/{id}/save` | List saved papers, star or unstar one |
| `POST /api/fetch?backfill=2` | Run a fetch |
| `GET /api/stats` · `GET /api/coverage?days=30` | Storage and per-day counts |
| `GET /api/docs` | Interactive API documentation |

---

## Tests

```bash
.venv/bin/python -m pytest tests/ -q
```

204 tests, no network needed: the scoring and tagging tests use the offline
hashing embedder and the API tests run against a temporary database.

---

## Troubleshooting

**`bin/paperboy doctor`** checks everything below first.

| Problem | Cause and fix |
|---|---|
| Scheduled fetch fails, `Operation not permitted` | macOS only: the folder is under `~/Desktop`, `~/Documents` or `~/Downloads`. Move it to `~/Paperboy`, then rerun `scripts/install_schedule.sh`. |
| `launchctl: command not found` from `install_schedule.sh` | You are on a version from before Linux support. Pull, then rerun it: on Linux it now installs a systemd user timer. |
| Linux timer never fires | `systemctl --user` jobs stop when you log out. Run `loginctl enable-linger "$USER"`. Check the next run with `systemctl --user list-timers paperboy-fetch.timer`. |
| `doctor` says it fell back to the hashing embedder | `model2vec` could not load, so matching is lexical and much weaker. Reinstall it, then `bin/paperboy rescore`. |
| Digest is empty | Nothing fetched yet for that window. Run `bin/paperboy fetch --backfill 7`. |
| Everything scores near zero | Your topic prose is too short or too far from the corpus. Write fuller descriptions and rescore. |
| PubMed is slow or rate-limited | Set `NCBI_API_KEY` in your environment. It raises the limit from 3 to 10 requests per second. |
| Port 8713 is busy | `bin/paperboy serve --port 9000`, or `PAPERBOY_PORT=9000 scripts/build_app.sh --desktop` for the app. |
| The app says it cannot find its Python environment | You moved the project folder. Rerun `scripts/build_app.sh --desktop`. |
| The app seems to do nothing, Finder says "not responding" | An old launcher is stuck. `pkill -f "Paperboy.app/Contents/MacOS/Paperboy"`, then rebuild with `scripts/build_app.sh`. |
| The app bounces and quits | Read `data/logs/app.log`. |
| `build_app.sh` cannot replace an installed app | Trash the old one in Finder, then rerun it. |
| The Desktop icon looks generic | Finder caches icons. Log out and back in, or rerun the build script. |
| The app vanished from the launcher, or Spotlight will not find it | Two causes, both handled by rerunning `scripts/build_app.sh --apps`. A major OS update rebuilds the LaunchServices database and can drop an ad-hoc signed app from it, so the build script now re-registers each installed copy. And two bundles sharing the `local.paperboy.app` identifier make Spotlight ambiguous about which is meant, so installing now removes the staging copy from the project folder. If a stale copy is sitting in your Trash, empty it. |

---

## Adding more sources

`paperboy/sources/` holds one module per source. Each exposes a fetch function that
returns a list of plain dicts with the fields in `paperboy/db.py`. Add a module,
call it from `run_fetch` in `paperboy/pipeline.py`, and the scoring, storage,
de-duplication and UI all work unchanged.

---

## Licence

MIT. See [LICENSE](LICENSE).
