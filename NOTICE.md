# Licences and credits

Copyright (C) 2026 Keven Crick and contributors. This repository is licensed under the **GNU General Public License, version 3** ([LICENSE](LICENSE)), with these exceptions:

| Part | Licence | From |
|---|---|---|
| `firmware/esp-sdr-3ab3b65b.patch`, and the firmware it makes | GPL-3.0-only here; ESP-SDR itself is GPL-3.0-or-later | **ESP-SDR, Florian Euchner / ESPARGOS and contributors**, https://github.com/ESPARGOS/esp-sdr, commit `3ab3b65b`, changed December 2026 as the patch shows |
| `sdio-sdr/pi5_sdio_driver/c6_sdio_sdr.c` (Linux kernel module) | GPL-2.0-only ([text](LICENSES/GPL-2.0.txt)) | this project |
| `sdio-sdr/pi5_sdio_driver/c6_sdr_link.h` | GPL-2.0-only or GPL-3.0-only | this project |
| `sdio-sdr/protocol/c6sdr_proto.h` | GPL-2.0-only, GPL-3.0-only or MIT | this project |
| `observatory/static/three.min.js` | MIT ([text](LICENSES/MIT-three.js.txt)) | three.js authors |
| letter outlines in `observatory/frame_font.py` | OFL-1.1 ([text](LICENSES/OFL-1.1-Inter.txt)) | Inter 4.1, The Inter Project Authors |
| tables in `decoders/nr/tables38212.py` (first two) and `decoders/nr/5G_bg2.csv` | Apache-2.0 ([text](LICENSES/Apache-2.0.txt), [notice](LICENSES/NOTICE-sionna.txt)) | NVIDIA Sionna |
| coastlines, lakes, borders, cities in `observatory/static/sky3d.js` | public domain | Natural Earth |
| stars in `observatory/static/sky3d.js` | public domain | Yale Bright Star Catalogue, 1,200 brightest |
| Earth, clouds and space station in the launch clip and its picture (`docs/media/`) | public domain (NASA); NASA does not endorse this project | NASA Blue Marble Next Generation (R. Stöckli, NASA Earth Observatory), VIIRS clouds from NASA GIBS, NASA 3D Resources |
| Australian cellular carrier licence table (`decoders/carriers.py`, `docs/REGIONS.md`) | CC BY 4.0 | Based on Australian Communications and Media Authority (ACMA) Register of Radiocommunications Licences, 23 December 2026 |
| Brazilian cellular carrier licence table (`decoders/carriers_br.py`, `docs/REGIONS.md`) | Brazilian Federal Open Data (Decree 8.777/2016; public regulatory facts) | Based on Anatel licensed SMP station register (`estacoes_smp.zip`), 1 January 2027 |

The firmware is built with ESP-IDF and ESP-DSP (both Apache-2.0) and contains binary radio libraries by Espressif. Orbital elements are downloaded from CelesTrak at run time and are not part of the repository.

The decoders were written from the specifications: 3GPP TS 36.211, 36.212, 36.213, 36.331 (LTE), TS 38.211, 38.212, 38.213, 38.214, 38.331 (NR), and the Bluetooth Core Specification.

Not affiliated with or endorsed by Espressif, SpaceX, SiriusXM, any network operator or the 3GPP. Names are used to say what is received.
