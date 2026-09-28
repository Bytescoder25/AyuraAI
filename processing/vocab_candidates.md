# Vocabulary candidates — 184 terms waiting for a decision

These are Sanskrit terms the text glosses often, which I could not place in a
category with confidence. **They are not used for tagging**, so tagging works
without them; deciding on them only adds a few more terms that can be searched
and filtered.

## What to do

For each term, either

1. **give it a category** — change `"category": "candidate"` to one of
   `dosha, taste, quality, dhatu, mala, srotas, agni, therapy, disease, body,
   concept, season, diet, herb` in `processing/vocab.json`, or
2. **delete the entry** if it is not a useful term (an English word, a Latin
   species fragment, a spelling we already have).

Then set `"reviewed": true` on the entries you touched — a rebuild
(`python processing/vocab.py`) never overwrites a reviewed entry — and run:

```bash
.venv/bin/python processing/vocab.py       # rebuild the vocabulary
.venv/bin/python processing/tag_topics.py  # re-tag mentions (free, no API call)
```

**My suggestion is in the table.** If you agree with a whole group, the fastest way
is to tell me the group names and I will apply them.

Counts are how many chunks name the term.


## Suggested category: disease — 40 terms

| Term | Meaning in the text | Chunks | Suggestion | Your decision |
|---|---|---|---|---|
| `visuchika` | non infectious gastroenteritis | 15 | disease | |
| `meha` | urinary disorders | 14 | disease | |
| `kshata` | injury | 13 | disease | |
| `alasaka` | sluggish bowels | 12 | disease | |
| `pidika` | papules | 11 | disease | |
| `pratishyaya` | rhinitis | 11 | disease | |
| `mada` | intoxication | 10 | disease | |
| `baddhodara` | enlargement of abdomen due to gastrointestinal obstruction | 9 | disease | |
| `halimaka` | a type of jaundice | 9 | disease | |
| `kandu` | itching | 9 | disease | |
| `murchcha` | syncope | 9 | disease | |
| `ardita` | facial paralysis | 8 | disease | |
| `gaurava` | heaviness | 8 | disease | |
| `jalodara` | ascites | 8 | disease | |
| `plihodara` | splenomegaly | 8 | disease | |
| `utklesha` | precipitation | 8 | disease | |
| `vibandha` | constipation | 8 | disease | |
| `agnimandya` | power | 7 | disease | |
| `bhagandara` | fistula in ano | 7 | disease | |
| `kilasa` | leucoderma | 7 | disease | |
| `klama` | mental fatigue | 7 | disease | |
| `paka` | suppuration | 7 | disease | |
| `pidaka` | pustule | 7 | disease | |
| `pravahika` | dysentery | 7 | disease | |
| `sanyasa` | coma | 7 | disease | |
| `bradhna` | inguinal swelling | 6 | disease | |
| `dhatukshaya` | depletion of dhatu | 6 | disease | |
| `glani` | feeling of weakness in the body | 6 | disease | |
| `graha` | diseases | 6 | disease | |
| `pinasa` | rhinitis | 6 | disease | |
| `timira` | cataract | 6 | disease | |
| `alaji` | gangrene | 5 | disease | |
| `arochaka` | anorexia | 5 | disease | |
| `mahagada` | grave disease | 5 | disease | |
| `pama` | scabies | 5 | disease | |
| `parikartika` | fissure in ano | 5 | disease | |
| `parshvashula` | pain in the sides of chest | 5 | disease | |
| `pipasa` | thirst | 5 | disease | |
| `piplu` | port-wine marks | 5 | disease | |
| `santapa` | excessively hot sensation | 5 | disease | |

## Suggested category: therapy — 21 terms

| Term | Meaning in the text | Chunks | Suggestion | Your decision |
|---|---|---|---|---|
| `pradeha` | external application | 19 | therapy | |
| `dhuma` | fumes | 14 | therapy | |
| `upanaha` | poultice | 11 | therapy | |
| `varti` | wick | 11 | therapy | |
| `bhasma` | powder | 8 | therapy | |
| `pana` | administration | 8 | therapy | |
| `bandha` | application of tourniquet | 7 | therapy | |
| `lekhana` | making thin | 7 | therapy | |
| `siravyadha` | venesection | 7 | therapy | |
| `snehapana` | drinking medicated oil/ghee | 7 | therapy | |
| `navana` | unctuous errhines | 6 | therapy | |
| `prashamana` | pacification | 6 | therapy | |
| `alepa` | applications | 5 | therapy | |
| `anulomana` | elimination through the downward movement | 5 | therapy | |
| `gana` | group of drugs for non-unctuous enema | 5 | therapy | |
| `harshana` | bringing excitement | 5 | therapy | |
| `prayoga` | rejuvenating medicines | 5 | therapy | |
| `samvahana` | gentle massage | 5 | therapy | |
| `sanskara` | processings | 5 | therapy | |
| `shoshana` | drying up by absorption | 5 | therapy | |
| `utsadana` | rubbing with herbs | 5 | therapy | |

