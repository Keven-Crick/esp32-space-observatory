# 2 MS/s without gaps: ESP32-C6 to Raspberry Pi 5 over SDIO

**Optional external hardware required:** a Raspberry Pi 5, six short wires, resistors. Receive only.

Both halves are written, compiled and tested as far as that is possible without wires: the C6 firmware that sends 2 MS/s without a gap, and the Pi 5 driver, reader and verifier that receive it.

**Experimental: nothing here has run on a C6 or over a wire yet.** 2 MS/s is the design rate, proven in simulation and by an instruction-level model of the built image, not a measurement. If you wire it up, the first real answer is Part S in `WIRING_AND_BRINGUP.md`. Please report it, good or bad.

## State
| Part | Compiled | Tested offline | Waits for |
|---|---|---|---|
| Firmware `c6_sdio_sdr/` | ESP-IDF 5.5.6, esp32c6: 0 errors, 0 warnings, 617,328 bytes | Yes, see below | flashing |
| Kernel module `pi5_sdio_driver/c6_sdio_sdr.c` | On the Pi 5 against its own headers (6.18.65+rpt-rpi-2712) and against 6.12.75+rpt-rpi-2712: 0 warnings with `W=1` | Its conversation with the chip (`c6_sdr_link.h`) ran against the firmware's own transmit queue. The kernel parts (thread, `/dev`, sysfs, unplugging) are only compiled | wires |
| Reader `c6_sdio_read.c`, verifier `c6_sdio_verify.py` | aarch64 and x86-64, 0 warnings | Yes, with more than 40 good and damaged inputs | wires |

**Raspberry Pi OS needs nothing installed.** The kernel headers and the compiler are there. No binary is shipped: `make` builds the module in about 10 s.

## Two things that cost time to find out
1. **`sdio_readsb()` does not work here.** It sends CMD53 with a fixed address. Espressif's protocol demands an incrementing one ("OP Code should be set to 1"). The driver uses `sdio_memcpy_fromio()`.
2. **One DMA descriptor cannot hold 16 KB.** The length field has 14 bits, at most 16,383. Each 16,384-byte frame uses two linked descriptors of 8,192.

## How it works
- **Chip.** The dump engine writes 16 MS/s into two SRAM banks in turn. The CPU changes the bank every 512 us, filters 8:1 with the `box2tri_r8` assembly kernel, packs, adds the CRC and offers one frame at a time over SDIO. Interrupts are masked; the CPU polls one status bit of the SDIO block.
- **Every bank change is checked.** Marker words show where the engine stopped in one bank and started in the other. If a single sample is missing or doubled, the ring restarts and the break is counted.
- **Frame.** 40 bytes head, 16,320 bytes payload, 24 bytes tail with CRC-32 (`protocol/c6sdr_proto.h`). `seq` counts every frame produced, sent or not. So a lost frame is always a hole in `seq`.
- **Pi.** While `/dev/c6_sdr0` is open, a kernel thread reads the packet length register and fetches each frame with one CMD53 of 32 blocks into a 16 MB ring, about 4 s at 4 MB/s. After a bus error it asks the chip for a resync. That costs one frame, and the hole is counted.

| Mode | Payload | Rate with frame overhead |
|---|---|---|
| `MODE COUNTER` | 32-bit counter, radio not used | as fast as the Pi reads |
| `MODE IQ2M 4` | 4+4 bit, offset removed, step chosen from the quiet noise | 2.01 MB/s |
| `MODE IQ2M 8` | 8+8 bit, fixed step of 4 ADC steps, cannot clip after the filter | 4.02 MB/s |

Use gain 65 or more with 8+8 bit. At low gain the noise is smaller than one step.

## What the tests show
`tests/run_all.sh` ran complete on x86-64 (85 checks) and without the image check on the Pi 5 itself (70 checks). All passed.

- **Firmware core against a model of the radio** (`sim_core.c`): 5 s in each I/Q mode, about 9,700 bank changes, every payload byte equal to an independent calculation. Lost word, doubled word, late CPU, slow host, gain change and resync are all noticed.
- **The built image itself** (`rv32_check.py`): the hot code from the ELF runs in an instruction interpreter with modelled registers. All samples exact, all CRCs equal to zlib.
- **Driver link layer against the firmware queue** (`link_test.c`): 5,000 frames over 78 wraps of the length register. A failed transfer costs exactly one frame.
- **Reader and verifier**, two separate implementations: holes, repeats, flipped bits, cut frames, forged headers with a valid CRC, chip-side drops, too low a rate, too short a run, empty input. Both programs fail every one of them for the right reason. A test carrier at +300 kHz comes out at +300 kHz.

## What could still go wrong
| Risk | What is known | How it would show |
|---|---|---|
| **The CPU is nearly full** | Model of the built image: a sample every 9.6 cycles (4+4 bit) or 9.4 (8+8 bit) is still possible, and one comes every 10. The model matches the one measured value, 7.03 against 7.061 cycles for the filter. It does not know memory conflicts between radio, SDIO and CPU | `ring_break` above 0 |
| SDIO speed and signal quality | Not measured. 4 bits at 50 MHz carry 25 MB/s at most | Part S below 4 MB/s, `io_errors` above 0 |
| Frame buffers | Taken from the memory left after Wi-Fi starts; I expect 4 or 5. At least 3 are needed. Each waiting frame bridges 8.2 ms (4+4 bit) or 4.1 ms (8+8 bit) of a busy Pi | `frame_buffers` in the `ID` answer |
| **Weak alias filter** | Calculated: within +-0.5 MHz other signals are suppressed by at least 18 dB and the level drops by 1.8 dB. At +-0.8 MHz it is only 7 dB. This is the price of using every sample at this CPU speed | strong neighbours appear inside the band |

If breaks appear, the first thing to shorten is the CRC. It takes 0.6 (4+4 bit) to 1.25 (8+8 bit) of the 10 cycles.

## Transmit check
- Wi-Fi runs in `WIFI_MODE_NULL`. There is no interface and no connection, and this source calls no send function.
- After start-up, every calibration tone of the vendor library is refused and counted. `TXAUDIT` shows `rx_only=1` and both counters.
- **Limit:** the vendor library may calibrate itself once at start, as in every ESP-IDF radio image, including the one now running. For complete silence at start, cover the antenna port.
- `python3 ../../scripts/firmware_tx_audit.py build/c6_sdio_sdr.elf --allow-wifi-lib`, run in `c6_sdio_sdr/`, lists who calls what in the finished image. `esp_wifi_internal_tx` is in it, because the Wi-Fi library is linked as a listener; its only caller belongs to a station that joins a network, which this image never does.

## Files
| Path | Content |
|---|---|
| `WIRING_AND_BRINGUP.md` | Wires, commands, pass and fail, undo |
| `protocol/c6sdr_proto.h` | Frame and register definitions, used by all parts |
| `c6_sdio_sdr/` | ESP-IDF project |
| `pi5_sdio_driver/` | Module, reader, verifier, `Makefile`, `Kbuild` |
| `tests/` | `run_all.sh` and the four offline tests |

## Sources
ESP-IDF 5.5.6 (Apache-2.0): register layer and "Communication with ESP SDIO Slave". The dump engine that makes this possible was found and published by Florian Euchner / ESPARGOS in [esp-sdr](https://github.com/ESPARGOS/esp-sdr) (GPL-3.0, commit 3ab3b65b); the code here is new and GPL-3.0 as well. The kernel module is GPL-2.0-only, as the kernel's SDIO interface requires. The two files both sides share carry both licences.
