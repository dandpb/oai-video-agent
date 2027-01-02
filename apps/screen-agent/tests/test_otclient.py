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
        self.assertLess(r["steps"][0]["ms"], 200)
        n, r = self.sequence(object, lambda: None, [ok] + [None] * 128)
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


class ContinuityTests(unittest.TestCase):
    def test_use_first_complete_frame_without_waiting_for_next_time_slot(self):
        clock = [0.0]
        initial, shifted = object(), object()

        def grab():
            return shifted if clock[0] >= 0.452 else initial

        with (
            patch.object(game, "time") as tm,
            patch.object(game, "tile_shift") as shift,
        ):
            shift.return_value = {
                "movement_confirmed": True,
                "map_shift_px": [40, 0],
                "matches": 4,
            }
            tm.monotonic.side_effect = lambda: clock[0]
            tm.sleep.side_effect = lambda dt: clock.__setitem__(0, clock[0] + dt)
            result = game.walk_frames(
                "left", 1, initial, (1, 2, 40), grab, lambda: None, Mock(), None
            )
        self.assertEqual(result["confirmed"], 1)
        self.assertLess(result["steps"][0]["ms"], 480)
        shift.assert_called_once()

    def test_unrelated_colour_below_text_is_not_a_health_bar(self):
        im, words = hud()
        draw = ImageDraw.Draw(im)
        draw.rectangle((308, 175, 480, 184), fill="black")
        draw.rectangle((351, 178, 370, 180), fill="green")
        self.assertEqual(game.battle_rows(im, words, "Troll"), [])

    def test_near_empty_health_bar_still_has_a_target(self):
        im, words = hud()
        draw = ImageDraw.Draw(im)
        draw.rectangle((308, 175, 480, 184), fill="black")
        draw.rectangle((309, 177, 310, 180), fill="red")
        self.assertEqual(len(game.battle_rows(im, words, "Troll")), 1)

    def test_no_reclick_on_one_missed_ocr_frame_or_while_selected(self):
        from otclient_battle import Battle

        b = Battle({"wolf"})
        rows = [game.Row(330, 100, False, "wolf")] * 5
        with patch("otclient_battle.log"):
            self.assertIsNotNone(b.choose(rows))
            b.pending = b.previous
            self.assertIsNone(b.choose([]))
            self.assertIsNone(b.choose(rows))
            self.assertIsNone(b.choose([game.Row(330, 100, True, "wolf")] + rows))

    def test_same_names_after_a_confirmed_selection_can_progress(self):
        from otclient_battle import Battle

        b = Battle({"wolf"})
        rows = [game.Row(330, 100, False, "wolf")] * 5
        with patch("otclient_battle.log"):
            b.choose(rows)
            b.record({"clicked": True, "target_confirmed": True})
            self.assertIsNone(b.choose(rows))
            self.assertIsNotNone(b.choose(rows))

    def test_repeated_frozen_frame_invalidates_stream(self):
        from otclient_battle import FrameHealth

        h = FrameHealth()
        frame = object()
        self.assertTrue(h.fresh(frame, 0))
        self.assertFalse(h.fresh(frame, 1))
        with self.assertRaisesRegex(RuntimeError, "stale"):
            h.fresh(frame, 4)
        self.assertTrue(h.fresh(object(), 5))

    def test_retry_once_after_timeout_and_guard_another_red_row(self):
        from otclient_battle import Battle

        b = Battle({"wolf"})
        wolf = game.Row(330, 100, False, "wolf")
        bear = game.Row(330, 140, True, "bear")
        failed = {"clicked": True, "target_confirmed": False}
        with (
            patch("otclient_battle.log"),
            patch("otclient_battle.time.monotonic", side_effect=[1, 1.2, 3, 3.2]),
        ):
            b.choose([wolf])
            b.record(failed)
            self.assertIsNone(b.choose([wolf]))
            self.assertIsNone(b.choose([wolf]))
            self.assertIs(b.choose([wolf]), wolf)
            b.record(failed)
            for _ in range(5):
                self.assertIsNone(b.choose([wolf]))
        click = Mock()
        reader = Mock(return_value=[wolf, bear])
        r = game.target_row(
            "wolf",
            "current",
            object,
            lambda: None,
            click,
            reader=reader,
            initial=(object(), [wolf]),
        )
        self.assertEqual(r["reason"], "selection_changed")
        click.assert_not_called()

    def test_monitor_reuses_first_scan_and_confirms_on_fresh_frame(self):
        wolf = game.Row(330, 100, False, "wolf")
        selected = game.Row(330, 100, True, "wolf")
        click = Mock()
        first, second, third = object(), object(), object()
        reader = Mock(side_effect=[[wolf], [selected]])
        with patch.object(game.time, "sleep"):
            r = game.target_row(
                "wolf",
                "current",
                iter([first, second, third]).__next__,
                lambda: None,
                click,
                reader=reader,
                initial=(first, [wolf]),
            )
        self.assertTrue(r["target_confirmed"])
        click.assert_called_once_with(wolf, second)
        self.assertEqual(reader.call_count, 2)

    def test_frozen_start_never_sends_an_arrow(self):
        import sys
        from contextlib import nullcontext
        from types import SimpleNamespace

        key = Mock()
        captured = object()
        stream = nullcontext(({"hwnd": 1}, lambda: captured, lambda: None))
        with (
            patch.dict(sys.modules, {"steer_windows": SimpleNamespace(hotkey=key)}),
            patch.object(game, "game", return_value=stream),
            patch.object(game, "viewport", return_value=(0, 0, 40)),
            patch.object(game, "fresh", return_value=None),
            patch.object(game, "step_frames", return_value=[]),
            self.assertRaisesRegex(RuntimeError, "fresh"),
        ):
            game.walk("right", 2, 1)
        key.assert_not_called()

    def test_supervisor_records_native_crash_code(self):
        import otclient_battle

        proc = Mock(pid=5, exitcode=-1073741819)
        proc.is_alive.return_value = False
        with (
            patch("multiprocessing.Process", return_value=proc),
            patch.object(otclient_battle, "log") as logger,
        ):
            self.assertEqual(otclient_battle.supervise(1, None, None), -1073741819)
        logger.assert_called_once_with(
            "exit", pid=5, code=-1073741819, win32_status="0xC0000005"
        )

    def test_foreground_display_request_always_released(self):
        from otclient_battle import display_request

        api = Mock(return_value=1)
        with self.assertRaisesRegex(RuntimeError, "stale"), display_request(api):
            raise RuntimeError("stale")
        self.assertEqual(
            [call.args[0] for call in api.call_args_list], [0x80000002, 0x80000000]
        )

    def test_adjacent_dark_border_is_one_map_but_separate_borders_are_ambiguous(self):
        im = Image.new("L", (900, 600), 100)
        draw = ImageDraw.Draw(im)
        draw.rectangle((149, 33, 750, 474), outline=4)
        draw.line((749, 33, 749, 474), fill=5)
        self.assertEqual(game.viewport(im), (150, 34, 40))
        draw.line((725, 33, 725, 474), fill=2)
        self.assertIsNone(game.viewport(im))

    def test_strip_positions_exclude_noise_and_recover_a_missing_label(self):
        im, words = hud()
        rows = game.battle_rows(im, words, "Mountain Troll")
        with patch.object(
            game, "read_labels", return_value=["Mountain Troll", "Mountain Troll"]
        ) as recover:
            actual = game.aligned_rows(im, (300, 34, 14), rows[1:])
        self.assertEqual([r.name for r in actual], ["mountain troll", "mountain troll"])
        self.assertTrue(actual[0].selected)
        self.assertFalse(actual[1].selected)
        self.assertEqual([r.y for r in actual], [76, 116])
        recover.assert_called_once()

    def test_split_ocr_token_requires_an_independent_read_of_the_label(self):
        im, _ = hud()
        rows = [game.Row(322, y, False, "w off") for y in (76, 116)]
        with patch.object(game, "read_labels", return_value=["Wolf", ""]) as recover:
            actual = game.aligned_rows(im, (300, 34, 14), rows)
        recover.assert_called_once()
        self.assertEqual([r.name for r in actual], ["wolf"])
        self.assertEqual(actual[0].y, 76)

    def test_reader_falls_back_to_wide_scan_and_does_not_reuse_old_names(self):
        import sys
        from types import SimpleNamespace
        from unittest.mock import AsyncMock

        im, words = hud()
        recognize = AsyncMock(side_effect=[[], words, [], []])
        reader = game.BattleReader()
        with patch.dict(
            sys.modules, {"steer_windows": SimpleNamespace(recognize=recognize)}
        ):
            self.assertEqual(len(reader(im, "Mountain Troll")), 2)
            self.assertIsNotNone(reader.region)
            self.assertEqual(reader(im, "Mountain Troll"), [])
            self.assertIsNone(reader.region)
        self.assertEqual(recognize.await_count, 4)
