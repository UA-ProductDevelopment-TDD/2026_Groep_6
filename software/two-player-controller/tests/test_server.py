"""Checks that the phone page and the server still work together.

Run from software/two-player-controller:
    python -m unittest discover -s tests -v
"""

import asyncio
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

from aiohttp.test_utils import TestClient, TestServer

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import server  # noqa: E402

# Servo limits of the Bittle legs, from angleLimit in software/arduino/src/OpenCat.h (BITTLE).
SERVO_LIMITS = {
    8: (-200, 80), 9: (-200, 80), 10: (-80, 200), 11: (-80, 200),     # shoulders
    12: (-80, 200), 13: (-80, 200), 14: (-80, 200), 15: (-80, 200),   # knees
}


class PageAndServerTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.game = server.Game()
        self.client = TestClient(TestServer(server.make_app(self.game)))
        await self.client.start_server()

    async def asyncTearDown(self):
        await self.client.close()

    async def receive_status(self, ws):
        msg = await asyncio.wait_for(ws.receive_json(), timeout=2)
        self.assertEqual(msg["type"], "status")
        return msg

    async def test_page_loads(self):
        response = await self.client.get("/")
        self.assertEqual(response.status, 200)
        self.assertIn("Bittle Duo", await response.text())

    async def test_roles_are_sent_right_after_connecting(self):
        # the role buttons on the page stay off until this first status arrives
        ws = await self.client.ws_connect("/ws")
        status = await self.receive_status(ws)
        self.assertEqual(status["roles"], server.ROLES)
        await ws.close()

    async def test_every_role_can_join_and_move_its_legs(self):
        for role, legs in server.ROLES.items():
            with self.subTest(role=role):
                self.game.reset()
                ws = await self.client.ws_connect("/ws")
                await self.receive_status(ws)  # the status sent on connect
                await ws.send_str(json.dumps({"type": "join", "role": role}))
                status = await self.receive_status(ws)
                self.assertEqual(status["roles"], server.ROLES)  # the page reads the legs from here
                self.assertEqual(status["players"][role], 1)
                for leg in legs:
                    await ws.send_str(json.dumps({"type": "leg", "leg": leg, "swing": 0.5, "lift": 1}))
                    status = await self.receive_status(ws)
                    self.assertEqual(status["legs"][leg], {"swing": 0.5, "lift": 1.0})
                # a leg that belongs to the partner is ignored
                other = next(leg for leg in server.LEGS if leg not in legs)
                await ws.send_str(json.dumps({"type": "leg", "leg": other, "swing": 1, "lift": 1}))
                status = await self.receive_status(ws)
                self.assertEqual(status["legs"][other], {"swing": 0.0, "lift": 0.0})
                await ws.close()

    async def test_horizontal_page_and_app_files_load(self):
        response = await self.client.get("/horizontal")
        self.assertEqual(response.status, 200)
        page = await response.text()
        self.assertIn("Kameleon GO!", page)
        for screen in ('id="start"', 'id="choose"', 'id="play"', 'id="end"', ">BITE<", "START</button>", ">END<"):
            self.assertIn(screen, page)
        self.assertIn('rel="manifest"', page)
        self.assertIn('class="ghost"', page)  # the walking guide: ghost knobs on the sliders
        self.assertIn("function ghostAt", page)  # the ghosts move to the laptop's shared beat
        self.assertIn("requestFullscreen", page)  # on a phone every tap asks for fullscreen until it is
        self.assertEqual(response.headers.get("Cache-Control"), "no-cache")
        self.assertRegex(page, r'src="/img/coin\.png\?v=\d+"')  # a changed picture gets a new address (iPhones)
        picture = await self.client.get("/img/coin.png?v=1")  # pictures too, so a changed button shows after a reload
        self.assertEqual(picture.status, 200)
        self.assertEqual(picture.headers.get("Cache-Control"), "no-cache")
        response = await self.client.get("/manifest.webmanifest")
        self.assertEqual(response.status, 200)
        manifest = json.loads(await response.text())
        self.assertEqual(manifest["start_url"], "/horizontal")
        for icon in manifest["icons"]:
            with self.subTest(icon=icon["src"]):
                response = await self.client.get(icon["src"])
                self.assertEqual(response.status, 200)
                self.assertEqual(response.content_type, "image/png")
        response = await self.client.get("/sw.js")
        self.assertEqual(response.status, 200)
        self.assertIn("javascript", response.content_type)

    async def test_status_sends_the_angles_the_robot_gets(self):
        # the horizontal page draws the legs from these, so it needs no copy of the formula
        self.game.legs["FL"] = {"swing": 0.5, "lift": 1.0}
        ws = await self.client.ws_connect("/ws")
        status = await self.receive_status(ws)
        for name, leg in self.game.legs.items():
            self.assertEqual(status["angles"][name], list(self.game.leg_angles(name, **leg)))
        await ws.close()

    async def latest_status(self, ws):
        """The newest status, skipping older ones that other players' moves sent to this phone too
        (and other messages, like a toast)."""
        status = None
        while status is None:
            msg = await asyncio.wait_for(ws.receive_json(), timeout=2)
            status = msg if msg["type"] == "status" else None
        while True:
            try:
                msg = await asyncio.wait_for(ws.receive_json(), timeout=0.1)
            except asyncio.TimeoutError:
                return status
            if msg["type"] == "status":
                status = msg

    async def join(self, role):
        ws = await self.client.ws_connect("/ws")
        await ws.send_str(json.dumps({"type": "join", "role": role}))
        await self.latest_status(ws)
        return ws

    async def bite(self, ws, pressed=True):
        await ws.send_str(json.dumps({"type": "bite", "pressed": pressed}))
        return await self.latest_status(ws)

    async def test_bite_alone_does_nothing(self):
        self.game.camouflaged = True
        front = await self.join("front")
        await self.join("back")
        status = await self.bite(front)
        self.assertEqual(status["bite"]["pressed"], ["front"])
        self.assertFalse(status["bite"]["active"])
        self.assertNotIn(server.TONGUE_COMMAND, self.game.pending)

    async def test_bite_together_shoots_the_tongue_not_the_head(self):
        self.game.camouflaged = True
        with mock.patch.object(server, "TONGUE_S", 0.2), mock.patch.object(server, "BITE_COOLDOWN_S", 0.1):
            front, back = await self.join("front"), await self.join("back")
            await self.bite(front)
            status = await self.bite(back)
            self.assertTrue(status["bite"]["active"])
            self.assertEqual(self.game.pending, server.BITE_EXTRA_COMMANDS + ["y flick"])  # the tongue servo command
            self.assertNotIn(" 0 ", " " + self.game.command() + " ")  # the head (joint 0) is never moved
            # pressing again while the tongue is out does not start a second one
            self.assertFalse(self.game.press_bite(object(), "front", True, self._noop))
            await asyncio.sleep(0.3)
            self.assertFalse(self.game.biting)
            self.assertEqual(self.game.pending[-1], server.TONGUE_IN)  # afterwards the tongue is sent back in

    async def test_recognize_rests_first_then_the_leds_change(self):
        class FakeRobot:
            sent = []

            async def connect(self):
                pass

            async def send(self, text):
                self.sent.append(text)

        robot = FakeRobot()
        self.enterContext(mock.patch.object(server, "REST_S", 0.1))
        loop_task = asyncio.create_task(server.robot_loop(self.game, robot))
        await asyncio.sleep(0.5)  # start commands and the starting stance
        self.game.camera_colour([255, 0, 0])
        self.assertEqual(await self.game.recognize(), [255, 0, 0])
        self.assertTrue(self.game.resting)
        self.assertTrue(self.game.camouflaged)  # BITE works while it rests
        await asyncio.sleep(0.3)
        loop_task.cancel()
        after = robot.sent[robot.sent.index(server.REST_COMMAND):]
        self.assertEqual(after[:2], [server.REST_COMMAND, "v 255 0 0"])  # lie down, then the colour
        self.assertEqual(after.count(server.REST_COMMAND), 1)

    async def test_bite_while_resting_moves_the_tongue_and_keeps_resting(self):
        self.game.resting = self.game.camouflaged = True
        front, back = await self.join("front"), await self.join("back")
        await self.bite(front)
        status = await self.bite(back)
        self.assertTrue(status["bite"]["active"])
        self.assertEqual(self.game.pending[-1], server.TONGUE_COMMAND)  # the tongue servo command goes out
        self.assertEqual(self.game.command(), server.REST_COMMAND)      # and the robot keeps lying down

    async def test_walking_stands_the_robot_up_and_locks_bite(self):
        # hard mode: a leg slider that moves stands the robot up; the same values again do not
        self.game.resting = self.game.camouflaged = True
        self.game.colour = [255, 0, 0]
        front = await self.join("front")
        leg = server.ROLES["front"][0]
        await front.send_str(json.dumps({"type": "leg", "leg": leg, **self.game.legs[leg]}))
        status = await self.latest_status(front)
        self.assertTrue(status["bite"]["resting"])
        self.assertEqual(self.game.command(), server.REST_COMMAND)
        await front.send_str(json.dumps({"type": "leg", "leg": leg, "swing": 0.5, "lift": 0.0}))
        status = await self.latest_status(front)
        self.assertFalse(status["bite"]["resting"])
        self.assertTrue(self.game.command().startswith("i "))
        self.assertFalse(status["camouflage"]["done"])  # BITE locked until the next RECOGNIZE...
        self.assertIsNone(status["colour"])             # ...and the LEDs turn off
        self.assertIn("v off", self.game.pending)
        # easy mode: the walk stick on "stop" keeps resting, walking or turning stands up
        self.game.split, self.game.resting = "easy", True
        walk, turn = await self.join("walk"), await self.join("turn")
        await walk.send_str(json.dumps({"type": "walk", "gait": "stop"}))
        await self.latest_status(walk)
        self.assertEqual(self.game.command(), server.REST_COMMAND)
        await walk.send_str(json.dumps({"type": "walk", "gait": "walk"}))
        await self.latest_status(walk)
        self.assertEqual(self.game.command(), server.EASY_WALK["walk"])
        self.game.resting = True
        await turn.send_str(json.dumps({"type": "turn", "dir": "left"}))
        await self.latest_status(turn)
        self.assertEqual(self.game.command(), server.EASY_TURN["left"])

    async def test_partner_tapping_shortly_after_also_counts(self):
        self.game.camouflaged = True
        front, back = await self.join("front"), await self.join("back")
        await self.bite(front)
        await self.bite(front, pressed=False)  # a quick tap...
        await self.bite(back)                  # ...and the partner taps right after
        self.assertTrue(self.game.biting)

    # ---------------- camera colour and RECOGNIZE ----------------
    async def camera(self, rgb):
        response = await self.client.post("/api/colour", json={"rgb": rgb})
        self.assertEqual(response.status, 200)
        return await response.json()

    async def recognize(self, ws):
        await ws.send_str(json.dumps({"type": "recognize"}))
        msgs = []
        while True:
            try:
                msgs.append(await asyncio.wait_for(ws.receive_json(), timeout=0.2))
            except asyncio.TimeoutError:
                return msgs

    async def test_bite_is_locked_until_recognize(self):
        front, back = await self.join("front"), await self.join("back")
        await self.camera([255, 0, 0])  # the camera sees a colour, but nobody pressed RECOGNIZE
        await self.bite(front)
        status = await self.bite(back)
        self.assertFalse(self.game.biting)
        self.assertEqual({k: status["camouflage"][k] for k in ("done", "camera", "needed")},
                         {"done": False, "camera": True, "needed": True})

    async def test_camera_colour_alone_changes_nothing(self):
        reply = await self.camera([255, 110.4, 300])
        self.assertEqual(reply["seen"], [255, 110, 255])  # rounded and kept within 0-255
        self.assertFalse(reply["camouflaged"])
        self.assertIsNone(self.game.colour)
        self.assertEqual(self.game.pending, [])

    async def recognize_both(self, first, second):
        await self.recognize(first)
        return await self.recognize(second)

    async def test_recognize_takes_the_camera_colour(self):
        front, back = await self.join("front"), await self.join("back")
        await self.camera([0, 0, 255])
        await self.camera([0, 200, 0])              # the camera now sees green
        msgs = await self.recognize_both(front, back)
        self.assertTrue(self.game.camouflaged)
        self.assertEqual(self.game.colour, [0, 200, 0])
        self.assertEqual(self.game.pending, ["v 0 200 0"])  # the LEDs on the Bittle
        status = [m for m in msgs if m["type"] == "status"][-1]
        self.assertEqual(status["colour"], [0, 200, 0])
        self.assertTrue(status["camouflage"]["done"])
        await self.camera([255, 0, 0])              # the camera sees something else...
        self.assertEqual(self.game.colour, [0, 200, 0])  # ...but the chameleon waits for the next RECOGNIZE
        await self.recognize_both(back, front)
        self.assertEqual(self.game.pending, ["v 255 0 0"])  # only the newest colour goes to the robot

    async def test_recognize_alone_waits_for_the_partner(self):
        front, back = await self.join("front"), await self.join("back")
        await self.camera([0, 200, 0])
        msgs = await self.recognize(front)
        self.assertIn("Waiting for your partner to press RECOGNIZE", [m.get("text") for m in msgs])
        partner = []
        while True:
            try:
                partner.append(await asyncio.wait_for(back.receive_json(), timeout=0.2))
            except asyncio.TimeoutError:
                break
        self.assertIn("Your partner pressed RECOGNIZE: press it too!", [m.get("text") for m in partner])
        self.assertEqual([m for m in msgs if m["type"] == "status"][-1]["camouflage"]["waiting"], ["front"])
        self.assertFalse(self.game.camouflaged)
        self.assertIsNone(self.game.colour)

    async def test_recognize_presses_too_far_apart(self):
        front, back = await self.join("front"), await self.join("back")
        await self.camera([0, 200, 0])
        await self.recognize(front)
        self.game.recognize_time["front"] -= server.RECOGNIZE_WINDOW_S + 1  # the partner was too late
        await self.recognize(back)
        self.assertFalse(self.game.camouflaged)

    async def test_recognize_takes_one_photo_from_the_esp32_camera(self):
        class FakeStillCamera:
            photos = 0

            def ready(self):
                return True

            async def still(self):
                FakeStillCamera.photos += 1
                return [10, 20, 230]

        self.game.still_camera = FakeStillCamera()
        front, back = await self.join("front"), await self.join("back")
        self.assertTrue(self.game.camera_on())  # RECOGNIZE is not grey, without taking a photo
        await self.recognize(front)
        self.assertEqual(FakeStillCamera.photos, 0)  # no photo until both pressed
        await self.recognize(back)
        self.assertEqual(FakeStillCamera.photos, 1)  # exactly one photo
        self.assertEqual(self.game.colour, [10, 20, 230])
        self.assertTrue(self.game.camouflaged)

    async def test_recognize_when_the_esp32_camera_is_away(self):
        class DeadCamera:
            def ready(self):
                return True

            async def still(self):
                raise OSError("not reachable")

        self.game.still_camera = DeadCamera()
        front, back = await self.join("front"), await self.join("back")
        await self.recognize(front)
        msgs = await self.recognize(back)
        self.assertIn("No colour from the camera", [m.get("text") for m in msgs])
        self.assertFalse(self.game.camouflaged)

    async def test_recognize_without_camera(self):
        front, back = await self.join("front"), await self.join("back")
        await self.recognize(front)
        msgs = await self.recognize(back)
        self.assertIn("toast", [m["type"] for m in msgs])  # the phone says there is no camera colour
        self.assertFalse(self.game.camouflaged)
        self.assertEqual(self.game.pending, [])

    async def test_recognize_with_an_old_camera_colour(self):
        front = await self.join("front")
        await self.camera([255, 0, 0])
        self.game.seen_at -= server.CAMERA_TIMEOUT_S + 1  # the camera program stopped
        await self.recognize_both(front, await self.join("back"))
        self.assertFalse(self.game.camouflaged)

    async def test_recognize_needs_a_role(self):
        await self.camera([255, 0, 0])
        ws = await self.client.ws_connect("/ws")
        await self.receive_status(ws)
        await ws.send_str(json.dumps({"type": "recognize"}))
        await asyncio.sleep(0.2)
        self.assertIsNone(self.game.colour)
        await ws.close()

    async def test_camera_rejects_wrong_input(self):
        for body in ({"rgb": [1, 2]}, {"rgb": "red"}, {"rgb": ["a", 0, 0]}, ["no", "dict"]):
            with self.subTest(body=body):
                response = await self.client.post("/api/colour", json=body)
                self.assertEqual(response.status, 400)
        response = await self.client.post("/api/colour", data="not json")
        self.assertEqual(response.status, 400)
        self.assertIsNone(self.game.seen)

    async def test_both_pages_have_recognize_and_no_colour_dots(self):
        for path in ("/", "/horizontal"):
            with self.subTest(page=path):
                page = await (await self.client.get(path)).text()
                button = 'id="recognize"' if path == "/" else 'id="camoBtn"'  # game page: "camouflage"
                self.assertIn(button, page)
                self.assertIn("type:'recognize'", page)
                self.assertNotIn("swatch", page)
                self.assertNotIn("palette", page)
        horizontal = await (await self.client.get("/horizontal")).text()
        self.assertIn("msg.colour", horizontal)      # the game page has no test buttons, but shows the colour
        self.assertNotIn('id="colours"', horizontal)
        self.assertIn("msg.camouflage", horizontal)  # BITE shows when it is locked
        self.assertIn('id="camoBtn"', horizontal)    # and "camouflage" on the chameleon is a button
        self.assertIn("type:'recognize'", horizontal)
        self.assertIn("drawTongue", horizontal)      # and the drawn tongue shoots out on a bite

    # ---------------- Kameleon GO! rounds (horizontal page) ----------------
    async def press_start(self, wish=None):
        ws = await self.client.ws_connect("/ws")
        await self.receive_status(ws)
        await ws.send_str(json.dumps({"type": "ready", "player": wish}))
        seat = await asyncio.wait_for(ws.receive_json(), timeout=2)
        self.assertEqual(seat["type"], "seat")
        await self.latest_status(ws)
        return ws, seat["player"]

    async def test_start_gives_seats_1_and_2_then_full(self):
        (a, n1), (b, n2), (c, n3) = await self.press_start(), await self.press_start(), await self.press_start()
        self.assertEqual((n1, n2, n3), (1, 2, None))
        await a.send_str(json.dumps({"type": "pick", "split": "hard"}))
        status = await self.latest_status(c)  # phones without a seat or role also get updates
        self.assertEqual(status["round"]["seats"], [1, 2])
        self.assertEqual(status["round"]["picked"], "hard")
        await a.close()
        await asyncio.sleep(0.1)
        _, again = await self.press_start(wish=1)  # the seat is free again
        self.assertEqual(again, 1)

    async def test_pick_and_confirm_start_the_round(self):
        (a, _), = [await self.press_start()]
        await a.send_str(json.dumps({"type": "pick", "split": "hard"}))
        await a.send_str(json.dumps({"type": "confirm"}))
        status = await self.latest_status(a)
        self.assertEqual(status["round"]["picked"], "hard")
        self.assertIsNone(status["round"]["split"])  # one player alone can't start
        b, _ = await self.press_start()
        await b.send_str(json.dumps({"type": "confirm"}))  # either player may confirm
        status = await self.latest_status(b)
        self.assertEqual(status["round"]["split"], "hard")
        self.assertAlmostEqual(status["round"]["remaining"], server.GAME_S, delta=1)
        self.assertEqual(server.SPLITS["hard"], ["diag1", "diag2"])  # player 1 gets diag1, player 2 diag2

    async def test_easy_mode_walk_and_turn_sticks_send_gaits(self):
        a, _ = await self.press_start()
        b, _ = await self.press_start()
        await a.send_str(json.dumps({"type": "pick", "split": "easy"}))
        await a.send_str(json.dumps({"type": "confirm"}))
        await self.latest_status(a)
        self.assertEqual(server.SPLITS["easy"], ["walk", "turn"])  # player 1 walks, player 2 turns
        await a.send_str(json.dumps({"type": "join", "role": "walk"}))
        await b.send_str(json.dumps({"type": "join", "role": "turn"}))
        await self.latest_status(a)
        await self.latest_status(b)
        self.assertEqual(self.game.command(), "kup")  # sticks at rest: stand
        await b.send_str(json.dumps({"type": "walk", "gait": "trot"}))  # the turner can't walk
        await a.send_str(json.dumps({"type": "walk", "gait": "walk"}))
        await self.latest_status(a)
        self.assertEqual(self.game.command(), "kwkF")
        await b.send_str(json.dumps({"type": "turn", "dir": "left"}))
        status = await self.latest_status(b)
        self.assertEqual(self.game.command(), "kvtL")  # turning wins while the stick is held
        self.assertEqual(status["round"]["drive"], {"walk": "walk", "turn": "left"})
        await b.send_str(json.dumps({"type": "turn", "dir": None}))
        await self.latest_status(b)
        await a.send_str(json.dumps({"type": "walk", "gait": "trot"}))
        await self.latest_status(a)
        self.assertEqual(self.game.command(), "ktrF")

    async def test_mode_toggle_switches_both_phones_and_stops_the_robot(self):
        a, _ = await self.press_start()
        b, _ = await self.press_start()
        await a.send_str(json.dumps({"type": "pick", "split": "easy"}))
        await a.send_str(json.dumps({"type": "confirm"}))
        await self.latest_status(a)
        self.game.drive["walk"] = "trot"
        await b.send_str(json.dumps({"type": "mode", "mode": "hard"}))
        status = await self.latest_status(a)
        self.assertEqual(status["round"]["split"], "hard")
        self.assertEqual(self.game.drive, {"walk": "stop", "turn": None})
        self.assertTrue(self.game.command().startswith("i "))  # hard: the legs again
        await a.send_str(json.dumps({"type": "mode", "mode": "easy"}))
        status = await self.latest_status(b)
        self.assertEqual(status["round"]["split"], "easy")
        self.assertEqual(self.game.command(), "kup")

    async def test_walking_guide_beat_is_shared_and_starts_with_the_round(self):
        a, _ = await self.press_start()
        b, _ = await self.press_start()
        status = await self.latest_status(a)
        self.assertIsNone(status["guide"]["start"])  # no round yet: no ghosts
        await a.send_str(json.dumps({"type": "pick", "split": "hard"}))
        await a.send_str(json.dumps({"type": "confirm"}))
        status_a, status_b = await self.latest_status(a), await self.latest_status(b)
        guide = status_a["guide"]
        self.assertEqual(guide["start"], status_b["guide"]["start"])  # both phones get the same beat
        self.assertAlmostEqual(guide["now"] - guide["start"], 0, delta=1)
        self.assertEqual(guide["period"], server.GUIDE_PERIOD_S)
        self.assertEqual(set(guide["phase"]), set(server.LEGS))
        # diagonal partners step together, the two pairs half a beat apart (a chameleon's walk)
        self.assertEqual(guide["phase"]["FL"], guide["phase"]["BR"])
        self.assertEqual(guide["phase"]["FR"], guide["phase"]["BL"])
        self.assertAlmostEqual(abs(guide["phase"]["FL"] - guide["phase"]["FR"]), 0.5)

    async def test_time_up_ends_the_round_and_again_goes_back_to_the_menu(self):
        with mock.patch.object(server, "GAME_S", 0.2):
            a, _ = await self.press_start()
            b, _ = await self.press_start()
            await a.send_str(json.dumps({"type": "pick", "split": "hard"}))
            await a.send_str(json.dumps({"type": "confirm"}))
            await self.latest_status(a)
            self.game.legs["FL"] = {"swing": 1.0, "lift": 1.0}
            await asyncio.sleep(0.3)
            status = await self.latest_status(b)  # the timer told the phones by itself
            self.assertTrue(status["round"]["over"])
            self.assertEqual(self.game.legs["FL"], {"swing": 0.0, "lift": 0.0})  # all feet down
            await b.send_str(json.dumps({"type": "again"}))
            status = await self.latest_status(a)
            self.assertFalse(status["round"]["over"])
            self.assertIsNone(status["round"]["split"])
            self.assertIsNone(status["round"]["picked"])

    async def test_everyone_leaving_resets_the_round(self):
        a, _ = await self.press_start()
        b, _ = await self.press_start()
        await a.send_str(json.dumps({"type": "pick", "split": "easy"}))
        await a.send_str(json.dumps({"type": "confirm"}))
        await self.latest_status(a)
        await a.close()
        await b.close()
        await asyncio.sleep(0.1)
        self.assertIsNone(self.game.split)
        self.assertEqual(self.game.seats, {})

    @staticmethod
    async def _noop():
        pass


