#!/usr/bin/env python3
"""firmware_tx_audit.py ELF [--objdump riscv32-esp-elf-objdump] [--allow-wifi-lib]: is there anything in a finished image that could transmit, and who calls it?
From the disassembly (direct calls) and the symbol table. Exit code 0 only if
  - no function of the frame-sending API (esp_wifi_80211_tx, esp_wifi_connect, BLE advertising, 802.15.4 transmit ...) is in the image, and
  - the PHY library's tone generator is reached only through the gate that refuses it after boot (__wrap_ram_start_tx_tone_step).
--allow-wifi-lib is for images that link Espressif's Wi-Fi library as a listener (sdio-sdr/): esp_wifi_internal_tx may then exist, but only its library caller may use it.
What this cannot see: calls through pointers inside the closed PHY library, which may calibrate itself once at start.
Copyright (C) 2026 Keven Crick. SPDX-License-Identifier: GPL-3.0-only"""
import argparse, re, subprocess, sys
NEVER = ("esp_wifi_80211_tx", "esp_wifi_connect", "esp_wifi_set_mac", "esp_now_send", "esp_ble_gap_start_advertising", "ble_gap_adv_start", "esp_ble_gap_ext_adv_start", "ble_gap_ext_adv_start", "esp_ieee802154_transmit", "esp_phy_tx_contin_en", "esp_phy_wifi_tx", "esp_phy_wifi_tx_tone", "esp_phy_ble_tx", "esp_phy_802154_tx")
GATE, TONE = "__wrap_ram_start_tx_tone_step", "ram_start_tx_tone_step"
CALL_RX = re.compile(r"\t(?:c\.)?(?:jalr?|jr|j|call|tail)\b.*?(?:#\s*)?[0-9a-f]+\s+<([^>+]+)(?:\+[^>]*)?>")


def main():
    p = argparse.ArgumentParser(); p.add_argument("elf"); p.add_argument("--objdump", default="riscv32-esp-elf-objdump"); p.add_argument("--allow-wifi-lib", action="store_true"); A = p.parse_args()
    out = subprocess.run([A.objdump, "-d", A.elf], capture_output=True, text=True, check=True).stdout; syms = subprocess.run([A.objdump, "-t", A.elf], capture_output=True, text=True, check=True).stdout
    have = {l.split()[-1] for l in syms.splitlines() if l.strip()}; at, call = "", {}
    for l in out.splitlines():
        m = re.match(r"^[0-9a-f]+ <([^>]+)>:", l)
        if m: at = m[1]; continue
        m = CALL_RX.search(l)
        if m and m[1] != at: call.setdefault(m[1], set()).add(at)
    bad = []
    for n in NEVER:
        print("%-34s %s" % (n, "IN THE IMAGE" if n in have else "not in the image"))
        if n in have: bad.append(n)
    wifi = "esp_wifi_internal_tx" in have; print("%-34s %s" % ("esp_wifi_internal_tx", "in the image, called by " + ", ".join(sorted(call.get("esp_wifi_internal_tx", ["nobody"]))) if wifi else "not in the image"))
    if wifi and (not A.allow_wifi_lib or call.get("esp_wifi_internal_tx", set()) - {"wpa_ether_send"}): bad.append("esp_wifi_internal_tx")
    if TONE not in have or GATE not in have: bad.append("the tone gate is missing")
    who = call.get(TONE, set()); print("%-34s called by %s" % (TONE, ", ".join(sorted(who)) or "nobody"))
    if who - {GATE}: bad.append("tone generator reached without the gate")
    print("%-34s called by %s" % (GATE, ", ".join(sorted(call.get(GATE, []))) or "nobody directly (through the PHY library's table)")); print("FAIL: " + "; ".join(bad) if bad else "PASS"); return bool(bad)


if __name__ == "__main__": sys.exit(main())
