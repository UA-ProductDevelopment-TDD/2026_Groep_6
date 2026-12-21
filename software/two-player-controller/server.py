"""Two-player Bittle controller.

One person steers the two left legs, the other the two right legs, each from
their own phone. This laptop script sits in the middle: it serves the phone
page, merges both players' input and sends joint angles to the Bittle over
USB or Bluetooth.

Run:  python server.py --serial COM5      (USB cable)
      python server.py --ble               (Bluetooth, finds the Bittle itself)
      python server.py --studio            (the simulated Bittle in Bittle Studio)
      python server.py --dry-run           (no robot, just prints the commands)
The ESP32 camera (chameleon colour) is built in: the server finds it by itself at <hotspot>.211, and
takes one photo only when both players press RECOGNIZE.
Use --camera URL for another address, or --no-camera to switch it off.
Add --legs natural to try the natural leg movement (see README).

The landscape game Kameleon GO! (start, choose, 5-minute round, end) is at /horizontal.
"""

import argparse
import asyncio
import json
import re
import socket
import threading
import urllib.request
from bisect import bisect_left
from pathlib import Path

from aiohttp import web, WSMsgType

from esp32_camera import StillCamera, default_urls

# --------------------------------------------------------------------------
# Tuning. Angles are in degrees, as the OpenCat firmware uses them.
# Shoulder: a smaller angle swings the foot forward, a larger one backward.
# Knee: a smaller (more negative) angle folds the leg and lifts the foot.
# The defaults come from Bittle's own walking gait (wkF in InstinctBittleESP.h).
# --------------------------------------------------------------------------
LEGS = {
    # name: shoulder joint, knee joint
    "FL": {"shoulder": 8, "knee": 12},
    "FR": {"shoulder": 9, "knee": 13},
    "BR": {"shoulder": 10, "knee": 14},
    "BL": {"shoulder": 11, "knee": 15},
}
# Who controls which legs. Players pick a role on their phone; roles come in pairs.
ROLES = {
    "left": ["FL", "BL"], "right": ["FR", "BR"],      # split left / right
    "front": ["FL", "FR"], "back": ["BL", "BR"],      # split front / back
    "diag1": ["FL", "BR"], "diag2": ["FR", "BL"],     # split diagonally (like a walking gait)
    "walk": [], "turn": [],                           # Kameleon GO! easy mode: no legs, the robot walks by itself
}
FRONT = {"center": 42, "range": 28, "knee_at_front": 0, "knee_slope": 0.45}
BACK = {"center": 48, "range": 26, "knee_at_front": 0, "knee_slope": 0.45}
LIFT_DEGREES = 35       # how far the knee folds when the foot is fully lifted
SEND_RATE_HZ = 15       # how often new angles go to the robot (max)
MOVE_S = 0.4            # seconds a joint takes to glide from its old angle to a new one (0 = jump at once)
MOVE_EASE = True        # True: start and stop softly (smoothstep), False: constant speed (plain lerp)
TONGUE_IN = "y in"  # tongue to its "in" position (not biting), see src/chameleonTongue.h
START_COMMANDS = ["gb"]  # gyro balancing off, so the robot doesn't fight the players
# TONGUE_IN is sent when the second player presses START (take_seat): by then the Bittle is surely ready
PARTNER = {"left": "right", "right": "left", "front": "back", "back": "front", "diag1": "diag2", "diag2": "diag1",
           "walk": "turn", "turn": "walk"}

# BITE button (on /horizontal). It only works when both players of a pair press within
# BITE_WINDOW_S of each other. Then the chameleon's tongue shoots out: the server sends
# TONGUE_COMMAND to the Bittle. "y flick" is the tongue servo command in the firmware
# (src/chameleonTongue.h): tongue out, hold, back in. Which servo is the tongue is set there with
# TONGUE_JOINT (socket 14), not here, so BITE never moves the head (joint 0).
TONGUE_COMMAND = "y flick"
TONGUE_S = 0.8         # how long the tongue is out in the drawing on the phones
BITE_EXTRA_COMMANDS = []  # extra commands sent when the bite starts, e.g. ["b 20 8"] for a beep
                          # (the firmware keeps the beeper silent with the tongue servo, see sound.h)
BITE_WINDOW_S = 0.5    # how close together the two presses must be
BITE_COOLDOWN_S = 1.0  # rest time after the tongue before BITE works again

# Hunting: when RECOGNIZE takes a colour, the chameleon lies down first (REST_COMMAND, the Bittle's own "rest"
# posture), then its LEDs take the colour. BITE only works while it rests. As soon as a player touches their
# controls again (easy: the walk or turn stick, hard: a leg slider), it stands up and walks; BITE locks and the
# LEDs turn off until the next RECOGNIZE. The tongue servo is not part of any posture (the firmware skips
# it, see src/chameleonTongue.h).
REST_COMMAND = "krest"
REST_S = 1.5  # time to lie down before the LED colour is sent (a command sent during the move gets lost)
IDLE_REST_S = 5.0  # nobody walks for this long: the robot lies down too (REST_COMMAND), so the servos don't give
                   # way under its weight; it gets up again as soon as a player walks
# Chameleon colour. RECOGNIZE only works when BOTH players of a pair press it (each on their own
# phone, within RECOGNIZE_WINDOW_S of each other). Then the ESP32 camera (esp32_camera.py, built in) takes ONE
# photo and the chameleon takes the colour in the middle of it. The camera takes no photos in between, so it
# stays cool. Without the ESP32 camera (--no-camera), a camera program (webcam_to_leds.py --server, via
# POST /api/colour) keeps sending the colour it sees, and RECOGNIZE takes the newest one. The server sends "v r g b" to the
# Bittle (the chameleon LED command in the firmware, src/chameleonLed.h), the chameleon on the
# phones takes the colour, and BITE (the tongue) unlocks while the robot rests (see REST_COMMAND).
CHAMELEON_COMMAND = "v"
CAMERA_TIMEOUT_S = 5.0        # a colour from a camera program older than this counts as "no camera"
RECOGNIZE_WINDOW_S = 5.0      # how close together the two RECOGNIZE presses must be
BITE_NEEDS_CAMOUFLAGE = True  # False: BITE works without RECOGNIZE first