## Suggested category: diet — 24 terms

| Term | Meaning in the text | Chunks | Suggestion | Your decision |
|---|---|---|---|---|
| `prasanna` | clear wine | 11 | diet | |
| `sidhu` | a type of wine | 10 | diet | |
| `khada` | a type of sour drink | 9 | diet | |
| `shankha` | conch | 8 | diet | |
| `dadhimanda` | whey | 7 | diet | |
| `gomutra` | cow's urine | 7 | diet | |
| `shukta` | vinegar | 7 | diet | |
| `aranala` | sour gruel | 6 | diet | |
| `laja` | popped paddy | 6 | diet | |
| `madhvika` | wine prepared from honey | 6 | diet | |
| `payasa` | milk pudding | 6 | diet | |
| `pinyaka` | oil cake | 6 | diet | |
| `sauviraka` | vinegar | 6 | diet | |
| `shasha` | rabbit | 6 | diet | |
| `tandulodaka` | rice-water | 6 | diet | |
| `utkarika` | cake | 6 | diet | |
| `anupa` | meat of animals of marshy land | 5 | diet | |
| `godha` | iguana | 5 | diet | |
| `kapinjala` | grey partridge | 5 | diet | |
| `krishara` | rice cooked with black gram | 5 | diet | |
| `madira` | alcoholic beverage | 5 | diet | |
| `matsya` | fish | 5 | diet | |
| `pulaka` | flesh | 5 | diet | |
| `yavakshara` | obtained by incinerating hordeum vulgare | 5 | diet | |

## Suggested category: herb — 5 terms

| Term | Meaning in the text | Chunks | Suggestion | Your decision |
|---|---|---|---|---|
| `panchamula` | five major roots | 10 | herb | |
| `triphala` | haritaki, bibhitaki and amalaki | 8 | herb | |
| `kumuda` | a variety of utpala | 7 | herb | |
| `alabu` | lagenaria siceraria | 6 | herb | |
| `bisa` | lotus rhizome | 6 | herb | |

## Suggested category: body — 6 terms

| Term | Meaning in the text | Chunks | Suggestion | Your decision |
|---|---|---|---|---|
| `parshva` | flanks | 10 | body | |
| `kukshi` | stomach | 7 | body | |
| `kloma` | pancreas | 6 | body | |
| `murdha` | head | 6 | body | |
| `payu` | anus | 5 | body | |
| `urdhva` | upper part of the body | 5 | body | |

## Suggested category: dhatu — 3 terms

| Term | Meaning in the text | Chunks | Suggestion | Your decision |
|---|---|---|---|---|
| `shonita` | ovum | 12 | dhatu | |
| `beeja` | sperm and ovum | 11 | dhatu | |
| `lasika` | lymph | 9 | dhatu | |

## Suggested category: mala — 1 terms

| Term | Meaning in the text | Chunks | Suggestion | Your decision |
|---|---|---|---|---|
| `kitta` | waste | 7 | mala | |

## Suggested category: dosha — 1 terms

| Term | Meaning in the text | Chunks | Suggestion | Your decision |
|---|---|---|---|---|
| `shleshma` | kapha that contains too much liquid | 5 | dosha | |

## Suggested category: agni — 1 terms

| Term | Meaning in the text | Chunks | Suggestion | Your decision |
|---|---|---|---|---|
| `kayagni` | power of digestion and metabolism | 5 | agni | |

## Suggested category: quality — 18 terms

| Term | Meaning in the text | Chunks | Suggestion | Your decision |
|---|---|---|---|---|
| `vidahi` | causing burning sensation | 15 | quality | |
| `tanu` | thin | 10 | quality | |
| `abhishyandi` | increasing secretions and causing obstruction | 8 | quality | |
| `grahi` | constipating | 8 | quality | |
| `shlakshna` | smooth | 8 | quality | |
| `chala` | mobile | 7 | quality | |
| `ghana` | viscous | 7 | quality | |
| `madhya` | moderate | 7 | quality | |
| `prakrita` | natural | 7 | quality | |
| `vrishya` | aphrodisiac | 7 | quality | |
| `avidahi` | which do not cause burning sensation | 6 | quality | |
| `bahu` | abundant | 6 | quality | |
| `hridya` | heart | 6 | quality | |
| `madhyama` | medium | 6 | quality | |
| `gambhira` | deep | 5 | quality | |
| `pakva` | mature | 5 | quality | |
| `sama` | with ama dosha | 5 | quality | |
| `vaikrita` | pathogenic | 5 | quality | |

