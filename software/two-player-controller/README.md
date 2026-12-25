# Bittle Duo: two-player leg controller

Two people steer one Bittle, each controlling two legs from their own phone. The dog only walks if you work together.

```
phone (left legs) ──┐   WiFi   ┌── laptop: server.py ── USB or Bluetooth ──> Bittle
phone (right legs) ─┘          └── (merges both players and sends joint angles)
```

The robot's firmware stays as it is. The laptop sends standard OpenCat commands (`i` = move joints, `gb` = gyro balancing off).

## Setup (once)

1. Install Python 3.10 or newer.
2. In this folder, run:
   ```
   pip install -r requirements.txt
   ```

## Run

**Quickest (Windows):** switch on the Bittle and the ESP32 camera, then double-click `start.bat`. It runs `python server.py --ble`: Bluetooth to the Bittle, with the ESP32 camera built in. For the other ways to connect, use the commands below.

1. Switch the Bittle on and put it on the floor, standing.
2. Start the server on the laptop. Pick one way to connect:
   - **USB cable:** `python server.py --serial COM5`. Find the COM port in Arduino IDE or Device Manager.
   - **Bluetooth:** `python server.py --ble`. First close the Petoi app on your phone, because the robot accepts only one Bluetooth connection at a time. If several Bittles are nearby, add part of the name: `--ble Bittle12`.
   - **The simulated Bittle in Bittle Studio:** first start the Studio (`launchers/windows/Start Bittle Studio`), then run `python server.py --studio`. This turns the Studio's physics on and the 3D Bittle follows the phones. It's a safe way to practise before using the real robot. Press **Follow** above the 3D view so the camera keeps the dog in view. If you press **Reset** in the Studio, press **Run physics** again afterwards.
   - **No robot, just testing the page:** `python server.py --dry-run`
3. The server prints an address like `http://192.168.1.23:8080`. Open it on both phones. The phones need to be on the **same WiFi as the laptop**. The first time, Windows asks to let Python through the firewall. Click Allow.
4. Pick a split and take one role each:
   - **Left / right:** LEFT has both left legs and RIGHT has both right legs.
   - **Front / back:** FRONT has both front legs and BACK has both back legs.
   - **Diagonal** (the way a chameleon walks): DIAGONAL 1 has left front and right back, and DIAGONAL 2 has right front and left back.

> University WiFi (eduroam) often blocks devices from talking to each other. If the phones can't open the page, turn on the laptop's **mobile hotspot** and connect both phones to it.

## The phone page

The page is `static/index.html`. The UI pair designs it there. It has:

