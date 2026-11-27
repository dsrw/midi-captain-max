# Wireless (2.4GHz / MIDI Mate) feedback on the MIDI Captain STD10 — working notes

Goal: get **incoming** MIDI from the phone (Loopy Pro → MIDI Mate → 2.4GHz) to
reach the firmware so it can drive the LEDs — i.e. wireless LED feedback, not
just wireless control. Target hardware: **MIDI Captain STD10 (gold/wireless)**.

## Status

- **Wired USB feedback: already works with stock MAX, no patch.** Incoming CC
  drives per-switch multicolor state via **Keytimes mode + "Listen CC" + a
  per-entry Receive value + per-entry color** (configure in the GUI editor, or
  `docs/user/keytimes.md`). Give each switch its own CC; inbound matching is
  channel+CC+value exact and the first switch in scan order wins a shared CC.
- **Wireless feedback: not yet working — needs the firmware to configure the
  LC12S radio on boot** (see below). This is a real but well-scoped addition.

## How the radio is wired (STD10)

The LC12S 2.4GHz module (BK2461) shares the serial-MIDI UART and adds two
control lines. Confirmed against `docs/hardware-reference.md` (GP4/GP5 are free
on STD10 — they're the display UART only on DUO2/ONE1) and paulhamsh's RE:

| Signal | Pin | Notes |
|--------|-----|-------|
| UART TX | GP16 | shared with DIN/serial MIDI |
| UART RX | GP17 | shared with DIN/serial MIDI |
| LC12S CS | GP4 | low = module enabled (high = power-down) |
| LC12S SET | GP5 | low = config/command mode, high = run/transparent mode |

## Why it isn't plug-and-play

1. **The LC12S must be configured on every boot.** Its parameters are **not
   retained across power cycles**, so the stock firmware reprograms it each
   time. MAX never touches GP4/GP5, so under MAX the radio is unconfigured and
   silent. A patch has to replicate the stock boot-time config.
2. **Baud.** The LC12S host baud comes from a fixed table (600/1200/2400/4800/
   9600/19200/**38400**). **31250 (MIDI) is not available**, so wireless mode
   has to run the GP16/17 UART at 38400 (stock Captain was observed at 38400).
   That's incompatible with simultaneous 31250 DIN MIDI — fine for us, since we
   want wireless *or* USB, not DIN.
3. **Pairing parameters must match the Mate** (network address + RF channel +
   baud + packet length). Device ID is an LC12S constant (0x2244) and isn't used
   for pairing.

## LC12S config protocol (verified: paulhamsh/BK2461-LC12S-JDY-40-Micropython)

Config mode: CS low, SET low, UART @ **9600 8N1**. Send 18 bytes:

```
AA 5A | DEVID(2)=22 44 | NET(2) | 00 | POWER | 00 | BAUDCODE | 00 | CHANNEL | 00 00 00 | PKTLEN | 00 | CRC
CRC = sum(frame[0:17]) % 256
```

Accepted → module replies starting `AA 5B ...` (its stored params). Then raise
SET high and reopen the UART at the configured baud to run transparently.

## The Mate's parameters (read 2026-11-26)

The Mate's `setup.txt` (mounts over USB-C):

```
WIRELESS_ID  = 8   # 1-100, the receiver's id; both ends must match
WIRELESS_dB  = 6   # power, 6 = 0 dBm  -> LC12S POWER byte = 6  (CONFIRMED)
MIDI_CHANNEL = 1   # MIDI-level filter, NOT an RF param
```

So **POWER=6** and **baud=38400** are settled. But `WIRELESS_ID` is the *only*
RF-pairing value exposed — the stock firmware DERIVES the LC12S **network
address** and/or **RF channel** from it. That derivation is the last unknown.

### RESOLVED from the Mate's boot.py (2026-11-26)
The MIDI Mate is itself a CircuitPython device (RP2040, CPy 7.3.1). Its `boot.py`
writes this exact LC12S frame, substituting `list_set[2]=WIRELESS_ID` and
`list_set[7]=WIRELESS_dB`:

```
AA 5A <ID> 44 11 33 00 <dB> 00 05 00 64 00 00 00 12 00 <CRC=sum[0:17]%256>
```

For `WIRELESS_ID=8`, `WIRELESS_dB=6`:  `AA 5A 08 44 11 33 00 06 00 05 00 64 00 00 00 12 00 15`

So, CONFIRMED (no more guessing):
- pairing id in **byte[2] = 8** (the Mate overwrites the default 0x22)
- network = 0x1133, RF **channel = 0x64 (100)**, power byte = 6
- **baud code 0x05 = 19200** (NOT 38400 — paulhamsh's observation was wrong)
- pktlen 0x12. Config at 9600; same CS=GP4/SET=GP5 pins.

Pins note: the Mate's own boot.py uses UART GP16/GP17, CS GP4, SET GP5 — identical
to the Captain, confirming the pin map.

## Installing on the Captain (drive is HIDDEN)

Device enum: Captain = "Feather RP2040" (Adafruit VID, serial DF656CB20B24182A);
Mate = "Pico" (serial E6656871D778372B). The Captain's stock firmware calls
`storage.disable_usb_drive()`, so **CIRCUITPY does not mount** — no drag-and-drop.
Before any install we must (a) back up stock and (b) have a recovery path. Options:
- **Safe mode** (skips boot.py) mounts CIRCUITPY normally -> read/back up + copy.
- **REPL over serial**: when the USB drive is disabled, CircuitPython has the FS
  read-write, so files can be read (backup) and written (install) via the REPL.
See MAX `firmware/dev/INSTALL.md` and `docs/recovery-bootloader-entry.md` for the
supported path. Interrupting the Captain's REPL stops stock MIDI until reset
(harmless, reversible). Flashing is the one hard-to-reverse step — back up first.

## How to test now (remote): `probe_lc12s.py`

Standalone CircuitPython diagnostic in this folder. It configures the LC12S with
candidate pairing params and prints any bytes received over the air. Steps are in
the file header. Non-destructive (no flash writes; power-cycle fully resets the
module). Report back:
- the `reply <-` line (did the module ACK with `AA 5B`? what are its params?)
- whether any `rx:` lines appear when you send MIDI from the phone via the Mate.

Once bytes flow with a known param set, those exact values go into the firmware.

## Eventual MAX patch (sketch — after probe confirms params)

A `wireless_in` option that, on STD10 when enabled:
1. Drives CS=GP4 low, SET=GP5 low; opens UART @ 9600; writes the LC12S config
   frame with NET/CHANNEL/BAUD/PKTLEN matching the Mate; verifies the `AA 5B` ACK.
2. Raises SET=GP5 high; opens the MIDI UART at the configured baud (38400) instead
   of 31250.
3. Leaves MAX's existing inbound handler untouched — it already polls that UART
   (`_handle_midi_once` → `midi_serial.receive()`, source="DIN") and maps CC/Note
   to LED/state. So wireless MIDI lands on the path that already drives the LEDs.

Open tuning question: **PKTLEN / flush latency.** The LC12S sends fixed-size RF
packets; small MIDI messages may be delayed until the packet fills or an idle
timeout flushes. Pick the smallest PKTLEN that the Mate also uses, and measure.
