#!/usr/bin/env python3
"""firmware_tx_audit.py ELF [--objdump PROGRAM] [--allow-wifi-lib]: is there anything in a finished image that could transmit, and who calls it?
Reads images for the ESP32-C6 (RISC-V) and the ESP32-S3 (Xtensa); the kind is in the file. From the disassembly (direct calls) and the symbol table. Exit code 0 only if
  - no function of the frame-sending API (esp_wifi_80211_tx, esp_wifi_connect, BLE advertising, 802.15.4 transmit ...) is in the image, and
  - the PHY library's tone generator is reached only through the gate that refuses it after boot (__wrap_ram_start_tx_tone_step, on the S3 __wrap_start_tx_tone_step).
On the S3 also: nothing but the gate loads the address of the tone generator, and it stands in no table of the image. There every call through a pointer starts with such a word.
--allow-wifi-lib is for images that link Espressif's Wi-Fi library as a listener (sdio-sdr/): esp_wifi_internal_tx may then exist, but only its library caller may use it.
What this cannot see: calls through pointers inside the closed PHY library, which may calibrate itself once at start.
Copyright (C) 2026 Keven Crick. SPDX-License-Identifier: GPL-3.0-only"""
import argparse, re, struct, subprocess, sys
NEVER = ("esp_wifi_80211_tx", "esp_wifi_connect", "esp_wifi_set_mac", "esp_now_send", "esp_ble_gap_start_advertising", "ble_gap_adv_start", "esp_ble_gap_ext_adv_start", "ble_gap_ext_adv_start", "esp_ieee802154_transmit", "esp_phy_tx_contin_en", "esp_phy_wifi_tx", "esp_phy_wifi_tx_tone", "esp_phy_ble_tx", "esp_phy_802154_tx")
NEVER_S3 = ("esp_phy_bt_tx_tone", "phy_txtone_start", "start_tx_tone", "bt_tx_tone", "tx_contin_en", "esp_tx_func", "wifitxout_func", "trig_tx_frame", "test_tx_frame", "tx_a_frame")      # test functions of the vendor's libraries, and the tone starter that would bypass the gate
KINDS = {243: ("riscv32-esp-elf-objdump", "ram_start_tx_tone_step", NEVER), 94: ("xtensa-esp32s3-elf-objdump", "start_tx_tone_step", NEVER + NEVER_S3)}      # ELF machine number
CALL_RX = re.compile(r"\t(?:c\.)?(?:jalr?|jr|j|call|tail|call0|call4|call8|call12|callx0|callx4|callx8|callx12|jx)\b.*?(?:#\s*)?[0-9a-f]+\s+<([^>+]+)(?:\+[^>]*)?>")


def words(elf, value):
    """addresses of the 32-bit words with this value in everything that is loaded into the chip"""
    with open(elf, "rb") as f: b = f.read()
    off = struct.unpack_from("<I", b, 32)[0]; size, n = struct.unpack_from("<HH", b, 46); out = []
    for i in range(n):
        _, kind, flags, addr, at, length = struct.unpack_from("<6I", b, off + i * size)
        if kind == 1 and flags & 2: out += [addr + k for k in range(-addr % 4, length - 3, 4) if struct.unpack_from("<I", b, at + k)[0] == value]
    return out


def main():
    p = argparse.ArgumentParser(description="Audit an ESP32-C6 or ESP32-S3 ELF for transmit APIs and tone-gate bypasses")
    p.add_argument("elf"); p.add_argument("--objdump"); p.add_argument("--allow-wifi-lib", action="store_true"); A = p.parse_args()
    with open(A.elf, "rb") as f: head = f.read(20)
    if len(head) < 20: print("FAIL: truncated ELF header"); return True
    machine = struct.unpack_from("<H", head, 18)[0]
    if machine not in KINDS: print("FAIL: not an image for the ESP32-C6 or ESP32-S3"); return True
    tool, TONE, never = KINDS[machine]; GATE = "__wrap_" + TONE; tool = A.objdump or tool
    out = subprocess.run([tool, "-d", A.elf], capture_output=True, text=True, check=True).stdout; syms = subprocess.run([tool, "-t", A.elf], capture_output=True, text=True, check=True).stdout
    table = [l.split() for l in syms.splitlines() if l.strip()]; have = {l[-1] for l in table}; at, call, load = "", {}, {}
    for l in out.splitlines():
        m = re.match(r"^[0-9a-f]+ <([^>]+)>:", l)
        if m: at = m[1]; continue
        m = CALL_RX.search(l)
        if m and m[1] != at: call.setdefault(m[1], set()).add(at)
        m = re.search(r"\tl32r\s+\w+, ([0-9a-f]+) <", l)
        if m: load.setdefault(int(m[1], 16), set()).add(at)
    bad = []
    for n in never:
        print("%-34s %s" % (n, "IN THE IMAGE" if n in have else "not in the image"))
        if n in have: bad.append(n)
    wifi = "esp_wifi_internal_tx" in have; print("%-34s %s" % ("esp_wifi_internal_tx", "in the image, called by " + ", ".join(sorted(call.get("esp_wifi_internal_tx", ["nobody"]))) if wifi else "not in the image"))
    if wifi and (not A.allow_wifi_lib or call.get("esp_wifi_internal_tx", set()) - {"wpa_ether_send"}): bad.append("esp_wifi_internal_tx")
    if TONE not in have or GATE not in have: bad.append("the tone gate is missing")
    who = call.get(TONE, set()); print("%-34s called by %s" % (TONE, ", ".join(sorted(who)) or "nobody"))
    if who - {GATE}: bad.append("tone generator reached without the gate")
    if machine == 94 and TONE in have:
        W = words(A.elf, int(next(l[0] for l in table if l[-1] == TONE), 16)); out = [w for w in W if load.get(w, {""}) - {GATE}]
        print("%-34s %s" % ("its address", "in no table and loaded by nobody else" if not out else "stands at " + ", ".join("%08x (%s)" % (w, ", ".join(sorted(load.get(w, ["a table"])))) for w in out)))
        if out: bad.append("tone generator reachable through a pointer")
    print("%-34s called by %s" % (GATE, ", ".join(sorted(call.get(GATE, []))) or "nobody directly (through the PHY library's table)")); print("FAIL: " + "; ".join(bad) if bad else "PASS"); return bool(bad)


if __name__ == "__main__": sys.exit(main())