# Kameleon GO! rounds (the horizontal page). Each phone presses START and gets a seat: player 1 or 2.
# With both seated, one of them picks a mode, EASY or HARD, and the round starts for both; player 1 gets the
# first role of that mode, player 2 the second. During the round either player can switch between EASY and HARD
# with the toggle on top of the screen. A round lasts GAME_S seconds, then both phones show the end screen.
#  - easy: player 1 walks with a stick (stop / walk / trot), player 2 turns with a stick (left / right).
#          The robot runs its own gaits (EASY_WALK, EASY_TURN). Turning wins while the stick is held.
#  - hard: each player moves two legs by hand (diagonal split), following the ghost knobs.
SPLITS = {"easy": ["walk", "turn"], "hard": ["diag1", "diag2"]}
EASY_WALK = {"stop": "kup", "walk": "kwkF", "trot": "ktrF"}
EASY_TURN = {"left": "kvtL", "right": "kvtR"}
GAME_S = 5 * 60

# Walking guide on /horizontal: a ghost knob on every slider glides up and down to one shared rhythm, the same on
# both phones (the server sends the clock). Following the ghosts with the sliders makes the chameleon walk.
# Per leg the ghost goes up (foot lifted, leg swings forward) during GUIDE_UP_SHARE of a beat, then down (foot on the
# floor, pushes the body forward) during the rest. GUIDE_PHASE shifts each leg in the beat (0..1).
GUIDE_PERIOD_S = 7.0      # seconds for one full up-and-down of a leg (higher = slower)
GUIDE_SWING = 0.6         # how far the ghost goes up and down (1 = the whole slider)
GUIDE_UP_SHARE = 0.5      # part of the beat the foot is up
GUIDE_PHASE = {"FL": 0.0, "BR": 0.0, "FR": 0.5, "BL": 0.5}  # diagonal legs together, like a chameleon (trot)
# Slower and steadier, one foot up at a time: GUIDE_PHASE = {"BL": 0, "FL": 0.25, "BR": 0.5, "FR": 0.75} with
# GUIDE_UP_SHARE = 0.25.

ble_service = "6E400001-B5A3-F393-E0A9-E50E24DCCA9E"  # Petoi BLE UART
ble_rx_char = "6E400002-B5A3-F393-E0A9-E50E24DCCA9E"  # we write commands here
ble_tx_char = "6E400003-B5A3-F393-E0A9-E50E24DCCA9E"  # the robot answers here
DEBUG = False  # --debug: print every command sent and every answer from the robot

STATIC = Path(__file__).parent / "static"


def clamp(value, low, high):
    return max(low, min(high, value))


def leg_angles(name, swing, lift):
    """swing: -1 (back) .. +1 (forward), lift: 0 (planted) .. 1 (up)."""
    cfg = FRONT if name[0] == "F" else BACK
    shoulder = cfg["center"] - clamp(swing, -1, 1) * cfg["range"]
    front_most = cfg["center"] - cfg["range"]
    knee = cfg["knee_at_front"] + cfg["knee_slope"] * (shoulder - front_most)
    knee -= clamp(lift, 0, 1) * LIFT_DEGREES
    return round(shoulder), round(knee)


# --------------------------------------------------------------------------
# Natural leg movement (--legs natural). Not tested on the real Bittle yet.
#
# Knee curves as (shoulder angle, knee angle), based on Bittle's own walking
# gait (wkF in software/arduino/src/InstinctBittleESP.h):
#  - down: foot on the floor. The knee is bent at the front and straightens as
#    the leg moves back, so the leg pushes the body forward. (The gait itself
#    also straightens the knee at the front, but then the dog walked backwards
#    when players slide without lifting, so that part was left out.)
#  - up:   foot in the air. Taken from the gait: the knee folds most in the
#    middle of the swing and reaches out again at the front.
# Note: the lift is weaker than in leg_angles (about 15-25 degrees of extra
# fold instead of 35), so check foot clearance on the real robot.
# --------------------------------------------------------------------------
NATURAL = {
    "F": {  # front legs (the "elbows")
        "down": [(13, -2), (26, 1), (38, 3), (44, 4), (50, 7), (56, 11), (60, 15),
                 (64, 20), (70, 26)],
        "up":   [(13, 0), (17, -1), (21, -2), (26, -4), (34, -6), (41, -9), (54, -9),
                 (60, -7), (64, -3), (70, 6)],
    },
    "B": {  # back legs (the knees)
        "down": [(22, -2), (33, 1), (39, 2), (49, 4), (55, 7), (61, 11),
                 (64, 15), (70, 22), (74, 28)],
        "up":   [(22, 0), (26, -1), (31, -3), (40, -5), (47, -7), (54, -9), (60, -7),
                 (65, -5), (68, -1), (74, 8)],
    },
}
EXTRA_LIFT = 15  # degrees of extra fold when the foot is fully up, so lifting is easy to see


def curve(points, x):
    """Straight-line interpolation between the (x, y) points; flat beyond the ends."""
    xs = [p[0] for p in points]
    if x <= xs[0]:
        return points[0][1]
    if x >= xs[-1]:
        return points[-1][1]
    i = bisect_left(xs, x)
    (x0, y0), (x1, y1) = points[i - 1], points[i]
    return y0 + (y1 - y0) * (x - x0) / (x1 - x0)


