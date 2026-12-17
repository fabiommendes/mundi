---
type: rfc
status: accepted
tags: [data]
created: 2026-12-17
decided: 2026-12-17
creator: Coordinator
---

# Census and household survey sources by country

Research only. This RFC records where the data is and what the terms say. It does not plan packages and it proposes no decision.

## Problem

mundi has the 2022 Census of Brazil (SIDRA table 9514) and no household survey for any country. To extend census and survey data to other countries, the maintainer needs to know, per country: which census is the latest, where the sub-national tables are, which survey is comparable to the Brazilian PNAD Contínua, how the units map to ISO 3166-2, and whether processed aggregates may be shipped in a PyPI package.

## How to read this document

- **verified** means that the page was opened, or the header of the file was fetched, on 2026-12-17. A row can be verified in part; the text then says which part is not.
- **not verified** means memory or a search result only.
- **not found** means that it was looked for and not found.
- Census dates come from the UNSD list of census dates, which was opened (last update 3 February 2026), unless a row says otherwise: <https://unstats.un.org/unsd/demographic-social/census/censusdates/>.
- Licence verdicts are a reading of the published terms, not legal advice:
  - **allowed**: the terms permit redistribution, with credit.
  - **allowed, share-alike**: permitted, and the derived data must carry the same licence.
  - **unclear**: there are terms, and they do not settle the question.
  - **not found**: no terms were found. Treat as no permission.
  - **forbidden**: the terms prohibit redistribution without written consent.
- "API" and "bulk" refer to unauthenticated access unless a key is mentioned.

## Summary: reference, Latin America, United States and China

| Country | Latest census (previous) | Survey | Smallest area (census / survey) | Format | Licence verdict | Barrier | Evidence |
|---|---|---|---|---|---|---|---|
| Brazil (reference) | 1 Aug 2022 (2010) | PNAD Contínua, monthly, quarterly, annual | municipality and finer / state | JSON API, FTP files | unclear, already `restricted-risk` in mundi | www.ibge.gov.br answers 403 to scripts; API and FTP do not | verified |
| Mexico | 2 to 27 Mar 2020 (2010); Intercensal Survey Oct to Nov 2025 | ENOE, quarterly | locality / state | csv zip | allowed | none for files | verified, except ENOE areas |
| Colombia | 2018 (2005) | GEIH, monthly | municipality / department, department capitals | xlsx, microdata zip | unclear, citation required | none seen | verified |
| Argentina | 18 May 2022 (2010) | EPH, quarterly | department or partido / 31 urban agglomerates | xlsx, REDATAM, txt | allowed, share-alike | site partly JavaScript | verified |
| Peru | Aug to Nov 2025 (2017) | ENAHO, yearly and quarterly | district / department | portal, REDATAM, SPSS | not found | 2025 portal is a JavaScript app, no file link found | verified, except ENAHO areas |
| Chile | 9 Mar 2024 (2017) | ENE, moving quarters | comuna and block / region | parquet, csv, REDATAM | allowed, share-alike | none | verified |
| Ecuador | 7 Nov 2022 (2010) | ENEMDU, quarterly and annual | canton (projections) / province | xlsx, csv | allowed | census sub-site, REDATAM and open data portal answer 403 | verified in part |
| Venezuela | 2011 (2001) | none official and current; ENCOVI (university) | not verified / nation and few areas | REDATAM, PDF | not found | no recent data exists | verified in part |
| Guatemala | 23 Jul to 16 Aug 2018 (2002) | ENEIC, quarterly | municipality / nation | portal, database files | not found | results portal is JavaScript | verified in part |
| Bolivia | 23 Mar 2024 (2012) | ECE, quarterly; EH, yearly | municipality / department (EH) | web tables, ANDA | not found | one host has a self-signed certificate | verified in part |
| Dominican Republic | 10 Nov 2022 (2010) | ENCFT, quarterly | municipal district / not verified | PDF, files | not found | ONE answers 403 to scripts | thin |
| Cuba | 14 to 24 Sep 2012 (2002) | none found | municipality (not verified) | PDF, yearbooks | not found | no new census, no API | verified in part |
| Honduras | 2013; new one in the field since Aug 2026 | EPHPM, yearly | municipality / sample domains | REDATAM, xlsx, zip | not found | none for files | verified |
| Paraguay | 9 Nov 2022 (2012) | EPHC, quarterly and annual | district / department (not verified) | PDF, tables, microdata | allowed | form in front of some downloads | verified |
| Uruguay | 2023 (2011) | ECH, monthly to annual | locality / department (not verified) | microdata, xlsx | forbidden for microdata, unclear for aggregates | none seen | verified |
| Costa Rica | 8 June 2022 (2011) | ENAHO, ECE (not verified) | canton | not seen | not found | inec.cr answers 403 | thin |
| Panama | 8 Jan 2023 (2010) | labour market and multi-purpose surveys | not verified | web volumes | allowed | none seen | verified in part |
| Nicaragua | 30 Apr 2024, no results (2005) | ECH, quarterly | municipality (2005) | PDF | not found | 2024 results not published | verified |
| El Salvador | 2 May to 26 June 2024 (2007) | EHPM (not verified) | municipality (not verified) | geoportal | not found | JavaScript portal | thin |
| Belize | 12 May 2022 (2010) | Labour Force Survey | city, town, village / not verified | xlsx | not found | none | verified |
| United States | 1 Apr 2020 (2010) | ACS, yearly; CPS, monthly | block / all areas (ACS 5-year), state (CPS) | csv, zip, API | allowed | API needs a key; bulk files do not | verified |
| China | 1 Nov 2020 (2010); 1% survey 1 Nov 2025 | yearly population sample survey; household income survey | province (online) / province | xls, jpg | doubtful: terms forbid onward reprinting | tables as images; no public microdata | verified |

## Two facts that apply to most countries

