# Forge and Word Open Library

A free, open archive of historical Bible study resources: original-language texts, translations, lexicons, cross-references, church fathers, Jewish commentary, classic Christian books and biblical geography. Built in the open, in the spirit of [Lastbook](https://lastbook.org/): collect what is free to share, keep it organized, and make it available offline.

**Every item here is public domain or openly licensed, and every license was checked at its source.** Anything that could not be confirmed is left out and listed in [catalog/EXCLUDED.md](catalog/EXCLUDED.md).

## What is in it

The library has two layers.

1. **In this repository (`library/`, about 530 MB):** 14 core datasets that anyone may use for any purpose, including commercial use.
2. **In the monthly archive (GitHub Releases):** everything too large for git or hosted outside GitHub, fetched by `tools/fetch.py` and filtered by license. That includes up to about 20,000 public-domain books from the Internet Archive (commentaries, lexicons, theology, sermons, church fathers, published before 1931; the cut-off moves forward one year every 1 January), tens of thousands more public-domain Internet Archive books and religious periodical issues that pass stricter per-item checks (`archive-org-pd-extended`), about 440 open Bible translations from eBible.org, the Berean Bibles, Sefaria's openly licensed texts, Project Gutenberg's public-domain religious books, religious books from the Library of Congress's Selected Digitized Books collection (public domain), a hand-picked set of standard works the other sets miss (`classic-gaps`: Gill's Exposition, Easton's Bible Dictionary, Josephus, Edersheim, Wesley's Journal and others), about 23,000 hand-keyed early English and American books on Bible, theology and preaching from the Text Creation Partnership (EEBO-TCP Phases I and II 1473-1700, Evans-TCP, ECCO-TCP), unfoldingWord's English Bible-study resources (translation notes, questions, key-term articles, Open Bible Stories and study notes, CC BY-SA), recent open-access scholarly books on Christianity and the Bible under CC BY or CC BY-SA from their publishers' sites, Standard Ebooks' public-domain Christian and spirituality titles, English Wikisource's Christian texts (CC BY-SA), the MACULA syntax datasets and the Perseus and First1KGreek corpora.

Non-commercial (NC) material is not collected at all, because the library also feeds paid study material. Everything here can be used commercially under its license.

### In the repository

| Folder | Contents | License |
| --- | --- | --- |
| `library/hebrew-bible/oshb` | Westminster Leningrad Codex with lemmas and morphology | WLC public domain; morphology CC BY 4.0 |
| `library/greek-new-testament/sblgnt` | SBL Greek New Testament with apparatus | CC BY 4.0 |
| `library/greek-new-testament/morphgnt-sblgnt` | Morphological tagging of the SBLGNT | CC BY-SA 3.0 |
| `library/greek-new-testament/byzantine-robinson-pierpont` | Robinson-Pierpont Byzantine Text 2018, parsed, with apparatus | Public domain (CC0) |
| `library/greek-new-testament/nestle1904` | Nestle 1904 text, morphology, XML, Berean glosses | Public domain / CC0; XML markup CC BY-SA 4.0 |
| `library/greek-new-testament/cntr-transcriptions` | Transcriptions of early Greek manuscripts and historic editions (TR, WH, RP) | CC BY-SA 4.0 |
| `library/tagged-bibles/stepbible` | STEPBible tagged Hebrew and Greek Bibles, lexicons, proper names, versification | CC BY 4.0 |
| `library/lexicons/openscriptures-hebrew-lexicon` | Brown-Driver-Briggs and Strong's Hebrew lexicons | Texts public domain; markup CC BY 4.0 |
| `library/lexicons/strongs` | Strong's Greek and Hebrew dictionaries | Public domain |
| `library/lexicons/abbott-smith` | Abbott-Smith, Manual Greek Lexicon of the NT (1922) | Public domain |
| `library/septuagint/swete-lxx` | Swete's Septuagint (1909-1930), Greek | Text public domain; edition CC BY-SA 4.0 |
| `library/cross-references/tsk-crossreferences-org` | Treasury of Scripture Knowledge, phrase-level, anchored to KJV and BSB | CC BY 4.0 |
| `library/church-fathers/apostolic-fathers` | Greek Apostolic Fathers (corrected Lake text) | CC BY-SA 4.0 |
| `library/geography/openbible-geocoding` | Every identifiable place in the Bible, with coordinates and sources | CC BY 4.0; OSM geometry ODbL |

Attribution for each dataset is in [library/NOTICE.md](library/NOTICE.md). The full list of sources, with the evidence link for each license, is [catalog/sources.yaml](catalog/sources.yaml).

## Getting the full archive

Open the **Releases** page and download the latest `archive-YYYY-MM` release. Each source is packed separately and split into parts under 2 GB:

```sh
cat ebible-open-shard0of2.tar.gz.part* | tar -xzf -
```

