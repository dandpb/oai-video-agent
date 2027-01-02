"""Replay a small artificial map and HUD without sending any system input."""

import unittest
from unittest.mock import Mock, patch

from PIL import Image, ImageDraw

import otclient_windows as game


class MapTests(unittest.TestCase):
    def test_viewports_and_exact_tile(self):
        for edge in [4, 29]:
            frame = Image.new("L", (900, 600), 100)
            draw = ImageDraw.Draw(frame)
            draw.rectangle((149, 33, 750, 474), outline=edge)
            draw.line((150, 474, 749, 474), fill=2)
            frame.paste(Image.effect_noise((600, 440), 55), (150, 34))
            box = game.viewport(frame)
            self.assertEqual(box, (150, 34, 40))
            for direction, (vx, vy) in game.VECTORS.items():
                after = frame.copy()
                after.paste(frame, (vx * 40, vy * 40))
                shift = game.tile_shift(frame, after, direction, box)
                self.assertEqual(shift["map_shift_px"], [vx * 40, vy * 40])
                partial = frame.copy()
                partial.paste(frame, (vx * 16, vy * 16))
                self.assertIsNone(game.tile_shift(frame, partial, direction, box))
                self.assertIsNone(game.tile_shift(frame, frame, direction, box))

    def test_bounds_never_reach_input(self):
        for count in (True, 0, -2, 13, 3.2):
            with self.assertRaises(ValueError):
                game.walk("up", count)
        with self.assertRaises(ValueError):
            game.walk("north", 1)

    def sequence(self, grab, guard, shift, count=3):
        clock = [0.0]
        press = Mock()

        def advance(dt):
            clock[0] += dt

        with (
            patch.object(game, "time") as tm,
            patch.object(game, "tile_shift", side_effect=shift),
        ):
            tm.monotonic.side_effect = lambda: clock[0]
            tm.sleep.side_effect = advance
            result = game.walk_frames(
                "left", count, object(), (1, 2, 3), grab, guard, press, None
            )
        return press.call_count, result

    def test_full_steps_in_one_call_and_no_retry_on_block(self):
        ok = {"movement_confirmed": True, "map_shift_px": [40, 0], "matches": 4}
        n, r = self.sequence(object, lambda: None, [None, ok, ok, ok])
        self.assertEqual((n, r["confirmed"], r["movement_confirmed"]), (3, 3, True))
        self.assertEqual(r["steps"][0]["ms"], 310)
        n, r = self.sequence(object, lambda: None, [ok] + [None] * 8)
        self.assertEqual((n, r["confirmed"], r["movement_confirmed"]), (2, 1, False))
        self.assertEqual(r["reason"], "unconfirmed")

    def test_interruption_during_animation_blocks_next_key(self):
        guard = Mock(side_effect=[None, None, RuntimeError("focus lost")])
        n, r = self.sequence(object, guard, [])
        self.assertEqual((n, r["confirmed"], r["reason"]), (1, 0, "focus lost"))


def hud():
    im = Image.new("RGB", (520, 300), "#404040")
    draw = ImageDraw.Draw(im)
    words = []

    def word(label, x, y, width):
        words.append({"label": label, "rect": [x, y, x + width, y + 14]})

    word("Battle", 300, 20, 49)
    word("List", 353, 20, 30)
    for y in (70, 110):
        word("Mountain", 308, y, 74)
        word("Troll", 390, y, 38)
        draw.rectangle((308, y + 18, 480, y + 24), fill="green", outline="black")
    draw.rectangle((310, 73, 402, 82), fill="#ff7777")
    word("Troll", 308, 158, 40)
    return im, words


class BattleTests(unittest.TestCase):
    def test_exact_name_header_health_and_red_state(self):
        im, words = hud()
        rows = game.battle_rows(im, words, "mountain troll")
        self.assertEqual(rows, [game.Row(368, 77, True), game.Row(368, 117, False)])
        self.assertEqual(game.pick(rows, "current"), rows[0])
        self.assertEqual(game.pick(rows, "next"), rows[1])
        self.assertEqual(game.pick(rows, "second"), rows[1])
        self.assertIsNone(game.pick(rows, "third"))
        self.assertEqual(game.battle_rows(im, words, "Troll"), [])
        self.assertEqual(game.battle_rows(im, words[2:], "Mountain Troll"), [])
        self.assertEqual(game.battle_rows(im, words, "Deer"), [])

    def evaluate(self, states, which="current"):
        click = Mock()
        with (
            patch.object(game, "read_battle", side_effect=states),
            patch.object(game, "loot_message", return_value=False),
            patch.object(game.time, "sleep"),
        ):
            result = game.target_row(
                "Mountain Troll", which, object, lambda: None, click
            )
        return click.call_count, result

    def test_target_needs_confirmation_and_click_is_not_repeated(self):
        row = game.Row(100, 120, False)
        target = game.Row(100, 120, True)
        n, r = self.evaluate([[row], [row], [target]])
        self.assertEqual((n, r["target_confirmed"]), (1, True))
        n, r = self.evaluate([[target]])
        self.assertEqual((n, r["reason"]), (0, "already_selected"))
        n, r = self.evaluate([[row], [row]] + [[]] * 5)
        self.assertEqual((n, r["target_confirmed"]), (1, False))
        n, r = self.evaluate([[row], [game.Row(100, 160, False)]])
        self.assertEqual((n, r["reason"]), (0, "list_changed"))

    def test_only_new_matching_loot_is_reported_separately(self):
        row = game.Row(100, 120, False)
        for previous in (True, False):
            click = Mock()
            with (
                patch.object(
                    game, "read_battle", side_effect=[[row], [row]] + [[]] * 5
                ),
                patch.object(game, "loot_message", side_effect=[True, previous] * 5),
                patch.object(game.time, "sleep"),
            ):
                result = game.target_row(
                    "Mountain Troll", "current", object, lambda: None, click
                )
            self.assertFalse(result["target_confirmed"])
            self.assertEqual(result.get("new_loot_message", False), not previous)
            click.assert_called_once()

    def test_next_never_toggles_last_selected_row(self):
        n, r = self.evaluate([[game.Row(100, 120, True)]], "next")
        self.assertEqual((n, r["reason"]), (0, "no_matching_row"))


class MonitorTests(unittest.TestCase):
    def test_only_catalogued_monsters_and_no_second_click(self):
        from otclient_battle import Battle

        battle = Battle({"wolf", "bear"})
        wolf = game.Row(100, 100, False, "wolf")
        bear = game.Row(100, 145, False, "bear")
        unknown = game.Row(100, 50, False, "unknown")
        with patch("otclient_battle.log"):
            self.assertIsNone(battle.choose([unknown]))
            self.assertIs(battle.choose([unknown, wolf, bear]), wolf)
            battle.pending = battle.previous
            self.assertIsNone(battle.choose([wolf, bear]))
            self.assertIsNone(battle.choose([game.Row(100, 100, True, "wolf"), bear]))
            self.assertIs(battle.choose([bear]), bear)

    def test_catalogue_only_reads_literal_attackable_entries(self):
        import tempfile
        from pathlib import Path

        from otclient_battle import catalogue

        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            for name, flag in (("Wolf", "true"), ("Other", "false")):
                (folder / (name + ".lua")).write_text(
                    f'local t = Game.createMonsterType("{name}")\n attackable = {flag},'
                )
            self.assertEqual(catalogue(folder), {"wolf"})
