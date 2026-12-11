# Editing tools

The tools sit beside the timeline on the Edit stage, with zoom and the render button after them. They flow to fill their panel, as many to a row as it holds: in the workspace's column they wrap, and dragged by its tab to dock over or under the timeline as a strip, the panel lays the tools, the zoom and the render button in one row and gives the timeline the width. Choose one, then press or drag a clip. The tool chosen is drawn lit, and decides what a press on a clip does: move the playhead, split the clip, or begin a drag that changes it.

Each works by mouse, by touch and by keyboard. The four drags that change a clip -- trim, slip, slide and dual roller -- keep following the pointer after it leaves the clip, and a drag the browser takes back (to scroll, say) leaves the clips as they were. A tool that cannot act where it was pressed says why, rather than doing nothing.

An edit that moves the picture moves the project's captions, and the words of its transcript, with it; they are saved with the timeline. [Words follow the picture](editing-by-text.md#words-follow-the-picture) says what each tool does to them.

The captions and the words in the Text lane under the clips are the tools' subjects as well: a press on a caption or a word with a tool does to it what the tool does to a clip. [The timeline's lanes](lanes.md#text) says what each tool does there.

## Keys

| Key | What it does, whichever tool is chosen |
| --- | --- |
| 1 to 7 | choose a tool, in the order they are laid out; Tab, then Enter or Space, reaches each as a button too |
| A and D | a short drag to the left or the right with the chosen tool, on the clip under the playhead: a tenth of a second, and with Shift a second |
| Delete or Backspace | with [Move](#move) chosen, remove the clip under the playhead |
| S | split the clip under the playhead (see [Cut](#cut)) |
| Ctrl+Z, or Cmd+Z on a Mac | take back the last edit ([Undo](editing-by-text.md#undo)); **Undo** at the end of the line under the rail does the same |
| ← and → | move the playhead 5 seconds back or on; with Shift, a tenth of a second |
| Home and End | move the playhead to the start or the end |
| Space | play or pause, unless the keyboard has just moved to a button |

None of these is taken while you type in a field, a menu or the text of a template.

A and D act on the clip the playhead is on, and leave the playhead on what they changed, so pressing again goes on with the same clip or the same cut. Presses one after another on one clip with one tool are taken back by one undo. With Time or Cut chosen they change nothing and say which tools they work with; at the end of what a tool allows they say so. The captions and words in the Text lane are edited by pointer.

## The pictures

`./al recipes` takes each picture below from the running app (`website/e2e/screens-tools.spec.js`), so they show the tools as they behave. Each starts from the same project of demo media:

| Clip | What it plays |
| --- | --- |
| `demo-bars.mp4` | seconds 0.5 to 2 of the colour bars, which are 3 seconds long |
| `alfred` | a title, 1 second long |
| `demo-testcard.mp4` | seconds 0.5 to 2 of the test card, whose counter shows the second of the file |

The panels either side of the viewer and the timeline are closed, and the timeline is zoomed in three steps, so that each clip has room to show its label: its name, then its in-point and out-point in its file. The test makes the edit by mouse, checks the clips came out as described, and saves the page.

## Time

`|`, the *time selector*, chosen when the editor opens. It moves the playhead to where you press on a clip, and the viewer shows that frame.

- **Mouse:** click a clip at the point you want.
- **Touch:** tap it. A swipe across the timeline scrolls it and leaves the playhead where it was: only a press that stays put moves it.
- **Keys:** ← and →, Home and End move the playhead with any tool chosen; Shift with ← or → moves it a tenth of a second.

![The time tool chosen, the playhead half way along the test card](assets/screens/tools/time.png)

*Time chosen and the test card pressed half way along: the playhead at 3.25 seconds, and the viewer on that frame of the card.*

## Trim

`[ ]`. It drags a clip's end: the clip gets longer or shorter, its out-point moves with it, and the clips after it move along. A media clip stops at the end of its file.

- **Mouse:** press the clip near its end and drag left or right.
- **Touch:** the same drag, with a finger.
- **Keys:** D moves the end of the clip under the playhead later, A earlier. A template clip's length can be typed as well, as its *Duration* beside the viewer.

![The trim tool chosen, the colour bars' end dragged in to 1.75 seconds](assets/screens/tools/trim.png)

*Trim chosen and the bars' end dragged a quarter of a second in: they now play 0.5 to 1.75 of their file, and the title and the test card have moved up behind them.*

## Move

The two arrows. It drags a clip to another place in the order; the timeline closes up behind it. A clip dragged off the timeline and let go is removed.

- **Mouse:** drag the clip and let go where it should go.
- **Touch:** the same drag, with a finger.
- **Keys:** A moves the clip under the playhead one place earlier, D one later, and the playhead goes with it. Delete or Backspace removes it.

![The move tool chosen, the test card dragged to the front](assets/screens/tools/move.png)

*Move chosen and the test card dragged from the end to the front: test card, bars, title.*

## Cut

The scissors. It splits a clip in two where you press, and puts the playhead at the cut, on the second half. Either half can then be trimmed, moved or deleted on its own. A media clip becomes two windows onto its file that meet; the second half of a template carries on its animation from the cut, rather than starting it again.

- **Mouse:** click the clip where it should split.
- **Touch:** tap it there.
- **Keys:** S splits the clip under the playhead, whichever tool is chosen. Too close to the start or end of a clip, it does nothing and says so.

![The cut tool chosen, the title split in two at its middle](assets/screens/tools/cut.png)

*Cut chosen and the title pressed at its middle: two half-second titles, the playhead at the cut, 2 seconds in.*

## Slip

It changes which part of its file a clip plays, keeping the clip's length and its place on the timeline. The picture follows the pointer: drag right for earlier material, left for later. It stops at the start and the end of the file. A template slips through its animation, but not before its start; a clip that already plays the whole of its file says there is nothing to slip.

- **Mouse:** drag the clip left or right.
- **Touch:** the same drag, with a finger.
- **Keys:** A and D slip the clip under the playhead as a drag to the left or the right does: A for later material, D for earlier.

![The slip tool chosen, the test card slipped to seconds 1 to 2.5 of its file](assets/screens/tools/slip.png)

*Slip chosen and the test card dragged half a second left: it now plays 1 to 2.5 of its file, in the same place, and the viewer's counter has moved on.*

## Slide

It moves a clip along the timeline between its neighbours, which give and take the time. The clip keeps what it shows; the clip before it ends later or sooner, and the clip after it starts later or sooner in its file, so the timeline keeps its length. The first clip has nothing before it to slide against, and says so.

- **Mouse:** drag the clip left or right.
- **Touch:** the same drag, with a finger.
- **Keys:** A slides the clip under the playhead earlier, D later, and the playhead goes with it.

![The slide tool chosen, the title slid a quarter of a second later](assets/screens/tools/slide.png)

*Slide chosen and the title dragged a quarter of a second later: the bars play on to 2.25, and the test card starts at 0.75 in its file.*

## Dual roller

It moves a cut: the clip before the cut ends where the clip after it now starts. Pressed on a clip's first half, it takes the cut at that clip's start; on its second half, the cut at its end. The cut moves only as far as both clips allow: no clip shorter than a tenth of a second, and none starting before its file does. A timeline of one clip has no cut to roll, and says so.

- **Mouse:** press near the cut and drag left or right.
- **Touch:** the same drag, with a finger.
- **Keys:** A moves the cut nearest the playhead earlier, D later, and puts the playhead on the cut.

![The dual roller chosen, the cut between the title and the test card moved half a second earlier](assets/screens/tools/dual-roller.png)

*Dual roller chosen and the cut between the title and the test card dragged half a second earlier: the title is half a second long, and the test card starts at 0 in its file.*

## Zoom

The magnifiers after the tools. Each press draws a second of the timeline narrower or wider; the edits are the same at any zoom, and the timeline scrolls once it is wider than its panel. Where the panel is wide enough, as a strip in the workspace or in the phone layout, a bar between them can be dragged as well; in the workspace's column the two buttons zoom alone.

- **Mouse:** click zoom out or zoom in.
- **Touch:** tap them, or drag the bar where it is drawn.
- **Keys:** Tab reaches each button, and Enter or Space presses it.

![The timeline zoomed in four steps, wider than its panel](assets/screens/tools/zoom.png)

*Zoom in pressed four times from where the timeline opens: each second is drawn six times as wide, and the test card runs past the panel's edge.*
