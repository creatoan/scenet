# Shot types (normative)

How the camera's `shot` value determines the scale of a figure in the panel.

## The unit: head-heights

Figures are measured in **head-heights**, the standard figure-drawing unit. An adult is
conventionally about 7.5 heads tall. Every puppet declares `units_per_head` and a set of vertical
**landmarks** measured downward from `head_top`, so the compiler can reason about anatomy without
knowing anything about the artwork.

## Why not "60% of panel height"

A tempting shortcut is to define each shot as a fixed fraction of panel height. It is wrong, because
what a shot type actually names is **where the frame cuts the body** — the waist, the chest, the
shoulders. The fraction of the panel that a figure then occupies falls out of that crop, and differs
between a child and an adult, or between a standing and a seated pose. Encoding the fraction instead
of the crop line bakes in one body and one pose. [A figure in a pose](#a-figure-in-a-pose) says how
a pose moves the crop lines.

So a shot type is defined by two things: a **crop landmark**, and a **headroom** fraction — the empty
space above the head that stops the figure colliding with the top edge.

## Resolution

```
visible_height_native = landmark[crop].y - landmark[head_top].y
available_height      = panel_height * (1 - headroom - footroom)
scale                 = available_height / visible_height_native
```

`landmark[crop]` is the shot's crop landmark when the puppet declares it; a puppet that leaves it
out is cropped as [the next section](#a-landmark-the-puppet-leaves-out) says.

The scaled figure is then anchored so its crop line meets the bottom of the available area.
`footroom` is the shot's own, from the [table](#table): `0.0` unless the shot lists one. No key
sets it; a panel chooses it by choosing the shot.

This anchoring rule is right whenever the crop landmark sits at the **edge** of what the shot
frames -- feet at the bottom of a long shot, chin at the bottom of a big close-up. It goes wrong at
the one rung where the landmark sits **inside** the thing being framed: `extreme_close_up` crops at
`eyes`, and bottom-anchoring the eyes puts the whole eye region below the panel, framing forehead
and eyebrows instead. Headroom cannot fix this -- it shifts the figure down and shrinks it by
exactly the same amount, so the crop line stays pinned to `panel_height * (1 - footroom)`
regardless of headroom. Footroom is the only lever that moves a crop line up from the bottom edge,
which is why `extreme_close_up` is the one shot in the table that needs it despite showing no feet.

## A figure in a pose

A pose moves the head and the feet: somebody seated is shorter than they are standing, and
somebody bowing has their head lower. So a shot frames a figure **as the pose draws it**. In a pose
that moves only the arms, every length is the one the puppet declares.

1. **The crop lines are measured down from the top of the head as posed.** The head moves by as much
   as the centre of the face does from `standing_neutral`. A chest or a chin is as far below the
   head as when standing, so a `close_up` of somebody seated is a `close_up` of them standing.
2. **The floor is where the lowest part of the figure rests**, and it takes the place of the `feet`
   landmark. A part that reaches the `feet` line when the puppet stands, such as a leg, rests on the
   floor as it does then, its round cap just below. Any other part, a knee or a hand, rests on it
   by its lowest point. The floor is never above the chin. A puppet not drawn down to its feet, a
   bust, keeps the line it declares.
3. **`long_shot` and `full_shot` show the whole body**, from the floor to the top of the head, or of
   the back, hips or legs where a pose brings them higher. Headroom is above that point. A body
   longer than it is high is measured along its length, up to its standing height, so somebody lying
   down is the size they are standing. Raised arms and tails go into the headroom. They are kept in
   the panel, 0.01 of its height clear of the top, but never by drawing the figure smaller than
   standing. The round caps below the floor are kept in the same way, in the footroom of a
   `full_shot` and 0.01 clear of the bottom. In a cast, this is so of the first member.
4. **A closer shot is composed on the head, at its standing size.** It becomes the full shot only
   when its line leaves less than half a head of the body out, or less than half of what it leaves
   out standing, if that is smaller.
5. **Nobody floats.** Where the floor would be above the footroom, the figure is lowered onto it.
   Headroom is then a minimum. The footroom is the shot's own at a `long_shot`, a `full_shot`'s at
   every other, and more where the round caps need it, to be 0.01 of the panel's height clear of the
   bottom. In a cast, a figure sharing no ground goes no lower than its standing feet would be.

The *body* is every part on the joints from the root to the face, and from the root to a part that
reaches the `feet` line. Somebody on their hands is framed up to their soles, and somebody touching
their toes up to their back.

**Somebody seated on a chair has the same picture at `medium_full_shot` and at `full_shot`.** A
`medium_full_shot` cuts as far below the head as the knees are when standing. Somebody seated is
hardly taller than that, so there is next to nothing left to cut off, and both shots show all of
them. `cowboy_shot` is still closer. So down the ladder a figure never
gets smaller, in any pose, but two neighbouring shots can be the same.

Seated means seated on something. The floor is under the feet, not under the seat, and no chair is
drawn: draw one in the [setting](language/setting.md#setting), or crop above it.

## A landmark the puppet leaves out

A person declares every landmark, so a shot crops a person standing where the table says. A quadruped
declares only `head_top`, `eyes`, `chin` and `feet`, and any others it likes; it has no waist in
any sense a shot could use. A shot whose crop landmark the puppet leaves out crops it at the next
landmark it declares below, so the shot shows more of it, never less, and is still a crop line plus
a headroom in head heights. The
[landmark requirements](asset_contract.md#landmark-requirements) give the rule and the table.

Such a shot also takes its **headroom and footroom** from the tightest shot in the table that crops
at that landmark, not its own. A `medium_shot` of a dog cropped at its feet is framed as a
`full_shot`, 0.05 above and 0.04 below, because what it shows is a full shot: with the
`medium_shot`'s own 0.10 above and nothing below, its paws would run off the bottom edge, where the
shin's round cap continues past the `feet` landmark. The [angle](#angle) scales the borrowed
headroom as it scales a shot's own. So down the ladder a quadruped's scale never decreases, and at
every shot that crops it at its feet the panel's bottom edge cuts nothing off it, in every pose:
its floor is [where the pose rests](#a-figure-in-a-pose), so a rump lower than the paws is what
sits on it. The round caps of the legs of a puppet that stands are kept in only while they fit within the footroom,
0.04 of the panel at `full_shot`; a low angle draws the figure larger, and the caps with it, in the
same footroom. A puppet whose legs are thick for its height must keep that in mind: the
[landmark requirements](asset_contract.md#landmark-requirements) give Rex's numbers.

A lone figure at a shot that shows all of it, crop line at its feet, is also fitted across the
panel: wider than the panel -- a dog, or a person pointing in a narrow panel -- the camera retreats
until it fits, with a [`camera-retreated`](diagnostics.md#camera-retreated) note. At a tighter shot
a lone figure wider than the panel runs off the edges, which is what a close-up is.

## Table

A comic script may name these in French; see
[French scripts](../howto/write_a_comic_script.md#french-scripts) for the rung-by-rung table.

| `shot` | Crop landmark | Headroom | Footroom | Reads as |
|---|---|---|---|---|
| `long_shot` | `feet` | 0.28 | 0.10 | Figure small in its environment |
| `full_shot` | `feet` | 0.05 | 0.04 | Whole body, environment secondary |
| `medium_full_shot` | `knees` | 0.08 | — | The three-quarter shot |
| `cowboy_shot` | `mid_thigh` | 0.08 | — | Stance and confrontation |
| `medium_shot` | `waist` | 0.10 | — | The conversational default |
| `medium_close_up` | `chest` | 0.10 | — | Emphasis on the speaker |
| `close_up` | `shoulders` | 0.08 | — | Emotion; face dominates |
| `big_close_up` | `chin` | 0.05 | — | Intensity |
| `extreme_close_up` | `eyes` | 0.00 | 0.45 | Crops through the face deliberately |

**Every rung is named as the literature names it**, an *X shot* or an *X close-up*:
`medium_full_shot` and `cowboy_shot` were `medium_full` and `cowboy` until 0.14, the two rungs
without the word. The language once also took `wide`, an exact synonym for `long_shot`; two
names for one rung made a reader look for a difference that was not there, so it is gone. Each
old spelling is refused with a finding that names the one to write.

**`medium_full_shot` and `cowboy_shot` are not synonyms**, though they were briefly implemented
as though they were. Medium full — the three-quarter shot — cuts at the knees. The cowboy
or American shot cuts at mid-thigh, a framing that comes from 1930s Westerns needing the
holster in shot. Naming two shots and drawing one collapses a rung of the ladder, and
nothing about the output makes that visible.

**Footroom is space left below the crop line.** For the two shots that show feet, that space
reads as ground, and it is not decoration. The crop lands the `feet` *landmark* on the frame
edge, but the drawing continues past it: the ankle joint sits exactly on that landmark and the
shin is drawn as a round-capped stroke, so half its width falls below. Without footroom a long
shot clipped the feet by nine panel units — the one thing a long shot is defined by not doing.
It is also compositionally right on its own: a figure standing on the exact bottom edge reads
as falling out of the panel rather than standing on anything.

`extreme_close_up` uses footroom for a different reason: its crop landmark (`eyes`) is inside
the face rather than at its edge, and footroom is the only lever that moves a crop line up off
the bottom edge — see **Resolution**, above.

The table is **monotonic**: reading down it, the figure never gets smaller. That is what
makes it a ladder, and it is enforced by a test rather than left to inspection —
`long_shot` and `full_shot` crop at the same landmark, so only headroom separates them,
and having those two the wrong way round inverted the ladder at its widest end without
anything noticing.

**`long_shot` and `full_shot` crop at the same landmark**, so headroom and footroom are all
that separate them. Until the [setting layer](language/setting.md#setting) existed the gap between them
had to stay modest: with nothing behind the figure, air is just white, and a small figure alone on
a page reads as a full shot with a generous margin rather than as a long shot. Now the air is the
environment — which is what a long shot is *about* — so the gap is a real rung, and a long shot
frames the figure at roughly two thirds the size a full shot does. The environment may be masses or
a [supplied picture](language/setting.md#settingimage): the camera reads neither, so a shot
frames the cast the same in front of either.

## A figure wider than its panel

A shot sets the figure's size; it does not shrink a lone figure to fit the panel's width unless
the shot shows all of it (`long_shot` and `full_shot`, which crop at the feet). Below those, a
figure wider than the panel is framed tightly and runs off the edges, which is what a close-up
is. Its face is kept in as far as the panel allows. The face *as drawn* — its disc cut to the
silhouette's own left and right extent — is held inside the panel's usable width, inside its
margin, above the figure's own bounds and below only non-overlap. So an arm pointing far to one
side runs off the frame, and the head stays in it. Where that drawn width is itself wider than
the usable width, it cannot stay in: it is centred, its middle on the middle of the panel, and
runs off both edges by the same amount. Alice's face at `close_up` in a 420-wide panel spans
−8.57 to 428.57, and at `extreme_close_up` −221.2 to 641.2.

This holds for every body plan, and only decides anything where the figure cannot fit: a
figure whose silhouette fits inside the panel sits on its anchor as before, because a face
inside that silhouette is then inside the panel too.

## Figures on one ground line

[`ground_shared_with`](language/staging.md#staging) stands figures on one floor: their feet are
level, so a child comes up to a grown-up's chest. The camera is composed on one head, so the
line they stand on is placed to keep them all in the frame:

1. It hangs under the head of the group's **first member in cast order**, framed as
   [above](#resolution). The order the cast is written in decides, never the ids.
2. Where that would put the head top of the tallest member above the panel, the line is lowered
   until that head top is at the top edge. A first member who is seated counts as taller than they
   sit, so that who is written first changes little: as tall as the head of any other member, less
   what they are shorter than that member by when both stand. The largest of these counts, up to
   their own standing height.
3. The camera retreats until everyone shorter than the tallest is shown at least down to the line of
   the next closer shot: at a `medium_shot` to the chest, at a `cowboy_shot` to the waist, at a
   `medium_full_shot` to mid-thigh. From a `close_up` on, that is the chin, so even an
   `extreme_close_up`, which crops through a face on purpose, keeps a shorter figure's chin whole on
   a shared ground line. A puppet with no such line is shown to the nearest it declares above. If
   that needs a camera as far back as the full shot, the panel is the full shot. This limit takes one
   headroom at every shot tighter than a full shot, the largest of theirs -- a medium shot's, as the
   [angle](#angle) scales it -- so that a closer shot never draws the cast smaller.
4. Where the shot crops the first of the cast at the feet, it retreats until the ground line is
   no lower than the footroom, so that everybody's feet are in.

Each of these is a limit on the camera's one scale. It takes the tighter of them and of the
width the cast needs, in one retreat from the shot asked for, with a
[`camera-retreated`](diagnostics.md#camera-retreated) note. Heights are those of the
[poses](#a-figure-in-a-pose), so somebody seated beside somebody
standing has their soles on the same floor and their head lower. The line is lowered, too, where
the figures on it would [float](#a-figure-in-a-pose). Figures of one height are not
moved, and a figure that
shares no ground is framed alone, its head under the top of the panel. So at a `long_shot` or a
`full_shot`, one much taller than the first of the cast, as somebody standing after somebody seated is, has its
feet below the frame, and a
[`cropped-feet`](diagnostics.md#cropped-feet) note says so.

## A panel with nobody in it

A shot is a crop landmark on a head, so a panel with no cast -- an establishing shot of a place,
an insert on an object -- has nothing for a shot to crop. Its setting is drawn whole, the same at
every shot, and Panel Core records no camera. The shot still says what the panel is: a shot the
document writes opens the panel's description, `Long shot. A street at night, in the rain.`, and
one left to its default is not said.

## Angle

`angle` scales the shot's **headroom**, the air above the head. That is the cue a reader takes
from an angle, and it is one that survives being drawn flat:

| `angle` | Headroom | Effect |
|---|---|---|
| `low` | × 0.5 | Less air above the head: the figure looms; viewer looks up |
| `eye_level` | × 1.0 | The shot's own headroom (default) |
| `high` | × 1.6 | More air above: the figure is diminished; viewer looks down |

A tilted camera never leaves less than 0.02 of the panel height above the head, so a shot whose
own headroom is zero, such as `extreme_close_up`, still moves under an angle.

**Current limitation:** angle changes headroom only. It does not apply perspective projection or
foreshortening, because the compiler is orthographic, so an extreme angle reads as the figure
sitting higher or lower rather than as a change of viewpoint. This is a known gap, not an
oversight.
