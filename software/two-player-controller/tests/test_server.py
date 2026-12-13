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
    0: (-120, 120),                                                    # head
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
        self.assertIn("function guideSteps", page)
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
        self.assertFalse(self.game.head_used)
        self.assertEqual(self.game.command().split()[1], "8")  # no head in the command yet

    async def test_bite_together_sweeps_the_head(self):
        quick = [(0, 0.0), (-120, 0.1), (120, 0.2), (0, 0.3)]
        self.game.camouflaged = True
        with mock.patch.object(server, "HEAD_SPIN", quick), mock.patch.object(server, "BITE_COOLDOWN_S", 0.1):
            front, back = await self.join("front"), await self.join("back")
            await self.bite(front)
            await self.bite(back)
            self.assertTrue(self.game.spinning)
            self.assertEqual(self.game.pending, server.BITE_EXTRA_COMMANDS)
            self.assertEqual(self.game.command().split()[1], str(server.HEAD_JOINT))
            # pressing again during the sweep does not start a second one
            self.assertFalse(self.game.press_bite(object(), "front", True, self._noop))
            await asyncio.sleep(0.5)
            self.assertFalse(self.game.spinning)
            self.assertEqual(self.game.head, 0)
            self.assertEqual(self.game.command().split()[1:3], [str(server.HEAD_JOINT), "0"])

    async def test_partner_tapping_shortly_after_also_counts(self):
        self.game.camouflaged = True
        front, back = await self.join("front"), await self.join("back")
        await self.bite(front)
        await self.bite(front, pressed=False)  # a quick tap...
        await self.bite(back)                  # ...and the partner taps right after
        self.assertTrue(self.game.spinning)

    # ---------------- camera colour and camouflage ----------------
    async def camera(self, rgb):
        response = await self.client.post("/api/colour", json={"rgb": rgb})
        self.assertEqual(response.status, 200)
        return await response.json()

    async def test_bite_is_locked_until_camouflaged(self):
        front, back = await self.join("front"), await self.join("back")
        await self.bite(front)
        status = await self.bite(back)
        self.assertFalse(self.game.spinning)  # both pressed, but no colour from the camera yet
        self.assertEqual(status["camouflage"], {"done": False, "camera": False, "needed": True})

    async def recognize(self, ws):
        await ws.send_str(json.dumps({"type": "recognize"}))
        return await self.latest_status(ws)

    async def test_camera_colour_is_only_remembered_until_camouflage_is_tapped(self):
        front = await self.join("front")
        reply = await self.camera([255, 110.4, 300])
        self.assertEqual(reply["seen"], [255, 110, 255])  # rounded and kept within 0-255
        self.assertFalse(reply["camouflaged"])
        self.assertIsNone(self.game.colour)                # nobody tapped camouflage: LEDs unchanged
        self.assertEqual(self.game.pending, [])
        status = await self.recognize(front)               # a player taps camouflage
        self.assertTrue(self.game.camouflaged)
        self.assertEqual(self.game.pending, ["v 255 110 255"])
        self.assertEqual(status["colour"], [255, 110, 255])
        self.assertTrue(status["camouflage"]["done"])
        self.assertTrue(status["camouflage"]["camera"])

    async def test_camouflage_takes_the_newest_colour(self):
        front = await self.join("front")
        await self.camera([255, 0, 0])
        await self.recognize(front)
        await self.camera([0, 0, 255])                     # the chameleon walked onto blue
        self.assertTrue(self.game.camouflaged)             # stays camouflaged until tapped again
        self.assertEqual(self.game.colour, [255, 0, 0])
        await self.recognize(front)
        self.assertEqual(self.game.colour, [0, 0, 255])
        self.assertEqual(self.game.pending, ["v 0 0 255"])  # only the newest colour goes to the robot

    async def test_camouflage_without_a_camera_colour(self):
        front = await self.join("front")
        await front.send_str(json.dumps({"type": "recognize"}))
        reply = await asyncio.wait_for(front.receive_json(), timeout=2)
        self.assertEqual(reply["type"], "toast")            # no camera yet: nothing happens, the phone is told
        await self.latest_status(front)
        self.assertFalse(self.game.camouflaged)
        await self.camera(None)                            # the camera is on but sees no colour
        await self.recognize(front)
        self.assertFalse(self.game.camouflaged)
        self.assertIsNone(self.game.colour)
        with mock.patch.object(server, "CAMERA_TIMEOUT_S", 0.05):
            await self.camera([255, 0, 0])
            await asyncio.sleep(0.1)                       # the camera stopped sending
            await self.recognize(front)
            self.assertFalse(self.game.camouflaged)

    async def test_camera_rejects_wrong_input(self):
        for body in ({"rgb": [1, 2]}, {"rgb": "red"}, {"rgb": ["a", 0, 0]}, ["no", "dict"]):
            with self.subTest(body=body):
                response = await self.client.post("/api/colour", json=body)
                self.assertEqual(response.status, 400)
        response = await self.client.post("/api/colour", data="not json")
        self.assertEqual(response.status, 400)
        self.assertIsNone(self.game.seen)

    async def test_test_buttons_are_off_by_default(self):
        diag1 = await self.join("diag1")
        await diag1.send_str(json.dumps({"type": "colour", "rgb": [255, 0, 0]}))
        status = await self.latest_status(diag1)
        self.assertEqual(status["palette"], [])  # the phones hide the buttons
        self.assertIsNone(self.game.seen)        # and the server ignores them

    async def test_test_buttons_act_like_the_camera(self):
        self.game.colour_buttons = True
        diag1 = await self.join("diag1")
        await diag1.send_str(json.dumps({"type": "colour", "rgb": [0, 0, 255]}))
        status = await self.latest_status(diag1)
        self.assertEqual(status["palette"], server.CHAMELEON_COLOURS)
        self.assertTrue(status["camouflage"]["done"])      # like the camera plus a tap on camouflage
        self.assertEqual(self.game.colour, [0, 0, 255])
        await diag1.send_str(json.dumps({"type": "colour", "rgb": None}))
        await self.latest_status(diag1)
        self.assertFalse(self.game.camouflaged)             # "off" turns the colour off again
        self.assertEqual(self.game.pending, ["v off"])

    async def test_colour_buttons_need_a_role(self):
        self.game.colour_buttons = True
        ws = await self.client.ws_connect("/ws")
        await self.receive_status(ws)
        await ws.send_str(json.dumps({"type": "colour", "rgb": [255, 0, 0]}))
        await asyncio.sleep(0.2)  # no status comes back: phones without a role aren't sent updates
        self.assertIsNone(self.game.seen)
        await ws.close()

    async def test_both_pages_handle_the_colour(self):
        page = await (await self.client.get("/")).text()
        self.assertIn('id="colours"', page)
        self.assertIn("type:'colour'", page)
        self.assertIn("msg.palette", page)  # the test buttons come from the server, not a copy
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
        await a.send_str(json.dumps({"type": "pick", "split": "diagonal"}))
        status = await self.latest_status(c)  # phones without a seat or role also get updates
        self.assertEqual(status["round"]["seats"], [1, 2])
        self.assertEqual(status["round"]["picked"], "diagonal")
        await a.close()
        await asyncio.sleep(0.1)
        _, again = await self.press_start(wish=1)  # the seat is free again
        self.assertEqual(again, 1)

    async def test_pick_and_confirm_start_the_round(self):
        (a, _), = [await self.press_start()]
        await a.send_str(json.dumps({"type": "pick", "split": "diagonal"}))
        await a.send_str(json.dumps({"type": "confirm"}))
        status = await self.latest_status(a)
        self.assertEqual(status["round"]["picked"], "diagonal")
        self.assertIsNone(status["round"]["split"])  # one player alone can't start
        b, _ = await self.press_start()
        await b.send_str(json.dumps({"type": "confirm"}))  # either player may confirm
        status = await self.latest_status(b)
        self.assertEqual(status["round"]["split"], "diagonal")
        self.assertAlmostEqual(status["round"]["remaining"], server.GAME_S, delta=1)
        self.assertEqual(server.SPLITS["diagonal"], ["diag1", "diag2"])  # player 1 gets diag1, player 2 diag2

    async def test_time_up_ends_the_round_and_again_goes_back_to_the_menu(self):
        with mock.patch.object(server, "GAME_S", 0.2):
            a, _ = await self.press_start()
            b, _ = await self.press_start()
            await a.send_str(json.dumps({"type": "pick", "split": "front_back"}))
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
        await a.send_str(json.dumps({"type": "pick", "split": "left_right"}))
        await a.send_str(json.dumps({"type": "confirm"}))
        await self.latest_status(a)
        await a.close()
        await b.close()
        await asyncio.sleep(0.1)
        self.assertIsNone(self.game.split)
        self.assertEqual(self.game.seats, {})

    def test_test_colours_are_valid(self):
        for c in server.CHAMELEON_COLOURS:
            self.assertEqual(len(c["rgb"]), 3)
            self.assertTrue(all(0 <= v <= 255 for v in c["rgb"]))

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

    def test_head_sweep_uses_the_whole_range_and_ends_in_the_middle(self):
        end = server.HEAD_SPIN[-1][1]
        angles = [server.head_angle_at(end * i / 200) for i in range(201)]
        self.assertEqual(min(angles), server.HEAD_LIMITS[0])
        self.assertEqual(max(angles), server.HEAD_LIMITS[1])
        self.assertEqual(angles[0], 0)
        self.assertEqual(angles[-1], 0)

    def test_head_stays_within_its_servo_limits(self):
        game = server.Game()
        game.head_used = True
        for head in (-500, -120, 0, 120, 500):
            game.head = head
            angle = int(game.command().split()[2])
            low, high = SERVO_LIMITS[0]
            self.assertTrue(low <= angle <= high, f"{angle} outside {low}..{high}")


if __name__ == "__main__":
    unittest.main()
