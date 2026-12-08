# Solar system scene: sources and licenses

Everything the scene uses ships in this folder; it downloads nothing while it runs.

## Library

- `lib/astronomy.browser.min.js`: [Astronomy Engine](https://github.com/cosinekitty/astronomy)
  v2.1.19 by Don Cross, MIT license (`lib/astronomy-LICENSE`). Gives the real
  positions of the planets, the Moon and Jupiter's four large moons when the scene
  opens; after that time runs faster than real time.

## Data

- `textures/stars.bin`: 83,123 stars brighter than magnitude 9 from the
  [HYG Database](https://github.com/astronexus/HYG-Database) v4.1 by David Nash
  (astronexus), CC BY-SA 4.0; this file is shared under the same license. Each star
  is 5 float32 values: direction on the sky sphere (x, y, z), point size, colour
  class + brightness (from the real position, magnitude and B−V colour index).
- Orbital elements of Pluto and comet 2P/Encke: NASA JPL Small-Body Database
  (public domain).
- Day lengths: NASA planetary fact sheets
  (https://nssdc.gsfc.nasa.gov/planetary/factsheet/).

## Textures (`textures/`)

| Files | Source | License |
|---|---|---|
| `2k_*`, `4k_*` colour maps of the Sun, planets, Moon, clouds and Saturn's ring | [Solar System Scope](https://www.solarsystemscope.com/textures/); the 4K Mercury, Earth and Mars maps were reduced from 8K | CC BY 4.0 |
| `2k_earth_normal.jpg` | Solar System Scope Earth normal map, reduced to 2048×1024 | CC BY 4.0 |
| `1k_moon_normal.jpg` | NASA's Scientific Visualization Studio, [CGI Moon Kit](https://svs.gsfc.nasa.gov/4720) (LRO LOLA elevation) | Public domain |
| `2k_mars_normal.jpg` | NASA PDS Geosciences Node, MGS MOLA MEGDR (MOLA Science Team) | Public domain |
| `2k_mercury_normal.jpg` | USGS Astrogeology, Mercury MESSENGER Global DEM 665m v2 (Becker et al. 2016) | Public domain |
| `1k_io`, `1k_europa`, `1k_ganymede`, `1k_callisto`, `1k_titan` | USGS Astrogeology global mosaics (NASA/JPL Voyager, Galileo SSI, Cassini ISS); Europa and Callisto tinted | Public domain |
| `1k_enceladus`, `1k_tethys`, `1k_dione`, `1k_iapetus`, `1k_rhea` | USGS Astrogeology global mosaics (NASA/JPL/Space Science Institute) | Public domain |
| `1k_mimas` | DLR Cassini ISS basemap of Mimas | Credit: DLR, NASA/JPL/SSI |
| `2k_pluto`, `1k_charon` | USGS Astrogeology, New Horizons global mosaics (NASA/JHUAPL/SwRI); tinted | Public domain |
| `1k_phobos`, `1k_triton` | USGS Astrogeology global mosaics (Viking, Voyager 2) | Public domain |
| `1k_deimos`, `1k_ariel`, `1k_umbriel`, `1k_miranda`, `1k_titania`, `1k_oberon` | [NASA/JPL map archive](https://maps.jpl.nasa.gov/tmaps/), Viking and Voyager 2 images processed by USGS. Voyager 2 only saw the southern halves of Uranus's moons; the rest is flat grey | NASA data |

Normal maps were computed from the elevation data. Maps were shifted so that 0°
longitude is in the middle; small regions with no data were filled with the mean colour.

## What is real and what is illustrative

- Real: textures, star positions and colours, starting positions of the planets,
  the Moon and Jupiter's large moons, orbits of Pluto and Encke, axial tilts, the
  ratio of day lengths, the Sun's direction of motion through the Galaxy.
- Illustrative: the nebula in the sky (drawn by code, not a photo of a real
  nebula), the asteroid and Kuiper belts (their shape follows observations, the
  rocks are not real objects), solar flares, the comet's tail, the lens flare and
  the starting positions of the other moons. Planets and moons are drawn larger
  than their real size so they stay visible from afar (see `ENLARGE` in `index.html`).
