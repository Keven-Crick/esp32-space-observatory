#!/usr/bin/env python3
"""carriers_br.py [CITY ...]: who holds which downlink frequencies in Brazil: Vivo, Claro, TIM and Brisanet in Bands 3, 1, 40 and 7 for twelve capitals across all five regions, their ITU/Anatel terrestrial network codes, and Vivo's Starlink Direct to Cell channel (2687.5 MHz). A table to look things up in; the receiver does not need it.
Source: Anatel licensed SMP station register (https://informacoes.anatel.gov.br/paineis/outorga-e-licenciamento/estacoes-do-smp, complete download estacoes_smp.zip of 1 January 2027, 3,332,562 rows; primary valid licences with carrier width >= 1 MHz within 25 km of each city centre, and valid tower sites overlapping 2685 to 2690 MHz within 50 km). Narrow 200 kHz GSM entries do not state the block width and are omitted (e.g. Vivo GSM-only in 1830 to 1832.5 MHz in Manaus and Belem).
A licence does not say that a tower is on the air.
Pure standard library. Copyright (C) 2026 Keven Crick and contributors. SPDX-License-Identifier: GPL-3.0-only"""
import sys, unicodedata
PLMN = {"724-02": "TIM", "724-03": "TIM", "724-04": "TIM",
        "724-05": "Claro", "724-38": "Claro", "724-39": "Claro",
        "724-06": "Vivo", "724-10": "Vivo", "724-11": "Vivo", "724-23": "Vivo",
        "724-21": "Ligue", "724-32": "Algar", "724-33": "Algar", "724-34": "Algar"}      # terrestrial network codes as SIB1 carries them (ITU/Anatel); 724-35 stays numeric
V, C, T, B = "Vivo", "Claro", "TIM", "Brisanet"
HOLDERS = (V, C, T, B)
# Band 7 (2620 to 2690 MHz): Sub-bands W (2630-2650, Claro), V1+V2 (2650-2670, TIM) and X (2670-2690, Vivo) are national; Sub-band P (2620-2630) is regional.
B7 = ((2630, 2650, C), (2650, 2670, T), (2670, 2690, V))
B7_V = ((2620, 2630, V), *B7)
B7_T = ((2620, 2630, T), *B7)
CITIES = {
    "Sao Paulo": {
        3: ((1805, 1820, T), (1820, 1830, C), (1830, 1835, T), (1835, 1850, C), (1850, 1860, T), (1860, 1880, V)),
        1: ((2110, 2125, T), (2125, 2145, C), (2145, 2170, V)),
        40: ((2300, 2350, C), (2350, 2390, V)),
        7: B7_V},
    "Rio de Janeiro": {
        3: ((1805, 1825, V), (1827.5, 1830, C), (1830, 1850, T), (1850, 1860, C), (1860, 1870, V), (1870, 1880, C)),
        1: ((2110, 2135, T), (2135, 2155, C), (2155, 2170, V)),
        40: ((2300, 2350, V), (2350, 2390, T)),
        7: B7_V},
    "Brasilia": {
        3: ((1805, 1820, T), (1820, 1825, C), (1825, 1845, T), (1850, 1860, V), (1870, 1880, C)),
        1: ((2110, 2115, T), (2117.5, 2122.5, V), (2125, 2145, C), (2145, 2155, T), (2155, 2170, V)),
        40: ((2300, 2350, C), (2350, 2390, V)),
        7: B7},
    "Belo Horizonte": {
        3: ((1807.5, 1817.5, V), (1820, 1835, T), (1835, 1865, C), (1865, 1870, T), (1870, 1880, V)),
        1: ((2110, 2125, C), (2125, 2135, T), (2135, 2145, C), (2145, 2150, T), (2150, 2165, V)),
        40: ((2300, 2350, V), (2350, 2390, T)),
        7: B7},
    "Fortaleza": {
        3: ((1805, 1820, T), (1820, 1825, V), (1825, 1835, T), (1835, 1850, V), (1850, 1860, C), (1860, 1870, V), (1870, 1880, C)),
        1: ((2110, 2125, C), (2125, 2135, T), (2135, 2145, C), (2145, 2170, V)),
        40: ((2300, 2350, B),),
        7: B7},
    "Salvador": {
        3: ((1805, 1825, V), (1825, 1835, T), (1835, 1860, C), (1860, 1870, V), (1872.5, 1880, C)),
        1: ((2110, 2135, T), (2135, 2155, C), (2155, 2170, V)),
        40: ((2305, 2345, B),),
        7: B7},
    "Recife": {
        3: ((1805, 1820, T), (1820, 1825, V), (1825, 1835, T), (1835, 1850, V), (1850, 1860, C), (1860, 1870, V), (1870, 1880, C)),
        1: ((2110, 2125, C), (2125, 2135, T), (2135, 2145, C), (2145, 2170, V)),
        40: ((2310, 2340, B),),
        7: B7_T},
    "Curitiba": {
        3: ((1805, 1820, C), (1820, 1850, T), (1850, 1860, V), (1870, 1880, C)),
        1: ((2125, 2145, C), (2145, 2155, T), (2155, 2165, V)),
        40: ((2300, 2350, C), (2365, 2375, T)),
        7: B7_T},
    "Porto Alegre": {
        3: ((1805, 1820, T), (1820, 1825, C), (1825, 1835, T), (1850, 1860, V), (1860, 1865, T), (1870, 1880, C)),
        1: ((2125, 2145, C), (2145, 2155, T), (2155, 2170, V)),
        40: ((2300, 2350, C),),
        7: B7_V},
    "Goiania": {
        3: ((1805, 1820, T), (1820, 1825, C), (1825, 1845, T), (1850, 1860, V), (1870, 1880, C)),
        1: ((2110, 2115, T), (2125, 2145, C), (2145, 2155, T), (2155, 2170, V)),
        40: ((2300, 2350, C), (2350, 2390, V)),
        7: B7},
    "Manaus": {
        3: ((1825, 1830, T), (1832.5, 1835, C), (1835, 1850, T), (1850, 1860, C), (1860, 1870, V), (1870, 1880, C)),
        1: ((2110, 2125, T), (2125, 2145, C), (2155, 2165, V), (2165, 2170, C)),
        40: ((2300, 2350, C),),
        7: B7},
    "Belem": {
        3: ((1815, 1830, T), (1832.5, 1835, C), (1835, 1850, T), (1850, 1860, C), (1860, 1870, V), (1870, 1880, C)),
        1: ((2110, 2125, T), (2125, 2145, C), (2155, 2165, V), (2165, 2170, C)),
        40: ((2300, 2350, C), (2365, 2375, V)),
        7: B7}}
