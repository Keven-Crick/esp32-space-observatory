# ESP32 Space Observatory v1.6.4

**One tower, not three.** During a 12-hour outdoor run in Argentina, @alheir saw a strong LTE signal at 2635 MHz and weaker copies at 2619 and 2651 MHz ([#21](https://github.com/Keven-Crick/esp32-space-observatory/issues/21)). The spacing fits copies that arise from sampling at 16 million samples a second, though nobody has confirmed that on hardware yet. The live list and exports now hide likely copies with the same PCI, within 0.3 MHz of that spacing and at least 6 dB weaker. Different decoded cell numbers or non-overlapping network lists keep both towers visible. The original log stays intact.

**More towers get a name.** Seven messages in that report passed their CRC but failed the old check. The reader now handles four optional hopping fields separately. When a tower announces a Release 14 or newer extension, the checker can use the earlier fields without claiming to have read the rest. Look for `OK (Rel-14+)`. With no further extension, even one stray bit in the padding still fails. The network table now includes Movistar, Personal and Claro Argentina.

**Trying this in the UK?** @denisovan222 reported 58 of 58 names matching the sky overnight ([#8](https://github.com/Keven-Crick/esp32-space-observatory/issues/8)). We need another independent UK station. Thanks to @AboveWeston for prompting the [first station guide](https://github.com/Keven-Crick/esp32-space-observatory/blob/v1.6.4/docs/FIRST_STATION.md). For offline replay of terrestrial broadcasts, see @vincentkoc's [esp-sideband](https://github.com/vincentkoc/esp-sideband).

Run `scripts/update.sh` from v1.6.3. No need to flash your board again.
