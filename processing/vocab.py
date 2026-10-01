"""Phase 2, step 4a — build the Ayurveda vocabulary used for tagging.

    python processing/vocab.py

The vocabulary is built from our own text, not typed from memory:
CarakaSamhitaOnline glosses its Sanskrit as it goes — "jwara (fever)", "pippali
(Piper longum)" — and the 3,136 chunks hold about 13,700 such pairs.

* A gloss that is a **Latin plant name** makes the term a herb. "Neem oil" is not
  one (a product word), nor is "Tila taila" or "Sadyo snehana": a Latin name holds
  no Sanskrit term of our own vocabulary.
* The text also glosses the other way round — "heart (hridya)", "diseases
  (kushtha)" — so when the term is an English word and the gloss is not, the two
  are swapped. English words glossed in English are skipped and remembered in
  ``skipped_english``, so a machine without a word list gets the same result.
* A term in ``SEED`` gets that category (dosha, taste, dhatu, therapy, disease …),
  with the classical spelling as its tag.
* Any other term glossed in at least ``MIN_CHUNKS`` chunks is kept as a
  ``candidate`` for a human to categorise or delete.

``vocab_review.json`` holds the decisions made on candidates — a category, or
``delete`` — and is applied on every rebuild, so a decision is never lost.

Each entry keeps its English meaning, spelling variants (jwara / jvara / jwar),
how many chunks name it, and ``reviewed``. A hand-edited entry is never
overwritten by a later run: set ``reviewed: true`` and it is kept as it is.

Output: processing/vocab.json (committed, editable by hand).
"""

import json
import re
import sys
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))

CHUNKS = ROOT / "data" / "processed" / "chunks" / "all_chunks.json"
VOCAB = Path(__file__).resolve().parent / "vocab.json"
REVIEW = Path(__file__).resolve().parent / "vocab_review.json"  # human decisions on candidates

MIN_CHUNKS = 5  # a term glossed in fewer chunks is not kept as a candidate
ENGLISH_WORDS = Path("/usr/share/dict/words")  # used when present; see skipped_english
# A gloss naming a product, not a plant: "Neem oil", "Barley water".
PRODUCT_RE = re.compile(r"\b(oil|seed|seeds|root|roots|fruit|fruits|leaf|leaves|bark|juice|powder|"
                        r"water|milk|paste|flower|flowers|stem|resin|latex|ghee|wine|salt|sugar|"
                        r"soup|gruel|decoction|ash|honey)\b", re.I)
GLOSS_RE = re.compile(r"\b([a-z][a-z'\-]{3,20})\s*\(([^()]{3,60})\)")
LATIN_RE = re.compile(r"^[A-Z][a-z]{3,}\s+[a-z\-]{3,}")
NOT_A_TERM_RE = re.compile(r"\d|cha\.|sa\.|see |chapter|verse|sthana|table|fig", re.I)

# English words that appear in the "term (gloss)" shape but are not Sanskrit terms.
NOT_SANSKRIT = {
    "body", "factors", "disease", "disorders", "tastes", "administration", "quantity", "treatment",
    "patient", "properties", "quality", "qualities", "action", "actions", "effect", "effects",
    "therapy", "therapies", "substance", "substances", "drugs", "drug", "medicine", "medicines",
    "食", "food", "diet", "water", "milk", "blood", "fever", "cough", "pain", "time", "season",
    "types", "type", "group", "groups", "parts", "part", "signs", "symptoms", "channels", "tissue",
    "tissues", "organs", "person", "people", "practice", "process", "procedure", "procedures",
    "condition", "conditions", "examples", "example", "result", "results", "purpose", "means",
    "power", "strength", "growth", "life", "death", "form", "forms", "name", "names", "number",
    "verses", "chapter", "chapters", "commentary", "reference", "references", "study", "studies",
    "research", "modern", "above", "below", "other", "others", "etc", "including", "include",
    # Technical English a general word list does not hold.
    "oleation", "sudation", "unction", "unctuous", "purgation", "emesis", "errhine", "fomentation",
    "medication", "rejuvenation", "aphrodisiac", "alleviation", "elimination", "evacuation",
    "cauterisation", "cauterization", "linctus", "collyrium", "decoction", "infusion", "dysuria",
    "haemorrhoids", "hemorrhoids", "erysipelas", "leucoderma", "constitution", "pathogenesis",
    "premonitory", "prognosis", "regimen", "sudorific", "vitiated", "vitiation", "humour", "humours",
}