class LegAnglesTest(unittest.TestCase):
    def test_angles_stay_within_servo_limits(self):
        steps = [i / 10 for i in range(-10, 11)]
        for style in server.LEG_STYLES:
            game = server.Game(legs=style)
            for swing in steps:
                for lift in (0, 0.3, 0.5, 1):
                    for name in server.LEGS:
                        game.legs[name] = {"swing": swing, "lift": lift}
                    parts = game.command().split()
                    self.assertEqual(parts[0], "i")
                    for joint, angle in zip(parts[1::2], parts[2::2]):
                        low, high = SERVO_LIMITS[int(joint)]
                        with self.subTest(style=style, swing=swing, lift=lift, joint=joint):
                            self.assertTrue(low <= int(angle) <= high, f"{angle} outside {low}..{high}")

    def test_lifting_folds_the_knee(self):
        for style, leg_angles in server.LEG_STYLES.items():
            for name in server.LEGS:
                for swing in (-1, 0, 1):
                    with self.subTest(style=style, leg=name, swing=swing):
                        _, knee_down = leg_angles(name, swing, 0)
                        _, knee_up = leg_angles(name, swing, 1)
                        self.assertLess(knee_up, knee_down)

    def test_default_is_simple(self):
        self.assertIs(server.Game().leg_angles, server.leg_angles)

    def test_the_head_is_not_in_the_leg_command(self):
        joints = server.Game().command().split()[1::2]
        self.assertNotIn("0", joints)


