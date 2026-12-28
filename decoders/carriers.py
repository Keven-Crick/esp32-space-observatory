#!/usr/bin/env python3
"""carriers.py [CITY ...]: who holds which downlink frequencies in Australia: Telstra, Optus and Vodafone in Bands 3, 1 and 7 for eight cities, their network codes, and the two channels of Starlink Direct to Cell. A table to look things up in; the receiver does not need it.
Source: the spectrum licences that cover each city centre, Register of Radiocommunications Licences (https://www.acma.gov.au/radiocomms-licence-data), complete download of 23 December 2026. Based on Australian Communications and Media Authority information.
A licence does not say that a tower is on the air, and nothing in this table has been received with this project yet.
Pure standard library. Copyright (C) 2026 Keven Crick. SPDX-License-Identifier: GPL-3.0-only"""
import sys
PLMN = {"505-01": "Telstra", "505-02": "Optus", "505-03": "Vodafone"}      # network codes as SIB1 carries them. Vodafone is the network of TPG Telecom
T, O, V = PLMN.values()
# blocks: from MHz, to MHz, holder. Subsidiaries count as their network: Telstra 3G Spectrum Holdings, Vodafone Hutchison Australia, TPG Internet, and Delta Networks, which holds 2620 to 2630 MHz and has the postal address of Telstra. The gaps in Band 3 belong to railways
B7 = ((2620, 2670, T), (2670, 2690, O))                                   # the same everywhere. Vodafone has no licence here
B1 = ((2110, 2130, T), (2130, 2150, O), (2150, 2170, V))                  # except in three cities
CITIES = {
    "Sydney": {3: ((1805, 1820, T), (1820, 1850, V), (1850, 1865, O)), 1: ((2110, 2125, V), (2125, 2130, T), (2130, 2150, O), (2150, 2160, T), (2160, 2170, V)), 7: B7},
    "Melbourne": {3: ((1805, 1820, T), (1820, 1850, V), (1850, 1865, O)), 1: ((2110, 2125, V), (2125, 2130, T), (2130, 2150, O), (2150, 2160, T), (2160, 2170, V)), 7: B7},
    "Brisbane": {3: ((1805, 1825, T), (1825, 1850, V), (1850, 1865, O)), 1: B1, 7: B7},
    "Perth": {3: ((1805, 1825, T), (1825, 1850, V), (1850, 1865, O)), 1: B1, 7: B7},
    "Adelaide": {3: ((1805, 1825, T), (1825, 1850, V), (1850, 1865, O), (1865, 1870, V)), 1: B1, 7: B7},
    "Hobart": {3: ((1805, 1840, T), (1840, 1860, V), (1860, 1880, O)), 1: B1, 7: B7},
    "Canberra": {3: ((1805, 1825, T), (1825, 1855, V), (1855, 1875, O), (1875, 1880, V)), 1: ((2110, 2130, T), (2130, 2150, O), (2150, 2160, T), (2160, 2170, V)), 7: B7},
    "Darwin": {3: ((1805, 1840, T), (1840, 1845, V), (1845, 1870, O), (1870, 1880, V)), 1: B1, 7: B7}}
D2C = (2622.5, 2627.5)                                                    # MHz: two LTE carriers of 5 MHz each, Starlink for Telstra, as measured with the Australia Telescope Compact Array (arXiv:2610.14336)
GROUND = dict(Sydney=549, Melbourne=537, Brisbane=129)                    # the catch: so many tower sites within 50 km are registered for 2620 to 2630 MHz as well, one carrier of 10 MHz on 2625.0 across both channels. 392 more stand elsewhere in New South Wales, Victoria and Queensland, none near the other five cities


def holder(city, mhz):
    """who holds the licence for this frequency in this city; None if it is none of the three"""
    return next((w for L in CITIES[city].values() for a, z, w in L if a <= mhz < z), None)


def main(names):
    for c in names or CITIES:
        if c not in CITIES: return "cities: " + ", ".join(CITIES)
        print(c)
        for b, L in CITIES[c].items(): print("  Band %d  " % b + ", ".join("%d-%d %s" % q for q in L))
        print("  Direct to Cell  SAT_FREQ_MHZ=%g or %g; " % D2C + ("CAUTION, %d tower sites within 50 km are registered across both" % GROUND[c] if c in GROUND else "no tower registered there within 50 km"))
    print("MHz, licences of December 2026. Nothing of this has been received with this project yet")


if __name__ == "__main__": sys.exit(main([a.capitalize() for a in sys.argv[1:]]))
