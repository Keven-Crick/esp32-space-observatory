# esp32_cell_reader: who runs this cell?

Two C files that read what mobile networks broadcast to every phone: the operator, the area code and the number of an LTE or 5G cell. Copy them into any ESP32 project; there is nothing else to install.

C11, no heap, no state, no operating system needed. On an ESP32-S3 they take 4.7 KB of flash and no RAM of their own, on an ESP32-C6 4.5 KB (GCC 14.2, `-Os`).

**This is a reader, not a receiver.** It starts with the bytes of a message whose checksum (CRC) has passed, and never touches a radio. [Where such bytes come from](#where-the-bytes-come-from).

```c
#include <stdio.h>
#include "esp32_cell_reader.h"

void show(const uint8_t *message, size_t length)      /* a SIB1 of LTE */
{
    ecr_lte_sib1_t cell;
    ecr_status_t s = ecr_parse_lte_sib1(message, length, &cell);
    if (s != ECR_OK) { printf("refused: %s\n", ecr_strerror(s)); return; }
    for (int i = 0; i < cell.n_plmn; i++) {
        const char *name = ecr_lookup_plmn(cell.plmn[i].str);
        printf("%s %s, area %u, eNodeB %lu\n", cell.plmn[i].str, name ? name : "", (unsigned)cell.tac, (unsigned long)cell.enb_id);
    }
}
```

## Put it into your project
| Your project | What to do |
|---|---|
| PlatformIO | copy `esp32_cell_reader.h` and `esp32_cell_reader.c` into `src/`. Or leave them here and name the folder **above** this one: `lib_extra_dirs = path/to/esp32-space-observatory` |
| ESP-IDF | copy both into `main/` and add the `.c` to `SRCS` in its `CMakeLists.txt` |
| Arduino IDE | copy both next to your `.ino`. The header can be used from C++; the IDE itself was not tried |
| anything else | compile the `.c` with a C11 compiler |

A complete example for the M5Stack CoreS3: [`examples/platformio_cores3/`](examples/platformio_cores3/README.md).

## What it reads
| Function | Message | You get |
|---|---|---|
| `ecr_parse_lte_sib1` | LTE SIB1 | up to 6 operators, area code (TAC), cell number (28 bits, also split into eNodeB and sector), barred or not, reselection, lowest signal level, band |
| `ecr_parse_nr_sib1` | 5G NR SIB1, its first part | up to 12 operators, each with area code (24 bits), cell number (36 bits) and RAN area code |
| `ecr_parse_lte_mib` | LTE MIB, 3 bytes | bandwidth, PHICH, frame number, antenna ports |
| `ecr_lookup_plmn` | a code such as `505-01` | the operator's name for a few well-known codes in the US, the UK, Australia, Japan, Argentina and Brazil, otherwise `NULL` |
| `ecr_strerror` | a status | the same in words |

Every field is explained in [`esp32_cell_reader.h`](esp32_cell_reader.h).

## What it refuses
A parser fills the result only if it returns `ECR_OK`. After any error the result is all zero, so half a message is never taken for a cell.

| Status | Meaning |
|---|---|
| `ECR_ERR_ARG` | a `NULL` pointer, or a number of antenna ports other than 1, 2 or 4 |
| `ECR_ERR_TRUNCATED` | the message ends in the middle of a field |
| `ECR_ERR_FORMAT` | another kind of message, or a value that the standard does not have, such as a digit above 9 |
| `ECR_ERR_PADDING` | LTE SIB1: a bit behind the end is not zero. The network fills up with zeros, so something was read wrongly |
| `ECR_ERR_OVERFLOW` | longer than such a message can be, or more operators than the standard allows |

## Good to know
- **No field proves a satellite.** `ecr_lookup_plmn` marks codes that operators use for Direct to Cell, but a tower on the ground can send the same code, and any cell number. How this project tells them apart: [How a satellite gets its name](../README.md#how-a-satellite-gets-its-name).
- **`complete` is false** if an LTE message goes on with an extension of release 14 or later. The fields are right then, but nobody has checked the end of the message.
- **`band` is what you want to show,** not `freq_band_indicator`: that one cannot count beyond 64, and bands 66 and 71 are common in the US.
- **5G:** the list of operators is read, the rest of SIB1 is not, so there is no check of its end. Whether a cell is barred is said in two places, and one of them is the MIB, which this library does not read for 5G.
- Not read: 5G MIB, LTE for machines (SIB1-BR, NB-IoT), and all other system information. In Python, SIB2 and SIB3 of LTE are read by [`decoders/rrc.py`](../decoders/rrc.py).
- **Area codes and cell numbers tell where you are.** Think before you publish them.

## Where the bytes come from
| From | What to pass on |
|---|---|
| [`decoders/onchip/rx.c`](../decoders/onchip/rx.h), the receiver for the chip itself | in the event handler, if `e->type == 3`: `ecr_parse_lte_sib1(e->msg, (size_t)e->tbs, &cell)` |
| [`decoders/tower_sib1`](../decoders/README.md), [`decoders/c6_live_det`](../decoders/README.md) | the bytes that `raw_hex` or `sib1_hex` of the JSON output spells |
| [`decoders/nr/nr_decode.py`](../decoders/README.md) | the bytes that `hex` of `sib1` spells |

The first pair was run on a computer with the synthetic satellite recording of this repository: all three cells were read, and nothing when the start times were shuffled. The pair has not run on a chip.

## Checked
```bash
make -C lib test          # gcc -std=c11 -Wall -Wextra -Werror
make -C lib sanitize      # the same with the address and undefined behaviour sanitizers
```
Each takes about a second and needs only gcc and make. They read known messages, cut each of them at every byte, change single fields, and feed in 10,000 damaged messages. `make -C lib clean` removes what they built.

Done once before the release, with tools that are not in this folder:
- 40,000 random messages, encoded from the ASN.1 of the standards with [PyCRATE](https://github.com/pycrate-org/pycrate), came back with every value right.
- On 400,000 damaged messages the library and the Python readers in `decoders/` accepted and refused the same, except in the few places where the library keeps closer to the standard.
- All checks of `make test` passed in Espressif's emulator of the ESP32-S3 as well.

All of these messages were synthetic. **On a real chip the library has not been tried yet.**

## Credits and licence
Copyright (C) 2026 Keven Crick. SPDX-License-Identifier: **GPL-3.0-only** ([LICENSE](../LICENSE)). If you pass on firmware that contains these files, it must come under the GPL 3 as well, with its source.

Written from 3GPP TS 36.331 (LTE) and TS 38.331 (5G NR).

That an ESP32 can hear such cells at all is the work of **[ESP-SDR](https://github.com/ESPARGOS/esp-sdr) by Florian Euchner / ESPARGOS and contributors** (GPL-3.0-or-later). They found the way to the raw radio samples of the chip, and the receiver of this project is built on their commit `3ab3b65b`. None of their code is in this folder.
