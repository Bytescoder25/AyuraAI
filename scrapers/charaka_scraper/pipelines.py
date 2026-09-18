"""Item pipelines: clean -> validate -> save one JSON file per chapter."""

import json
import logging
from pathlib import Path

from itemadapter import ItemAdapter

from charaka_scraper.constants import STHANA_CHAPTERS, slug
from charaka_scraper.textutils import clean_text, has_devanagari, word_count

logger = logging.getLogger(__name__)

# Repository root: scrapers/charaka_scraper/pipelines.py -> ../../
PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATA_RAW = PROJECT_ROOT / "data" / "raw"


class CleanTextPipeline:
    """Normalise every text field of every verse/shloka."""

    def process_item(self, item, spider):
        adapter = ItemAdapter(item)

        for key in ("chapter_title", "chapter_title_english", "chapter_title_sanskrit"):
            if adapter.get(key):
                adapter[key] = clean_text(adapter[key])

        entries = adapter.get("content") or adapter.get("shlokas") or []
        for entry in entries:
            for key in ("text", "english", "sanskrit", "transliteration", "section"):
                if entry.get(key):
                    # Footnote markers like "[1]" are wikipedia refs on the wiki and
                    # glossary links on wisdomlib; verse markers like "[1-2]" are
                    # stripped by the spiders before this point.
                    entry[key] = clean_text(entry[key])

        adapter["word_count"] = sum(
            word_count(entry.get("text") or entry.get("english") or "") for entry in entries
        )
        return item


class ValidateDataPipeline:
    """Drop nothing, but loudly report chapters that look wrong."""

    def open_spider(self, spider):
        self.problems: list[dict] = []
        self.seen: dict[str, int] = {}

    def process_item(self, item, spider):
        adapter = ItemAdapter(item)
        entries = adapter.get("content") or adapter.get("shlokas") or []
        ref = f"{adapter['sthana']} ch{adapter['chapter_number']}{adapter.get('chapter_part') or ''}"

        issues = []
        if not entries:
            issues.append("no verses extracted")
        if adapter.get("word_count", 0) < 100:
            issues.append(f"suspiciously short ({adapter.get('word_count')} words)")

        if "shlokas" in adapter.field_names():
            with_sanskrit = sum(1 for e in entries if has_devanagari(e.get("sanskrit", "")))
            if entries and with_sanskrit / len(entries) < 0.9:
                issues.append(f"sanskrit present in only {with_sanskrit}/{len(entries)} shlokas")

        self.seen[adapter["sthana"]] = self.seen.get(adapter["sthana"], 0) + 1

        if issues:
            self.problems.append({"chapter": ref, "url": adapter.get("url"), "issues": issues})
            logger.warning("%s: %s", ref, "; ".join(issues))
        return item

    def close_spider(self, spider):
        for sthana, expected in STHANA_CHAPTERS.items():
            got = self.seen.get(sthana, 0)
            if got != expected:
                logger.warning("%s: scraped %d chapters, expected %d", sthana, got, expected)
        spider.crawler.stats.set_value("charaka/problem_chapters", len(self.problems))
        spider.validation_problems = self.problems


class SaveJsonPipeline:
    """Write ``data/raw/<source>/<sthana>_ch<NN>.json``, one file per chapter."""

    def open_spider(self, spider):
        self.out_dir = DATA_RAW / spider.output_dir
        self.out_dir.mkdir(parents=True, exist_ok=True)
        self.written: list[str] = []

    def process_item(self, item, spider):
        adapter = ItemAdapter(item)
        name = slug(
            adapter["sthana"], adapter["chapter_number"], adapter.get("chapter_part") or ""
        )
        path = self.out_dir / f"{name}.json"
        path.write_text(
            json.dumps(adapter.asdict(), ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        self.written.append(path.name)
        return item

    def close_spider(self, spider):
        logger.info("Wrote %d chapter files to %s", len(self.written), self.out_dir)