def natural_leg_angles(name, swing, lift):
    """Like leg_angles, but the knee follows the walking-gait curves above."""
    cfg = FRONT if name[0] == "F" else BACK
    shoulder = cfg["center"] - clamp(swing, -1, 1) * cfg["range"]
    lift = clamp(lift, 0, 1)
    knees = NATURAL[name[0]]
    down, up = curve(knees["down"], shoulder), curve(knees["up"], shoulder)
    knee = down + lift * (up - down) - lift * EXTRA_LIFT
    return round(shoulder), round(knee)


LEG_STYLES = {"simple": leg_angles, "natural": natural_leg_angles}


def clean_rgb(rgb):
    """[r, g, b] from a phone or camera as whole numbers 0-255; None stays None (= no colour)."""
    return None if rgb is None else [int(clamp(round(float(c)), 0, 255)) for c in rgb]


class Game:
    def __init__(self, legs="simple"):
        self.leg_angles = LEG_STYLES[legs]
        self.legs = {name: {"swing": 0.0, "lift": 0.0} for name in LEGS}
        self.players = {role: set() for role in ROLES}
        self.changed = asyncio.Event()
        self.pending = []    # one-off commands (beep, tongue, colour) for the robot loop to send
        self.bite_held = {}  # websocket -> role, while that player holds BITE
        self.bite_time = {}  # role -> time of its last BITE press
        self.biting = False  # the tongue is out
        self.bite_ready_at = 0.0
        self.resting = False  # the robot lies down (REST_COMMAND) after RECOGNIZE, until a player walks again
        self.idle = False     # the robot lies down because nobody walked for IDLE_REST_S
        self.last_active = None  # loop time a player last used their controls (None = now, see idle_check)
        self.colour = None      # chameleon LED colour as [r, g, b] (0-255), None = off
        self.seen = None        # the colour the camera sees right now
        self.seen_at = -99.0    # when the camera last sent it
        self.camouflaged = False  # RECOGNIZE took a camera colour: BITE is unlocked
        self.still_camera = None  # esp32_camera.StillCamera: one photo per RECOGNIZE (None = camera program)
        self.recognize_time = {}  # role -> time of its last RECOGNIZE press
        self.taking_photo = False
        self.on_change = None   # async function that tells the phones (set by make_app)
        self.sockets = set()    # every connected phone, with or without a role
        # Kameleon GO! round
        self.seats = {}         # websocket -> player number (1 or 2)
        self.picked = None      # split someone tapped in the menu, not confirmed yet
        self.split = None       # split of the running round (a key of SPLITS), None = in the menu
        self.round_end = None   # loop time when the round ends
        self.drive = {"walk": "stop", "turn": None}  # easy mode: the walk stick (EASY_WALK) and turn stick (EASY_TURN)
        self.over = False       # the time is up: end screen
        self._round_timer = None

    # ---------------- Kameleon GO! round ----------------
    def take_seat(self, ws, wish=None):
        """A phone pressed START. Returns its player number, or None when two players already play."""
        if ws in self.seats:
            return self.seats[ws]
        free = [n for n in (1, 2) if n not in self.seats.values()]
        if not free:
            return None
        self.seats[ws] = wish if wish in free else free[0]  # a phone that reconnects gets its number back
        if len(self.seats) == 2:  # both players are here: tongue in before they play
            self.pending.append(TONGUE_IN)
            self.changed.set()
        return self.seats[ws]

    def leave_seat(self, ws):
        if self.seats.pop(ws, None) and not self.seats:
            self.new_round()  # nobody left: the next players start from the menu

    def pick(self, split):
        if split in SPLITS and self.split is None:
            self.picked = split

    def confirm(self):
        """Start the round with the picked split. Needs both players."""
        if self.picked is None or self.split is not None or len(self.seats) < 2:
            return False
        self.split, self.over = self.picked, False
        self.reset()
        loop = asyncio.get_running_loop()
        self.round_end = loop.time() + GAME_S
        self._round_timer = loop.call_later(GAME_S, self._time_up)
        print(f"Round started: {self.split}")
        return True

    def set_mode(self, mode):
        """Switch the running round between easy and hard (the toggle on top of the play screen)."""
        if mode not in SPLITS or self.split is None or self.over or mode == self.split:
            return False
        self.split = self.picked = mode
        self.reset()
        print(f"Mode: {mode}")
        return True

    def _time_up(self):
        self._round_timer = None
        self.over = True
        self.reset()  # all feet down
        print("Time is up!")
        if self.on_change:
            asyncio.get_running_loop().create_task(self.on_change())

    def camera_colour(self, rgb):
        """The camera sees rgb ([r, g, b] 0-255, or None for no colour). Only remembered: RECOGNIZE uses it."""
        self.seen = clean_rgb(rgb)
        self.seen_at = asyncio.get_running_loop().time()

    def camera_on(self):
        """True when RECOGNIZE can get a colour: the ESP32 camera is set up, or a camera program keeps sending."""
        if self.still_camera is not None:
            return self.still_camera.ready()
        return asyncio.get_running_loop().time() - self.seen_at <= CAMERA_TIMEOUT_S

    def press_recognize(self, role):
        """A player pressed RECOGNIZE. True when the partner pressed it too (within RECOGNIZE_WINDOW_S):
        then it's time to take the colour. Otherwise this press waits for the partner."""
        now = asyncio.get_running_loop().time()
        self.recognize_time[role] = now
        if now - self.recognize_time.get(PARTNER[role], -99) > RECOGNIZE_WINDOW_S or self.taking_photo:
            return False
        self.recognize_time.clear()
        return True

    def recognize_waiting(self):
        """Roles that pressed RECOGNIZE and wait for their partner."""
        now = asyncio.get_running_loop().time()
        return sorted(r for r, t in self.recognize_time.items() if now - t <= RECOGNIZE_WINDOW_S)

    async def recognize(self):
        """Both players pressed RECOGNIZE: the chameleon takes the colour the camera sees now.
        With the ESP32 camera that is one fresh photo. Returns the new colour, or None when there is none."""
        if self.still_camera is not None:
            self.taking_photo = True
            try:
                rgb = await self.still_camera.still()
            except OSError as error:
                print(f"RECOGNIZE: no photo from the camera ({error})")
                return None
            finally:
                self.taking_photo = False
        elif self.camera_on():
            rgb = self.seen
        else:
            return None
        if rgb is None:
            return None
        self.resting = True  # the robot lies down first (robot_loop sends REST_COMMAND before the colour)...
        self.set_colour(rgb)  # ...then the LEDs take the colour
        self.camouflaged = True  # BITE works while it rests
        return self.colour

    def new_round(self):
        """Back to the menu ("Opnieuw")."""
        if self._round_timer:
            self._round_timer.cancel()
            self._round_timer = None
        self.split = self.picked = self.round_end = None
        self.over = False

    def set_colour(self, rgb):
        """Set the chameleon LEDs to rgb ([r, g, b], 0-255), or turn them off with None."""
        self.colour = clean_rgb(rgb)
        line = f"{CHAMELEON_COMMAND} off" if self.colour is None else " ".join([CHAMELEON_COMMAND, *map(str, self.colour)])
        # only the newest colour matters: drop an older one that wasn't sent yet
        self.pending = [cmd for cmd in self.pending if cmd.split()[0] != CHAMELEON_COMMAND]
        self.pending.append(line)
        self.changed.set()

    def press_bite(self, ws, role, pressed, on_change):
        """A player pressed (or let go of) BITE. Returns True if this press started the tongue."""
        now = asyncio.get_running_loop().time()
        if not pressed:
            self.bite_held.pop(ws, None)
            return False
        self.bite_held[ws] = role
        self.bite_time[role] = now
        partner = PARTNER[role]
        together = partner in self.bite_held.values() or now - self.bite_time.get(partner, -99) <= BITE_WINDOW_S
        locked = BITE_NEEDS_CAMOUFLAGE and not self.camouflaged  # no RECOGNIZE yet, or the robot walks again
        if not together or locked or self.biting or now < self.bite_ready_at:
            return False
        self.bite_time.clear()
        self.biting = True
        self.bite_ready_at = now + TONGUE_S + BITE_COOLDOWN_S
        self.pending.extend(BITE_EXTRA_COMMANDS)
        self.pending.append(TONGUE_COMMAND)
        self.changed.set()
        asyncio.get_running_loop().create_task(self._tongue(on_change))
        return True

    def stand_up(self):
        """A player touches their controls: the robot gets up and walks again (command() gives the normal stance or
        gait). BITE locks and the LEDs turn off until the next RECOGNIZE."""
        self.idle = False
        if self.resting:
            self.resting = False
            self.camouflaged = False
            self.set_colour(None)
        self.changed.set()

    def touch(self, moving):
        """A player used their controls. moving: they walk or turn (the robot gets up); False: e.g. the walk stick
        back on stop (only restarts the IDLE_REST_S count)."""
        self.last_active = None  # idle_check counts from now
        if moving:
            self.stand_up()

    def idle_check(self, now):
        """Nobody walked for IDLE_REST_S: the robot lies down, so the servos don't have to hold it up."""
        if self.last_active is None:
            self.last_active = now
        walking = self.split == "easy" and (self.drive["walk"] != "stop" or self.drive["turn"])
        if walking:
            self.last_active = now
        elif not self.idle and now - self.last_active >= IDLE_REST_S:
            self.idle = True
            print("Nobody walks: resting")
            self.changed.set()

    async def _tongue(self, on_change):
        await asyncio.sleep(TONGUE_S)
        self.pending.append(TONGUE_IN)  # back in, also if the flick's own "in" got lost
        self.changed.set()
        self.biting = False
        await on_change()
        await asyncio.sleep(BITE_COOLDOWN_S)
        await on_change()  # so the BITE button lights up again

    def command(self):
        if self.resting or self.idle:  # lying down after RECOGNIZE or when nobody walks, until a player walks again
            return REST_COMMAND
        if self.split == "easy":  # the robot walks by itself: one gait command
            turn = self.drive["turn"]
            return EASY_TURN[turn] if turn else EASY_WALK[self.drive["walk"]]
        parts = ["i"]
        for name, leg in LEGS.items():
            shoulder, knee = self.leg_angles(name, **self.legs[name])
            parts += [str(leg["shoulder"]), str(shoulder), str(leg["knee"]), str(knee)]
        return " ".join(parts)

    def reset(self):
        for leg in self.legs.values():
            leg.update(swing=0.0, lift=0.0)
        self.drive = {"walk": "stop", "turn": None}
        self.resting = False
        self.changed.set()

    def status(self):
        return {
            "type": "status",
            "legs": self.legs,
            "players": {role: len(ws) for role, ws in self.players.items()},
            "roles": ROLES,  # the phone page takes each role's legs from here
            # joint angles the robot gets, so the horizontal page can draw the legs without its own formula
            "angles": {name: self.leg_angles(name, **leg) for name, leg in self.legs.items()},
            "colour": self.colour,  # chameleon LED colour [r, g, b], or None when off
            "camouflage": {
                "done": self.camouflaged,       # RECOGNIZE took a colour: BITE is unlocked
                "camera": self.camera_on(),     # a camera program is sending colours
                "needed": BITE_NEEDS_CAMOUFLAGE,
                "waiting": self.recognize_waiting(),  # roles that pressed RECOGNIZE, waiting for their partner
                "photo": self.taking_photo,           # the camera is taking the photo right now
            },
            "round": {  # Kameleon GO! (horizontal page)
                "seats": sorted(self.seats.values()),  # player numbers that pressed START
                "splits": SPLITS,
                "picked": self.picked,
                "split": self.split,
                "over": self.over,
                "remaining": None if self.round_end is None or self.over
                else max(0.0, round(self.round_end - asyncio.get_running_loop().time(), 1)),
                "length": GAME_S,
                "drive": self.drive,  # easy mode: what the walk and turn sticks ask for
            },
            "guide": {  # the moving ghost knobs on /horizontal (see GUIDE_PERIOD_S)
                "start": None if self.round_end is None else self.round_end - GAME_S,  # server time the beat started
                "now": asyncio.get_running_loop().time(),  # server time now, so the phones share one clock
                "period": GUIDE_PERIOD_S,
                "swing": GUIDE_SWING,
                "up": GUIDE_UP_SHARE,
                "phase": GUIDE_PHASE,
            },
            "bite": {
                "pressed": sorted(set(self.bite_held.values())),  # roles holding BITE right now
                "active": self.biting,                            # the tongue is out
                "resting": self.resting,                          # the robot lies down: BITE can strike
                "cooldown": asyncio.get_running_loop().time() < self.bite_ready_at,
            },
        }


