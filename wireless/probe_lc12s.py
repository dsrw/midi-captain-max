# probe_lc12s.py - LC12S 2.4GHz wireless-receive probe for the MIDI Captain STD10 (gold)
#
# PURPOSE
#   Confirm that the Captain's on-board LC12S radio can be configured from
#   CircuitPython and can RECEIVE MIDI over the air from a paired MIDI Mate.
#   Once we see bytes arrive here, we know the exact pairing parameters a MAX
#   firmware patch must program on boot -- which is the one thing blocking
#   wireless LED feedback.
#
# THIS IS A STANDALONE DIAGNOSTIC. It does not import or modify MAX.
#   1. Back up the Captain's current code.py (copy it OFF the CIRCUITPY drive).
#   2. Copy this file onto CIRCUITPY as  code.py
#   3. Open the serial console (Mu, Thonny, or `screen`/`tio` on the usbmodem
#      port) to read the output.
#   4. Plug the MIDI Mate into the iPhone's USB-C. In Loopy Pro, send some MIDI
#      (e.g. a CC) out to the Mate. Watch this console for "rx:" lines.
#   5. Restore your backed-up code.py when done.
#
#   Nothing is written to flash and the change is NOT permanent: the LC12S
#   forgets its configuration on every power cycle, so fully unplugging the
#   Captain resets it to factory state.
#
# PINS (MIDI Captain STD10, confirmed): LC12S shares the MIDI UART.
#   UART TX = GP16, RX = GP17        CS = GP4 (low = module enabled)
#   SET = GP5 (low = config/command mode, high = run/transparent mode)
#
# PROTOCOL (from paulhamsh/BK2461-LC12S-JDY-40-Micropython, working code):
#   Config mode = CS low + SET low, UART @ 9600 8N1. Send an 18-byte frame:
#     [0]=0xAA [1]=0x5A        header
#     [2:4]  = device id       (LC12S constant 0x2244; read-only, "cannot be altered")
#     [4:6]  = network address (PAIRING - must match the Mate)
#     [6]=0x00 [7]=power
#     [8]=0x00 [9]=baud code   (0=600 1=1200 2=2400 3=4800 4=9600 5=19200 6=38400)
#     [10]=0x00 [11]=channel    (PAIRING - must match the Mate)
#     [12:15]=0x00 0x00 0x00
#     [15]=packet length (bytes per RF packet)
#     [16]=0x00
#     [17]=checksum = sum(frame[0:17]) % 256
#   A successful write is acknowledged with a reply beginning 0xAA 0x5B ...
#   Then raise SET high and reopen the UART at the configured baud to run.
#
# >>> PAIRING PARAMS <<<
#   From the Mate's setup.txt (read 2026-11-26):
#     WIRELESS_ID  = 8   -> pairing id (1-100). The stock firmware DERIVES the
#                          LC12S network address and/or RF channel from this.
#                          That derivation is the remaining unknown -> read the
#                          Captain's stock code.py to get it exactly.
#     WIRELESS_dB  = 6   -> 0 dBm -> LC12S POWER byte = 6  (CONFIRMED below)
#     MIDI_CHANNEL = 1   -> MIDI filter, NOT an RF param (ignored here)
#   CONFIRMED: POWER=6, BAUDCODE=6 (38400). GUESSED pending stock code.py:
#   NET/CHANNEL (first guess: network addr = WIRELESS_ID, channel unknown).
WIRELESS_ID = 8

NET_HI   = 0x00          # GUESS: network addr = WIRELESS_ID -> 0x0008
NET_LO   = WIRELESS_ID   # GUESS (pending stock code.py)
CHANNEL  = 0x60          # GUESS: RF channel (pending stock code.py)
BAUDCODE = 0x06          # 6 = 38400 baud (stock Captain observed here)
POWER    = 0x06          # CONFIRMED from setup.txt WIRELESS_dB=6 (0 dBm)
PKTLEN   = 0x12          # 18; may need lowering for low-latency MIDI (see NOTES.md)
DEVID_HI = 0x22          # LC12S constant; ignored for pairing
DEVID_LO = 0x44

import board
import busio
import time
from digitalio import DigitalInOut, Direction

BAUD_TABLE = {0: 600, 1: 1200, 2: 2400, 3: 4800, 4: 9600, 5: 19200, 6: 38400}


def phex(label, data):
    print(label, " ".join("%02x" % b for b in data))


def build_config():
    cfg = [0xAA, 0x5A, DEVID_HI, DEVID_LO, NET_HI, NET_LO, 0x00, POWER,
           0x00, BAUDCODE, 0x00, CHANNEL, 0x00, 0x00, 0x00, PKTLEN, 0x00, 0x00]
    cfg[17] = sum(cfg[0:17]) % 256
    return cfg


print("=== LC12S wireless probe (MIDI Captain STD10) ===")

cs = DigitalInOut(board.GP4)
cs.direction = Direction.OUTPUT
st = DigitalInOut(board.GP5)
st.direction = Direction.OUTPUT

# Enter config/command mode: module enabled (CS low), command mode (SET low).
cs.value = False
st.value = False
time.sleep(1.0)

uart = busio.UART(tx=board.GP16, rx=board.GP17, baudrate=9600, timeout=0.3)

# Best-effort: some modules emit their current params on entering config mode.
time.sleep(0.2)
n = uart.in_waiting
if n:
    phex("pre-read <-", uart.read(n))

cfg = build_config()
phex("config ->", cfg)
uart.write(bytes(cfg))
time.sleep(0.5)
n = uart.in_waiting
if n:
    reply = uart.read(n)
    phex("reply   <-", reply)
    if len(reply) >= 2 and reply[0] == 0xAA and reply[1] == 0x5B:
        print("  -> LC12S accepted config (0xAA 0x5B). Reply bytes 2.. are its stored params.")
    else:
        print("  -> unexpected reply; module may use different framing. Note the bytes above.")
else:
    print("  -> NO reply in config mode. Check: is this the wireless (gold) unit?")
    print("     Check pins (CS=GP4, SET=GP5) and that the module is present.")

uart.deinit()

# Run/transparent mode: SET high, reopen UART at the configured baud.
st.value = True
runbaud = BAUD_TABLE[BAUDCODE]
time.sleep(0.2)
uart = busio.UART(tx=board.GP16, rx=board.GP17, baudrate=runbaud, timeout=0.05)

print("Listening at %d baud. Send MIDI from the phone through the Mate." % runbaud)
print("Each 'rx:' line is raw bytes received over the air (MIDI status+data).")
print("(If nothing arrives, the pairing params above do not match the Mate -")
print(" set them from the Mate's setup.txt and re-run.)")

last_beat = time.monotonic()
while True:
    n = uart.in_waiting
    if n:
        data = uart.read(n)
        if data:
            phex("rx:", data)
    now = time.monotonic()
    if now - last_beat > 5.0:
        print("...waiting (listening at %d baud)..." % runbaud)
        last_beat = now
    time.sleep(0.01)