Each archive includes a `MANIFEST*.json` listing every file, its license, its source URL and its SHA-256, plus the items that were skipped and why.

To build it yourself:

```sh
pip install pyyaml
python tools/fetch.py list                     # what can be fetched
python tools/fetch.py ebible-open --out dist   # one source
```

The **Build archive** workflow does this for every source on the 1st of each month, or on demand from the Actions tab. A full run has 216 fetch jobs and takes a day or more, mostly the Internet Archive downloads. To add one source to an existing release, run it with `only` set to the source id and `tag` set to that release (for example `archive-2026-11`).

## Clean text, quality scores and readiness

The books come in several formats: hand-keyed TEI transcriptions (TCP), proofread plain text (Project Gutenberg, Wikisource), EPUB (Standard Ebooks), publisher PDFs (DOAB) and machine-read OCR text from old scans (Internet Archive, Library of Congress). After fetching, the Build archive workflow runs `tools/normalize.py` on every book and publishes the result next to the raw files:

- `clean-<source>-shardXofN.tar.gz.part*`: one Markdown file per book under `clean/<source>/`, with YAML front matter (title, author, date, language, source link, license, how the text was made, word count, quality score) and the text in one consistent shape: one paragraph per block, headings marked with `#`, hymn and verse lines kept, long s (ſ) written as s, words split across line ends rejoined, OCR page numbers, running heads and repeated pages removed, and the two safest kinds of OCR misreading fixed in English books (a long s read as f, as in "fuch" for "such", and common slips such as "tbe" and "aud"). Spelling is otherwise left as printed.
- `clean-catalog.jsonl.gz`: the same metadata for every book in one file, one line per book, for search, the AI library guide and picking texts.
- `clean-summary.md`: how many books from each source are in each grade, and how many are ready.

Each book gets a **quality score** from 0 to 100, measured from its text, not its source: the share of words found in an English word list (the main sign of OCR errors), the share of tokens that look like real words, stray OCR symbols, how much ordinary running prose there is, and, for TCP texts, passages the transcribers marked illegible. Grades: excellent 90+, good 75+, fair 55+, poor below 55. Then:

- **`ready_for_reading`**: good or excellent, and at least 200 words.
- **`ready_for_narration`**: ready for reading, score 90+, English, modern spelling (TCP texts in early modern spelling such as "vnto" and "haue" are held back until they are modernised), no illegible passages, at least 500 words.

Anything that kept a book back is listed in its `held_back` field. To clean a release that is already built, run Build archive with `step` set to `clean only` (and `only` set to one source id if you want just that source). To check one file: `python tools/normalize.py --file book.txt --source archive-org-pd`.

### Single-book access for the library guide

The clean shards are `.tar.gz`, so reading one book means downloading its whole shard. After cleaning, Build archive runs `tools/guide_pack.py`, which repacks every book that is ready for reading into `guide-<source>-shardXofN.zip` (each book compressed on its own, without its front matter) and publishes:

- `guide-catalog.json.gz`: every ready book's metadata plus the asset, byte offset and length of its text, so a reader can fetch one book with an HTTP Range request and inflate it. The Forge & Word library guide uses it.
- `guide-index.jsonl.gz`: the same locations, one line per book, kept so a one-source rebuild only repacks that source.

To build these for a release that is already cleaned, run Build archive with `step` set to `guide only`.

## License rules

- Public domain, CC0, CC BY, CC BY-SA, ODbL: allowed in `library/` and in the main archive.
- CC BY-ND: allowed in the main archive only, stored verbatim; never edit, merge or re-translate these files.
- CC BY-NC and CC BY-NC-ND: excluded. The library feeds paid study material, so non-commercial licenses never apply here.
- Anything else, or anything without a clear license: excluded.

"Public domain" here means public domain in the United States. Some works (for example the King James Version in the UK) are still protected elsewhere.

`tools/validate.py` runs on every pull request and blocks non-open material, uncatalogued folders, files over 50 MB and known problem material.

## Using the library in paid products

Everything in `library/` and the main `archive-YYYY-MM` release may be used in commercial work, including a paid study archive, if you follow each license:

- **Public domain and CC0:** no conditions.
- **CC BY (and ODbL):** credit the source as shown in `library/NOTICE.md`.
- **CC BY-SA:** credit the source, and if you publish a modified version or a derivative of that dataset (for example an edited lexicon or a reworked text), that derivative must also be released under CC BY-SA. Quoting it in your own teaching material with credit is fine; selling an edited copy of the dataset under exclusive terms is not.
- **CC BY-ND:** use only verbatim copies, with credit.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). The short version: one source per pull request, with a link to the page that shows its license.

## License of this repository

The tools and documentation (`tools/`, `catalog/`, `.github/`, and the top-level `.md` files) are MIT licensed; see [LICENSE](LICENSE). Every dataset keeps its own license, shown in `catalog/sources.yaml` and `library/NOTICE.md`.