# ---------------------------- robot connections ----------------------------
class DryRunRobot:
    async def connect(self):
        print("Dry run: no robot connected, commands are printed instead.")

    async def send(self, text):
        print("->", text)


class SerialRobot:
    def __init__(self, port):
        self.port = port

    async def connect(self):
        import serial  # pyserial

        # Open with DTR and RTS low: Windows raises them by default, and on the BiBoard (ESP32) that holds the
        # boot pin low, so the robot starts in "waiting for download" mode instead of running the firmware.
        self.serial = serial.Serial(None, 115200, timeout=0.1)
        self.serial.port = self.port
        self.serial.dtr = False
        self.serial.rts = False
        self.serial.open()
        await asyncio.sleep(3)  # the board may still restart when the port opens: give it time to boot
        threading.Thread(target=self._print_replies, daemon=True).start()
        print(f"Connected to the Bittle on {self.port}")

    def _print_replies(self):
        while True:
            line = self.serial.readline()
            if line:
                print("<-", line.decode(errors="replace").rstrip())

    async def send(self, text):
        self.serial.write((text + "\n").encode())


class BleRobot:
    def __init__(self, name_part):
        self.name_part = (name_part or "").lower()

    async def connect(self):
        from bleak import BleakClient, BleakScanner

        print("Looking for the Bittle over Bluetooth...")
        found = await BleakScanner.discover(timeout=8, return_adv=True)
        matches = [
            device
            for device, adv in found.values()
            if ble_service.lower() in [u.lower() for u in adv.service_uuids]
            or (device.name and "_ble" in device.name.lower())
        ]
        if self.name_part:
            matches = [d for d in matches if d.name and self.name_part in d.name.lower()]
        if not matches:
            raise SystemExit(
                "No Bittle found. Is it switched on, and disconnected from the phone app?"
            )
        if len(matches) > 1:
            print("Several Bittles found: " + ", ".join(d.name or d.address for d in matches) +
                  ". Using the first one; pick yours with --ble <part of its name>, e.g. --ble Bittle14")
        self.device = matches[0]
        self.chunk = 20  # the firmware handles one BLE packet of at most 20 bytes as one command
        self.fresh = False  # True right after a reconnect: robot_loop then sends the current command again
        self.next_try = 0.0
        await self._open()

    async def _open(self):
        from bleak import BleakClient

        self.client = BleakClient(self.device, disconnected_callback=self._lost)
        await asyncio.wait_for(self.client.connect(), timeout=15)
        self.last_angles = {}  # joint -> angle the robot already got (see send)
        print(f"Connected to {self.device.name} over Bluetooth")
        try:
            await self.client.start_notify(ble_tx_char, self._reply)
        except Exception as error:  # older firmware may not offer answers: sending still works
            print(f"(No answers from the robot over Bluetooth: {error})")

    def _lost(self, _client):
        print("Bluetooth: lost the robot. Reconnecting by itself...")

    async def _reconnect(self):
        """The connection dropped (robot restarted, out of range...): connect again, at most every 3 seconds."""
        loop = asyncio.get_running_loop()
        if loop.time() < self.next_try:
            return False
        self.next_try = loop.time() + 3
        try:
            await self._open()
        except Exception as error:
            print(f"Bluetooth: reconnecting failed ({error}). Is the Bittle on? Trying again...")
            return False
        self.fresh = True
        return True

    def _reply(self, _sender, data):
        text = bytes(data).decode(errors="replace").strip()
        if text and DEBUG:
            print("<-", text)

    # The firmware glues BLE packets back into one command, but waits only 10 ms (SERIAL_TIMEOUT) for the next
    # packet. Windows sends a packet only every ~15-30 ms, so a long "i ..." command (3 packets of 20 bytes) gets
    # cut off and the robot ignores it. So: every command is sent as ONE packet, with a pause in between, and an
    # "i" command is split into small "i joint angle ..." commands with only the joints that changed.
    # The write waits for the robot's confirmation; the extra gap only has to cover the firmware's 10 ms.
    PACKET_GAP = 0.02  # seconds between packets, so the robot has handled one before the next arrives

    async def send(self, text):
        parts = text.split()
        if parts and parts[0] == "i" and len(parts) > 3:
            last = getattr(self, "last_angles", {})
            changed = [(j, a) for j, a in zip(parts[1::2], parts[2::2]) if last.get(j) != a]
            piece = []
            for joint, angle in changed:
                if piece and len(" ".join(["i"] + piece + [joint, angle])) + 1 > self.chunk:
                    await self._send_angles(piece)
                    piece = []
                piece += [joint, angle]
            if piece:
                await self._send_angles(piece)
        else:
            await self._send_packet(text)

    async def _send_angles(self, piece):
        # Remember the angles only once the robot has them. After a failed send we forget everything,
        # so the next update sends all joints again (also covers a robot that restarted).
        if await self._send_packet(" ".join(["i"] + piece)):
            self.last_angles.update(zip(piece[0::2], piece[1::2]))
        else:
            self.last_angles = {}

    async def _send_packet(self, text):
        """Send one command; True if the robot confirmed it."""
        if DEBUG:
            print("->", text)
        if not self.client.is_connected and not await self._reconnect():
            return False
        data = (text + "\n").encode()
        for start in range(0, len(data), self.chunk):
            try:
                await asyncio.wait_for(self.client.write_gatt_char(
                    ble_rx_char, data[start:start + self.chunk], response=True
                ), timeout=2)
            except asyncio.TimeoutError:
                print(f"Bluetooth: sending '{text}' got stuck (robot not listening?)")
                return False
            except Exception as error:
                print(f"Bluetooth: sending '{text}' failed: {error}")
                return False
        await asyncio.sleep(self.PACKET_GAP)
        return True