# category -> {tag: English meaning}. The classical terms; herbs come from the Latin glosses.
SEED = {
    "dosha": {"vata": "wind humour", "pitta": "bile humour", "kapha": "phlegm humour",
              "tridosha": "the three humours", "dosha": "humour", "prana": "prana vata",
              "udana": "udana vata", "samana": "samana vata", "vyana": "vyana vata",
              "apana": "apana vata", "pachaka": "pachaka pitta", "ranjaka": "ranjaka pitta",
              "sadhaka": "sadhaka pitta", "alochaka": "alochaka pitta", "bhrajaka": "bhrajaka pitta",
              "kledaka": "kledaka kapha", "avalambaka": "avalambaka kapha", "bodhaka": "bodhaka kapha",
              "tarpaka": "tarpaka kapha", "shleshaka": "shleshaka kapha"},
    "taste": {"rasa": "taste", "madhura": "sweet", "amla": "sour", "lavana": "salty",
              "katu": "pungent", "tikta": "bitter", "kashaya": "astringent"},
    "quality": {"guna": "quality", "guru": "heavy", "laghu": "light", "sheeta": "cold",
                "ushna": "hot", "snigdha": "unctuous", "ruksha": "dry", "manda": "slow",
                "tikshna": "sharp", "sthira": "stable", "sara": "mobile", "mridu": "soft",
                "kathina": "hard", "picchila": "slimy", "vishada": "non-slimy", "khara": "rough",
                "sukshma": "subtle", "sthula": "gross", "drava": "liquid", "sandra": "dense",
                "virya": "potency", "vipaka": "post-digestive effect", "prabhava": "special action"},
    "dhatu": {"dhatu": "body tissue", "rakta": "blood", "mamsa": "muscle", "meda": "fat",
              "asthi": "bone", "majja": "bone marrow", "shukra": "semen", "ojas": "vital essence",
              "artava": "menstrual blood", "stanya": "breast milk"},
    "mala": {"mala": "waste product", "mutra": "urine", "purisha": "faeces", "sweda": "sweat"},
    "srotas": {"srotas": "body channel", "rasavaha": "channels of plasma", "raktavaha": "channels of blood",
               "pranavaha": "channels of breath", "annavaha": "channels of food",
               "udakavaha": "channels of water", "medovaha": "channels of fat",
               "asthivaha": "channels of bone", "majjavaha": "channels of marrow",
               "shukravaha": "channels of semen", "mutravaha": "channels of urine",
               "purishavaha": "channels of faeces", "swedavaha": "channels of sweat",
               "artavavaha": "channels of menstruation"},
    "agni": {"agni": "digestive fire", "jatharagni": "digestive fire of the stomach",
             "dhatvagni": "tissue fire", "bhutagni": "elemental fire", "mandagni": "weak digestion",
             "tikshnagni": "sharp digestion", "vishamagni": "irregular digestion",
             "samagni": "balanced digestion", "ama": "undigested matter", "ajirna": "indigestion"},
    "therapy": {"panchakarma": "the five therapies", "vamana": "therapeutic emesis",
                "virechana": "therapeutic purgation", "basti": "medicated enema",
                "nasya": "nasal medication", "shirovirechana": "head cleansing",
                "raktamokshana": "bloodletting", "snehana": "oleation", "sneha": "unctuous substance",
                "swedana": "sudation", "langhana": "lightening", "brimhana": "nourishing",
                "rukshana": "drying", "stambhana": "astringing", "shodhana": "cleansing",
                "shamana": "pacifying", "rasayana": "rejuvenation", "vajikarana": "aphrodisiac therapy",
                "santarpana": "nourishing therapy", "apatarpana": "depleting therapy",
                "jivaniya": "vitalising group of drugs",
                "anuvasana": "unctuous enema", "niruha": "decoction enema", "dhoomapana": "medicated smoking",
                "gandusha": "gargling", "kavala": "mouth rinse", "abhyanga": "oil massage",
                "udvartana": "powder massage", "avagaha": "tub bath", "parisheka": "affusion",
                "lepa": "paste application", "anjana": "collyrium", "ashchyotana": "eye drops",
                "tarpana": "eye nourishing", "agnikarma": "cauterisation", "kshara": "alkali",
                "shastra": "surgery", "pathya": "wholesome regimen", "apathya": "unwholesome regimen"},
    "disease": {"jwara": "fever", "atisara": "diarrhoea", "grahani": "malabsorption", "arsha": "haemorrhoids",
                "gulma": "abdominal lump", "pandu": "anaemia", "kamala": "jaundice",
                "raktapitta": "bleeding disorder", "rajayakshma": "tuberculosis", "kasa": "cough",
                "shwasa": "dyspnoea", "hikka": "hiccup", "chhardi": "vomiting", "trishna": "morbid thirst",
                "hridroga": "heart disease", "unmada": "insanity", "apasmara": "epilepsy",
                "kushtha": "skin disease", "shwitra": "leucoderma", "krimi": "worms",
                "prameha": "urinary disease", "madhumeha": "diabetes", "ashmari": "urinary calculus",
                "mutrakrichhra": "dysuria", "udara": "abdominal enlargement", "shotha": "oedema",
                "visarpa": "erysipelas", "vatarakta": "gout", "vatavyadhi": "diseases of vata",
                "urustambha": "stiff thigh", "yonivyapad": "gynaecological disorder",
                "vrana": "wound", "bhagna": "fracture", "galaganda": "goitre", "granthi": "nodule",
                "arbuda": "tumour", "vidradhi": "abscess", "visha": "poison", "madatyaya": "alcoholism",
                "shiroroga": "head disease", "klaibya": "impotence", "shosha": "wasting",
                "shula": "colic", "amlapitta": "hyperacidity", "sthaulya": "obesity",
                "karshya": "emaciation", "gridhrasi": "sciatica", "kshatakshina": "wasting from injury",
                "pradara": "excessive menstrual bleeding", "vataja": "caused by vata",
                "pittaja": "caused by pitta", "kaphaja": "caused by kapha", "sannipata": "all three humours"},
    "body": {"shira": "head", "hridaya": "heart", "nabhi": "navel", "amashaya": "stomach",
             "pakvashaya": "colon", "yakrit": "liver", "pliha": "spleen", "guda": "rectum",
             "yoni": "vagina", "garbhashaya": "uterus", "netra": "eye", "karna": "ear",
             "nasa": "nose", "mukha": "mouth", "danta": "tooth", "jihva": "tongue",
             "twacha": "skin", "kesha": "hair", "sira": "vein", "snayu": "ligament",
             "kandara": "tendon", "sandhi": "joint", "marma": "vital point", "koshtha": "abdomen",
             "shakha": "limb", "bastimarma": "bladder", "shukla": "sclera"},
    "concept": {"prakriti": "constitution", "vikriti": "morbidity", "satmya": "accustomed",
                "satva": "mind", "bala": "strength", "vaya": "age", "smriti": "memory",
                "buddhi": "intellect", "atma": "soul", "manas": "mind", "indriya": "sense organ",
                "karma": "action", "hetu": "cause", "linga": "sign", "samprapti": "pathogenesis",
                "nidana": "cause of disease", "purvarupa": "premonitory sign", "upashaya": "relief test",
                "sadhya": "curable", "asadhya": "incurable", "yapya": "palliable", "arishta": "fatal sign",
                "pariksha": "examination", "pramana": "means of knowledge", "aptopadesha": "authoritative text",
                "pratyaksha": "direct perception", "anumana": "inference", "yukti": "reasoning",
                "tantrayukti": "principles of exposition", "ayu": "life span", "swastha": "healthy",
                "dinacharya": "daily regimen", "ritucharya": "seasonal regimen", "sadvritta": "good conduct",
                "ahara": "food", "viruddha": "incompatible", "matra": "measure", "garbha": "embryo",
                "prasava": "childbirth", "sutika": "post-partum woman", "bhishaja": "physician",
                "aushadha": "medicine", "rogi": "patient", "paricharaka": "attendant",
                "purusha": "the person", "apatya": "progeny", "moksha": "liberation",
                "sadhyasadhyata": "prognosis", "janapadodhvansa": "destruction of communities",
                "jnana": "knowledge", "vyadhikshamatva": "resistance to disease"},
    "diet": {"ghrita": "ghee", "taila": "oil", "madhu": "honey", "ksheera": "milk",
             "dugdha": "milk", "dadhi": "curd", "takra": "buttermilk", "mastu": "whey",
             "sura": "wine", "madya": "alcoholic drink", "asava": "fermented infusion",
             "arishta": "fermented decoction", "yavagu": "thin gruel", "peya": "thin gruel",
             "vilepi": "thick gruel", "mantha": "flour drink", "odana": "boiled rice",
             "saktu": "roasted flour", "yusha": "pulse soup", "mamsarasa": "meat soup",
             "anna": "food", "udaka": "water", "jala": "water", "ikshu": "sugarcane",
             "sharkara": "sugar", "phanita": "thickened juice", "kshara": "alkali"},
    "season": {"ritu": "season", "hemanta": "early winter", "shishira": "late winter",
               "vasanta": "spring", "grishma": "summer", "varsha": "monsoon", "sharad": "autumn",
               "kala": "time"},
}

