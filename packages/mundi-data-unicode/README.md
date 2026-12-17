# mundi-data-unicode

Data from the Unicode [CLDR](https://cldr.unicode.org) for
[mundi](https://github.com/fabiommendes/mundi). The provider `cldr` has the names of 5,300 regions
in 99 languages, the currency in use and the official languages of 249 regions. The source is CLDR
49 (2026-10-21): the JSON form of `cldr-json` and, for the names of subdivisions, the XML.

```python
import mundi

mundi.select(["cldr.name_de", "cldr.name_ja", "cldr.currency"], ["BR", "DE", "JP"])
mundi.select(["cldr.official_languages", "cldr.regional_languages"], ["CH"])
```

The package has no historic universe. Every value has the release date of CLDR 49,
2026-10-21, in `mundi.provenance`.

## Names

The table `names` has one column `name_<locale>` per language, for the regions that CLDR names:
the countries, `XX` (the World, CLDR key `001`), the M49 areas, the continents and the ISO 3166-2
subdivisions. The name is the one of the source, in NFC. The only change: CLDR puts `²` or `³` after
the name of a subdivision when another one has the same name (`Île-de-France²`), and this mark is
taken out.

- The languages are the ones that CLDR 49 covers at the `modern` level, without a region or script
  (`pt`, `zh`, `sr`), and four variants whose names differ for many readers: `pt-PT`, `es-419`,
  `zh-Hant` and `sr-Latn`. The base codes are the CLDR defaults: `pt` is Brazilian Portuguese,
  `zh` is simplified, `sr` is Cyrillic.
- A territory has its standard name. The `-alt-short` and `-alt-variant` forms of CLDR (`UK`,
  `Czech Republic`) are not shipped.
- A name that a locale does not have is missing. It is never the English name or the code. CLDR
  falls back to the code of a region when it has no name; a value that is only the code, empty or
  `↑↑↑` would be dropped (CLDR 49 has none). The JSON of a locale such as `pt-PT` already holds the
  values it inherits from `pt`, and they are kept. The JSON does not say which values a locale
  inherits from English, and a name that equals the English one is kept: the share is 94% in `fil`
  and 90% in `ig`.

| Column | Locale | Language |
| --- | --- | --- |
| `name_af` | af | Afrikaans |
| `name_ak` | ak | Akan |
| `name_am` | am | Amharic |
| `name_ar` | ar | Arabic |
| `name_as` | as | Assamese |
| `name_az` | az | Azerbaijani |
| `name_be` | be | Belarusian |
| `name_bg` | bg | Bulgarian |
| `name_bn` | bn | Bangla |
| `name_bs` | bs | Bosnian |
| `name_ca` | ca | Catalan |
| `name_chr` | chr | Cherokee |
| `name_cs` | cs | Czech |
| `name_cv` | cv | Chuvash |
| `name_cy` | cy | Welsh |
| `name_da` | da | Danish |
| `name_de` | de | German |
| `name_dsb` | dsb | Lower Sorbian |
| `name_el` | el | Greek |
| `name_en` | en | English |
| `name_es` | es | Spanish |
| `name_es_419` | es-419 | Latin American Spanish |
| `name_et` | et | Estonian |
| `name_eu` | eu | Basque |
| `name_fa` | fa | Persian |
| `name_fi` | fi | Finnish |
| `name_fil` | fil | Filipino |
| `name_fr` | fr | French |
| `name_ga` | ga | Irish |
| `name_gd` | gd | Scottish Gaelic |
| `name_gl` | gl | Galician |
| `name_gu` | gu | Gujarati |
| `name_ha` | ha | Hausa |
| `name_he` | he | Hebrew |
| `name_hi` | hi | Hindi |
| `name_hr` | hr | Croatian |
| `name_hsb` | hsb | Upper Sorbian |
| `name_hu` | hu | Hungarian |
| `name_hy` | hy | Armenian |
| `name_id` | id | Indonesian |
| `name_ig` | ig | Igbo |
| `name_is` | is | Icelandic |
| `name_it` | it | Italian |
| `name_ja` | ja | Japanese |
| `name_jv` | jv | Javanese |
| `name_ka` | ka | Georgian |
| `name_kk` | kk | Kazakh |
| `name_km` | km | Khmer |
| `name_kn` | kn | Kannada |
| `name_ko` | ko | Korean |
| `name_kok` | kok | Konkani |
| `name_ky` | ky | Kyrgyz |
| `name_lo` | lo | Lao |
| `name_lt` | lt | Lithuanian |
| `name_lv` | lv | Latvian |
| `name_mk` | mk | Macedonian |
| `name_ml` | ml | Malayalam |
| `name_mn` | mn | Mongolian |
| `name_mr` | mr | Marathi |
| `name_ms` | ms | Malay |
| `name_my` | my | Burmese |
| `name_ne` | ne | Nepali |
| `name_nl` | nl | Dutch |
| `name_nn` | nn | Norwegian Nynorsk |
| `name_no` | no | Norwegian |
| `name_or` | or | Odia |
| `name_pa` | pa | Punjabi |
| `name_pcm` | pcm | Nigerian Pidgin |
| `name_pl` | pl | Polish |
| `name_ps` | ps | Pashto |
| `name_pt` | pt | Portuguese |
| `name_pt_pt` | pt-PT | European Portuguese |
| `name_qu` | qu | Quechua |
| `name_ro` | ro | Romanian |
| `name_ru` | ru | Russian |
| `name_sd` | sd | Sindhi |
| `name_si` | si | Sinhala |
| `name_sk` | sk | Slovak |
| `name_sl` | sl | Slovenian |
| `name_so` | so | Somali |
| `name_sq` | sq | Albanian |
| `name_sr` | sr | Serbian |
| `name_sr_latn` | sr-Latn | Serbian (Latin) |
| `name_sv` | sv | Swedish |
| `name_sw` | sw | Swahili |
| `name_ta` | ta | Tamil |
| `name_te` | te | Telugu |
| `name_th` | th | Thai |
| `name_tk` | tk | Turkmen |
| `name_tr` | tr | Turkish |
| `name_uk` | uk | Ukrainian |
| `name_ur` | ur | Urdu |
| `name_uz` | uz | Uzbek |
| `name_vi` | vi | Vietnamese |
| `name_yo` | yo | Yoruba |
| `name_yue` | yue | Cantonese |
| `name_zh` | zh | Chinese |
| `name_zh_hant` | zh-Hant | Traditional Chinese |
| `name_zu` | zu | Zulu |

### Coverage

- Countries: all 250 countries have a name in all 99 locales.
- Subdivisions: all 5,021 that mundi has and CLDR names have a name in English. The other languages
  vary: 4,891 in German, 4,791 in Spanish, 4,576 in Portuguese and Japanese, 303 in Amharic.
  `prepare.py --coverage` prints the count of each.
- 14 locales have almost no names of subdivisions. CLDR has no file of subdivisions for `ak`, `chr`,
  `cv`, `dsb`, `es-419`, `hsb`, `kok`, `nn`, `pcm`, `pt-PT` and `qu`; in `fil`, `gd` and `zh-Hant` the
  file has only England, Scotland and Wales. Use `name_pt` for `pt-PT`, for example: the
  package does not fill one locale from another.
- Regions: `names` has 5,307 rows: 250 countries, `XX`, 29 M49 areas, 6 continents (`XAN`, Antarctica,
  is not in CLDR as a continent) and 5,021 subdivisions.

### Provisional names

In every language but English, the names of the subdivisions are provisional, except the ones of
England, Scotland and Wales. `provisional` is the status that CLDR gives to a name that its reviewers
have not confirmed. The JSON release of CLDR leaves these names out; this package ships them, because
CLDR has no other name for these regions. Expect some flaws:

- a name may be in another variant of the language: `name_pt` has `Moscovo` and `Nova Iorque`, the
  forms of Portugal;
- `name_zh` mixes simplified and traditional characters;
- some names have the type of the region or a disambiguation, and others in the same country do
  not: `Mendoza (província)`;
- two regions of a country may have the same name: `AR-B` and `AR-C` are both `Buenos Aires` in
  `name_pt`;
- a few are wrong: `GB-ENG` in `name_ig` is a description of England.

Check the names of the subdivisions before you show them to readers. The names of countries,
continents and M49 areas are not provisional. In `mundi.provenance`, the source of the names of
subdivisions is `cldr-common-49`, and the source of everything else is `cldr-49.0.0`.

### Keys and regions

Every key of CLDR goes to a region of the spine or is dropped with a reason (534 keys, in
`_dropped`; `curated/drops.csv` has the reasons).

- A key `BR` is the country, `001` is `XX`, `142` is `XX-M49:142` and `brsp` is `BR-SP`.
- The areas that are also continents give their name to both: `002` is `XX-M49:002` and `XAF`
  (also `005`, `009`, `142`, `150`). `003`, North America, is the continent `XNA`. `CP`,
  Clipperton Island, is `FR-CP`, and the subdivision key `frcp` is dropped, so there is one name.
- An ISO 3166-2 code of a region that is a country in mundi (`US-PR` is `PR`; also `NL-AW`,
  `FR-971`, `FI-01` and the others of the spine) is dropped: the name of the territory is the
  only value. Legacy codes of the same regions (`fryt`, `cn71`) and old codes of renamed
  subdivisions whose new code has its own name (`inct` for `IN-CG`, `gtav` for `GT-16`) are dropped
  too.
- 437 subdivision keys are dropped because the spine has no region with that ISO 3166-2 code:
  CLDR keeps the municipalities of Latvia and the regions of Greece, Norway or Morocco that ISO
  has retired.
- 21 territory keys are dropped: groupings (`EU`, `EZ`, `UN`, `QO`), pseudo-locales (`XA`, `XB`),
  `ZZ`, exceptional reservations that are part of another region (`AC`, `TA`, `DG`, `CQ`, `EA`,
  `IC`) and the withdrawn codes that have no current currency or language (`BU`, `DD`, `SU`,
  `YD`, `YU`, `ZR`, `TP`, `CS`).

## Currency and languages

The table `currency_languages` has four columns for 249 regions.

| Column | Regions | What |
| --- | --- | --- |
| `currency` | 249 | ISO 4217 code of the legal tender in use on 2026-10-21 |
| `other_currencies` | 7 | the other legal tenders in use, separated by commas |
| `official_languages` | 246 | official languages of the whole country, separated by commas |
| `regional_languages` | 31 | languages that are official in some regions only |

- Currency: CLDR lists the currencies of a territory with `_from` and `_to`. The currency is the
  first of the list, in the order of CLDR, that is tender and in use on the release date (it
  started and has not ended). The others in use are in `other_currencies`. Funds and codes that
  CLDR marks `_tender = "false"` (`CHE`, `BOV`, `USN`, `XAU`) are not currencies. The order of
  CLDR is kept even when it is not the one a reader expects: Lesotho has `ZAR` first and `LSL` in
  `other_currencies`.
- Languages: `official_languages` has the languages with the status `official` or
  `de_facto_official` for the whole country, the one with the largest share of the population
  first. `regional_languages` has the `official_regional` ones. The codes are the CLDR language
  codes with `-` (`zh-Hant`, not `zh_Hant`).
- `de_facto_official` counts as official. CLDR gives it to 21 languages, such as English in the
  United States, the United Kingdom and Australia, Japanese in Japan, and Swiss German (`gsw`) in
  Switzerland. Without them, those countries would have none. The consequence is that Switzerland
  has `de,gsw,fr,it`, with `gsw` second by share. Romansh is `rm` in `regional_languages`.

## Update

`cldr/prepare.py` reads the two zips in `cldr/sources.toml` and writes `cldr/schema` and `cldr/data`;
`--check` fails when they differ, and `--coverage` prints the table by locale. It fails when a key
of CLDR is in neither `curated/maps.csv` nor `curated/drops.csv`, when a locale appears in or
leaves the `modern` level (`curated/languages.csv`), or when a currency attribute or language
status is new.

## Licence

The code is MIT. The data is the Unicode License v3 (`LICENSE.Unicode-3.0.txt`, the licence file
of the CLDR packages in full), copyright Unicode, Inc. The text of the standard UTS #35, which
that file also restricts, is not part of this package.