class StudioRobot:
    """The simulated Bittle in Bittle Studio. Start the Studio first; its servo
    settings (Servo setup) translate the robot's joint numbers to the 3D model."""

    def __init__(self, url):
        self.url = url.rstrip("/")
        # talk to the Studio directly, never through a proxy or VPN set up in Windows
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def _call(self, path, body=None):
        data = None if body is None else json.dumps(body).encode()
        request = urllib.request.Request(self.url + path, data, {"Content-Type": "application/json"})
        with self.opener.open(request, timeout=30) as response:
            return json.load(response)

    async def connect(self):
        try:
            model = await asyncio.to_thread(self._call, "/api/model")
        except OSError as error:
            raise SystemExit(
                f"Can't reach Bittle Studio at {self.url}: {error}\n"
                "Is it running (Start Bittle Studio)? If it uses another address, pass it: --studio http://127.0.0.1:PORT"
            )
        self.joints = {m["servo"]: (name, m["sign"], m.get("offset", 0)) for name, m in model["mapping"].items()}
        await asyncio.to_thread(self._call, "/api/command", {"action": "run", "value": True})
        print(f"Connected to Bittle Studio at {self.url} (physics is now running)")

    async def send(self, text):
        parts = text.split()
        if parts[0].startswith("k"):  # a gait or posture (easy mode: kwkF, ktrF, kvtL, kup...): the Studio plays it
            await asyncio.to_thread(self._call, "/api/skill", {"command": text})
            return
        if parts[0] != "i":  # otherwise the simulator only needs the joint angles
            return
        pose = {}
        for servo, angle in zip(parts[1::2], parts[2::2]):
            if int(servo) in self.joints:
                name, sign, offset = self.joints[int(servo)]
                pose[name] = (float(angle) - offset) * sign
        await asyncio.to_thread(self._call, "/api/command", {"action": "pose", "pose": pose})