# Candidates seen often in the text, categorised by hand (2026-09-28).
CURATED = {
    # Added 2026-09-30 after the model kept reaching for them and the text confirmed
    # each one (processing/check_meanings.py and the invented-tag review).
    # Found by backend/check_claims.py: an answer named "chyawanprash", which is
    # nowhere in the corpus - but "chyavanaprasha" is, 8 times, as "the famous
    # chyavanaprasha, an excellent rasayana". A search failure, not an invention.
    "chyavanaprasha": ("therapy", "the chyavanaprasha rasayana formulation"),
    # Added 2026-10-01 after the 500-question test: common things people search
    # for that the text does name, each count verified in the corpus first.
    "khalitya": ("disease", "hair fall, alopecia"),
    "palitya": ("disease", "premature greying of the hair"),
    "darunaka": ("disease", "dandruff, disease of the scalp"),
    "anidra": ("disease", "sleeplessness"),
    "amavata": ("disease", "rheumatism arising from ama and vata"),
    "ardhavabhedaka": ("disease", "migraine, pain in half the head"),
    "shiroroga": ("disease", "disease of the head"),
    "dagdha": ("disease", "a burn"),
    # samana is NOT shamana: the spelling key collapses sh/s, but samana vata is a
    # wind and shamana is pacifying treatment. It needs its own entry.
    "samana": ("dosha", "samana vata, the wind beside the digestive fire"),
    "dharma": ("concept", "right conduct, duty"),
    "ropana": ("therapy", "healing of a wound"),
    "kizhi": ("therapy", "fomentation with a heated bolus"),
    "sannipatika": ("disease", "caused by all three doshas together"),
    "sannipataja": ("disease", "caused by all three doshas together"),
    "kaphodara": ("disease", "abdominal disease caused by kapha"),
    "vatodara": ("disease", "abdominal disease caused by vata"),
    "pittodara": ("disease", "abdominal disease caused by pitta"),
    "sannipatodara": ("disease", "abdominal disease caused by all three doshas"),
    "chhidrodara": ("disease", "abdominal disease from a perforated gut"),
    "yakritodara": ("disease", "abdominal disease of the liver"),
    "raktatisara": ("disease", "diarrhoea with blood"),
    "mutraghata": ("disease", "obstruction of urine"),
    "svarabheda": ("disease", "hoarseness of the voice"),
    "shvayathu": ("disease", "swelling"),
    "atikrisha": ("disease", "excessive emaciation"),
    "kshayaja": ("disease", "arising from wasting"),
    "sattvavajaya": ("therapy", "control of the mind, psychotherapy"),
    "snehabasti": ("therapy", "enema of oil or fat"),
    "swasthavritta": ("concept", "the regimen for staying healthy"),
    "samskara": ("concept", "processing that changes a substance's qualities"),
    "panchamahabhuta": ("concept", "the five great elements"),
    "loka": ("concept", "the world"),
    "daiva": ("concept", "fate, what is carried over from past deeds"),
    "achara": ("concept", "conduct, observed practice"),
    "vada": ("concept", "debate, discussion of a thesis"),
    "jalpa": ("concept", "wrangling debate, arguing to win"),
    "vitanda": ("concept", "destructive debate, contradicting without a thesis"),
    "drishtanta": ("concept", "an example both sides accept"),
    "siddhanta": ("concept", "an established conclusion"),
    "manovaha": ("srotas", "the channels of the mind"),
    "shilajatu": ("herb", "asphaltum, mineral pitch"),
    "roga": ("disease", "disease"), "vyadhi": ("disease", "disease"), "kshaya": ("disease", "wasting"),
    "daha": ("disease", "burning sensation"), "udavarta": ("disease", "upward movement of vata"),
    "adhmana": ("disease", "distension"), "anaha": ("disease", "obstruction"), "shopha": ("disease", "swelling"),
    "atyagni": ("disease", "excessive digestion"), "aruchi": ("disease", "anorexia"),
    "murchha": ("disease", "fainting"), "bhrama": ("disease", "giddiness"), "tandra": ("disease", "drowsiness"),
    "chikitsa": ("therapy", "treatment"), "pachana": ("therapy", "digestive treatment"),
    "deepana": ("therapy", "appetiser treatment"), "samshodhana": ("therapy", "cleansing therapy"),
    "samshamana": ("therapy", "pacifying therapy"), "upakrama": ("therapy", "line of treatment"),
    "kriya": ("therapy", "procedure"), "anupana": ("therapy", "after-drink"),
    "kalpana": ("therapy", "pharmaceutical preparation"), "yoga": ("therapy", "formulation"),
    "churna": ("therapy", "powder"), "kwatha": ("therapy", "decoction"), "avaleha": ("therapy", "linctus"),
    "vati": ("therapy", "pill"), "swarasa": ("therapy", "fresh juice"), "kalka": ("therapy", "paste"),
    "sneha pana": ("therapy", "drinking of fats"), "shamanopaga": ("therapy", "pacifying adjunct"),
    "dravya": ("concept", "substance"), "desha": ("concept", "habitat or region"),
    "lakshana": ("concept", "sign"), "vikara": ("concept", "morbidity"), "aushadhi": ("concept", "medicine"),
    "avastha": ("concept", "stage"), "sanjna": ("concept", "consciousness"), "chesta": ("concept", "activity"),
    "varna": ("concept", "complexion"), "swara": ("concept", "voice"), "gati": ("concept", "movement"),
"shareera": ("body", "body"), "mastishka": ("body", "brain"),
    "vrishana": ("body", "testicle"), "medhra": ("body", "penis"), "vankshana": ("body", "groin"),
}