class BleSendTest(unittest.IsolatedAsyncioTestCase):
    """BleRobot only remembers joint angles the robot confirmed (no Bluetooth needed: packets are faked)."""

    def make_robot(self, results):
        robot = server.BleRobot("")
        robot.chunk = 20
        robot.last_angles = {}
        robot.sent = []

        async def fake_packet(text):
            robot.sent.append(text)
            return results.pop(0)

        robot._send_packet = fake_packet
        return robot

    async def test_unchanged_joints_are_skipped(self):
        robot = self.make_robot([True, True])
        await robot.send("i 8 10 9 20")
        await robot.send("i 8 10 9 25")
        self.assertEqual(robot.sent, ["i 8 10 9 20", "i 9 25"])

    async def test_lost_packet_is_sent_again(self):
        robot = self.make_robot([False, True])
        await robot.send("i 8 10 9 20")  # the robot never got this one
        await robot.send("i 8 10 9 20")  # same angles: must be sent again
        self.assertEqual(robot.sent, ["i 8 10 9 20", "i 8 10 9 20"])

    async def test_packets_stay_within_20_bytes(self):
        robot = self.make_robot([True] * 10)
        await robot.send("i 8 -100 9 -100 10 100 11 100 12 100 13 100 14 100 15 100")
        self.assertTrue(all(len(p) + 1 <= 20 for p in robot.sent), robot.sent)
        self.assertEqual(len(robot.last_angles), 8)