**1. One uniform source of population by age and sex already exists: the OCHA/UNFPA Common Operational Datasets (COD-PS).** One dataset per country on HDX, csv and xlsx per admin level, with sex and five-year age groups. Landing page `https://data.humdata.org/dataset/cod-ps-<iso3>`, API `https://data.humdata.org/api/3/action/package_show?id=cod-ps-<iso3>`. Both opened without a key. The licence field of nearly all of them is CC BY-IGO (<http://creativecommons.org/licenses/by/3.0/igo/legalcode>), so redistribution is allowed with credit.

| COD-PS levels | Countries (reference year) |
|---|---|
| admin 0 to 3 | Chile 2022, Costa Rica 2021, El Salvador 2024, Bangladesh 2022, Ethiopia 2022 (csv) and 2026 (xlsx) |
| admin 0 to 2 | Mexico 2024, Colombia 2025, Venezuela 2011, Guatemala 2024, Dominican Republic 2023, Honduras 2024, Paraguay 2023, Nicaragua 2020, Belize 2010, Brazil 2022, Philippines 2022 to 2025, DR Congo 2020, Turkey 2022, Iran 2016, Thailand 2023, South Africa 2020 |
| admin 0 to 1 | Argentina 2021, Peru 2024, Ecuador 2020, Bolivia 2022, Cuba 2024, Uruguay 2023, Panama 2023, Nigeria 2022, Vietnam 2024 |
| levels not checked | Egypt 2016 |
| licence "humanitarian use only", so redistribution is blocked | Indonesia 2020, Pakistan 2017 |
| no dataset | United States, China, India, Russia, Japan, Germany, United Kingdom, France, Italy, South Korea, Spain, Canada |

Limits: most are projections and not census counts, and several predate the latest census (Argentina, Bolivia, Ecuador, Costa Rica). They hold population only. File quality varies: the admin-1 csv of Nicaragua has 153 rows, which looks like the municipalities, and the one of the Dominican Republic has the 10 regions, not the provinces.

**2. National codes are numeric and ISO 3166-2 codes are mostly letters.** The COD admin-1 files were compared by name with the `region.csv` of mundi-spine. Only Guatemala has equal codes everywhere (22 of 22).

| Country | Units in COD / in mundi | Finding |
|---|---|---|
| Mexico, Honduras, Uruguay, Costa Rica, El Salvador | 32/32, 18/18, 19/19, 7/7, 14/14 | every name matches, no code does: a fixed table is enough |
| Colombia | 33/33 | 31 match by name; Bogotá and San Andrés are spelled differently |
| Argentina | 24/24 | 23 match by name; the city of Buenos Aires is spelled differently |
| Paraguay | 18/18 | 14 codes equal, the others are not (`PY17` is `PY-16`, `PY16` is `PY-19`, `PY00` is `PY-ASU`): **do not reuse the number** |
| Cuba | 16/16 | 1 code equal, 15 different (`CU01` is `CU-15`): **do not reuse the number** |
| Panama | 13/14 | 2 codes equal, 9 different; mundi has one unit more |
| Peru | 25/26 | ISO separates Lima province from the Lima region |
| Venezuela | 24/25 | ISO has one unit more; two units have old names in COD |
| Ecuador | 25/24 | COD has an extra row for undelimited zones |
| Chile, Bolivia | 16/16, 9/9 | same units; the names need cleaning ("Región de ..."; a mismatch for Beni) |

Below admin-1, mundi has no ids in any Latin American country except the Dominican Republic (32 provinces at level 2), and none in the United States, China, India, Russia or Canada. Municipal tables have no id to attach to today.

## Brazil (reference row)

- Census: 1 August 2022. API `https://apisidra.ibge.gov.br/values/t/9514/...`, JSON. verified.
- Survey: PNAD Contínua, IBGE. Quarterly table by state: <https://apisidra.ibge.gov.br/values/t/4093/n3/all/v/4099/p/last/c2/6794?formato=json>. Table metadata: <https://servicodados.ibge.gov.br/api/v3/agregados/4093/metadados>. Microdata and documents (folders Mensal, Trimestral, Anual): <https://ftp.ibge.gov.br/Trabalho_e_Rendimento/Pesquisa_Nacional_por_Amostra_de_Domicilios_continua/>. verified. It also covers state capitals and metropolitan regions (not verified).
- Licence: the FTP says "Todos os arquivos aqui disponíveis são públicos". The API states none. The repository records CC BY-ND 3.0 for the portal and the status `restricted-risk`.
- Codes: IBGE numeric; mundi already maps them.

## Priority 1: Latin America

### Mexico

- Census: Censo de Población y Vivienda 2020, INEGI. <https://www.inegi.org.mx/programas/ccpv/2020/>. File per locality with the main topics: <https://www.inegi.org.mx/contenidos/programas/ccpv/2020/datosabiertos/iter/iter_00_cpv2020_csv.zip>. verified.
- Newer: Encuesta Intercensal 2025, reference date 15 October 2025, results published 22 September 2026. <https://www.inegi.org.mx/programas/eic/2025/>. Sample of about 7.3 million dwellings, estimates for the 32 states and 2,478 municipalities. INEGI warns that some municipalities have no reliable estimate. Open data files such as <https://www.inegi.org.mx/contenidos/programas/eic/2025/datosabiertos/conjunto_de_datos_eic2025_105_csv.zip>. verified.
- Survey: ENOE, quarterly. <https://www.inegi.org.mx/programas/enoe/15ymas/>. Microdata of the third quarter of 2026: <https://www.inegi.org.mx/contenidos/programas/enoe/15ymas/microdatos/enoe_2026_trim3_csv.zip> (36 MB). verified. Representative for states and selected cities: not verified. ENOE covers labour; household income and spending are in ENIGH (not verified).
- Codes: state (2 digits) plus municipality (3 digits). Catalogue: <https://www.inegi.org.mx/app/ageeml/> (opened; code lengths from memory).
- Licence: <https://www.inegi.org.mx/contenidos/inegi/doc/terminos_info.pdf>: "Puede hacer y distribuir copias de la información", "Puede adaptar", "Puede explotar comercialmente", with credit to INEGI. **Allowed.**
- Barriers: none for files. The indicators API asks for a token (not verified).

### Colombia

- Census: Censo Nacional de Población y Vivienda 2018, DANE. UNSD lists 18 April 2018. <https://www.dane.gov.co/index.php/estadisticas-por-tema/demografia-y-poblacion/censo-nacional-de-poblacion-y-vivenda-2018>. Tables: <https://www.dane.gov.co/files/censo2018/informacion-tecnica/PERSONAS_DEMOGRAFICO_Cuadros_CNPV_2018.xlsx> (140 MB). Microdata by department: <https://microdatos.dane.gov.co/index.php/catalog/643/get-microdata>. verified.
- Projections based on that census, by municipality, area, sex and age, 2018 to 2042: <https://www.dane.gov.co/index.php/estadisticas-por-tema/demografia-y-poblacion/proyecciones-de-poblacion>. verified.
- Survey: GEIH, monthly, October 2026 is the latest. <https://www.dane.gov.co/index.php/estadisticas-por-tema/mercado-laboral/empleo-y-desempleo>, annex <https://www.dane.gov.co/files/operaciones/GEIH/anex-GEIH-oct2026.xlsx>. DANE says it gives information "a nivel nacional, cabecera - resto, regional, departamental, y para cada una de las capitales de los departamentos": <https://www.dane.gov.co/index.php/estadisticas-por-tema/mercado-laboral/empleo-y-desempleo/geih-historicos>. Publication frequency differs by area. verified.
- Codes: DIVIPOLA, department (2 digits) plus municipality (3 digits).
- Licence: <https://www.dane.gov.co/index.php/terrminos-y-condiciones-dane>: "Se autoriza el uso, aprovechamiento, transformación y análisis de la información", with the source cited. Distribution is not mentioned, and the page also speaks of an end user licence. **Unclear**, probably allowed.
- Quality: the 2018 count was corrected for omission; the rate was not found on a DANE page. The October 2026 bulletin reports GEIH sample municipalities affected by an earthquake.

### Argentina

- Census: Censo 2022, INDEC, 18 May 2022. Server-rendered index of all tables: <https://www.indec.gob.ar/Nivel4/Tema/2/41/165>. Example: <https://www.indec.gob.ar/ftp/cuadros/poblacion/c2022_tp_est_c2.xlsx>. One file set per province, at department, partido or comuna level, plus local government. REDATAM (2022, 2010, 2001): <https://redatam.indec.gob.ar/>. verified.
- Survey: EPH, quarterly, 31 urban agglomerates. <https://www.indec.gob.ar/Nivel4/Tema/4/31/58>. Microdata up to the second quarter of 2026, txt and xls: <https://www.indec.gob.ar/Institucional/Indec/BasesDeDatos>. A yearly extension, "EPH total urbano", adds localities of 2,000 people or more in third quarters. verified. Agglomerates are not provinces, so most EPH results do not map to ISO 3166-2. The total urbano edition may give provinces (not verified).
- Codes: INDEC numeric province (2 digits) plus department (3 digits) (from memory).
- Licence: footer of every page: "Todo el material publicado en el sitio web del INDEC posee la licencia Creative Commons (CC), salvo contenidos específicamente indicados", linked to CC BY-SA 4.0. **Allowed, share-alike.**
- Barriers: `censo.gob.ar` has a broken TLS chain. Use `indec.gob.ar`.

### Peru

- Census: Censos Nacionales 2025, INEI, field work August to November 2025. <https://www.gob.pe/institucion/inei/campa%C3%B1as/92656-los-censos-nacionales-2025-ya-estan-en-marcha>. Results portal: <https://censos2025.inei.gob.pe/> (JavaScript; no file link found). verified. Total of 34,157,732 people including an estimated omission of 4.25 percent, with results for 1,892 districts published in July 2026: not verified, from search results.
- Previous: 22 October 2017, REDATAM: <https://censos2017.inei.gob.pe/redatam/>. verified.
- Survey: ENAHO, INEI. Microdata: <https://proyectos.inei.gob.pe/microdatos/>. verified. Frequency (yearly and quarterly) and representativeness for departments: not verified.
- Codes: ubigeo, 2 digits per level for department, province and district (from memory).
- Licence: **not found**. The microdata page has a "Términos y Condiciones" item whose text was not reachable. The national portal <https://www.datosabiertos.gob.pe> opens, but the ENAHO dataset addresses redirected to the search page.
- Barriers: `iinei.inei.gob.pe` was not reachable.

### Chile

- Census: Censo 2024, INE, 9 March 2024, 18,480,432 people. <https://censo2024.ine.gob.cl/resultados/>. Region, province, comuna, block. REDATAM: <https://redatam.ine.gob.cl/redbin/RpWebEngine.exe/Portal?BASE=CENSO_2024&lang=esp>. Microdata in parquet, public: <https://storage.googleapis.com/bktdescargascenso2024/viv_hog_per_censo2024.zip> (394 MB). Previous: 2017. verified.
- Survey: ENE, moving quarters published every month. <https://www.ine.gob.cl/estadisticas-por-tema/mercado-laboral/ocupacion-y-desocupacion>. csv with region and province columns: <https://www.ine.gob.cl/docs/default-source/ocupacion-y-desocupacion/bbdd/2026/csv/ene-2026-08-jas.csv> (38 MB). verified. Representative for regions: not verified. Income and poverty are in CASEN, from the Ministry of Social Development (not verified).
- Codes: CUT, region, province, comuna. Region numbers are not ISO codes (`CL13` is `CL-RM`).
- Licence: <https://www.ine.gob.cl/terminos-de-uso-y-licencia-de-datos-abiertos>: "Creative Commons Reconocimiento-CompartirIgual 4.0 Internacional". **Allowed, share-alike.**

### Ecuador

- Census: Censo 2022, INEC. UNSD lists 7 November 2022. <https://www.ecuadorencifras.gob.ec/censo-de-poblacion-y-vivienda/>. verified. The result sites <https://www.censoecuador.gob.ec/> and <https://redatam.inec.gob.ec/> answer 403 to scripts, so the census tables themselves were **not verified**.
- Projections based on the 2022 census, by canton, sex and age: <https://www.ecuadorencifras.gob.ec/documentos/web-inec/Poblacion_y_Demografia/Proyecciones_Poblacionales/censo_2022/revision_2024_areas/Tabulados_Estimacion_Proyeccion_v2.xlsx>. verified.
- Survey: ENEMDU, quarterly <https://www.ecuadorencifras.gob.ec/enemdu-trimestral/> and annual <https://www.ecuadorencifras.gob.ec/enemdu-anual/>. The annual edition is meant for provinces. Tables 2025: <https://www.ecuadorencifras.gob.ec/documentos/web-inec/EMPLEO/2025/anual/ENEMDU_Tabulados_anual_2025-CSV.zip>. Microdata are public in csv and SPSS. verified.
- Codes: INEC numeric province (2 digits) and canton (4 digits).
- Licence: "Esta obra está bajo una Licencia Creative Commons Atribución 4.0 Internacional", on the census page. **Allowed.**
- Quality: omission of about 4.2 percent, and people imputed in dwellings where nobody answered (not verified, from search). The ENEMDU method changed in May 2021.

### Venezuela

- Census: the last usable one is 2011, INE. REDATAM: <http://redatam.ine.gob.ve/redatam/>. verified. The UNSD list shows a census on 22 March 2021, but no result was found. The site of that census describes self-enumeration and has no data: <https://xvcenso.gob.ve/>.
- Survey: no current official household survey was found. The independent ENCOVI (Universidad Católica Andrés Bello) is yearly: <https://www.proyectoencovi.com/>. The 2025 edition has 11,352 households and only a few areas. Output is PDF. verified.
- Licence: **not found** for both.
- Quality: the INE home page showed an unemployment rate of 0.0 percent for 2026. Do not use it. Emigration makes any projection from 2011 weak.

### Guatemala

- Census: 2018, INE, 14,901,286 people counted. <https://www.ine.gob.gt/produccion-estadistica/censos/poblacion-y-vivienda>, portal <https://censo2018.ine.gob.gt/>. verified. Municipal tables are in a JavaScript portal and no file was opened.
- `censopoblacion.gt`, still cited by many pages, now looks like a parked domain. Do not use it.
- Survey: ENEIC, quarterly, with a longitudinal design since 2024. <https://www.ine.gob.gt/produccion-estadistica/encuestas/empleo-e-ingresos>: "representatividad nacional". So no department results. verified.
- Codes: department numbers are equal to the ISO codes.
- Licence: **not found**. `datos.ine.gob.gt` did not answer.

### Bolivia

- Census: 23 March 2024, INE. <https://cpv2024.ine.gob.bo/>, tables by department and municipality. 2012 and 2024 are in the ANDA catalogue: <https://anda.ine.gob.bo/index.php/catalog>. verified. No direct file was opened.
- Surveys: Encuesta de Hogares, yearly, data collected in the nine departments: <https://anda.ine.gob.bo/index.php/catalog/256> (2025). Encuesta Continua de Empleo, quarterly: <https://anda.ine.gob.bo/index.php/catalog/258> (first quarter of 2026); it has a larger urban sample and a smaller rural one. verified.
- Licence: **not found**. The ANDA pages state copyright of INE and no reuse terms.
- Quality: the total was first announced as 11,312,620 and the INE home page now shows 11,365,333. The result was contested in Santa Cruz (not verified, from search).

### Dominican Republic (thin)

- Census: X Censo Nacional, ONE, 10 November 2022. `one.gob.do` answers 403 to scripts. Coverage survey: <https://www.one.gob.do/publicaciones/2024/informe-general-de-la-encuesta-de-cobertura-y-calidad-del-x-censo-nacional-de-poblacion-y-vivienda-2022/>. Total of about 10.77 million. not verified.
- Survey: ENCFT, by the Central Bank, quarterly. <https://www.bancentral.gov.do/a/d/2541-encuesta-continua-encft>. The page opened once; its file list is JavaScript, and no file was opened.
- Codes: mundi has the 10 regions at level 1 and the 32 provinces at level 2.
- Licence: **not found**.

### Cuba

- Census: 14 to 24 September 2012, ONEI. <https://www.onei.gob.cu/publicaciones/censos/>. verified. The next one was planned for 2022 and postponed; UNSD lists "(2026)" and no evidence was found that it took place.
- Yearly population by province is in the yearbooks: <https://www.onei.gob.cu/publicaciones/anuarios/>. ONEI now computes an "effective population" that subtracts emigrants: 9,434,593 at the end of 2025: <https://www.onei.gob.cu/noticias/onei-anuncia-poblacion-efectiva-de-cuba/>. Series before and after that change are not comparable. verified.
- Survey: no public household survey comparable to PNAD was found.
- Licence: **not found**.

### Honduras

- Census: 10 to 25 August 2013, INE. <https://ine.gob.hn/censo-de-poblacion-y-vivienda-2013/>. verified.
- A new census is in the field. On 11 December 2026 the press reported about 3.6 million people counted: <https://www.latribuna.hn/2026/12/11/ine-acelera-el-censo-nacional-y-fortalece-la-planificacion-del-desarrollo/>. verified. It will replace 2013, so wait before building on 2013.
- Survey: EPHPM, yearly, June 2026 is the latest, with a sample of 19,808 dwellings allocated to domains. Tables: <https://ine.gob.hn/2026/09/17/encuesta-permanente-de-hogares-de-propositos-multiples-ephpm-2026/>. Microdata: <https://ine.gob.hn/bases-de-datos/>. Method: <https://ine.gob.hn/wp-content/uploads/2026/09/Metodologia-Junio-2026.pdf>. An edition by department exists for 2023. verified.
- Licence: **not found**.

### Paraguay

- Census: 9 November 2022, INE. <https://www.ine.gov.py/censo2022/>. The previous one is 2012. verified.
- Survey: EPHC, quarterly and annual. <https://www.ine.gov.py/microdato/encuesta-permanente-de-hogares-continua-ephc-2022-2023-2024-anual>. verified. Smallest area: not verified.
- Codes: departments, districts and neighbourhoods: <https://www.ine.gov.py/microdatos/codigo-geografico-2022.php>. The numbers are not safe to reuse as ISO codes (see above).
- Licence: <https://www.ine.gov.py/microdatos/license.php> allows "copia, extracción, reproducción, distribución, comunicación pública, adaptación, transformación". **Allowed.**
- Barriers: some downloads pass through a registration form. It was not submitted.
- Quality: the count was 6,109,903, against an earlier projection of about 7.45 million. The figures and the dispute over the gap are not verified, from search. If they hold, rates that use the old projection as denominator are off by about a fifth.

### Uruguay

- Census: 2023, INE, count combined with registers. <https://www.gub.uy/instituto-nacional-estadistica/tematica/censo-2023-0>. Weighted microdata, updated in November 2026: <https://www4.ine.gub.uy/anda/index.php/catalog/786>. The weights expand to 3,499,451 people. Method: <https://www5.ine.gub.uy/documents/CENSO%202023/Uso_microdatos_Censo%202023_noviembre26.pdf>. Localities in xlsx: <https://www5.ine.gub.uy/documents/Cartografía/Censo%202023/DATOS%20CENSALES/Cuadro_11_CAR_2023.xlsx>. verified.
- Survey: ECH, with monthly, quarterly, half-yearly and annual results on labour and income. <https://www.gub.uy/instituto-nacional-estadistica/datos-y-estadisticas/encuestas/encuesta-continua-hogares>. Microdata by year: <https://www.gub.uy/instituto-nacional-estadistica/politicas-y-gestion/microdatos-metadatos-cuestionarios-manuales-ech-edicion>. verified. Smallest area: not verified.
- Licence: **conflict**. The census page says "para uso libre" within the statistics law. The ANDA download page says that the data "no serán redistribuidos o vendidos a otras personas, instituciones u organizaciones sin el consentimiento escrito del Instituto Nacional de Estadística": <https://www4.ine.gub.uy/anda/index.php/catalog/786/get-microdata>. Older files in <https://catalogodatos.gub.uy/organization/ine> carry open licences. So microdata are forbidden, and aggregates that we compute from them are unclear.

### Costa Rica, Panama, Nicaragua, El Salvador, Belize

- **Costa Rica** (thin). Census June 2022, INEC. `inec.cr` answers 403. The census failed on coverage: INEC said 61 percent (<https://semanariouniversidad.com/pais/inec-asegura-que-datos-del-censo-son-confiables-aunque-la-cobertura-fue-de-solo-un-61/>), and a review committee said 48.3 percent and that the data are very unlikely to be representative (<https://observador.cr/es-muy-improbable-que-los-datos-del-censo-2022-sean-probabilisticos-o-representativos-concluye-comite-evaluador/>). Press verified, agency not. Use 2011 or the estimates. Surveys ENAHO and ECE: not verified. Licence: not found.
- **Panama**. Census 8 January 2023, INEC: <https://www.inec.gob.pa/publicaciones/Default2.aspx?ID_CATEGORIA=19&ID_SUBCATEGORIA=71>. Surveys: Encuesta de Mercado Laboral and Encuesta de Propósitos Múltiples. Footer of <https://www.inec.gob.pa/>: "Licencia Creative Commons Atribución 4.0 Internacional". **Allowed.** verified; file formats and survey areas not checked.
- **Nicaragua**. A census started on 30 April 2024. INIDE still shows only 2005 (<https://www.inide.gob.ni/Estadisticas/censoCEPOV>), and the press reports that no result was released: <https://confidencial.digital/en/english/census-fails-in-nicaragua-4-3-million-spent-with-no-results/>. Survey ECH, quarterly, in PDF: <https://www.inide.gob.ni/Home/ech>. verified. Licence: not found.
- **El Salvador** (thin). Census 2024 by the Central Bank: <https://censo2024.bcr.gob.sv/>, results at <https://geoportal.bcr.gob.sv/> (opens, JavaScript). Survey EHPM: not verified. The 2024 reform merged municipalities into larger ones, so municipal series break (not verified). Licence: not found.
- **Belize**. Census 12 May 2022, SIB: <https://sib.org.bz/census/2022-census/>, with xlsx tables such as <https://sib.org.bz/wp-content/uploads/Census2022_GeneralCharacteristics.xlsx>. Labour Force Survey: <https://sib.org.bz/statistics/labour-force/>. Census verified, survey link seen only. Licence: not found.

## Priority 2: United States and China

### United States

- Census: 1 April 2020, Census Bureau. Bulk files without a key: <https://www2.census.gov/programs-surveys/decennial/2020/data/>, with the Demographic and Housing Characteristics file by state: <https://www2.census.gov/programs-surveys/decennial/2020/data/demographic-and-housing-characteristics-file/>. verified.
- Yearly county population: <https://www2.census.gov/programs-surveys/popest/datasets/2020-2025/counties/totals/co-est2025-alldata.csv> (2 MB). verified.
- ACS, the closest match to PNAD for income, education and housing. Yearly. The 1-year edition covers areas of 65,000 people or more; the 5-year edition covers all areas: <https://www.census.gov/programs-surveys/acs/guidance/estimates.html>. Files: <https://www2.census.gov/programs-surveys/acs/summary_file/>. verified.
- CPS, monthly labour survey, about 60,000 housing units, designed for national and state estimates: <https://www.census.gov/programs-surveys/cps/technical-documentation/methodology/sampling.html>. Data: <https://www.census.gov/programs-surveys/cps/data.html>. County unemployment comes from the BLS model-based series LAUS: <https://www.bls.gov/lau/>. verified.
- Codes: FIPS, state (2 digits) and county (3 digits). State FIPS to ISO is a fixed table. Counties have no ISO code.
- Licence: works of the US government are generally not under copyright: <https://www.usa.gov/government-copyright>. The API terms require the notice "This product uses the Census Bureau Data API but is not endorsed or certified by the Census Bureau": <https://www.census.gov/data/developers/about/terms-of-service.html>. **Allowed.**
- Barriers: `api.census.gov` now redirects requests without a key to a "missing key" page. `data.census.gov` answers 403 to scripts.
- Quality: the Census Bureau published undercount and overcount rates by state: <https://www.census.gov/programs-surveys/decennial-census/about/coverage-measurement/pes.html>. The 2020 files have noise added on purpose, which matters for small areas (the folder of noisy measurement files was seen; the effect was not studied).

### China

- Census: 1 November 2020, National Bureau of Statistics. Tables: <https://www.stats.gov.cn/sj/pcsj/rkpc/7rp/indexch.htm>, example <https://www.stats.gov.cn/sj/pcsj/rkpc/7rp/zk/html/A0101.xls>. Province level, with city, town and rural splits. Many tables are xls and others are jpg. verified. County tables online: not found.
- 1 percent sample survey of 1 November 2025, published 22 May 2026: 1,405.45 million people, 20.52 million sampled, net undercount 0.72 percent, 31 provinces. <https://www.stats.gov.cn/english/PressRelease/202605/t20260522_1963789.html>. verified.
- Yearly: sample survey on population changes, about 1 per thousand (<https://www.stats.gov.cn/sj/ndsj/2025/html/sme02.htm>), and the household income and living conditions survey, 160,000 households, quarterly (<https://www.stats.gov.cn/sj/zxfb/202601/t20260119_1962321.html>). Results are published for provinces in the yearbook: <https://www.stats.gov.cn/sj/ndsj/2025/indexeh.htm>. The English yearbook tables that were opened are jpg images. No public microdata was found. verified.
- Codes: GB/T 2260, 6 digits (from memory). ISO codes for the 31 provinces are letters, so a fixed table is needed. Hong Kong, Macao and Taiwan are not in these statistics.
- Licence: <https://www.stats.gov.cn/english/nbs/200701/t20070104_59236.html>: "You are allowed to download and use the statistical data on this website", with the source cited, but one may not "Allow others to continue to reprint and quote the content of this website without authorization". A package under an open licence does exactly that. The census volume also carries the copyright notice of China Statistics Press. **Doubtful, treat as blocked.**
- Barriers: `data.stats.gov.cn` is a JavaScript application.
- Quality: the bureau reports an undercount of 0.05 percent for 2020: <https://www.stats.gov.cn/english/PressRelease/202105/t20210510_1817185.html>.

## Priority 3

| Country | Census | Survey | Codes and ISO 3166-2 | Licence verdict | Barrier and quality | Evidence |
|---|---|---|---|---|---|---|
| India | 2011. The next one has its reference date on 1 Mar 2027: [government note](https://static.pib.gov.in/WriteReadData/specificdocs/documents/2026/apr/doc2026425856601.pdf) | PLFS, monthly, quarterly and yearly: [catalogue](https://microdata.gov.in/NADA/index.php/catalog) | state codes are numeric, ISO uses letters | not found | census site unreachable; data.gov.in 403; data is 15 years old | survey and date verified; census tables, PLFS areas not |
| Indonesia | 15 Sep 2020; intercensal survey SUPAS 2025 | Sakernas, Susenas | mundi has provinces at level 2 | unclear: API terms refer to other rules and forbid commercial use without agreement ([API](https://webapi.bps.go.id/)) | www.bps.go.id 403; API needs a personal token; COD-PS is blocked by licence | API terms verified; SUPAS and surveys not |
| Pakistan | 2023, digital: [tables](https://www.pbs.gov.pk/census/) by district | [LFS](https://www.pbs.gov.pk/labour-force-statistics/) 2024-25, with microdata; [PSLM](https://www.pbs.gov.pk/pslm-3/) | letters in ISO | not found | census tables are PDF; COD-PS is blocked by licence | verified; PSLM link seen only |
| Nigeria | 2006; no date for the next: [press](https://allafrica.com/stories/202606300083.html) | labour force and living standards surveys | states, letters in ISO | **forbidden**: data "will not be redistributed or sold" without written agreement ([terms](https://nigerianstat.gov.ng/page/terms)) | microdata need an account; all population figures are projections | terms verified; surveys not |
| Bangladesh | 15 Jun 2022 | Labour Force Survey, HIES | mundi has 64 districts at level 2 | not found; COD-PS allowed | bbs.gov.bd gave an empty answer | thin |
| Russia | 1 Oct 2021, called "2020" | labour force survey | ISO uses letters; 83 units in mundi | not found | Rosstat unreachable; demographers dispute the count (search) | thin |
| Japan | 1 Oct 2025, [results out](https://www.stat.go.jp/english/data/kokusei/2025/summary.html); files at [e-Stat](https://www.e-stat.go.jp/en/stat-search/files?toukei=00200521) | [Labour Force Survey](https://www.stat.go.jp/english/data/roudou/index.html), monthly | the prefecture number is the ISO code (from memory) | **allowed**: compatible with CC BY 4.0 ([terms](https://www.e-stat.go.jp/en/terms-of-use)) | API needs a key (from memory); files do not | verified; survey areas not |
| Ethiopia | 2007, nothing since: [agency](https://ess.gov.et/population-census/) | [household surveys](https://ess.gov.et/households/) | regions were split after 2007 (from memory) | not found; COD-PS allowed | census postponed several times | verified in part |
| Philippines | 1 Jul 2024, 112,729,484 people (search); 1 May 2020 | Labour Force Survey, FIES | provinces at level 2, letters in ISO; PSGC is numeric | not found; COD-PS allowed | all psa.gov.ph sites 403 | thin |
| Egypt | 2017; next expected Apr 2027 | labour force survey, HIECS | letters in ISO | not found; COD-PS allowed | [site](https://www.capmas.gov.eg/) is JavaScript | thin |
| Vietnam | 1 Apr 2019: [page](https://www.nso.gov.vn/en/population-and-houses-census/) | labour force survey, VHLSS | mundi has 63 provinces; the 2025 merger cut the number (from memory) | "All rights reserved"; COD-PS allowed | province change breaks the series | census page verified, rest not |
| DR Congo | 1984; full count planned for July 2027: [press agency](https://acp.cd/nation/rdc-le-recensement-lance-avant-le-denombrement-exhaustif-prevu-en-juillet-2027/) | no regular one found | 26 provinces, letters in ISO | not found; COD-PS allowed | no census in 42 years | verified in part |
| Turkey | register based, 31 Dec 2021 in the UNSD list | Household Labour Force Survey, SILC | the province number is the ISO code (from memory) | not found | [data portal](https://veriportali.tuik.gov.tr) and [MEDAS](https://biruni.tuik.gov.tr/medas/?locale=en) are JavaScript | portals verified, rest not |
| Iran | 2016; next planned for late 2026, not confirmed (search) | labour force survey, household budget survey | ISO codes were renumbered (from memory) | not found; COD-PS allowed | amar.org.ir gave an empty answer | thin |
| Germany | 15 May 2022: [Destatis](https://www.destatis.de/DE/Themen/Gesellschaft-Umwelt/Bevoelkerung/Zensus2022/_inhalt.html), municipality and [grid](https://www.destatis.de/static/DE/zensus/gitterdaten/Zensus2022_Bevoelkerungszahl.zip) | [Mikrozensus](https://www.destatis.de/DE/Themen/Gesellschaft-Umwelt/Bevoelkerung/Haushalte-Familien/Methoden/mikrozensus.html), 1 percent, yearly | state key is numeric, ISO uses letters | **allowed**: "Vervielfältigung und Verbreitung, auch auszugsweise, mit Quellennachweis gestattet" ([terms](https://www.destatis.de/DE/Service/Impressum/copyright-allgemein.html)) | none seen | verified |
| Thailand | 1 Apr 2025, preliminary 70.3 million: [press](https://www.nationthailand.com/news/general/40061744); [NSO](https://www.nso.go.th/nsoweb/main/summano/aE) | Labour Force Survey, socio-economic survey | the province number is the ISO code (from memory) | not found; COD-PS allowed | the civil register has about 65.8 million (search), a large gap | census verified, rest not |
| United Kingdom | England and Wales 21 Mar 2021: [bulk csv](https://www.nomisweb.co.uk/sources/census_2021_bulk); [N. Ireland](https://www.nisra.gov.uk/statistics/census/2021-census) 2021; [Scotland](https://www.scotlandscensus.gov.uk/) 2022 | [Labour Force Survey](https://www.ons.gov.uk/surveys/informationforhouseholdsandindividuals/householdandindividualsurveys/labourforcesurvey) | ONS 9-character codes; a name table is needed for the 217 level 2 units in mundi | **allowed**: [OGL v3](https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/) | three agencies, two reference years; ONS publishes [quality reports](https://www.ons.gov.uk/employmentandlabourmarket/peopleinwork/employmentandemployeetypes/methodologies/labourforcesurveyperformanceandqualitymonitoringreports) on the LFS | verified |
| France | rolling; populations of 1 Jan 2025 [published 17 Dec 2026](https://www.insee.fr/fr/statistiques/9180920) by commune | [Enquête Emploi](https://www.insee.fr/en/metadonnees/source/serie/s1223), continuous | the department number is the ISO code, regions use letters | **allowed**: Licence Ouverte 2.0 ([terms](https://www.insee.fr/fr/information/2008466)) | none seen | verified; survey areas not |
| Italy | [permanent census](https://www.istat.it/en/statistical-themes/censuses/permanent-census-of-population-and-housing/), yearly | labour force survey | regions numeric and provinces letters, as in ISO (region numbers differ) | **allowed**: CC BY 4.0 ([terms](https://www.istat.it/en/legal-notice/)) | [data browser](https://esploradati.istat.it/databrowser/) is JavaScript; no file opened | page and licence verified |
| South Africa | 2 Feb 2022, 31 percent undercount; [post-enumeration survey](https://www.statssa.gov.za/publications/P03015/P030152022.pdf) | QLFS, quarterly, 2026 Q3 at [DataFirst](https://www.datafirst.uct.ac.za/dataportal/index.php/catalog?sk=quarterly+labour+force+survey+2026) | 9 provinces, letters in ISO | not found | statssa.gov.za blocks scripts; demographers of UCT and the SAMRC advise caution with the census (search) | files verified, undercount value from search |
| South Korea | 1 Nov 2025, register based, [51.8 million](https://www.koreatimes.co.kr/southkorea/20260728/s-koreas-population-slightly-up-in-2025-on-immigration-census) (press) | Economically Active Population Survey, monthly | ISO uses its own numbers | not found: [KOSIS](https://kosis.kr/eng/) says "All rights reserved" | [API](https://kosis.kr/openapi/index/index.jsp) needs an account and a key | portals verified, rest not |
| Spain | yearly census from registers, [1 Jan 2026](https://www.ine.es/dyngs/INEbase/en/operacion.htm?c=Estadistica_C&cid=1254736176992&menu=resultados&idp=1254735572981); [csv by municipality, sex, year](https://www.ine.es/jaxiT3/files/t/es/csv_bdsc/68542.csv) | [EPA](https://www.ine.es/dyngs/INEbase/en/operacion.htm?c=Estadistica_C&cid=1254736176918&menu=ultiDatos&idp=1254735976595), quarterly; [csv by province](https://www.ine.es/jaxiT3/files/t/en/csv_bdsc/65354.csv) | numeric province; ISO uses letters; mundi has 50 provinces | **allowed**: CC BY 4.0 ([terms](https://www.ine.es/dyngs/AYU/en/index.htm?cid=125)) | none | verified |
| Canada | 11 May 2021; 2026 census results start 10 Feb 2027: [schedule](https://www.statcan.gc.ca/sites/default/files/documents/2026-09/census-2026-key-content-release-schedule.pdf) | Labour Force Survey, monthly: [table](https://www150.statcan.gc.ca/n1/tbl/csv/14100287-eng.zip) | province number (SGC); ISO uses letters | **allowed**: "use, reproduce, publish, freely distribute, or sell" ([licence](https://www.statcan.gc.ca/en/terms-conditions/open-licence)) | census site 403 to scripts; [table files](https://www150.statcan.gc.ca/n1/tbl/csv/98100002-eng.zip) are open | verified |

## Cross-country sources

| Source | What it could replace | Level | Access | Licence verdict | Evidence |
|---|---|---|---|---|---|
| [COD-PS](https://data.humdata.org/dataset/cod-ps-mex) | population by sex and age for most priority 1 and several priority 3 countries | admin 1 to 3 | API, no key | allowed, CC BY-IGO, except Indonesia and Pakistan | verified |
| Eurostat | EU-LFS, regional population and census for DE, FR, IT, ES. Examples: [unemployment by NUTS 2](https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/lfst_r_lfu3rt?lang=en&geo=DE11&sex=T&age=Y15-74&isced11=TOTAL&unit=PC&sinceTimePeriod=2023), [population by NUTS 3](https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/demo_r_pjangrp3?lang=en&geo=DE111&sex=T&age=TOTAL&sinceTimePeriod=2023) | NUTS 2 and 3, which are not ISO 3166-2 | API, no key | [allowed](https://ec.europa.eu/eurostat/web/main/help/copyright-notice) | verified |
| Eurostat [census](https://ec.europa.eu/eurostat/web/population-demography/population-housing-censuses) | harmonised 2021 census, with a 1 km grid | NUTS, grid | the Census Hub gave 502; table codes not found | same as above | page verified |
| [EU-LFS](https://ec.europa.eu/eurostat/web/microdata/collections-research/european-union-labour-force-survey) and [EU-SILC](https://ec.europa.eu/eurostat/web/microdata/collections-research/european-union-statistics-on-income-and-living-conditions) microdata | nothing that mundi can ship | NUTS 2 (LFS), NUTS 1 (SILC) | recognised research entities only | blocked | verified |
| ILOSTAT | national labour indicators for every country. [Example](https://rplumber.ilo.org/data/indicator/?id=UNE_DEAP_SEX_AGE_RT_A&ref_area=BRA&timefrom=2024&format=.csv) | national | API, no key | allowed, CC BY 4.0 for [datasets](https://www.ilo.org/rights-and-permissions) | verified |
| CEPALSTAT | national social indicators for Latin America. [API](https://api-cepalstat.cepal.org/cepalstat/api/v1/thematic-tree?lang=en&format=json) | national | API, no key | not found: www.cepal.org 403 | API verified |
| [REDATAM / CELADE](https://redatam.org/en/online-process) | custom census tables down to municipality for many Latin American countries | municipality and finer | web form per country, no common API found | each country's own terms | verified |
| [IPUMS International](https://international.ipums.org/international/) | harmonised microdata of 104 countries, 656 censuses and surveys | admin 1, some admin 2 | registration per person | blocked: "redistribution of the data to third parties is prohibited" ([terms](https://international.ipums.org/international/terms.shtml)). Publishing results is permitted; shipping a table set needs their answer | verified |
| [LIS](https://www.lisdatacenter.org/data-access/) | harmonised income microdata | mostly national | remote jobs, registered researchers | blocked | verified |
| [World Bank Microdata Library](https://microdata.worldbank.org/index.php/terms-of-use) | a catalogue to find surveys; its search API works without a key | varies | varies by study | blocked for licensed files | verified |
| [UNSD Demographic Yearbook](https://unstats.un.org/unsd/demographic-social/products/dyb/) | national census tables and city populations | national, cities | files | allowed for [UNdata](https://data.un.org/Host.aspx?Content=UNdataUse): "may be copied freely, duplicated and further distributed" | verified |
| [Census Bureau IDB](https://www.census.gov/programs-surveys/international-programs/about/idb.html) | population by age and sex for over 200 countries and thousands of sub-national areas | varies | API with a key; bulk file | allowed, as US government work; third-party input not checked | page verified |
| [GeoNames](https://www.geonames.org/export/) | city and admin-unit population, without year or method | admin 1 to 4 (from memory) | files | allowed, CC BY | licence verified |

No single source replaces a PNAD-like survey at admin-1 level outside Europe. Eurostat comes closest for Europe. For Latin America it has to be done country by country.

## Easiest first

The order takes into account three things: files that opened without a key, terms that were read and permit redistribution, and survey results for the units that mundi has.

1. **Mexico**. Direct csv files for census, 2025 survey and ENOE. Terms state that copies may be distributed. Needs a 32-row code table.
2. **Spain**. csv by municipality with a new edition each year, EPA by province, CC BY 4.0.
3. **United States**. Bulk files without a key, no copyright. ACS is the best match for PNAD topics. The work is in the file size and table structure.
4. **Canada**. Open licence that allows even sale, direct csv zips. New census in February 2027, so 2021 will soon be old.
5. **Ecuador**. CC BY 4.0, csv and xlsx, yearly survey for provinces. The census tables themselves are behind a 403, so start from the projections.
6. **United Kingdom, Germany, France, Japan**. Permissive terms and files. More agencies, more codes, or tables in the local language.
7. **Chile, Argentina**. Data as good as Mexico's, but CC BY-SA: the share-alike question has to be answered first. The quarterly EPH of Argentina does not give provinces.
8. **Italy, Panama, Paraguay**. Permissive terms. No direct file was opened for them, and Paraguay puts a form in front of some.
9. **Colombia**. Excellent files. The terms do not mention distribution.
10. **Brazil (PNAD Contínua)**. The easiest technically, since mundi already reads this API. The licence status is the same `restricted-risk` as the current census data.
11. **COD-PS only**: Guatemala, Honduras, Dominican Republic, Cuba, El Salvador, Bolivia, Peru, Bangladesh, Philippines, Ethiopia, Egypt, Vietnam, Thailand, Iran, Turkey, South Africa. Population is easy through HDX. Anything else needs a permission that was not found.
12. **Hard**: Uruguay (terms conflict), Belize (no terms found), Costa Rica (failed census, 403), Pakistan (PDF, and COD-PS is not usable), India (no new census until 2027), Indonesia (token, 403, and COD-PS is not usable), South Korea (key, all rights reserved), Russia (unreachable, disputed).
13. **Hardest**:
    - China: the terms forbid onward reprinting, and tables are images.
    - Venezuela: no census since 2011 and no usable official survey.
    - Nigeria: no census since 2006 and redistribution is forbidden.
    - DR Congo: no census since 1984.
    - Nicaragua: the 2024 census was never published.

## Rows that are thin or not verified

- **Thin**: Dominican Republic, Costa Rica, El Salvador, Bangladesh, Russia, Philippines, Egypt, Iran. The agency sites refused or did not answer.
- **Survey areas not verified**: Mexico (ENOE), Peru, Chile, Paraguay, Uruguay, the Dominican Republic, and most of priority 3.
- **Priority 3 surveys**: those without a link are from memory.
- **Census tables not opened**: Ecuador, Peru 2025, Guatemala, Bolivia, El Salvador, Italy, India.

## Open questions for the maintainer

1. Is data under CC BY-SA 4.0 (Chile, Argentina) acceptable in a `mundi-data-*` package? ADR 0007 has `open`, `attribution-required` and `restricted-risk`, and none of them states share-alike.
2. Where no licence was found, is the rule "do not ship", as with `freire2019`, or "ship as `restricted-risk`", as with `wesp`? That decides at least Peru, Guatemala, Bolivia, Honduras, the Dominican Republic, Cuba and Belize.
3. Will someone write to the agencies? Uruguay (conflicting terms), Colombia (distribution not mentioned), Peru and IPUMS are the cases where one answer would change the verdict. Only the maintainer can write or register.
4. Are aggregates that mundi computes from microdata acceptable, or only tables that the agency published? Computed figures need weights, sampling errors and a method note.
5. Are COD-PS projections acceptable as "population", or must census counts and projections be separate columns?
6. Should mundi gain ids below ISO 3166-2 outside Brazil? Municipal data for Mexico, Colombia, Chile and the United States has no id to attach to today.
7. May a build use a personal API key (US Census Bureau, Indonesia, South Korea), or only sources without a key?
8. How should a contested or failed census be shown: Costa Rica 2022, South Africa 2022, Paraguay 2022, Venezuela 2011?
9. Which topics come first? Population by sex and age is available almost everywhere. Labour, income, education and housing by admin-1 are available in a much smaller set of countries.

---
by: Coordinator

The human accepted the recommendations on 2026-12-17.

- Order: (1) COD-PS, population by sex and age of Latin America at the first administrative level; (2) United States (census and ACS) and Mexico (census and ENOE), one distribution per country; (3) PNAD Contínua in `mundi-data-ibge`; (4) Spain, Canada and Ecuador, then Chile, Argentina and Colombia.
- Question 1: CC BY-SA data is accepted, in distributions of their own under that licence.
- Question 2: where no licence was found, the data of the agency is not shipped. COD-PS covers those countries.
- Question 5: projections and census counts are separate columns.
- Question 6: first administrative level only, for now.
- China: the maintainer asked for a way to download and process the data on the machine of the user, without publishing it. It has its own RFC.

Correction: the census tables of China 2020 are not only images. The eight tables tried (such as https://www.stats.gov.cn/sj/pcsj/rkpc/7rp/zk/html/A0101.xls) exist as xls next to the jpg.