# Spelling variants: the sources transliterate differently (jwara / jvara, shwasa / svasa).
VARIANT_RULES = [("w", "v"), ("sh", "s"), ("ee", "i"), ("oo", "u"), ("aa", "a"), ("ksh", "ksh"),
                 ("chh", "ch"), ("ri", "ru"), ("ph", "f")]


# Words the spelling rules would merge although they are different words. The
# rules collapse sh/s and ri/ru, which is right for shleshma/sleshma and
# brihati/bruhati, but samana (the wind beside the digestive fire) is not shamana
# (pacifying), and purusha (the person) is not purisha (faeces).
KEEP_APART = {"samana", "shamana", "purusha", "purisha"}


def spelling_key(tag: str) -> str:
    """One key for the spellings of a term: bilva / bilwa, madhuka / madhooka,
    abhaya / abhayam all collapse to the same key, so they become one entry."""
    key = tag.lower()
    for a, b in (("w", "v"), ("sh", "s"), ("ee", "i"), ("oo", "u"), ("aa", "a"), ("chh", "ch"), ("ph", "f")):
        key = key.replace(a, b)
    key = re.sub(r"(am|m)$", "a", key)       # abhayam -> abhaya (the accusative ending)
    return re.sub(r"(as|ah|s|h)$", "", key)  # vatas, vatah -> vata