class IdleRestTest(unittest.TestCase):
    def test_nobody_walks_for_a_while_then_rest_until_someone_walks(self):
        game = server.Game()
        game.idle_check(100.0)  # the count starts
        game.idle_check(100.0 + server.IDLE_REST_S - 0.1)
        self.assertTrue(game.command().startswith("i "))
        game.idle_check(100.0 + server.IDLE_REST_S)
        self.assertEqual(game.command(), server.REST_COMMAND)  # nobody walked: lie down
        game.touch(moving=True)                               # a leg slider moves
        self.assertTrue(game.command().startswith("i "))
        game.idle_check(200.0)                                # the count starts again from here
        self.assertTrue(game.command().startswith("i "))

    def test_easy_mode_walking_is_not_idle(self):
        game = server.Game()
        game.split = "easy"
        game.drive["walk"] = "walk"  # the walk stick is held: the robot walks by itself
        game.idle_check(100.0)
        game.idle_check(100.0 + 3 * server.IDLE_REST_S)
        self.assertEqual(game.command(), server.EASY_WALK["walk"])
        game.drive["walk"] = "stop"
        game.touch(moving=False)  # stick back on stop: the count starts now
        game.idle_check(200.0)
        game.idle_check(200.0 + server.IDLE_REST_S)
        self.assertEqual(game.command(), server.REST_COMMAND)


class TongueInTest(unittest.IsolatedAsyncioTestCase):
    async def test_tongue_goes_in_when_the_second_player_joins(self):
        game = server.Game()
        first, second = object(), object()
        game.take_seat(first)
        self.assertNotIn(server.TONGUE_IN, game.pending)  # one player: not yet
        game.take_seat(first)                             # pressing START again changes nothing
        self.assertNotIn(server.TONGUE_IN, game.pending)
        game.take_seat(second)
        self.assertEqual(game.pending, [server.TONGUE_IN])  # both players: tongue in, once
        game.take_seat(second)
        self.assertEqual(game.pending, [server.TONGUE_IN])


if __name__ == "__main__":
    unittest.main()
