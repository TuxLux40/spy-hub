# Design notes

Primary reference: the author's Flipper Zero “Opsat” asset pack
(Momentum asset pack + launcher, not published), especially its
CodePen-based reference CSS/HTML and screenshot.

The CodePen CSS is by Karl Saunders (Mobius1),
https://codepen.io/Mobius1/pen/qqJwbY, kept there as a layout and
colour reference. Compiled palette:

| Role         | Hex       |
|--------------|-----------|
| LCD ground   | `#91a568` |
| Ink          | `#0b1500` |
| Shade        | `#768851` |
| Highlight    | `#d0ed99` |
| Page         | `#000000` |

Implemented without Ubisoft or game assets:

1. **Olive-khaki monochrome.** Light LCD, near-black olive ink, no night-vision green.
2. **LCD dot grid.** 10 px cross grid (`rgba(50,50,50,0.45)`), originally over the whole device including the left arrow tip.
3. **Thick, dark frames** (5–6 px) with a slight radius (6 px) and boxed rows.
4. **Inverted tab.** The active tab is an ink box on LCD type, like GOALS / NOTES / DATA.
5. **Four square slots on the left** as instruments in the reference (LIGHT, SOUND, ALARM, UPLINK).
6. **Two wide bottom buttons** in the original reference (MAIN MENU / BACK TO GAME). Those buttons were later removed from the live UI to give the main content more room.
7. **Device silhouette** on a black ground, with a bevelled left arrow edge (later dropped from the live chrome so the grid can scroll cleanly).
8. **Fonts as in the reference.** Ghost Clan Condensed for titles, tabs and buttons; C&C Red Alert (`cnc.ttf` from the CodePen reference, shipped here as CncRedAlert) for LCD body text. Pixelify Sans (SIL OFL 1.1) only as a fallback, especially for ß, which `cnc.ttf` lacks. Ghost Clan and `cnc.ttf` are personal-use faces in this private repo — do not publish them to a public remote.

Goal rows follow the reference screen: a round status dot and a framed box. No game content, no Third Echelon marks, no imported game fonts.

## v2

- The instrument slots became navigation. Canonical labels (stable from 2.0.11):
  DASHBOARD, ARSENAL, DOSSIERS, ASSISTANT, SETTINGS — see NAMING.md.
  The active slot is inverted like the active tab.
- Tabs are contextual per slot.
- Forms, the editor, dialogs and the input line use the same 3–5 px ink frames.
- Graph: ink on olive, shapes per type (person filled circle, organisation square,
  lead diamond, source triangle, media frame, open links dashed).
  Typed relations are solid with an arrow and label; wikilinks are dashed.

## v3: Contrast

- Dedicated file `css/opsat-contrast.css`, loaded last.
- Ink `#0b1500` at full opacity, secondary text `#2a3a0c`. No outline shadows.
- Backgrounds: frame `#9fb476`, panel `#bccd93`, boxes `#d3e1ad`, inputs/graph `#e6f1c8`. Inverted: `#e3f0c0` on ink.
- The dot grid sits only behind the content and is very faint (7 % ink).
- C&C Red Alert has a pixel grid of 78/1000 em, about 12.8 px per em. Labels use 12.8 px (1×), body text 19.2 px (1.5×, sharp on 2× displays).
- Contrast (WCAG): ink on panel 10.96:1, on boxes 13.50:1, on frames 8.26:1. Secondary text at least 5.42:1. Inverted 15.60:1.

## v4: Android CLASSIC follows the same CSS

The Android theme OPSAT CLASSIC (v0.4.3) implements this CSS as its own component set
(`ui/hud/Lcd.kt`), not as a recolour of CHAOS THEORY: black page, olive LCD device with a
pointed left edge when unfolded, 4 px ink frame with 6 px radius, 3 px bordered controls with
4 px radius, inverted active tab, goal rows (round dot + bordered box), segmented meters,
wide bordered bottom buttons (MAIN MENU | BACK), chunky scrollbar, 10 px LCD cross-grid on top,
Ghost Clan for titles/tabs/buttons and C&C Red Alert for LCD text. Graph shapes per type as in v2.