def variants(tag: str) -> list[str]:
    forms = {tag}
    for a, b in VARIANT_RULES:
        for form in list(forms):
            if a in form:
                forms.add(form.replace(a, b))
            if b in form and b != a:
                forms.add(form.replace(b, a))
    forms |= {f + "s" for f in list(forms)}  # English plural, as the translations write it
    return sorted(f for f in forms if f != tag)


def english_words(previous: dict) -> set[str]:
    """English words, from the system list when there is one, plus the ones a
    previous run recorded (so the build does not depend on the machine)."""
    words = set(previous.get("skipped_english", []))
    if ENGLISH_WORDS.exists():
        words |= {w.strip().lower() for w in ENGLISH_WORDS.read_text(errors="ignore").splitlines()
                  if w.strip().isalpha() and len(w.strip()) > 1}
    return words


def _is_english(word: str, english: set[str]) -> bool:
    """English, including plurals the word list may not hold ("diseases", "doshas")."""
    return word in english or (word.endswith("s") and word[:-1] in english) or (
        word.endswith("es") and word[:-2] in english)


def harvest(chunks: list[dict], english: set[str]) -> tuple[dict, Counter, set]:
    """(term -> glosses with counts), (term -> chunks naming it), English terms skipped.

    The text glosses both ways round, "jwara (fever)" and "heart (hridya)": when the
    term is an English word and the gloss is a single word that is not, they swap.
    """
    glosses, chunk_count, skipped = defaultdict(Counter), Counter(), set()
    for chunk in chunks:
        text = " ".join(filter(None, [chunk.get("english_text"), chunk.get("english_alt_text")]))
        seen = set()
        for match in GLOSS_RE.finditer(text):
            # The text lists drugs as "yavashakam- (Chenopodium purpurascens)"; the
            # dash belongs to the list, not to the word.
            term, gloss = match.group(1).lower().strip("-–—.,;:"), match.group(2).strip()
            if not term:
                continue
            if NOT_A_TERM_RE.search(gloss):
                continue
            if term in NOT_SANSKRIT or _is_english(term, english):
                single = gloss.lower().strip(" .")
                if " " in single or _is_english(single, english) or len(single) < 4 or not single.isalpha():
                    skipped.add(term)
                    continue
                term, gloss = single, term  # "heart (hridya)" -> hridya, meaning heart
            glosses[term][gloss] += 1
            seen.add(term)
        for term in seen:
            chunk_count[term] += 1
    return glosses, chunk_count, skipped


