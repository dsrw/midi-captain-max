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

### Definitive way to get it: the stock firmware
The Captain ships running CircuitPython, so its stock `code.py` configures the
LC12S from the wireless id. **Back up the whole CIRCUITPY drive** (also the
restore point before flashing MAX) and read how it maps `WIRELESS_ID` ->
network/channel/baud/pktlen. That removes all guessing. Look for: the 18-byte
`AA 5A ...` frame, GP4/GP5 handling, a 9600-baud UART open, or the strings
`WIRELESS_ID` / `wireless` / `lc12`.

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
