# mundi-data-datasus

DATASUS data for [mundi](https://github.com/fabiommendes/mundi):

- `susterr`: the health regions (CIR) and health macro-regions of the Brazilian public
  health system (SUS), from the Base Territorial of DATASUS, June 2026. Codes and
  membership only, no health indicators.

```python
import mundi

mundi.code("Brazil/MG/CIR:Passos")     # 'BR-CIR:31092'
mundi.region("BR-CIR:31092").children("sus_cir")      # its municipalities
mundi.region("BR-MACSUS:3116").children("sus_macsus")  # the ones of a macro-region
```

- `sus_cir` goes from municipality to health region to state, and `sus_macsus` from
  municipality to macro-region to state. `sus_cir_macsus` links each health region to its
  macro-regions: it is an overlay, because the region 11003 (Rondônia) is split between two.
- A region is its set of municipalities. DATASUS reused 8 codes for different regions since
  2023: the old one keeps the plain code and is retired, and the new one has the year, as
  `BR-CIR:23011~2024` (Sobral, after Ceará went from 22 regions to 5).
- The history starts with the 2023 base. The date of a change is the date of the first
  release read that shows it, so the change itself may be some months older.

The municipality ids come from `mundi-data-ibge`, which is installed with this package. The
code is MIT; the data keeps the terms of its source, see `NOTICE`. DATASUS does not endorse
this package.
