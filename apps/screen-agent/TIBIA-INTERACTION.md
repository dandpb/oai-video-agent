# Tibia interaction notes

Reusable guidance for the next agent interacting with Tibia:

- **Movement:** For a requested count of 2–12 steps in one direction, call `otclient_walk` once. It sends one extended arrow at a time. For a single step use `otclient_step`. Check the resulting screen before issuing the next step; do not assume continuous movement or a multi-step command succeeded.
- **Mountain Troll combat:** Use `otclient_attack` with the exact name `Mountain Troll`. It selects by **left-clicking the creature name in the Battle List on the right**. Do not use keyboard movement to target it.
- **Verify before reporting:** Confirm the target/combat state or visible damage on screen before claiming an attack succeeded. An issued click or the user's report alone is not screen confirmation.
- **Separate evidence sources:** Attribute claims precisely: say what the user observed versus what the current screen/tool confirms. If the screen does not establish an outcome, state that it remains unverified.

## Voice and visual checks

Use Windows Pi mode with the visible game focused. Ask “Ande cinco passos para a esquerda”. Each completed step requires aligned map patches in the requested direction. The counted command checks for a full tile in the 15 by 11 map. The first unconfirmed step stops the sequence. Read `confirmed`, `sent_count`, `reason` and `steps` in the tool result. A key already sent cannot be recalled. Hold Esc, change focus or say “pare” to interrupt a sequence. The voice interrupt needs the input transcript to arrive. With the speaker guard enabled, wait for the agent to finish speaking or use Esc.

For “Ataque o Mountain Troll”, use `which=current`. A matching red name is already selected, so another click could cancel the attack. For “o próximo”, use `next`. Use an ordinal such as `second` only when requested. Check the exact name, the life bar underneath and the target position in a second frame. A click requires a visible, uncovered row. A white hover highlight, an empty row or a disappearing monster does not prove selection. `target_confirmed` reports a red target label. A new matching loot notification is separate evidence and cannot identify the attacker.

## Continuous Battle List monitoring

Start this separately only when continuous selection is wanted. From the repository root in PowerShell, use the numeric HWND from `just agent windows` and an absolute path to the local Canary monster folder.

```powershell
just agent battle <HWND> "<absolute-path-to-monster-folder>"
```

This foreground-only helper uses the English Battle List on the right and only literal names in attackable Canary monster definitions. It reads Lua files as text. It never runs them. Keep the list visible and do not use another targeting controller at the same time. The helper waits when the window loses focus, resumes when it returns, and exits when the client closes or you hold Esc in the game. No API session is needed. The helper only selects targets. Game settings determine whether the character follows a target. No pathfinding or looting is performed.

OCR can miss clipped names, other UI themes or names outside the scanned area. Rows with identical names have no stable creature ID. The monitor skips unknown names and waits for evidence of a change before attempting the same list again.

## Verification

Run `just check` for controlled movement, stale frames, duplicate targets, interruption, blocked steps and voice tool dispatch. For a supervised game check, pick an open straight stretch, request two steps, then check for two separate map shifts. Try a blocked direction and expect no repeated key. With a visible monster, compare the Battle List before and after one request. Confirm the red label separately from any damage or loot. Keep recordings and game screenshots local.
