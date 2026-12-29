# 45 mm flat window-mesh reflector (measured)

A flat sheet of stainless-steel 12-mesh (`280 x 400 mm` open area, `1.8 mm` aperture, `0.3 mm` wire, less than 1/50 wavelength at 2.3 GHz) mounted `45 mm` behind a window-taped 2.4 GHz FPC sticker antenna on the room side. It reflects skyward RF back onto the sticker in phase while shielding the antenna from indoor room noise.

The printable two-plate **v2 pipe-socket frame** (`0 g` supports, ~349 g PETG, ~10 h; slip-fit spigots, open M3 through-holes + nut pockets + zip-tie slots + optional sun shade, CAD/slicer-verified and not yet printed) and parametric `build123d` source are in [`hardware/reflector/`](../hardware/reflector/README.md). Only the left and right vertical feet (`25.4 mm` wide) tape to the glass; top and bottom remain completely open (`265 x 38.7 mm` clear tunnel) so the board, coax, and USB cable pass through without pinching. *(The live RF measurements below were taken on the v1 frame, which shares the exact same `280 x 400 mm` opening and `45.0 mm` standoff.)*

## Why 45 mm
For an incoming wave at off-normal angle $\theta$, a flat reflector adds in phase when the two-way path equals half a wavelength:

$$d = \frac{\lambda}{4 \cos \theta}$$

| Off-normal angle $\theta$ | 1992.5 MHz (Starlink D2C) | 2335 MHz (GEO satellite radio) |
|---|---|---|
| 0° | 37.6 mm | 32.1 mm |
| 35° | 45.9 mm | 39.2 mm |
| 45° | 53.2 mm | 45.4 mm |

The frame prints at `44.5 mm` foot-to-mesh ledge; adding `1.0 mm` double-sided mounting tape minus ~`0.5 mm` sticker thickness puts the mesh right at **`45.0 mm`**, placing the constructive peak near `44°` off-normal at `2.33 GHz` and `~34°` at `1.99 GHz`.

## Live before-vs-after measurements (13 h 45 min active run)
Measured over the air on a single XIAO ESP32-C6 + 3M FPC sticker behind a standard glass window (receive only, no LNA). Both windows use the same schedule-aware `40 ms` receiver mode:
- **Without reflector (baseline):** 11 h 10 min window (`666` dwells, `331` sweeps per band).
- **With 45 mm reflector:** 13 h 45 min active run (`1,187` dwells, `541` sweeps per band), until afternoon sunlight drove the board past its `53 °C` automatic thermal pause threshold.

### 1. Stationary GEO satellite radio (`2320 to 2345 MHz`, no orbital motion)
Stationary geostationary carriers paired with the board's RF-switch-released hardware control (`ANT 2`) provide a direct A/B check without pass-geometry drift:

| Carrier / Control | Without (median, `n = 331`) | With (median, `n = 541`) | Change | Power factor |
|---|---:|---:|---:|---:|
| GEO TDM carrier, `2335.3 MHz` | `+4.63 dB` | **`+7.45 dB`** | **`+2.83 dB`** | `1.92x` |
| GEO TDM carrier, `2342.2 MHz` | `+2.74 dB` | **`+4.43 dB`** | **`+1.69 dB`** | `1.48x` |
| GEO TDM carrier, `2330.2 MHz` | `+6.96 dB` | **`+8.81 dB`** | **`+1.85 dB`** | `1.53x` |
| Quiet band floor (`ANT 1`) | `70.72 dB` | `70.74 dB` | `+0.02 dB` | |
| **Switch-released control (`ANT 2`)** | `68.03 dB` | `68.20 dB` | **`+0.17 dB`** | flat control |

The internal `ANT 2` hardware control stayed flat within `0.17 dB` across the entire 13 h 45 min run (for reference, an ideal short dipole over an infinite flat reflector reaches up to ~`+4.8 dB` at `45 mm`, `2335 MHz`, `45°` off-normal, and `+3 dB` is only the hemisphere average).

### 2. Room-side noise floor shielding (`1.9 to 5.8 GHz`)
Because the mesh sits between the sticker and the room, indoor wideband noise dropped across bands while `ANT 2` hardware controls stayed near flat:

| Band | Ambient floor change (`ANT 1`) | External excess change | `ANT 2` control change |
|---|---:|---:|---:|
| `1930 to 1990 MHz` (PCS) | **`-1.20 dB`** | `+0.00 dB` | `-0.10 dB` |
| `2110 to 2180 MHz` (AWS) | **`-1.20 dB`** | **`+3.20 dB`** | `+0.00 dB` |
| `2200 to 2290 MHz` (S-band) | **`-1.80 dB`** | `+1.90 dB` | `-0.10 dB` |
| `2496 to 2690 MHz` (Band 41) | **`-1.40 dB`** | `+0.60 dB` | `-0.10 dB` |

### 3. Starlink Direct to Cell (`1992.5 MHz` LEO, schedule-aware dwells)
| Per dwell | Without (`666` dwells) | With (`1,187` dwells) | Change |
|---|---:|---:|---:|
| Cell detections | `2.75 ± 0.07` | **`3.07 ± 0.06`** | **`+12%`** |
| `SIB1` decodes | `2.18 ± 0.06` | **`2.38 ± 0.05`** | **`+9%`** |
| Blind 4 s `SIB1` (`locked_40ms`, `597` vs `1,106`) | `1.61 ± 0.06` | **`1.84 ± 0.05`** | **`+14%`** |
| Median carrier excess | `+1.05 dB` | **`+1.31 dB`** | `+0.26 dB` |

**Time-of-day caveat:** The without-reflector and with-reflector windows cover different hours of the day, and LEO satellite traffic swings from hour to hour, so even this `+9%` to `+14%` Starlink increase cannot all be credited to the reflector.

## Limits and safety
- **One window, one 13 h 45 min active run.** The stationary GEO carriers (`+1.69` to `+2.83 dB`) and flat `ANT 2` control (`+0.17 dB`) are the primary proof of reflector gain.
- **Sun & heat:** A board taped to a sun-facing window behind an enclosed frame can exceed the configured pause limit (`MAX_DIE_C`, default `65 °C` on ESP32-C6 and `68 °C` on ESP32-S3; up to `~69 °C` measured in direct afternoon sun), triggering the scanner's automatic thermal pause. Shade the board or mount it away from direct afternoon sunlight if you want continuous daytime operation.
- **No solar focus risk:** a flat mesh sheet does not focus sunlight (unlike a parabolic dish).
- **Cut wire safety:** cut stainless-steel wire mesh is razor sharp: wear gloves and eye protection when cutting and clamping it into the edge-guard trim strips, and keep wire clippings away from powered electronics.
- **Interior mounting only:** mount strictly on the inside of the glass, well clear of any exterior overhead power lines.