async def robot_loop(game, robot):
    await robot.connect()
    for cmd in START_COMMANDS:
        await robot.send(cmd)
        await asyncio.sleep(0.3)
    last = None
    glide = Glide(MOVE_S)
    game.changed.set()  # send the starting stance right away
    while True:
        if not glide.moving():  # nothing gliding: sleep until a phone changes something
            try:  # wake up now and then anyway, to notice when nobody walks (IDLE_REST_S)
                await asyncio.wait_for(game.changed.wait(), timeout=0.5)
            except asyncio.TimeoutError:
                pass
        game.idle_check(asyncio.get_running_loop().time())
        game.changed.clear()
        if game.resting and last != REST_COMMAND:  # RECOGNIZE: lie down first, then the LEDs (in pending) change
            await robot.send(REST_COMMAND)
            last = REST_COMMAND
            await asyncio.sleep(REST_S)  # the robot misses commands while it lies down: wait before the colour
        while game.pending:
            await robot.send(game.pending.pop(0))
        cmd = game.command()
        if not cmd.startswith("i"):
            glide = Glide(MOVE_S)  # easy mode runs the robot's own gaits; the legs start fresh afterwards
        elif last and not last.startswith("i") and last != EASY_WALK["stop"]:
            await robot.send(EASY_WALK["stop"])  # from a gait back to moving the legs: stand still first
            await asyncio.sleep(0.5)
        cmd = glide.step(cmd, asyncio.get_running_loop().time())
        if cmd != last:
            await robot.send(cmd)
            last = cmd
        if getattr(robot, "fresh", False):  # Bluetooth came back: send everything again
            robot.fresh = False
            last = None
            game.changed.set()
        await asyncio.sleep(1 / SEND_RATE_HZ)


class Glide:
    """Lets every joint glide to its new angle in MOVE_S seconds instead of jumping there.

    For each joint it remembers where the move started, where it goes and when it started, and
    interpolates (lerp) between the two. A new target in the middle of a move starts a new glide from
    the angle the joint has right now, so it never jumps back. The very first command is sent as is."""

    def __init__(self, seconds):
        self.seconds = seconds
        self.moves = {}  # joint -> (start angle, target angle, start time)
        self.now = 0.0

    def angle(self, joint, now):
        start, target, t0 = self.moves[joint]
        if self.seconds <= 0:
            return target
        t = clamp((now - t0) / self.seconds, 0, 1)
        if MOVE_EASE:
            t = t * t * (3 - 2 * t)  # smoothstep: slow start, slow stop
        return start + (target - start) * t

    def moving(self):
        return any(self.angle(j, self.now) != target for j, (_, target, _) in self.moves.items())

    def step(self, cmd, now):
        """cmd: "i joint angle ..." with the target angles. Returns the command for this moment."""
        self.now = now
        parts = cmd.split()
        if not parts or parts[0] != "i":
            return cmd
        out = ["i"]
        for joint, target in zip(parts[1::2], map(float, parts[2::2])):
            if joint not in self.moves:
                self.moves[joint] = (target, target, now)
            elif self.moves[joint][1] != target:
                self.moves[joint] = (self.angle(joint, now), target, now)
            out += [joint, str(round(self.angle(joint, now)))]
        return " ".join(out)