- **Role picker:** every split has a small dog drawing showing which legs each role gets, and a "1 playing" badge on roles someone already took. Which legs belong to a role comes from `ROLES` in `server.py`; the page only has the labels and colours.
- **Status pill:** green = connected and partner is here, yellow = waiting for partner, red = lost the laptop.
- **Pads:** a "foot down / foot lifted" label, a bar that shows how far the leg is swung, and the pad lights up green while the foot is lifted.
- **Vibration** when the foot lifts or touches down (Android; iPhones don't allow it).
- **Screen stays on** while you play, but only on `https://` or `localhost`. The phones open `http://<laptop IP>`, where browsers don't allow it, so the page shows a tip to set the screen timeout longer instead.
- **Landscape:** turn the phone sideways to get one pad per thumb with the dog in the middle.
- **RECOGNIZE:** when both players press it, the camera takes one photo and the chameleon takes its colour; the button and the back of the little dog show it (see [Camera colour and camouflage](#camera-colour-and-camouflage)).

## How to play

Each phone has two pads, one for each of your legs. You can use one thumb on each.

- **Hold a pad and slide sideways** to lift the foot (the dot turns green).
- **Slide up or down** to swing the leg forward or back.
- **Let go** to put the foot down. The leg stays where you left it.
- Moving a leg back while its foot is down pushes the dog forward.

A walking hint: Bittle walks by moving diagonal pairs of legs together. So the left front leg goes with the right back leg, and the right front leg goes with the left back leg. In the diagonal split, each player moves their own two legs together. In the other splits, you have to time your moves with your partner's. Call out the rhythm to each other.

The little dog at the top of the screen shows all four legs, including your partner's. **Reset legs** puts all four feet down in the middle.

## Kameleon GO! (`/horizontal`)

The game page, designed by the UI pair (screens from their sketch). Open `http://<laptop IP>:8080/horizontal` (or tap the link under the role picker) and hold the phone sideways. The server keeps both phones on the same screen:

1. **Start:** the chameleon sticks its tongue out now and then: the mouth opens a little at the front and the tongue slides out of it (`setStartTongue()`). Press **START**; the tongue sweeps to the next screen. The first phone becomes **player 1** (dark blue), the second **player 2** (light blue). A third phone is told that two players already play. Until the other player is there, you see *Waiting for partner*.
2. **Choose:** both phones show two green cards without a border, **EASY** and **HARD** (the picked one lifts a little). Either player taps one and the round starts right away on both phones (the page sends `pick` and then `confirm`). The legend on top of the board shows only your own player (*player 1* or *player 2*). Player 1 gets the first role of the mode, player 2 the second (`SPLITS` in `server.py`).
   - **EASY:** player 1 **walks** with a stick on the right rail: push it up to walk (`kwkF`), further up to trot (`ktrF`); let go and it springs back and the robot stands (`kup`). Player 2 **turns** with a sideways stick: left turns on the spot to the left (`kvtL`), right to the right (`kvtR`); let go and it springs back. Turning wins while the stick is held. These are the robot's own gaits (`EASY_WALK`, `EASY_TURN` in `server.py`); the leg sliders and ghosts are hidden.
   - **HARD:** each player moves two legs by hand (the diagonal split: player 1 left front and right back, player 2 right front and left back), following the ghost knobs (below).
   - During the round, the **EASY / HARD** toggle on the left of the play screen (two plates with upright words in a wide piece of the orange frame, `#framePanel`, in the material of BITE and the stopwatch; they start at picture x 56, because the camera island of an iPhone covers the screen up to x 51) switches both phones to the other mode. Switching stops the robot and puts all feet down first.
   - The top of BITE, the chameleon's head and the stopwatch are on one line (picture y 59); in EASY the walk stick starts there too, in HARD the leg names (with the sliders below them). Sideways, BITE (with its lamps) and the stopwatch stand in the free space next to the chameleon, and in EASY everything stands a little to the left (`--cham`), so there is air on the right; that differs per view (`data-view` on `#play`: `walk`, `turn`, `hard`). The stopwatch (`clock.png`) is a separate picture the page places, and the blue slider bars are drawn by the page (`.bar`, one look for all sliders), so measure from the page, not from the design.
3. **Play:** the picture is zoomed in so its orange frame reaches the edges of the screen (the leaves outside it may fall off). The start screen does the same: both have the class `zoom`, with the frame's size and centre in picture pixels (`--fw`, `--fh`, `--fx`, `--fy`). One slider per leg on the outer edges, on a solid dark-blue rail (painted into `play-bg.png`). Like a real slider, tapping the rail moves the knob there, and grabbing the knob lets it follow your finger without jumping. **Drag up** to swing the leg forward; the foot lifts while it goes up. **Drag down** to swing it back with the foot on the floor, which pushes the chameleon forward. Let go and the foot goes down. In the middle a top view of the chameleon shows all four legs live (each foot in the colour of the player who has it), and takes the camera colour. Top right a **timer** counts down from 5:00 (`GAME_S`). Everything else sits inside the frame: under BITE two lamps (*you* / *partner*, lit while that player holds BITE). There is no reset button on this page.

   **Walking guide (ghost knobs):** a see-through knob glides slowly up and down on every slider; keep your knob on it. The laptop sends one shared beat with the round (`guide` in its status), so the ghosts on both phones move together and in walking order: the diagonal legs go up together (left front with right back, then right front with left back), like a chameleon. A ghost glows while it goes up (foot lifted) and turns green while your knob is on it. Following the ghosts with both players makes the chameleon walk. Speed and pattern are at the top of `server.py`: `GUIDE_PERIOD_S` (seconds per step, higher is slower), `GUIDE_SWING`, `GUIDE_UP_SHARE` and `GUIDE_PHASE` (a slower walk with one foot up at a time is in the comment there). The drawing is `ghostAt()` in `static/horizontal.html`. No texts on the play screen.
4. **BITE** only works when the chameleon is **camouflaged** (**both players** tap the word *camouflage* on the chameleon, see below; until then the button is grey and shakes when pressed), and when **both players press together** (within `BITE_WINDOW_S`, or while the other is still holding). The drawn tongue shoots out of the snout and back (`TONGUE` in the page). On the robot the **tongue servo** shoots the tongue out and back: the server sends `y flick`, the tongue command of the firmware (`src/chameleonTongue.h`, servo on socket 14 = `TONGUE_JOINT` in `OpenCatEsp32.ino`). BITE never moves the head (joint 0).
5. **End:** when the time is up all feet go down and both phones show **END**. **again →** goes back to the choose screen. When both players leave, the next ones start fresh.

The look is the UI pair's design picture itself. Each screen is a piece cut from it (`static/img/`, served on `/img`): `start.png`, `choose.png`, `end.png` and `play-bg.png` (only the frame, the leaves and an even green with soft shadows along the frame; the stopwatch is `clock.png`, also drawn again 5 times larger). The buttons are painted out of those pictures and lie on top as real buttons, cut from the same picture: **START** (`start-btn.png`; the bottom of the tail curl, `tail-tip.png`, lies over it as in the design), the three cards (`card-1/2/3.png`), **BITE** (`coin.png`, grey while locked, drawn again 5 times larger so it is sharp) and **again →** (`again.png`). Pressed, they sink in and their shadow gets small (the page sets the `.down` class itself, because `:active` does not work on every phone), let go they spring back, and Android phones give a short buzz. START, the cards and again wait 0.16 s before the screen changes, so you see the press. A locked BITE shakes "not yet". Everything else that moves is drawn on top too: the slider knobs (`knob.png`, a smooth ball like the feet), the leg names (text, one word per line; a left leg always has the left slider and a right leg the right one), the timer, the tongue (on the start screen it shoots out of the front of the mouth with a sticky round tip) and the four legs. The chameleon's body (`cham.png`, drawn again in the shape of the design at 4 times the size, so it is sharp on a phone; the eyes and the shadow are in `cham-back.png`, because they do not take the camera colour) lies over legs the page draws itself, so they move with the sliders like the robot's legs: each foot moves straight up and down (`legPose()`, `LEG_STEP` picture pixels each way), slider up moves the foot forward towards the head, down backwards; the leg stretches from the shoulder to the foot. Front elbows point back and back knees forward. A lifted foot folds the leg a bit, gets bigger, glows and leaves its shadow on the ground. Right after you let go, the page ignores the server's older position for your own legs (`ownUntil`), so the foot really goes down. The feet are smooth balls (`ball1.png` / `ball2.png`, drawn again in the design's colours of player 1 and 2, with a see-through background); only a lifted foot has a shadow. In the game the body and legs take the camera colour: the page recolours only the green skin pixel by pixel, so light and shadow stay (`tintChameleon()`). Positions are in picture pixels in `PLAY`, `CARDS` and `START_MOUTH` in the page. The app icon in `static/icons/` is the icon from the same design. The pictures of the start and end screen (`start.png`, `end.png`, `start-btn.png`, `tail-tip.png`, `again.png`) are the same drawings enlarged 3 times with sharper edges; the page still places them in the original picture pixels. If the design changes, cut the pieces again at the same sizes, or update those numbers.

All texts on the game page are in English. The design had Dutch words in its pictures; they were replaced in the same style: *EINDE* became **END** (made from the letters of EINDE), *speler 1/2* became **player 1/2** (`choose.png`), *opnieuw →* became **again →** (from the letters of opnieuw, `again.png`) and *TONG* on the coin became **BITE** (`coin.png`), the name the server already uses. The game's name, Kameleon GO!, stays.

### Install it as an app on the phone

In the browser on a phone the page asks for **fullscreen** (no browser bars) and landscape at the first tap, and again at every tap while it is not fullscreen (after a reload, or after "back" left fullscreen). This works on Android (Chrome, Samsung Internet). iPhones don't allow it, in Safari nor in Chrome: there, install the page as an app (below) to hide the bars. With the bars, the picture still fits in the part you see (the page uses `dvh`, the visible height). The pages, pictures and icons are sent with `Cache-Control: no-cache`, so a reload always gets the newest version. iPhones still keep pictures in their memory, so the server also adds the time a picture last changed to its address in the page (`/img/coin.png?v=…`, `with_picture_versions()` in `server.py`): a changed picture gets a new address and the phone fetches it.

`/horizontal` can be put on the home screen as an app: chameleon icon, fullscreen, and (on Android) locked to landscape. The laptop server must still be running.

- **Android (Chrome):** Chrome only installs apps from secure sites, and the laptop is plain `http://`. So first open `chrome://flags`, search **Insecure origins treated as secure**, type the laptop address (e.g. `http://192.168.43.127:8080`, without `/horizontal`), set it to **Enabled** and tap **Relaunch**. Then open `/horizontal`, tap **⋮** > **Add to home screen** > **Install** (not "Create shortcut").
- **iPhone (Safari):** open `/horizontal`, tap **Share** > **Add to Home Screen**. iPhones can't lock the direction, so hold the phone sideways.

The app remembers the laptop address. If the laptop gets another address, delete the app and install it again.

## Camera colour and camouflage

The chameleon first has to blend in, and only then can it strike with its tongue:

```
ESP32 camera ──/capture (photo)──> server.py   (measures and keeps the newest camera colour)
phone: RECOGNIZE ──────────────────────────────> server.py ──"v r g b"──> Bittle LEDs
                                                     └──────────────────> phones: chameleon takes the colour, BITE unlocks
phone: BITE (both players) ────────────────────> server.py ──"y flick"──> Bittle tongue servo
```

When RECOGNIZE takes a colour, the Bittle first lies down (`krest`), then its LEDs take the colour. BITE only works while it rests. As soon as a player touches their controls again (easy mode: the walk stick on walk or trot, or the turn stick; hard mode: a leg slider that moves), it stands up and walks. BITE then locks and the LEDs turn off until the next RECOGNIZE. The colour waits `REST_S` after `krest`, because the Bittle misses commands while it lies down.

1. Switch on the XIAO ESP32-S3 camera (CameraWebServer with a fixed IP, see `hardware/xiao-camera-webserver`). The server has the camera built in, but only uses it when both players press RECOGNIZE: then it fetches ONE photo from `http://<hotspot network>.211/capture` (e.g. `192.168.236.211`) and measures the colour in the middle, the same way as `webcam_to_leds.py` (code in `esp32_camera.py`). In between, it takes no photos, so the camera stays cool. At start-up it takes one test photo and prints `Camera connected` when it finds the camera.
   - Camera at another address: `python server.py --ble --camera http://192.168.236.150`
   - The laptop webcam instead: `python server.py --ble --no-camera`, and next to it `python software/chameleon-photo/webcam_to_leds.py --server` (it sends the colour to `POST /api/colour`).
2. Point the camera at a colour, and **both players press RECOGNIZE** on their own phone (on the game page `/horizontal`: tap the word *camouflage* on the chameleon), within `RECOGNIZE_WINDOW_S` (5 s) of each other. The first one sees *Waiting for your partner*, the partner sees *press it too*. Then the camera takes the photo. The server sends `v r g b` to the Bittle, the chameleon on both phones takes the colour, and **BITE** unlocks.
3. Both press RECOGNIZE again to take a new colour. When the camera doesn't answer, the phones say *No colour from the camera*. With `--no-camera` and a camera program instead, RECOGNIZE takes the newest colour that program sent (and says *No colour* when it stopped sending for `CAMERA_TIMEOUT_S`).

A separate camera program only talks to the server, never to the Bittle itself: the server already holds the connection to the robot, and the robot can only listen to one program at a time. So don't give `webcam_to_leds.py` a `--port` too. Any other camera program works the same way, for example:

```python
import json, urllib.request
body = json.dumps({"rgb": [255, 0, 0]}).encode()
urllib.request.urlopen(urllib.request.Request("http://localhost:8080/api/colour", body, {"Content-Type": "application/json"}))
```

The `v` (LEDs) and `y` (tongue) commands need the chameleon firmware (`chameleonLed.h` and `chameleonTongue.h` in `software/arduino/OpenCatEsp32/src`); older firmware ignores them. Bittle Studio doesn't show the colour or the tongue yet.

## Tuning

All the numbers are at the top of `server.py`:

| Setting | What it does |
|---|---|
| `FRONT` / `BACK` `center`, `range` | Shoulder angle in the middle, and how far a full swing goes |
| `knee_slope` | How much the knee bends as the leg swings back, so the body stays level |
| `LIFT_DEGREES` | How high the stepping foot is lifted |
| `SEND_RATE_HZ` | How often the robot gets new angles. Lower it if the robot stutters over Bluetooth |
| `START_COMMANDS` | Sent once at the start. `gb` turns off gyro balancing |
| `NATURAL`, `EXTRA_LIFT` | Knee curves and lift for `--legs natural` (see below) |
| `TONGUE_COMMAND`, `TONGUE_S` | What BITE sends to the tongue servo (default `y flick`; the angles are in the firmware) and how long the drawn tongue is out |
| `REST_COMMAND`, `REST_S` | The posture the Bittle takes after RECOGNIZE, while BITE works (default `krest`), and how long it gets to lie down before the LEDs change |
| `IDLE_REST_S` | Nobody walks this long: the Bittle lies down (`krest`) so the servos don't give way, and gets up when a player walks again |
| `BITE_EXTRA_COMMANDS` | Sent when BITE starts (default a beep, `[]` for silence) |
| `BITE_WINDOW_S`, `BITE_COOLDOWN_S` | How close together the two presses must be, and the rest time after a sweep |
| `CAMERA_TIMEOUT_S` | A camera colour older than this counts as "no camera" |
| `RECOGNIZE_WINDOW_S` | How close together (seconds) both players must press RECOGNIZE |
| `BITE_NEEDS_CAMOUFLAGE` | `False` lets BITE work without RECOGNIZE first |
| `GAME_S`, `SPLITS` | Length of a Kameleon GO! round in seconds, and which roles player 1 and 2 get per choice |

The defaults come from Bittle's own walking gait in the OpenCat firmware. They haven't been tested on a real robot yet. If a leg moves the wrong way or too far, change these numbers first. Start with small moves. If the robot falls over and tries to stand back up on its own, that's the firmware's fall recovery.

## Natural leg movement (`--legs natural`, experiment)

By default (`--legs simple`) the knee (on the front legs: the elbow) moves a little in a straight line with the shoulder, and folds 35° when the foot is lifted.
With `--legs natural`, the knee follows curves based on Bittle's own walking gait (`wkF` in `software/arduino/src/InstinctBittleESP.h`):

- **Foot on the floor:** the knee is bent when the leg is at the front and straightens as the leg moves back, so the leg pushes the dog forward.
- **Foot lifted:** the knee folds most in the middle of the swing and reaches out again at the front to put the foot down.

For example: `python server.py --studio --legs natural`. The numbers are in `NATURAL` and `EXTRA_LIFT` in `server.py`.

In Bittle Studio, with a diagonal pattern, the dog walks forward with no lift (about 13 cm), a little lift (about 34 cm) and a full lift (about 29 cm), in 4 steps.
**Not tested on the real robot yet.** The lift is weaker than with `simple` (about 15 to 25° of extra fold instead of 35°), so check that the feet clear the floor before making it the default.

## Test

After changing the page or `server.py`, run the automatic test in this folder:

```
python -m unittest discover -s tests -v
```

It checks that the page loads, that every role can join and move only its own legs, that the server sends the roles to the page, and that both leg styles stay within the Bittle's servo limits. For the horizontal page it checks that the page and app files load, that BITE alone does nothing, that BITE together sends the tongue command (`y flick`) and never moves the head, and that BITE stays locked until RECOGNIZE takes a camera colour. It needs no robot. Then start `python server.py --dry-run` and check on a phone (or in a browser) that the pads move.

## Tested in Bittle Studio

The `--studio` connection was tested against the Studio's physics simulation. An earlier one-slider-per-side version walked the simulated Bittle about 40 to 47 cm forward in 10 to 16 seconds.

## Files

- `server.py`: the laptop server (web page, game logic, leg movement, robot connection)
- `static/index.html`: the phone page
- `static/horizontal.html`: Kameleon GO!, the landscape game page (start, choose, play with sliders and BITE, end)
- `static/manifest.webmanifest`, `static/sw.js`, `static/icons/`: make `/horizontal` installable as an app
- `tests/test_server.py`: the automatic test
- `requirements.txt`: Python packages