SEED_TAGS = {tag for terms in SEED.values() for tag in terms}


def build(chunks: list[dict], previous: dict) -> dict:
    english = english_words(previous)
    glosses, chunk_count, skipped = harvest(chunks, english)
    kept = {entry["tag"]: entry for entry in previous.get("entries", []) if entry.get("reviewed")}
    entries = {}

    for category, terms in SEED.items():
        for tag, meaning in terms.items():
            entries[tag] = {"tag": tag, "category": category, "english": meaning,
                            "variants": variants(tag), "chunks": chunk_count.get(tag, 0),
                            "from": "seed", "reviewed": False}
    for tag, (category, meaning) in CURATED.items():
        entries[tag] = {"tag": tag, "category": category, "english": meaning,
                        "variants": variants(tag), "chunks": chunk_count.get(tag, 0),
                        "from": "curated", "reviewed": False}
    known = {form for entry in entries.values() for form in [entry["tag"], *entry["variants"]]}
    sanskrit_terms = set(known)  # a Latin name holds none of these ("Tila taila", "Sadyo snehana")
    for term, found in glosses.items():
        if term in entries or term in NOT_SANSKRIT or term in known:
            continue  # already a tag or one of its spelling variants ("doshas")
        if _is_english(term, english) or not term.replace("-", "").isalpha():
            continue  # an English word, or junk like "yavashakam-"
        latin = [g for g in found if LATIN_RE.match(g) and not PRODUCT_RE.search(g)
                 and not (set(re.findall(r"[a-zA-Z]{3,}", g.lower())) & sanskrit_terms)]
        if latin:
            entries[term] = {"tag": term, "category": "herb", "english": Counter(latin).most_common(1)[0][0],
                             "variants": variants(term), "chunks": chunk_count[term],
                             "from": "latin gloss", "reviewed": False}
        elif chunk_count[term] >= MIN_CHUNKS:
            entries[term] = {"tag": term, "category": "candidate",
                             "english": found.most_common(1)[0][0].lower(),
                             "variants": variants(term), "chunks": chunk_count[term],
                             "from": "glossed often", "reviewed": False}
    entries.update(kept)  # never overwrite a hand-reviewed entry

    # Decisions made on candidates (processing/vocab_review.json).
    decisions = json.loads(REVIEW.read_text(encoding="utf-8"))["terms"] if REVIEW.exists() else {}
    curated = set(SEED_TAGS) | set(CURATED)
    for tag, decision in decisions.items():
        if decision == "delete":
            if tag in curated:
                # A stale decision would otherwise remove a term added on purpose.
                print(f"  warning: vocab_review.json deletes {tag!r}, which is a curated term")
            entries.pop(tag, None)
        elif tag in entries:
            fix = dict(decision) if isinstance(decision, dict) else {"category": decision}
            # "extra_variants": a spelling the rules cannot reach, such as the two-word
            # "basti marma" the book actually prints. Added to the generated ones.
            extra = fix.pop("extra_variants", [])
            entries[tag] = {**entries[tag], **fix, "from": "reviewed", "reviewed": True,
                            "variants": sorted(set(entries[tag]["variants"]) | set(extra))}

    # One entry per term, with its other spellings as variants.
    merged: dict[str, dict] = {}
    for entry in sorted(entries.values(), key=lambda e: (-e["chunks"], e["tag"])):
        key = entry["tag"] if entry["tag"] in KEEP_APART else spelling_key(entry["tag"])
        if key in merged:
            first = merged[key]
            if first.get("reviewed") or not entry.get("reviewed"):
                first["variants"] = sorted(set(first["variants"]) | {entry["tag"], *entry["variants"]}
                                           - {first["tag"]})
                first["chunks"] = max(first["chunks"], entry["chunks"])
                continue
        merged[key] = entry

    # A spelling variant may never be another entry's headword, nor a form two
    # entries both claim. The ri/ru rule is right for brihati/bruhati but also turns
    # purisha (faeces) into purusha (the person); a form that could be either word
    # is dropped from both, so a mention is never filed under the wrong meaning.
    headwords = {entry["tag"] for entry in merged.values()}
    claims = Counter(v for entry in merged.values() for v in set(entry["variants"]))
    for entry in merged.values():
        entry["variants"] = [v for v in entry["variants"] if v not in headwords and claims[v] == 1]
    ordered = sorted(merged.values(), key=lambda e: (e["category"], -e["chunks"], e["tag"]))
    return {"generated": str(date.today()), "min_chunks": MIN_CHUNKS,
            "categories": dict(Counter(e["category"] for e in ordered)),
            "skipped_english": sorted(skipped | set(previous.get("skipped_english", []))),
            "entries": ordered}


def main() -> int:
    chunks = json.loads(CHUNKS.read_text(encoding="utf-8"))
    previous = json.loads(VOCAB.read_text(encoding="utf-8")) if VOCAB.exists() else {}
    vocab = build(chunks, previous)
    VOCAB.write_text(json.dumps(vocab, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"{len(vocab['entries'])} vocabulary entries -> {VOCAB.relative_to(ROOT)}")
    for category, count in sorted(vocab["categories"].items(), key=lambda kv: -kv[1]):
        print(f"  {category:12} {count:>5}")
    kept = sum(1 for e in vocab["entries"] if e.get("reviewed"))
    print(f"  hand-reviewed entries kept: {kept}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