## Suggested category: concept — 42 terms

| Term | Meaning in the text | Chunks | Suggestion | Your decision |
|---|---|---|---|---|
| `kama` | passion | 19 | concept | |
| `karana` | doer | 19 | concept | |
| `nija` | endogenous | 16 | concept | |
| `dushya` | dhatu and mala | 15 | concept | |
| `vyayama` | exercise | 14 | concept | |
| `chetana` | consciousness | 13 | concept | |
| `avarana` | obstruction | 12 | concept | |
| `agantuja` | exogenous | 11 | concept | |
| `atiyoga` | excessive utilization | 11 | concept | |
| `dhriti` | restraint | 10 | concept | |
| `pravritti` | therapy | 10 | concept | |
| `ayoga` | non-utilisation | 9 | concept | |
| `prajnaparadha` | intellectual blasphemy | 9 | concept | |
| `samyoga` | combination | 9 | concept | |
| `shabda` | sound | 9 | concept | |
| `adhyashana` | frequent eating | 8 | concept | |
| `gandha` | smell | 8 | concept | |
| `mahabhuta` | in their subtle form | 8 | concept | |
| `asatmya` | unwholesome | 7 | concept | |
| `dushti` | doshahetu | 7 | concept | |
| `nidra` | sleep | 7 | concept | |
| `shoka` | grief | 7 | concept | |
| `sparsha` | touch | 7 | concept | |
| `ashraya` | residence with or continual guidance from eminent mentors | 6 | concept | |
| `brahmacharya` | celibacy | 6 | concept | |
| `karya` | action | 6 | concept | |
| `prasada` | building blocks | 6 | concept | |
| `rashi` | quantity | 6 | concept | |
| `samanya` | similarity | 6 | concept | |
| `vishesha` | dissimilarity | 6 | concept | |
| `abhyasa` | continuous practice | 5 | concept | |
| `ahamkara` | ego | 5 | concept | |
| `avyakta` | invisible | 5 | concept | |
| `bhaya` | fear | 5 | concept | |
| `medha` | power of retention | 5 | concept | |
| `mithyayoga` | perverted correlation | 5 | concept | |
| `nadi` | pulse | 5 | concept | |
| `prayatna` | effort | 5 | concept | |
| `vighata` | detachment | 5 | concept | |
| `vikshepa` | moving | 5 | concept | |
| `vishamashana` | meal | 5 | concept | |
| `vyapat` | complications | 5 | concept | |

## Suggested category: season — 1 terms

| Term | Meaning in the text | Chunks | Suggestion | Your decision |
|---|---|---|---|---|
| `pravrita` | early rains | 6 | season | |

## Suggested: delete (English words, Latin fragments, spellings already in the vocabulary) — 21 terms

| Term | Meaning in the text | Chunks | Suggestion | Your decision |
|---|---|---|---|---|
| `sthana` | site | 12 | delete | |
| `activities` | cause heart to pump blood properly to | 11 | delete | |
| `mahabhutas` | each sense faculty has one dominant mahabhuta | 9 | delete | |
| `shvayathu` | edema | 8 | delete | |
| `jeevaniya` | vitalizers | 7 | delete | |
| `mutrakrichchra` | dysuria | 7 | delete | |
| `turpethum` | linn. | 7 | delete | |
| `arti` | pain | 6 | delete | |
| `grahas` | seizures | 6 | delete | |
| `montanum` | willd. | 6 | delete | |
| `panduroga` | anemia | 6 | delete | |
| `staimitya` | hide | 6 | delete | |
| `agantu` | exogenous | 5 | delete | |
| `faculties` | indriyabhigraha | 5 | delete | |
| `hemothermia` | raktapitta | 5 | delete | |
| `hispida` | thunb | 5 | delete | |
| `kshayaja` | tissues | 5 | delete | |
| `lifestyle` | vihara | 5 | delete | |
| `pichchila` | slimy | 5 | delete | |
| `spinosa` | thunb. | 5 | delete | |
| `virechaka` | purgative | 5 | delete | |