# ------------------------------- web server --------------------------------
async def broadcast(game):
    message = json.dumps(game.status())
    for ws in list(game.sockets):  # also phones still on a start or menu screen
        try:
            await ws.send_str(message)
        except ConnectionError:
            pass


async def toast(game, sockets, text):
    """A short message on these phones."""
    for ws in list(sockets):
        try:
            await ws.send_str(json.dumps({"type": "toast", "text": text}))
        except ConnectionError:
            pass


async def websocket(request):
    game = request.app["game"]
    ws = web.WebSocketResponse(heartbeat=10)
    await ws.prepare(request)
    await ws.send_str(json.dumps(game.status()))  # the page needs the roles before a player picks one
    game.sockets.add(ws)
    role = None
    try:
        async for msg in ws:
            if msg.type != WSMsgType.TEXT:
                continue
            data = json.loads(msg.data)
            if data.get("type") == "join" and data.get("role") in ROLES:
                if role:
                    game.players[role].discard(ws)
                role = data["role"]
                game.players[role].add(ws)
                print(f"A player joined as {role}")
            elif data.get("type") == "leg" and role:
                name = data.get("leg")
                if name in ROLES[role]:
                    leg = {"swing": clamp(float(data.get("swing", 0)), -1, 1),
                           "lift": clamp(float(data.get("lift", 0)), 0, 1)}
                    if leg != game.legs[name]:
                        game.touch(moving=True)  # a leg moves: the player walks again
                    game.legs[name].update(leg)
                    game.changed.set()
            elif data.get("type") == "bite" and role:
                if game.press_bite(ws, role, bool(data.get("pressed")), lambda: broadcast(game)):
                    print("Both players hit BITE: tongue out!")
            elif data.get("type") == "recognize" and role:
                if not game.press_recognize(role):
                    await toast(game, [ws], "Waiting for your partner to press RECOGNIZE")
                    await toast(game, game.players[PARTNER[role]], "Your partner pressed RECOGNIZE: press it too!")
                else:
                    both = game.players[role] | game.players[PARTNER[role]]
                    await toast(game, both, "Both pressed RECOGNIZE: taking a photo...")
                    await broadcast(game)
                    rgb = await game.recognize()
                    print(f"RECOGNIZE: chameleon takes the camera colour {rgb}" if rgb else
                          "RECOGNIZE: no colour from the camera (is the ESP32 camera on, on the same hotspot?)")
                    if rgb is None:
                        await toast(game, both, "No colour from the camera")
            elif data.get("type") == "walk" and role == "walk":  # easy mode: the walk stick
                if data.get("gait") in EASY_WALK:
                    game.drive["walk"] = data["gait"]
                    game.touch(moving=data["gait"] != "stop")
                    game.changed.set()
            elif data.get("type") == "turn" and role == "turn":  # easy mode: the turn stick (None = straight)
                if data.get("dir") in (None, *EASY_TURN):
                    game.drive["turn"] = data.get("dir")
                    game.touch(moving=bool(data.get("dir")))
                    game.changed.set()
            elif data.get("type") == "mode" and ws in game.seats:  # the EASY / HARD toggle
                game.set_mode(data.get("mode"))
            elif data.get("type") == "reset":
                game.reset()
            # Kameleon GO! round (horizontal page)
            elif data.get("type") == "ready":
                player = game.take_seat(ws, data.get("player"))
                await ws.send_str(json.dumps({"type": "seat", "player": player}))  # None: two already play
            elif data.get("type") == "pick" and ws in game.seats:
                game.pick(data.get("split"))
            elif data.get("type") == "confirm" and ws in game.seats:
                game.confirm()
            elif data.get("type") == "again" and ws in game.seats:
                game.new_round()
            await broadcast(game)
    finally:
        game.sockets.discard(ws)
        game.leave_seat(ws)
        game.bite_held.pop(ws, None)
        if role:
            game.players[role].discard(ws)
            for name in ROLES[role]:  # put the leaving player's feet down
                game.legs[name]["lift"] = 0.0
            if role == "walk":  # and stop what their stick asked for
                game.drive["walk"] = "stop"
            elif role == "turn":
                game.drive["turn"] = None
            game.changed.set()
            print(f"A player left ({role})")
            await broadcast(game)
    return ws


async def api_colour(request):
    """The camera program sends the colour it sees here, as JSON: {"rgb": [r, g, b]} (0-255),
    or {"rgb": null} when it sees no colour. Send it as often as you like (at least every few seconds):
    the server only remembers it. The chameleon takes it when a player presses RECOGNIZE."""
    game = request.app["game"]
    try:
        rgb = (await request.json()).get("rgb")
        if rgb is not None and not (isinstance(rgb, list) and len(rgb) == 3):
            raise ValueError
        camera_was_on = game.camera_on()
        game.camera_colour(rgb)
    except (ValueError, TypeError, AttributeError):
        return web.json_response({"ok": False, "error": 'send JSON like {"rgb": [255, 0, 0]} or {"rgb": null}'},
                                 status=400)
    if not camera_was_on:
        await broadcast(game)  # the phones show that the camera is there, so RECOGNIZE can be used
    return web.json_response({"ok": True, "seen": game.seen, "colour": game.colour, "camouflaged": game.camouflaged})