D2C = (2687.5,)                                                                          # MHz: 5 MHz LTE downlink, Starlink for Vivo (Anatel Act 11.334 of 2 September 2026)
# Valid primary Vivo Band 7 tower sites within 50 km overlapping 2685 to 2690 MHz (Sub-band X, 2670 to 2690 MHz); GROUND_ALL also counts secondary TIM RAN-sharing sites.
GROUND = {"Sao Paulo": 2700, "Rio de Janeiro": 1610, "Brasilia": 639, "Belo Horizonte": 688, "Fortaleza": 425, "Salvador": 400, "Recife": 508, "Curitiba": 440, "Porto Alegre": 416, "Goiania": 347, "Manaus": 433, "Belem": 244}
GROUND_ALL = {"Sao Paulo": 2774, "Rio de Janeiro": 1611, "Brasilia": 639, "Belo Horizonte": 694, "Fortaleza": 429, "Salvador": 402, "Recife": 523, "Curitiba": 440, "Porto Alegre": 447, "Goiania": 351, "Manaus": 433, "Belem": 244}
NATIONWIDE = (21340, 22493)                                                              # all 27 state capitals have >= 45 overlapping sites within 50 km (Palmas 45, Porto Velho 47)
_NORM = {"".join(ch for ch in unicodedata.normalize("NFKD", k) if not unicodedata.combining(ch)).lower(): k for k in CITIES}


def resolve(name):
    """map a city name (case- and accent-insensitive) to its key in CITIES, or None"""
    return _NORM.get("".join(ch for ch in unicodedata.normalize("NFKD", name.strip()) if not unicodedata.combining(ch)).lower())


def holder(city, mhz):
    """who holds the primary licence for this frequency in this city; None if unlicensed or unknown"""
    k = resolve(city)
    return next((w for L in CITIES[k].values() for a, z, w in L if a <= mhz < z), None) if k else None


def main(names):
    want = []
    for raw in names or CITIES:
        k = resolve(raw)
        if not k: return "cities: " + ", ".join(CITIES)
        want.append(k)
    for c in want:
        print(c)
        for b, L in CITIES[c].items(): print("  Band %2d  " % b + ", ".join("%g-%g %s" % q for q in L))
        p, a = GROUND[c], GROUND_ALL[c]
        extra = " (%d incl. secondary sharing)" % a if a > p else ""
        print("  Direct to Cell  SAT_FREQ_MHZ=%g; CAUTION, %d primary Vivo tower sites within 50 km overlap 2685-2690 MHz%s" % (D2C[0], p, extra))
    print("MHz, Anatel licensed SMP stations of 1 January 2027 (nationwide overlapping 2685-2690 MHz: %d primary Vivo, %d total). A licence does not say that a tower is on the air." % NATIONWIDE)


if __name__ == "__main__": sys.exit(main(sys.argv[1:]))
