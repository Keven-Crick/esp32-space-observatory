# Example: M5Stack CoreS3 with PlatformIO

Prints every 5 seconds what LTE and 5G cells say about themselves. The messages are stored in [`src/main.c`](src/main.c) and synthetic, so it needs no antenna, and **the radio is never started**: the finished image holds no code of Espressif's radio libraries.

> **Not tried on a real CoreS3 yet.** It was built with PlatformIO Core 6.2.0 on Linux (181,929 bytes of flash, 14,024 bytes of RAM, no warnings), and the same program ran in Espressif's emulator of the ESP32-S3 with its text on a UART. Reports from real boards are welcome.

```bash
cd lib/examples/platformio_cores3
pio run                             # the first time this downloads more than 1 GB of tools
pio run -t upload -t monitor        # overwrites what is on the board
```
The build leaves its own files in this folder. Before you commit something or run `scripts/test_repo.sh`, remove them: `rm -rf .pio sdkconfig.cores3 CMakeLists.txt src/CMakeLists.txt`.

This is what the emulator printed:
```
LTE carrier: 10.0 MHz, 50 resource blocks, 2 antenna ports, frame 512
LTE cell: eNodeB 4242, sector 7, area 1, band 3, from -124 dBm
    505-01  Telstra
    505-02  Optus
LTE cell: eNodeB 90007, sector 3, area 4660, band 25, from -124 dBm
    310-830  T-Mobile US (Direct to Cell code)
5G cell: number 0x123456789, area 11259375
    310-260  T-Mobile US
LTE SIB1 refused: the message ends in the middle of a field
```
The last line is on purpose: half a message is refused as a whole. *Direct to Cell code* means that the operator uses this code for its satellite service, not that a satellite sent the message.

## In your own project
Copy `esp32_cell_reader.h` and `esp32_cell_reader.c` into `src/`, and leave out the line `lib_extra_dirs`. Here that line points to the top of this repository, so that the example uses the files in [`lib/`](../../README.md) and not a second copy.

## With a receiver
The chain has three parts, and this example is the last one:

| | Part | Where |
|---|---|---|
| 1 | raw radio samples, 1 ms at a time | [ESP-SDR](https://github.com/ESPARGOS/esp-sdr) by Florian Euchner / ESPARGOS and contributors, commit `3ab3b65b`, with the [receive-only firmware](../../../firmware/README.md) of this repository |
| 2 | samples to message: `rx_step()` | [`decoders/onchip/rx.c`](../../../decoders/onchip/rx.h). For the CoreS3 with `-DRX_S3`: its store of 440 snapshots needs 7.2 of the 8 MB of PSRAM |
| 3 | message to operator, area and cell | this library |

Parts 2 and 3 meet in the event handler of the receiver:
```c
#include "rx.h"
#include "esp32_cell_reader.h"

static void on_event(rx *r, const rx_event *e)
{
    (void)r;
    if (e->type != 3) return;                   /* 3: a SIB1 whose CRC has passed */
    ecr_lte_sib1_t cell;
    if (ecr_parse_lte_sib1(e->msg, (size_t)e->tbs, &cell) == ECR_OK)
        printf("%s, area %u, eNodeB %lu\n", cell.plmn[0].str, (unsigned)cell.tac, (unsigned long)cell.enb_id);
}
```
Parts 2 and 3 have run together on a computer, with the synthetic recording `samples/d2c_1997.bin`. **All three together on one chip have not been built yet.** Today the observatory sends the samples over USB and decodes them on a computer.

What a CoreS3 hears with this receiver is not known. With another program, [ESP32 Tower Compare](https://github.com/justinmclean/esp32-tower-compare), a CoreS3 SE has decoded LTE towers in Australia and SIB1 on the satellite channels there, with the antenna on its board ([#20](https://github.com/Keven-Crick/esp32-space-observatory/issues/20)). Other ESP32-S3 boards have decoded Bluetooth and LTE towers with this firmware, but no satellite yet ([ESP32-S3](../../../firmware/README.md#esp32-s3)).

## Why ESP-IDF 5.5.5
The library does not care. The receiver does. ESP-SDR calls functions inside Espressif's closed radio library (`libphy.a`) that are documented nowhere, so it is written for one build of that library. It names a development commit of ESP-IDF for it, [`25fe69f9`](https://github.com/espressif/esp-idf/commit/25fe69f946311abdaf9ad56591f25fedbc20ac98), which PlatformIO does not offer.

ESP-IDF 5.5.5 has the same radio library: all five archives in `components/esp_phy/lib` are byte for byte those of that commit, for the ESP32-S3 and for the ESP32-C6. None of the other releases compared (5.5.2 to 5.5.4, 5.5.6, 5.5.7, 6.0, 6.0.1, 6.1, 6.1.1) has all of them. So 5.5.5 is the release to start from if you want to bring the receiver into a PlatformIO project. The rest of ESP-IDF differs from that commit, and it has not been tried here: the tested way to build the receiver is still [`firmware/build.sh`](../../../firmware/README.md) with the exact commit.

`platformio.ini` names the compilers as well. PlatformIO would combine this ESP-IDF with GCC 15.2, and ESP-IDF 5.5.5 stops the build then (`Tool doesn't match supported version`).

## Licence
Copyright (C) 2026 Keven Crick. SPDX-License-Identifier: GPL-3.0-only. ESP-SDR is GPL-3.0-or-later. Firmware that you pass on with these files in it must come under the GPL 3, with its source.
