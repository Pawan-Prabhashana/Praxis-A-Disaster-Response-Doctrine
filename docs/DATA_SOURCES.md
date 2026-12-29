# Data sources

`just data-report` prints every loaded table with its source and whether it is real or inferred.
Downloads are cached in `backend/data/raw`, which git ignores.

## Real data

| Source | Used for | Licence |
| --- | --- | --- |
| [CHIRPS v2.0](https://www.chc.ucsb.edu/data/chirps), through the IRI Data Library | Rainfall history for training and replays | Public domain |
| [ECMWF ensemble](https://open-meteo.com/en/docs/ensemble-api) through Open-Meteo | Live risk outlook | CC BY 4.0 |
| [Open-Meteo](https://open-meteo.com/) and [MET Norway](https://api.met.no/) | Current conditions; MET Norway is the fallback | CC BY 4.0 |
| [GloFAS](https://global-flood.emergency.copernicus.eu/) through Open-Meteo | River discharge | CC BY 4.0, Copernicus |
| [DesInventar Sri Lanka](https://www.desinventar.net/) | Loss history, 1990 to 2019, for training and review | UNDRR terms; cite the source |
| [Disaster Management Centre](https://www.dmc.gov.lk) situation report, 10 December 2025 | Cyclone Ditwah losses by district | Government publication; cite the source |
| [UNOSAT](https://unosat.org/) FL20240603LKA and FL20251128LKA | Flood extents, landslide scars | UNOSAT terms; cite the source |
| [HDX: Sri Lanka floods 2017](https://data.humdata.org/dataset/priority-index-sri-lanka-floods-may-2017), Netherlands Red Cross | 2017 flood extent | As stated on HDX |
| [WorldPop](https://www.worldpop.org/) 2020 constrained, 100 m | Where people live | CC BY 4.0 |
| [Copernicus DEM GLO-90](https://registry.opendata.aws/copernicus-dem/) | Slope and elevation | Copernicus, free with attribution |
| [NASA landslide susceptibility](https://gpm.nasa.gov/landslides/projects.html) (Stanley and Kirschbaum, 2017) | Landslide-prone slopes | NASA open data |
| [COD-AB](https://data.humdata.org/dataset/cod-ab-lka) and [COD-PS](https://data.humdata.org/dataset/cod-ps-lka), OCHA | Boundaries, names, population | As stated on HDX |
| [OpenStreetMap](https://www.openstreetmap.org/) | Roads, candidate shelters | ODbL 1.0 |
| [GDACS](https://www.gdacs.org/) | Current alerts | Cite the source |

Check the current terms at each source before reusing its data.

## Inferred data

| Layer | How |
| --- | --- |
| Road closures | Any mapped road with 100 m or more inside the flood extent. No open closure feed exists. |

Shelter capacities are planning assumptions by building type, because OpenStreetMap records almost none.
Shelters are schools, colleges and community centres, not an official list.

## Things to know

- **DesInventar** reporting rose sharply in the mid-2000s and ends in 2019. A blank loss field means "not
  recorded" and is kept apart from zero.
- **Flood extents** from radar miss water under trees and buildings and can take wet paddy for flood.
  Under Ditwah's extent, Praxis counts about twice as many people as UNOSAT's own table does, although
  the flooded area agrees closely, so the stress test uses a wide range.
- **District codes.** In December 2026 the boundary file on HDX changed its codes from `LK11` to
  `LKA.001.001`. Praxis reads both editions (`app/etl/boundaries.py`).
- **NBRO's** landslide zonation is more detailed than NASA's map but is available only on request. Put a
  copy at `backend/data/raw/nbro_landslide.gpkg` and the loader uses it.
