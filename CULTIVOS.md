# Cultivos y modelos de DSSAT soportados por cropsimpy

Estado al 2026-12-28 de la rama `main` (versión 0.0.6). El símbolo acompaña a cada modelo,
porque un mismo cultivo puede tener uno soportado y otro no.

| Cultivo | Código DSSAT (2 caracteres) | Código ICASA (3 caracteres) | Modelo predeterminado | Modelo alternativo 1 | Modelo alternativo 2 |
| --- | :---: | :---: | --- | --- | --- |
| Alfalfa | AL | ALF | ❌ FORAGE-alfalfa | | |
| Barley | BA | BAR | ✅ CROPSIM-CERES-barley | 🟡 CSCRP-barley ([#17]) | |
| Bahia | BH | BHG | ❌ CROPGRO-bahia [^bahia] | | |
| Bermudagrass | BM | BMD | ❌ FORAGE-bermuda | | |
| Dry bean | BN | BND | ✅ CROPGRO-drybean | | |
| Brachiaria | BR | BRC | ❌ FORAGE-brachiaria [^brachiaria] | | |
| Cabbage | CB | CBG | ✅ CROPGRO-cabbage | | |
| Chickpea | CH | CHP | ✅ CROPGRO-chickpea | | |
| Canola | CN | CNL | ✅ CROPGRO-canola | | |
| Cotton | CO | COT | ✅ CROPGRO-cotton | | |
| Cowpea | CP | CWP | ✅ CROPGRO-cowpea | | |
| Cassava | CS | CSV | ❌ CSYCA-cassava | ❌ CSCAS-cassava | |
| Fallow | FA | FAL | ✅ CROPGRO | | |
| Faba bean | FB | FBN | ✅ CROPGRO-fababean | | |
| Generic forage | G0 | FRG | ❌ CROPGRO ??? | ❌ FORAGE ??? | |
| Green bean | GB | BNG | ✅ CROPGRO-greenbean | | |
| Millet | ML | FML | ❌ CERES-millet | | |
| Maize | MZ | MAZ | ✅ CERES-maize | 🟡 IXIM-maize ([#16]) | |
| Napier grass | NP | NPG | ❌ CROPGRO-napiergrass [^napier] | | |
| Pineapple | PI | PNA | ❌ ALOHA-pineapple | | |
| Peanut | PN | PNT | ✅ CROPGRO-peanut | | |
| Pigeonpea | PP | PGP | ✅ CROPGRO-pigeonpea | | |
| Bellpepper | PR | PPR | ✅ CROPGRO-pepper | | |
| Potato | PT | POT | ❌ SUBSTOR-potato | | |
| Ryegrass | RG | RGP | ❌ FORAGE-ryegrass | | |
| Rice | RI | RIC | 🟡 CERES-rice ([#19]) | | |
| Soybean | SB | SBN | ✅ CROPGRO-soybean | | |
| Sugarcane | SC | SUC | ❌ CANEGRO | ❌ CASUPRO | ❌ SAMUCA |
| Sugarbeet | BS | SBT | ❌ CERES-Sugarbeet | | |
| Safflower | SF | SAF | ✅ CROPGRO-safflower | | |
| Sorghum | SG | SGG | 🟡 CERES-sorghum ([#18]) | | |
| Sunflower | SU | SUN | ✅ CROPGRO-sunflower | | |
| Sweetcorn | SW | SWC | ❌ CERES-sweetcorn | | |
| Tef | TF | TEF | ❌ NWHEAT-tef | | |
| Tomato | TM | TOM | ✅ CROPGRO-tomato | | |
| Tanier | TN | TAN | ❌ AROIDS | | |
| Taro | TR | TAR | ❌ AROIDS | | |
| Velvetbean | VB | VBN | ✅ CROPGRO-velvetbean | | |
| Wheat | WH | WHB, WHD | ✅ CROPSIM-CERES-wheat | 🟡 NWHEAT ([#15]) | 🟡 CSCRP-wheat ([#17]) |

## Leyenda

| Símbolo | Significado |
| :---: | --- |
| ✅ | Soportado en la versión actual (`main`, 0.0.6). |
| 🟡 | Todavía no soportado en `main`; tiene un PR abierto en GitHub (enlazado en la celda). |
| ❌ | No soportado y sin PR abierto. |
| ??? | Dudoso en la tabla original de DSSAT. |
| (vacío) | DSSAT no lista un modelo alternativo. |

[^bahia]: `main` reconoce el código BH en CROPGRO, pero no incluye sus archivos de genotipo ni lo
    ha validado. Todos los experimentos de bahia que distribuye DSSAT usan FORAGE.
[^brachiaria]: Brachiaria sí está soportada con CROPGRO, si el experimento lo pide
    (`SMODEL` = `CRGRO`). Lo que falta es FORAGE, su modelo predeterminado.
[^napier]: `main` reconoce el código NP en CROPGRO, pero DSSAT 4.8.6.4 no trae su archivo de
    especie.

[#15]: https://github.com/joaquinperaza/cropsimpy/pull/15
[#16]: https://github.com/joaquinperaza/cropsimpy/pull/16
[#17]: https://github.com/joaquinperaza/cropsimpy/pull/17
[#18]: https://github.com/joaquinperaza/cropsimpy/pull/18
[#19]: https://github.com/joaquinperaza/cropsimpy/pull/19
