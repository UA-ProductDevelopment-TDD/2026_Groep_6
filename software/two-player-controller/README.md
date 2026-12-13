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
- **Chameleon colour:** the back of the little dog takes the colour the camera found (see [Camera colour and camouflage](#camera-colour-and-camouflage)).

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
2. **Choose:** both phones show **FRONT / BACK**, **LEFT / RIGHT** and **DIAGONAL**, with the legs of each player coloured. Either player taps one and the round starts right away on both phones (the page sends `pick` and then `confirm`); there is no extra button or text under the board. The legend on top of the board shows only your own player (*player 1* or *player 2*): the page covers the legend in `choose.png` with wood from the same board and moves your half to the middle (`#legendMine`). Speler 1 gets the first half (front, left or diagonal 1), player 2 the second (`SPLITS` in `server.py`).
3. **Play:** the picture is zoomed in so its orange frame reaches the edges of the screen (the leaves outside it may fall off). The start screen does the same: both have the class `zoom`, with the frame's size and centre in picture pixels (`--fw`, `--fh`, `--fx`, `--fy`). One slider per leg on the outer edges, on a solid dark-blue rail (painted into `play-bg.png`). Like a real slider, tapping the rail moves the knob there, and grabbing the knob lets it follow your finger without jumping. **Drag up** to swing the leg forward; the foot lifts while it goes up. **Drag down** to swing it back with the foot on the floor, which pushes the chameleon forward. Let go and the foot goes down. In the middle a top view of the chameleon shows all four legs live (each foot in the colour of the player who has it), and takes the camera colour. Top right a **timer** counts down from 5:00 (`GAME_S`). Everything else sits inside the frame: under BITE two lamps (*you* / *partner*, lit while that player holds BITE). There is no reset button on this page.

   **Walking guide (ghost knobs):** a see-through, breathing knob on a slider shows where to move it next. Per player: first leg up, second leg up, then both down (that pushes the chameleon forward). As soon as a slider reaches its ghost, the next step appears and the phone buzzes. Each player follows their own steps, so nobody waits for the partner. Speler 1 starts with their first leg, player 2 with the leg diagonal to it (when they have it), and every other round the other leg goes first, so the chameleon walks straight. The guide is always on and has no texts; it is only on the phone (`GUIDE_FORWARD`, `GUIDE_BACK` and `guideSteps()` in `static/horizontal.html`). It is the idea of the ghost guide on `main`'s old horizontal page, made for one slider per leg. Nothing else: no texts on the play screen.
4. **BITE** only works when the chameleon is **camouflaged** (tap the word *camouflage* on the chameleon, see below; until then the button is grey and shakes when pressed), and when **both players press together** (within `BITE_WINDOW_S`, or while the other is still holding). The drawn tongue shoots out of the snout and back (`TONGUE` in the page). On the robot the head servo sweeps through its whole range for now, as a test before the real tongue servo is connected.
5. **End:** when the time is up all feet go down and both phones show **END**. **again →** goes back to the choose screen. When both players leave, the next ones start fresh.

The look is the UI pair's design picture itself. Each screen is a piece cut from it (`static/img/`, served on `/img`): `start.png`, `choose.png`, `end.png` and `play-bg.png` (the play screen with the leg names, slider knobs and timer digits painted out). The buttons are painted out of those pictures and lie on top as real buttons, cut from the same picture: **START** (`start-btn.png`; the bottom of the tail curl, `tail-tip.png`, lies over it as in the design), the three cards (`card-1/2/3.png`), **BITE** (`coin.png`, grey while locked) and **again →** (`again.png`). Pressed, they sink in and their shadow gets small (the page sets the `.down` class itself, because `:active` does not work on every phone), let go they spring back, and Android phones give a short buzz. START, the cards and again wait 0.16 s before the screen changes, so you see the press. A locked BITE shakes "not yet". Everything else that moves is drawn on top too: the slider knobs (`knob.png`), the leg names (made from the words `w-left`, `w-right`, `w-front`, `w-back`), the timer, the tongue (on the start screen it shoots out of the front of the mouth with a sticky round tip) and the four legs. The chameleon's body (`cham.png`, the background, legs and feet made see-through) lies over legs the page draws itself, so they move with the sliders like the robot's legs: each foot moves straight up and down (`legPose()`, `LEG_STEP` picture pixels each way), slider up moves the foot forward towards the head, down backwards; the leg stretches from the shoulder to the foot. Front elbows point back and back knees forward. A lifted foot folds the leg a bit, gets bigger, glows and leaves its shadow on the ground. Right after you let go, the page ignores the server's older position for your own legs (`ownUntil`), so the foot really goes down. The feet are the balls of the design (`ball1.png` / `ball2.png`, the colours of player 1 and 2). In the game the body and legs take the camera colour: the page recolours only the green skin pixel by pixel, so light and shadow stay (`tintChameleon()`). Positions are in picture pixels in `PLAY`, `CARDS` and `START_MOUTH` in the page. The app icon in `static/icons/` is the icon from the same design. If the design changes, cut the pieces again at the same sizes, or update those numbers.

All texts on the game page are in English. The design had Dutch words in its pictures; they were replaced in the same style: *EINDE* became **END** (made from the letters of EINDE), *speler 1/2* became **player 1/2** (`choose.png`), *opnieuw →* became **again →** (from the letters of opnieuw, `again.png`) and *TONG* on the coin became **BITE** (`coin.png`), the name the server already uses. The game's name, Kameleon GO!, stays.

A full 360° head turn isn't possible: a normal servo can't spin round, and the firmware limits the Bittle's head to -120..+120° (`angleLimit` in `software/arduino/src/OpenCat.h`). In Bittle Studio the 3D head stops at ±90°, the limit of the 3D model.
The head only joins the `i` command after the first bite, so nothing changes for players on the portrait page.

### Install it as an app on the phone

In the browser on a phone the page asks for **fullscreen** (no browser bars) and landscape at the first tap, and again at every tap while it is not fullscreen (after a reload, or after "back" left fullscreen). This works on Android (Chrome, Samsung Internet). iPhones don't allow it, in Safari nor in Chrome: there, install the page as an app (below) to hide the bars. With the bars, the picture still fits in the part you see (the page uses `dvh`, the visible height). The pages, pictures and icons are sent with `Cache-Control: no-cache`, so a reload always gets the newest version. iPhones still keep pictures in their memory, so the server also adds the time a picture last changed to its address in the page (`/img/coin.png?v=…`, `with_picture_versions()` in `server.py`): a changed picture gets a new address and the phone fetches it.

`/horizontal` can be put on the home screen as an app: chameleon icon, fullscreen, and (on Android) locked to landscape. The laptop server must still be running.

- **Android (Chrome):** Chrome only installs apps from secure sites, and the laptop is plain `http://`. So first open `chrome://flags`, search **Insecure origins treated as secure**, type the laptop address (e.g. `http://192.168.43.127:8080`, without `/horizontal`), set it to **Enabled** and tap **Relaunch**. Then open `/horizontal`, tap **⋮** > **Add to home screen** > **Install** (not "Create shortcut").
- **iPhone (Safari):** open `/horizontal`, tap **Share** > **Add to Home Screen**. iPhones can't lock the direction, so hold the phone sideways.

The app remembers the laptop address. If the laptop gets another address, delete the app and install it again.

## Camera colour and camouflage

The chameleon first has to blend in, and only then can it strike with its tongue:

```
camera program ──POST /api/colour──> server.py ──"v r g b"──> Bittle LEDs
                                         └──────────────────> phones: chameleon takes the colour, BITE unlocks
```

1. A camera program sends the colour it sees to the server, as often as it likes:
   `POST http://<laptop>:8080/api/colour` with JSON `{"rgb": [255, 0, 0]}`, or `{"rgb": null}` when it sees no colour.
2. The server only remembers that colour. A player **taps the word "camouflage"** on the chameleon's belly in the play screen (like RECOGNIZE on `main`; the page sends `recognize`). Then the chameleon is **camouflaged**: the server sends `v r g b` to the Bittle, the chameleon on both phones takes the colour, and **BITE** unlocks. Until then the word breathes a light ring; afterwards it keeps a calm ring in the new colour.
3. Tapping again takes the newest camera colour. When the camera sent nothing in the last `CAMERA_TIMEOUT_S` (5 seconds), nothing changes: the server answers with a `toast` and the word shakes "not yet".

The camera program runs separately and only talks to the server, never to the Bittle itself: the server already holds the connection to the robot, and the robot can only listen to one program at a time. Which camera is used doesn't matter to the server. For now the software pair tests with a laptop webcam (`webcam_to_leds.py` on their branch); the real camera is ordered. Sending a colour from Python, for example:

```python
import json, urllib.request
body = json.dumps({"rgb": [255, 0, 0]}).encode()
urllib.request.urlopen(urllib.request.Request("http://localhost:8080/api/colour", body, {"Content-Type": "application/json"}))
```

**Without a camera:** start the server with `--colour-buttons` (e.g. `python server.py --dry-run --colour-buttons`). The portrait page (`/`) then shows a row of test colours (the rainbow circle for any colour, ✕ for none). Tapping one acts as if the camera saw it and camouflage was tapped at once (✕ makes the chameleon green again and locks BITE). The list is `CHAMELEON_COLOURS` in `server.py`. The game page (`/horizontal`) has no test colours, so its play screen stays like the design; to test it without a camera, send a colour from the laptop and then tap *camouflage* within 5 seconds, for example in PowerShell: `Invoke-RestMethod -Method Post -Uri http://localhost:8080/api/colour -ContentType application/json -Body '{"rgb":[255,0,0]}'`.

The `v` command needs the chameleon LED firmware (`chameleonLed.h`, on the software pair's branch until it is merged); older firmware ignores it. Bittle Studio doesn't show the colour yet.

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
| `HEAD_JOINT`, `HEAD_SPIN` | Which servo BITE sweeps (0 = head; later the tongue servo) and the sweep as (angle, seconds) points. Use smaller angles to test carefully first |
| `BITE_EXTRA_COMMANDS` | Sent when BITE starts (default a beep, `[]` for silence) |
| `BITE_WINDOW_S`, `BITE_COOLDOWN_S` | How close together the two presses must be, and the rest time after a sweep |
| `CAMERA_TIMEOUT_S` | How long a camera colour stays usable for *camouflage* after the camera sent it |
| `BITE_NEEDS_CAMOUFLAGE` | `False` lets BITE work without a camera colour, like before |
| `GAME_S`, `SPLITS` | Length of a Kameleon GO! round in seconds, and which roles player 1 and 2 get per choice |
| `CHAMELEON_COLOURS` | The test colours shown with `--colour-buttons` |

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

It checks that the page loads, that every role can join and move only its own legs, that the server sends the roles to the page, and that both leg styles stay within the Bittle's servo limits. For the horizontal page it checks that the page and app files load, that BITE alone does nothing, that BITE together sweeps the head through its whole range and back to 0, and that the head stays within its servo limits. It needs no robot. Then start `python server.py --dry-run` and check on a phone (or in a browser) that the pads move.

## Tested in Bittle Studio

The `--studio` connection was tested against the Studio's physics simulation. An earlier one-slider-per-side version walked the simulated Bittle about 40 to 47 cm forward in 10 to 16 seconds.

## Files

- `server.py`: the laptop server (web page, game logic, leg movement, robot connection)
- `static/index.html`: the phone page
- `static/horizontal.html`: Kameleon GO!, the landscape game page (start, choose, play with sliders and BITE, end)
- `static/manifest.webmanifest`, `static/sw.js`, `static/icons/`: make `/horizontal` installable as an app
- `tests/test_server.py`: the automatic test
- `requirements.txt`: Python packages
