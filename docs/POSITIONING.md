# Finding a receiver from Starlink Direct to Cell, without GPS

`positioning/blind_geo.py` answers one question: where on Earth was this antenna? Its input is what the satellites broadcast (which satellite, which area code) and what the receiver measured (time, Doppler, drift). There is no start position; the search covers the whole globe. It needs NumPy: `pip install -r requirements.txt` in `.venv`.

**Read this first if you run a receiver: your raw log is a map to your home.** That is why the samples here are synthetic, and why no report to a [collector](../collector/README.md) or to [ListenToSpace](JOIN_LISTENTOSPACE.md#what-it-can-give-away) has a field for Doppler, area codes or exact times. Names of decoded satellites can be in a report; both guides say what they give away.

```bash
python3 positioning/demo.py                      # an invented receiver in London, about 40 s
python3 positioning/demo.py --place 35.68,139.69 --seed 12
python3 positioning/demo.py --place=-23.55,-46.63 --fc-mhz 2687.5
python3 positioning/demo.py --stale-hours 47     # old orbital elements, solved with and without their drag term
python3 positioning/demo.py --shuffle            # control: area codes exchanged, no lock allowed
```

Each observation can carry its own carrier frequency `fc_mhz` (for example `1807.6` in the UK, `2112.5`/`2132.5`/`2167.5` in Japan, `2622.5`/`2627.5` in Australia or `2687.5` in Brazil); rows without `fc_mhz` fall back to `1992.5` or `--fc-mhz`. `blind_geo.py` also accepts `--drag 0` to switch off the TLE drag term from the command line.

## How it works
The satellites correct their Doppler for the centre of each beam, so a classic Doppler fix is about 1,500 km off. What is left, about 1.8 kHz of the natural 25 kHz, is the difference between the receiver and the beam centre. Beams with the same tracking area code aim at the same region from many directions. So the program solves for the receiver and one unknown ground point per area code together, with heavy-tailed errors.

## Results on one real archive
20 hours, 4,118 decoded SIB1 from 512 satellites, one $6 board behind a window.

| Orbital elements | as published | drag term removed | drag factor, drift and small time errors solved |
|---|---|---|---|
| 2 days old | 130 km | 20.8 km | **17.3 km** |
| 1 day newer | 20.2 km | 19.2 km | **16.5 km** |

**Why the drag term hurts:** these satellites fly low but hold their orbit with thrusters. SGP4 lets them decay by the published B* and places them up to 15 s ahead after two days. `Sats(path, drag=0)` switches that off. The solver for the last column is not in this repository; the first two are.

## Limits
- One place, one day. The first result (130 km) was declared before the true position was used, the improvements were found afterwards.
- The error ellipses are too small. They cover random scatter, not wrong orbits: at 130 km and in some of the better variants the true place lay outside.
- **A lock is not proof.** Clock errors of 2 or 92 minutes also lock, 700 to 2,000 km away. Clock and position along the orbit cannot be separated: an error of 100 s looks like 0.42 degrees of longitude to within 0.0003 Hz. The clock must be right, NTP is enough.
- It does not detect GPS spoofing. To check a given position by Doppler, it would need outside limits for the clock and the beams.
- The synthetic demo uses the same beam model as the solver, so its few kilometres are optimistic.
- Places above 80 degrees of latitude are not searched.

## Earlier work
Positioning with Starlink signals is an active field, with far better receivers and results: J. Khalife, M. Neinavaie, Z. Kassas, "The First Carrier Phase Tracking and Positioning Results With Starlink LEO Satellite Signals", IEEE Trans. Aerosp. Electron. Syst. 58(2), 2022, doi:10.1109/TAES.2021.3113880. The orbit model is SGP4 after Vallado et al., 2006.

## One satellite, several cells
One satellite can send several cells at once, most likely one per beam. In 21,278 detections of our US receiver, 58 % of the looks with a numbered satellite had two or more cells. In 87 % of these, at least two had the same satellite number. And 68 % of the cells that were seen within 4 seconds of each other came from the same satellite.
