# v1.6.6: A correction for Brazilian network code `724-12`

If your receiver picks up `724-12`, the live page now shows just the number. The survey exports and standalone C reader also leave the operator unnamed. Neither the 2018 nor the 2023 ITU E.212B list confirms who operates this code. Other labels, including `724-05` (Claro) and `724-21` (Ligue), are unchanged.

Run `./scripts/update.sh` to update the software. **No need to flash your board.** The two receive-only firmware images and their checksum file are unchanged from v1.6.5.