# The pages are never cached, so a phone always gets the newest version after a reload.
NO_CACHE = {"Cache-Control": "no-cache"}


async def index(request):
    return web.FileResponse(STATIC / "index.html", headers=NO_CACHE)


def with_picture_versions(html):
    """Adds the time a picture last changed to its address: /img/coin.png -> /img/coin.png?v=1765614000.
    iPhones keep pictures in their memory even when told not to; a changed picture then has a new address,
    so the phone has to fetch it. The server ignores the ?v= part."""
    def versioned(match):
        file = STATIC / "img" / match.group(1)
        return f"{match.group(0)}?v={int(file.stat().st_mtime)}" if file.exists() else match.group(0)
    return re.sub(r"/img/([\w.-]+\.png)", versioned, html)


async def horizontal(request):
    html = with_picture_versions((STATIC / "horizontal.html").read_text(encoding="utf-8"))
    return web.Response(text=html, content_type="text/html", headers=NO_CACHE)


# These make /horizontal installable as an app on the phone's home screen (see README).
async def manifest(request):
    return web.FileResponse(STATIC / "manifest.webmanifest", headers={"Content-Type": "application/manifest+json"})


async def service_worker(request):
    # must come from the site root so it may control /horizontal; never cached, so phones get new versions
    return web.FileResponse(STATIC / "sw.js", headers={"Content-Type": "text/javascript", "Cache-Control": "no-cache"})


async def no_cache_files(request, response):
    """The pictures and icons are never cached either: when one changes (a new word on a button, say), phones
    show it after a reload. no-cache still lets a phone keep its copy; it only asks the laptop whether the
    file changed (that answer is tiny), so nothing is downloaded twice."""
    if request.path.startswith(("/img/", "/icons/")):
        response.headers["Cache-Control"] = "no-cache"


def make_app(game):
    """The web app: the phone pages on / and /horizontal, the game on /ws. Used by main() and the tests."""
    app = web.Application()
    app["game"] = game
    app.on_response_prepare.append(no_cache_files)
    game.on_change = lambda: broadcast(game)  # so the round timer can tell the phones
    app.router.add_get("/", index)
    app.router.add_post("/api/colour", api_colour)
    app.router.add_get("/horizontal", horizontal)
    app.router.add_get("/ws", websocket)
    app.router.add_get("/manifest.webmanifest", manifest)
    app.router.add_get("/sw.js", service_worker)
    app.router.add_static("/icons", STATIC / "icons")
    app.router.add_static("/img", STATIC / "img")  # the pictures of Kameleon GO!, cut from the UI pair's design
    return app


def local_ips():
    """All IPv4 addresses of this laptop; the one used for internet comes first."""
    ips = []
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("8.8.8.8", 80))
            ips.append(s.getsockname()[0])
        except OSError:
            pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if ip not in ips and not ip.startswith("127."):
                ips.append(ip)
    except OSError:
        pass
    return ips or ["127.0.0.1"]


def quiet_disconnects(loop, context):
    """Windows prints a long ConnectionResetError each time a phone closes the page: that is normal, hide it."""
    if isinstance(context.get("exception"), ConnectionResetError):
        return
    loop.default_exception_handler(context)


async def main():
    asyncio.get_running_loop().set_exception_handler(quiet_disconnects)
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    link = parser.add_mutually_exclusive_group(required=True)
    link.add_argument("--serial", metavar="PORT", help="USB serial port, e.g. COM5 or /dev/ttyUSB0")
    link.add_argument("--ble", nargs="?", const="", metavar="NAME", help="connect over Bluetooth (optionally part of the robot's name)")
    link.add_argument("--studio", nargs="?", const="http://127.0.0.1:8765", metavar="URL", help="drive the simulated Bittle in Bittle Studio")
    link.add_argument("--dry-run", action="store_true", help="no robot, print the commands")
    parser.add_argument("--camera", metavar="URL", action="append",
                        help="address of the ESP32 camera, e.g. http://192.168.236.211 "
                             "(default: this laptop's network, ending in .211)")
    parser.add_argument("--no-camera", action="store_true",
                        help="don't use the ESP32 camera (e.g. when webcam_to_leds.py --server sends the colour)")
    parser.add_argument("--port", type=int, default=8080, help="web server port (default 8080)")
    parser.add_argument("--legs", choices=sorted(LEG_STYLES), default="simple",
                        help="how the knees move: simple (default) or natural (experiment, see README)")
    parser.add_argument("--debug", action="store_true", help="print every command sent to the robot and its answers")
    args = parser.parse_args()
    global DEBUG
    DEBUG = args.debug

    if args.serial:
        robot = SerialRobot(args.serial)
    elif args.studio:
        robot = StudioRobot(args.studio)
    elif args.ble is not None:
        robot = BleRobot(args.ble)
    else:
        robot = DryRunRobot()

    game = Game(legs=args.legs)
    print(f"Leg movement: {args.legs}")
    if not args.no_camera:
        # one photo per RECOGNIZE (both players); one test photo now, so you see whether it's found.
        # Keep a reference to the task, so it isn't cleaned up before it's done.
        game.still_camera = StillCamera(args.camera or default_urls(local_ips()))
        game.camera_task = asyncio.create_task(game.still_camera.check())
    runner = web.AppRunner(make_app(game))
    await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", args.port).start()
    print(f"\nTest it on this laptop first:  http://localhost:{args.port}")
    print("Then open one of these on both phones (same WiFi as this laptop):")
    for ip in local_ips():
        print(f"    http://{ip}:{args.port}")
    print("If the first one shows something else, try the next. Use the one that says 'Bittle Duo'.")
    print("The game Kameleon GO! (landscape): add /horizontal to the address.\n")

    await robot_loop(game, robot)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
