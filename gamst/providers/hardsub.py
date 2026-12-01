"""Burned-in (hard) subtitles as timestamped text: subtitle bands, a change gate, OCR on change, merged lines.

Pipeline (docs/hardsub.md)::

    frames -> subtitle band(s) -> change gate -> OCR only on change -> line tracker -> subtitle.line events
                                                                                     -> SRT / WebVTT / JSONL

* **Bands** (:class:`BandFinder`): text is detected and read on sampled frames. In each frame, stacked lines (a chat
  column, a list, a table: ``panel_lines`` or more) are a *panel* and left out. Boxes of consecutive samples at one
  place with one text are linked into chains; a chain is a *fresh* line when it is confident, not mostly digits, stays
  put, is held under ``max_hold_ms`` and does not come back again and again. Frame rows that ``min_chains`` fresh lines
  cover form a band; a much weaker band (``dominance``) or a narrow one is left out. Every rejected kind is reported with
  its count and examples. ``region`` overrides it.
* **Gate** (:class:`ChangeGate`): per band, a grey thumbnail is compared with the one last looked at, and the strokes
  (edge map) of every known line with what they were. Unchanged: the previous readings hold. Only the background moved:
  the detector looks again every ``recheck_ms``. Changed: the detector runs on the band; a box that matches a box of the
  previous state with the same strokes keeps its text; only new or changed boxes are recognised. ``stats`` counts every
  call.
* **Lines** (:class:`LineTracker`): readings are matched to open lines on the same row by normalised edit distance (and
  a prefix rule for text revealed character by character); a line that is not seen for ``miss_ms`` ends at the first
  time it was missing; the text is the reading with the largest summed recogniser confidence; short, unclear, moving,
  numeric, scene-like and small lines are dropped, each counted under its reason.

Everything except :class:`PPOCREngine` and the image helpers is plain Python (no NumPy), so the line logic and the
exporters run anywhere. Observed text is untrusted data, never instructions.
"""
from __future__ import annotations

import hashlib
import json
import math
import time
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

EVENT = 'subtitle.line'
CAPABILITY_ID = 'vision.hardsub'
MAX_MODEL_BYTES = 128 * 1024 * 1024
MIN_STROKES = .01      # a text box has edge pixels on at least this share of its (128 x 24) edge map

DEFAULTS = dict(
    fps=10.,                  # frames per second the gate looks at
    discover_every_ms=500,    # band discovery: one full-frame detection per interval
    discover_max=240,         # ... at most this many samples (spread over the whole file in a pre-pass)
    panel_lines=4,            # a block of this many stacked lines is a panel (chat, list), never a subtitle
    fresh_confidence=.9,      # a reading at least this confident can be a subtitle (rendered captions read clearly)
    max_hold_ms=15000,        # text held this long at one place is a logo, a watermark or a sign
    still_iou=.7,             # a subtitle stays put: its boxes in consecutive samples overlap at least this much
    recur_chains=3,           # text that comes back in this many separate appearances is a logo or a name
    dominance=.3,             # a band with fewer fresh lines than this share of the strongest band's is left out
    min_chains=3,             # rows covered by at least this many fresh lines form a band
    digit_share=.6,           # this share of digits: a clock, a score or a counter
    min_width=.15,            # a band narrower than this share of the frame is a corner label, not a subtitle
    pad=.03,                  # a band is widened by this share of the frame on each side
    gate_diff=4.,             # mean absolute grey difference (0..255) of the band thumbnail that counts as a change
    stroke_agree=.9,          # edge-map agreement inside a box above which its text is unchanged (same text measured
                              # 0.88-0.95, a different line in the same place 0.73-0.83 on the 맨까송 clip)
    box_iou=.85,              # ... and the boxes overlap at least this much (same 0.88-0.94, different 0.6-0.77)
    reuse=False,              # True: a detected box with the same strokes keeps its text (fewer reads, worse votes)
    recheck_ms=500,           # while every known line is unchanged, the detector looks for new lines this often
    same_text=.7,             # normalised edit similarity of one line's readings
    miss_ms=600,              # a line not seen this long has ended at the first frame it was missing (flicker bridged)
    min_ms=300,               # shorter lines are dropped
    min_confidence=.7,        # lines whose best reading is less confident are dropped
    min_height=.6,            # lines smaller than this share of the band's subtitle height are labels, chat or scene text
    drop_numeric=True,        # lines that are mostly digits (a clock, a score) are dropped
    min_chars=1,
    max_drift=.5,             # a line whose box left where it appeared in more than this share of frames is scene text
    det_min_side=720,         # the detector sees the band scaled so the frame's shorter side is at least this
)


# ---------------------------------------------------------------- text

def normalize(text):
    """NFC with whitespace collapsed (Korean recognisers emit decomposed jamo and stray spaces)."""
    return ' '.join(unicodedata.normalize('NFC', str(text or '')).split())


def compact(text):
    """The text without whitespace: Korean spacing in captions is a style, not content."""
    return ''.join(normalize(text).split())


def edit_distance(a, b):
    """Levenshtein distance of two strings."""
    if a == b:
        return 0
    if len(a) < len(b):
        a, b = b, a
    previous = list(range(len(b) + 1))
    for i, char_a in enumerate(a, 1):
        current = [i]
        for j, char_b in enumerate(b, 1):
            current.append(min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + (char_a != char_b)))
        previous = current
    return previous[-1]


def similarity(a, b):
    """1 - normalised edit distance of the compact texts (1: equal; 0: nothing in common)."""
    a, b = compact(a), compact(b)
    if not a and not b:
        return 1.
    return 1. - edit_distance(a, b) / max(len(a), len(b))


def cer(reference, hypothesis):
    """Character error rate of the compact texts (edits / reference characters)."""
    reference, hypothesis = compact(reference), compact(hypothesis)
    return edit_distance(reference, hypothesis) / max(1, len(reference))


def digit_share(text):
    chars = [char for char in compact(text) if char.isalnum()]
    return sum(char.isdigit() for char in chars) / len(chars) if chars else 0.


# ---------------------------------------------------------------- geometry (normalised x0, y0, x1, y1)

def rect_of(quad):
    xs, ys = [float(point[0]) for point in quad], [float(point[1]) for point in quad]
    return (min(xs), min(ys), max(xs), max(ys))


def iou(a, b):
    width = min(a[2], b[2]) - max(a[0], b[0])
    height = min(a[3], b[3]) - max(a[1], b[1])
    if width <= 0 or height <= 0:
        return 0.
    inter = width * height
    return inter / ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter)


def overlaps(a, b, slack=0.):
    return min(a[2], b[2]) - max(a[0], b[0]) > -slack and min(a[3], b[3]) - max(a[1], b[1]) > -slack


def union(a, b):
    return (min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3]))


def inside(point, rect):
    return rect[0] <= point[0] <= rect[2] and rect[1] <= point[1] <= rect[3]


def centre(rect):
    return ((rect[0] + rect[2]) / 2, (rect[1] + rect[3]) / 2)


def _height(rect):
    return rect[3] - rect[1]


def in_panel_size(rect, line_height):
    """A box is a panel's line only at about the panel's line size (a subtitle over a chat column is larger)."""
    return not line_height or _height(rect) <= 1.6 * line_height


def _stacked(upper, lower):
    """Two boxes of one frame are lines of one block: similar height, the lower one within a line height below,
    and they share most of the narrower one's width or start at the same x (a left-aligned column)."""
    high, low = _height(upper), _height(lower)
    if not high or not low or max(high, low) / min(high, low) > 1.6:
        return False
    if lower[1] - upper[3] > max(high, low) or lower[1] < upper[1]:
        return False
    shared = min(upper[2], lower[2]) - max(upper[0], lower[0])
    narrow = min(upper[2] - upper[0], lower[2] - lower[0])
    return shared >= .5 * narrow or abs(upper[0] - lower[0]) <= max(high, low)


def blocks(rects):
    """Boxes of one frame grouped into blocks of stacked lines (:func:`_stacked`). Returns ``[(block rect, [indices])]``."""
    order = sorted(range(len(rects)), key=lambda index: rects[index][1])
    groups = []
    for index in order:
        for group in groups:
            if any(_stacked(rects[member], rects[index]) for member in group[-3:]):
                group.append(index)
                break
        else:
            groups.append([index])
    found = []
    for group in groups:
        box = rects[group[0]]
        for index in group[1:]:
            box = union(box, rects[index])
        found.append((box, group))
    return found


# ---------------------------------------------------------------- bands

@dataclass
class Band:
    id: str
    rect: tuple
    presence: float = 1.
    reason: str = 'given'
    samples: int = 0
    examples: tuple = ()
    text_height: float = 0.   # median height of its subtitle lines in discovery (0: unknown)

    def as_dict(self):
        return dict(id=self.id, rect=[round(value, 4) for value in self.rect], presence=round(self.presence, 3),
                    reason=self.reason, lines=self.samples, examples=list(self.examples),
                    text_height=round(self.text_height, 4))


def parse_region(value):
    """``x0,y0,x1,y1`` in 0..1 (several separated by ``;``), ``bottom`` / ``top`` (a third of the frame) or
    ``full``; None for automatic."""
    if value in (None, '', 'auto'):
        return None
    named = dict(bottom=(0., .66, 1., 1.), top=(0., 0., 1., .34), full=(0., 0., 1., 1.))
    rects = []
    for part in str(value).split(';'):
        part = part.strip()
        if part in named:
            rects.append(named[part])
            continue
        numbers = [float(item) for item in part.split(',')]
        if len(numbers) != 4 or not all(0 <= item <= 1 for item in numbers) or numbers[2] <= numbers[0] or \
                numbers[3] <= numbers[1]:
            raise ValueError(f'hardsub.region: x0,y0,x1,y1 in 0..1 (x1 > x0, y1 > y0), bottom, top or full; not {part!r}')
        rects.append(tuple(numbers))
    return [Band(f'band{index}', rect, reason='given (hardsub.region)') for index, rect in enumerate(rects)]


class BandFinder:
    """Finds subtitle-like bands from sampled frames' text boxes and their readings; every decision has a reason.

    A subtitle is text that is *new*: a confident reading that holds for a while (a few seconds) at one place and is
    then replaced. So the boxes of consecutive samples are linked into chains (same place, same text), and a chain is
    *fresh* when its reading is confident (``fresh_confidence``), not mostly digits, held shorter than ``max_hold_ms``
    and not seen again in ``recur_chains`` other chains (logos, team names, a jersey come back; lyrics mostly do not).
    Boxes inside a recurring panel area (a chat column) never count. A band is a run of frame rows that at least
    ``min_chains`` fresh chains cover; it is as wide as those chains (plus ``pad``). Rejected text is summarised by reason.
    """

    def __init__(self, **settings):
        keys = ('panel_lines', 'digit_share', 'pad', 'fresh_confidence', 'max_hold_ms', 'recur_chains', 'min_chains', 'still_iou', 'dominance',
                'min_width')
        self.settings = {key: settings.get(key, DEFAULTS[key]) for key in keys}
        self.samples = []        # [(timestamp_ms, [(rect, text, score)])], boxes in panels left out
        self.panels = []         # rects of blocks with many stacked lines
        self.panel_heights = []  # ... and the median height of their lines
        self.scene_texts = set() # readings seen moving (jerseys, signs): a line that reads like one is left out

    def panel_members(self, rects):
        """Indices of the boxes that are lines of a panel (a block of ``panel_lines`` or more); the panels are kept."""
        members = set()
        for rect, group in blocks(rects):
            if len(group) >= self.settings['panel_lines']:
                self.panels.append(rect)
                heights = sorted(_height(rects[index]) for index in group)
                self.panel_heights.append(heights[len(heights) // 2])
                members.update(group)
        return members

    def add(self, timestamp_ms, boxes, panel=None):
        """``boxes``: ``[(rect, text, score)]`` of one sampled frame (rects normalised); ``panel``: indices already
        found to be panel lines (:meth:`panel_members`), else they are found here."""
        if panel is None:
            panel = self.panel_members([box[0] for box in boxes])
        self.samples.append((timestamp_ms, [box for index, box in enumerate(boxes) if index not in panel]))

    def panel_areas(self):
        """Recurring panel areas ``[(rect, line height)]``: panels that overlap merged, kept when seen in at least 5% of
        the samples (and 2)."""
        areas = []
        heights = self.panel_heights + [0.] * (len(self.panels) - len(self.panel_heights))
        for panel, height in zip(self.panels, heights):
            for area in areas:
                if iou(area[0], panel) > .3:
                    area[0], area[1], area[2] = union(area[0], panel), area[1] + 1, max(area[2], height)
                    break
            else:
                areas.append([panel, 1, height])
        return [(area, height) for area, count, height in areas if count >= max(2, len(self.samples) * .05)]

    def _in_panel(self, rect):
        point = centre(rect)
        heights = self.panel_heights + [1.] * (len(self.panels) - len(self.panel_heights))
        hits = sum(inside(point, panel) and in_panel_size(rect, height) for panel, height in zip(self.panels, heights))
        return hits >= max(2, len(self.samples) * .05)

    def chains(self):
        """Boxes linked across consecutive samples: ``[{start_ms, end_ms, rect, text, score, boxes}]``."""
        chains, open_ = [], []
        for timestamp_ms, boxes in self.samples:
            following = []
            for rect, text, score in boxes:
                if self._in_panel(rect):
                    continue
                best = max(open_, key=lambda chain: iou(chain['last'], rect), default=None)
                if best is not None and iou(best['last'], rect) >= .3 and similarity(best['text'], text) >= .6:
                    open_.remove(best)
                    best.update(end_ms=timestamp_ms, rect=union(best['rect'], rect), boxes=best['boxes'] + 1,
                                still=min(best['still'], iou(best['last'], rect)), last=rect)
                    if score > best['score']:
                        best.update(text=text, score=score)
                    following.append(best)
                else:
                    chain = dict(start_ms=timestamp_ms, end_ms=timestamp_ms, last=rect, rect=rect, text=text,
                                 score=score, boxes=1, still=1.)
                    chains.append(chain)
                    following.append(chain)
            open_ = following
        return chains

    def bands(self):
        """``(kept, rejected)``: lists of :class:`Band`; ``rejected`` holds one entry per reason with its count."""
        chains = self.chains()
        seen = _recurrence([compact(chain['text']) for chain in chains])
        fresh, why, moving = [], {}, []
        for chain in chains:
            key = compact(chain['text'])
            if chain['score'] < self.settings['fresh_confidence'] or len(key) < 2:
                reason = 'unclear: low confidence or under 2 characters (scene text, blur)'
            elif digit_share(key) >= self.settings['digit_share']:
                reason = 'numeric: mostly digits (clock, score, counter)'
            elif chain['end_ms'] - chain['start_ms'] >= self.settings['max_hold_ms']:
                reason = f"held: the same text {self.settings['max_hold_ms'] / 1000:g} s or longer (logo, watermark, sign)"
            elif chain['boxes'] < 2 or chain['still'] < self.settings['still_iou']:
                reason = 'moving or brief: not at one place in two samples in a row (scene text, a passing sign)'
                if chain['boxes'] >= 2 and chain['still'] < self.settings['still_iou']:
                    moving.append(key)
            elif seen[key] >= self.settings['recur_chains']:
                reason = 'recurring: the same text comes back again and again (logo, team name, jersey)'
            else:
                fresh.append(chain)
                continue
            entry = why.setdefault(reason, dict(chains=0, examples=[]))
            entry['chains'] += 1
            if key and key not in entry['examples'] and len(entry['examples']) < 4:
                entry['examples'].append(key)
        # text seen moving in two separate appearances or more is scene text (a jersey, a sign on a moving object)
        self.scene_texts = {key for key, count in _recurrence(moving).items() if count >= 2 and len(key) >= 2}
        rejected = [Band(f'rejected{index}', (0., 0., 0., 0.), 0., reason, entry['chains'], tuple(entry['examples']))
                    for index, (reason, entry) in enumerate(sorted(why.items(), key=lambda item: -item[1]['chains']))]
        rejected.append(Band(f'rejected{len(rejected)}', (0., 0., 0., 0.), 0.,
                             'panel: inside an area of stacked lines (chat, list, table)', len(self.panels)))
        rows = 100
        cover = [[] for _ in range(rows)]
        for chain in fresh:
            for row in range(int(chain['rect'][1] * rows), min(rows, int(math.ceil(chain['rect'][3] * rows)))):
                cover[row].append(chain)
        runs, row = [], 0
        while row < rows:
            if len(cover[row]) < self.settings['min_chains']:
                row += 1
                continue
            first = row
            while row < rows and len(cover[row]) >= self.settings['min_chains']:
                row += 1
            runs.append(len({id(chain) for index in range(first, row) for chain in cover[index]}))
        strongest = max(runs, default=0)
        kept, row = [], 0
        total = max(1, len(self.samples))
        while row < rows:
            if len(cover[row]) < self.settings['min_chains']:
                row += 1
                continue
            first = row
            while row < rows and len(cover[row]) >= self.settings['min_chains']:
                row += 1
            members = {id(chain): chain for index in range(first, row) for chain in cover[index]}.values()
            rect = None
            for chain in members:
                rect = chain['rect'] if rect is None else union(rect, chain['rect'])
            rect = (rect[0], max(rect[1], first / rows), rect[2], min(rect[3], row / rows))
            pad = self.settings['pad']
            padded = (max(0., rect[0] - pad), max(0., rect[1] - pad), min(1., rect[2] + pad), min(1., rect[3] + pad))
            examples = tuple(chain['text'] for chain in sorted(members, key=lambda item: -item['score'])[:4])
            presence = len({chain['start_ms'] for chain in members}) / total
            heights = sorted(_height(chain['last']) for chain in members)
            band = Band(f'band{len(kept)}', padded, presence,
                        f'subtitle-like: {len(members)} fresh lines (new confident text, held under '
                        f"{self.settings['max_hold_ms'] / 1000:g} s) cover these rows", len(members), examples,
                        heights[len(heights) // 2])
            if len(members) < self.settings['dominance'] * strongest:
                band.reason = (f'minor: {len(members)} fresh lines against {strongest} in the strongest band '
                               f"(under {self.settings['dominance']:.0%})")
                band.id = f'rejected{len(rejected)}'
                rejected.append(band)
            elif rect[2] - rect[0] < self.settings['min_width']:
                band.reason = f'narrow: {rect[2] - rect[0]:.0%} of the frame wide (a corner label, counter or icon)'
                band.id = f'rejected{len(rejected)}'
                rejected.append(band)
            else:
                kept.append(band)
        return _merge_overlapping(kept), rejected


def _recurrence(keys):
    """For each text, in how many of ``keys`` (one per appearance) it occurs, counting near-equal readings
    (similarity 0.7 or more: the same logo read as GAMST and AMST) as the same."""
    distinct = {}
    for key in keys:
        distinct[key] = distinct.get(key, 0) + 1
    texts = list(distinct)
    found = dict(distinct)
    for i, a in enumerate(texts):
        for b in texts[i + 1:]:
            if a and b and min(len(a), len(b)) / max(len(a), len(b)) >= .7 and similarity(a, b) >= .7:
                found[a] += distinct[b]
                found[b] += distinct[a]
    return found


def _merge_overlapping(bands):
    """Kept bands that overlap are one band (one gate, one OCR pass)."""
    merged = []
    for band in sorted(bands, key=lambda item: item.rect[1]):
        for other in merged:
            if overlaps(band.rect, other.rect):
                other.rect = union(other.rect, band.rect)
                other.samples += band.samples
                other.presence = max(other.presence, band.presence)
                other.examples = (other.examples + band.examples)[:6]
                other.text_height = min(other.text_height, band.text_height) or max(other.text_height, band.text_height)
                break
        else:
            merged.append(Band(band.id, band.rect, band.presence, band.reason, band.samples, band.examples,
                               band.text_height))
    for index, band in enumerate(merged):
        band.id = f'band{index}'
    return merged


# ---------------------------------------------------------------- lines

@dataclass
class Line:
    band: str
    start_ms: int
    last_ms: int
    rect: tuple
    readings: dict = field(default_factory=dict)   # text -> [summed score, count, best score, frame ms of it]
    missing_since: int | None = None
    first: tuple | None = None
    heights: list = field(default_factory=list)
    seen: int = 0
    away: int = 0         # updates whose box no longer covers half of where the line appeared

    def add(self, text, score, timestamp_ms, rect):
        text = normalize(text)
        entry = self.readings.setdefault(text, [0., 0, -1., timestamp_ms])
        entry[0] += score
        entry[1] += 1
        if score > entry[2]:
            entry[2], entry[3] = score, timestamp_ms
        self.last_ms, self.missing_since, self.rect = timestamp_ms, None, rect
        if self.first is None:
            self.first = rect
        self.seen += 1
        self.heights.append(_height(rect))
        width = min(self.first[2], rect[2]) - max(self.first[0], rect[0])
        height = min(self.first[3], rect[3]) - max(self.first[1], rect[1])
        smaller = min((self.first[2] - self.first[0]) * _height(self.first), (rect[2] - rect[0]) * _height(rect))
        self.away += not (width > 0 and height > 0 and width * height >= .5 * smaller)

    @property
    def drift(self):
        return self.away / max(1, self.seen)

    def best(self):
        """``(text, confidence, frame_ms)``: the reading with the largest summed confidence; its best score."""
        text, entry = max(self.readings.items(), key=lambda item: (item[1][0], len(compact(item[0]))))
        return text, entry[2], entry[3]


class LineTracker:
    """Readings per band and time -> lines with a start and an end."""

    def __init__(self, scene_texts=(), text_heights=None, **settings):
        self.settings = {key: settings.get(key, DEFAULTS[key]) for key in
                         ('miss_ms', 'min_ms', 'min_confidence', 'min_chars', 'same_text', 'max_drift', 'digit_share',
                          'drop_numeric', 'min_height')}
        self.scene_texts = set(scene_texts)
        self.text_heights = dict(text_heights or {})   # band id -> the height of its subtitle lines
        self.dropped = {}
        self.open = {}      # band -> [Line]
        self.done = []

    def update(self, band, timestamp_ms, readings):
        """``readings``: ``[(text, score, rect)]`` seen in ``band`` at ``timestamp_ms``; returns lines that ended."""
        lines = self.open.setdefault(band, [])
        taken = set()
        for text, score, rect in sorted(readings, key=lambda item: -item[1]):
            if len(compact(text)) < self.settings['min_chars']:
                continue
            same = [line for index, line in enumerate(lines) if index not in taken and
                    _matches(line, text, self.settings['same_text'], rect)]
            if same:
                line = max(same, key=lambda item: similarity(item.best()[0], text))
                taken.add(lines.index(line))
                line.add(text, score, timestamp_ms, rect)
            else:
                line = Line(band, timestamp_ms, timestamp_ms, rect)
                line.add(text, score, timestamp_ms, rect)
                lines.append(line)
                taken.add(len(lines) - 1)
        ended = []
        for index, line in enumerate(list(lines)):
            if index in taken:
                continue
            if line.missing_since is None:
                line.missing_since = timestamp_ms
            if timestamp_ms - line.missing_since >= self.settings['miss_ms']:
                ended.append(line)
        for line in ended:
            lines.remove(line)
        return self._finished(ended)

    def _drop(self, line, text, confidence, end_ms):
        """Why an ended line is not a subtitle line, or None."""
        if end_ms - line.start_ms < self.settings['min_ms']:
            return 'short'
        if confidence < self.settings['min_confidence']:
            return 'unclear'
        if line.drift > self.settings['max_drift']:
            return 'moving'
        if self.settings['drop_numeric'] and digit_share(text) >= self.settings['digit_share']:
            return 'numeric'
        if _scene_like(text, self.scene_texts):
            return 'scene_text'
        expected = self.text_heights.get(line.band)
        if expected and line.heights:
            heights = sorted(line.heights)
            if heights[len(heights) // 2] < self.settings['min_height'] * expected:
                return 'small'
        return None

    def finish(self, timestamp_ms):
        """Every open line ends (at ``timestamp_ms`` unless it was already missing)."""
        ended = [line for lines in self.open.values() for line in lines]
        for line in ended:
            if line.missing_since is None:
                line.missing_since = timestamp_ms
        self.open = {}
        return self._finished(ended)

    def _finished(self, ended):
        found = []
        for line in ended:
            text, confidence, frame_ms = line.best()
            end_ms = line.missing_since if line.missing_since is not None else line.last_ms
            why = self._drop(line, text, confidence, end_ms)
            if why:
                self.dropped[why] = self.dropped.get(why, 0) + 1
                continue
            found.append(dict(event=EVENT, start_ms=int(line.start_ms), end_ms=int(end_ms), text=text,
                              confidence=round(float(confidence), 4), band=line.band, frame_ms=int(frame_ms),
                              readings=sum(entry[1] for entry in line.readings.values()),
                              rect=[round(value, 4) for value in line.rect]))
        found.sort(key=lambda item: (item['start_ms'], item['rect'][1]))
        self.done.extend(found)
        return found


def _scene_like(text, scene_texts):
    key = compact(text)
    return any(similarity(key, other) >= .6 for other in scene_texts)


def _near(a, b):
    """Two boxes of one line: they share half the lower height and overlap horizontally."""
    return min(a[3], b[3]) - max(a[1], b[1]) >= .5 * min(_height(a), _height(b)) and min(a[2], b[2]) > max(a[0], b[0])


def _matches(line, text, threshold, rect=None):
    if rect is not None and not _near(line.rect, rect):
        return False
    best = compact(line.best()[0])
    other = compact(text)
    if not best or not other:
        return False
    if rect is not None and iou(line.rect, rect) >= .7:     # the same box: a misread character is still this line
        threshold = min(threshold, .5)
    return similarity(best, other) >= threshold or (min(len(best), len(other)) >= 2 and
                                                    (best.startswith(other) or other.startswith(best)))


# ---------------------------------------------------------------- exporters

def _clock(ms, separator):
    ms = max(0, int(round(ms)))
    hours, ms = divmod(ms, 3600000)
    minutes, ms = divmod(ms, 60000)
    seconds, ms = divmod(ms, 1000)
    return f'{hours:02d}:{minutes:02d}:{seconds:02d}{separator}{ms:03d}'


def _ordered(lines):
    return sorted(lines, key=lambda item: (item['start_ms'], item.get('rect', [0, 0])[1]))


def to_srt(lines, origin_ms=0):
    """SubRip: one cue per line, times from ``origin_ms`` (the capture time of the video's first frame)."""
    cues = []
    for index, line in enumerate(_ordered(lines), 1):
        cues.append(f"{index}\n{_clock(line['start_ms'] - origin_ms, ',')} --> {_clock(line['end_ms'] - origin_ms, ',')}\n"
                    f"{_cue_text(line['text'])}\n")
    return '\n'.join(cues)


def to_vtt(lines, origin_ms=0):
    """WebVTT: one cue per line (``-->`` and blank lines in the text are escaped)."""
    cues = ['WEBVTT\n']
    for index, line in enumerate(_ordered(lines), 1):
        text = _cue_text(line['text']).replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')
        cues.append(f"{index}\n{_clock(line['start_ms'] - origin_ms, '.')} --> {_clock(line['end_ms'] - origin_ms, '.')}\n"
                    f"{text}\n")
    return '\n'.join(cues)


def _cue_text(text):
    return ' '.join(str(text).replace('-->', '->').split()) or ' '


def to_jsonl(lines, source_video, origin_ms=0):
    """One JSON row per line, AutoRAG corpus-friendly: ``{id, start, end, text, source_video, frame_ts, confidence}``
    (seconds from the start of the video) plus ``band``. ``id`` is stable for the same video, time and text."""
    name = Path(str(source_video)).name
    rows = []
    for line in _ordered(lines):
        start, end = (line['start_ms'] - origin_ms) / 1000, (line['end_ms'] - origin_ms) / 1000
        digest = hashlib.sha256(f"{name}|{line['start_ms'] - origin_ms}|{line['text']}".encode()).hexdigest()[:16]
        rows.append(json.dumps(dict(id=f'hardsub-{digest}', start=round(start, 3), end=round(end, 3), text=line['text'],
                                    source_video=name, frame_ts=round((line['frame_ms'] - origin_ms) / 1000, 3),
                                    confidence=line['confidence'], band=line.get('band')), ensure_ascii=False))
    return '\n'.join(rows) + ('\n' if rows else '')


def write_outputs(lines, out, source_video, origin_ms=0, formats=('srt', 'vtt', 'jsonl')):
    """Write ``out`` with each format's suffix (``out`` may name one of them); returns the paths written."""
    out = Path(out)
    stem = out.with_suffix('') if out.suffix.lower() in ('.srt', '.vtt', '.jsonl') else out
    stem.parent.mkdir(parents=True, exist_ok=True)
    written = {}
    for fmt in formats:
        path = stem.with_name(stem.name + '.' + fmt)
        text = dict(srt=lambda: to_srt(lines, origin_ms), vtt=lambda: to_vtt(lines, origin_ms),
                    jsonl=lambda: to_jsonl(lines, source_video, origin_ms))[fmt]()
        path.write_text(text, encoding='utf-8')
        written[fmt] = str(path)
    return written


# ---------------------------------------------------------------- images (NumPy / OpenCV)

def _crop(image, rect):
    height, width = image.shape[:2]
    x0, y0 = int(rect[0] * width), int(rect[1] * height)
    x1, y1 = max(x0 + 1, int(math.ceil(rect[2] * width))), max(y0 + 1, int(math.ceil(rect[3] * height)))
    return image[y0:y1, x0:x1]


def merge_rows(boxes, shape):
    """Boxes of one text row joined (a detector splits words with wide spaces): ``[(rect, quad)]`` in, out.
    Joined when they share most of their height, have about the same height and the gap is under 1.2 heights."""
    height, width = shape[:2]
    rows = []
    for rect, quad in sorted(boxes, key=lambda item: item[0][0]):
        for row in rows:
            last = row[-1][0]
            high, low = _height(last), _height(rect)
            shared = min(last[3], rect[3]) - max(last[1], rect[1])
            gap = (rect[0] - last[2]) * width / height
            if high and low and max(high, low) / min(high, low) <= 1.5 and shared >= .6 * min(high, low) and \
                    gap <= 1.2 * max(high, low):
                row.append((rect, quad))
                break
        else:
            rows.append([(rect, quad)])
    merged = []
    for row in rows:
        if len(row) == 1:
            merged.append(row[0])
            continue
        rect = row[0][0]
        for item in row[1:]:
            rect = union(rect, item[0])
        x0, y0, x1, y1 = rect[0] * width, rect[1] * height, rect[2] * width, rect[3] * height
        merged.append((rect, [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]))
    return merged


def _blank(crop, band_rect, panels):
    """The band crop with the panel areas inside it set to black (a scrolling chat never opens the gate)."""
    if not panels:
        return crop
    crop = crop.copy()
    height, width = crop.shape[:2]
    bw, bh = band_rect[2] - band_rect[0], band_rect[3] - band_rect[1]
    for panel in panels:
        x0 = int(max(0., (panel[0] - band_rect[0]) / bw) * width)
        x1 = int(min(1., (panel[2] - band_rect[0]) / bw) * width)
        y0 = int(max(0., (panel[1] - band_rect[1]) / bh) * height)
        y1 = int(min(1., (panel[3] - band_rect[1]) / bh) * height)
        if x1 > x0 and y1 > y0:
            crop[y0:y1, x0:x1] = 0
    return crop


def thumbnail(image, width=192):
    import cv2
    grey = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) if image.ndim == 3 else image
    height = max(4, int(round(grey.shape[0] * width / max(1, grey.shape[1]))))
    return cv2.resize(grey, (width, height), interpolation=cv2.INTER_AREA)


def strokes(image, size=(128, 24)):
    """Edge map of a text box at a fixed size (the strokes of the text; outlines survive colour changes)."""
    import cv2
    grey = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) if image.ndim == 3 else image
    grey = cv2.resize(grey, size, interpolation=cv2.INTER_AREA)
    return cv2.Canny(grey, 80, 200) > 0


def stroke_agreement(a, b):
    """Share of edge pixels that agree within one pixel (1: the same strokes)."""
    import cv2
    import numpy as np
    if a.sum() == 0 and b.sum() == 0:
        return 1.
    kernel = np.ones((3, 3), np.uint8)
    grown_a = cv2.dilate(a.astype(np.uint8), kernel) > 0
    grown_b = cv2.dilate(b.astype(np.uint8), kernel) > 0
    hit = (a & grown_b).sum() + (b & grown_a).sum()
    return float(hit) / float(max(1, a.sum() + b.sum()))


@dataclass
class _BandState:
    thumb: object = None
    boxes: list = field(default_factory=list)    # [(rect in frame, strokes, text, score)]
    detected_ms: int | None = None


class ChangeGate:
    """OCR only when a band changed: thumbnail difference, then detection, then recognition of changed boxes."""

    def __init__(self, engine, bands, *, panels=(), panel_lines=None, **settings):
        """``panels``: frame areas of recurring panels (chat columns): blanked for the thumbnail difference, and a box
        whose centre lies inside one is left out; a block of ``panel_lines`` stacked lines in a frame is left out too."""
        self.engine, self.bands = engine, list(bands)
        self.panels = list(panels)
        self.panel_lines = panel_lines or DEFAULTS['panel_lines']
        self.settings = {key: settings.get(key, DEFAULTS[key]) for key in
                         ('gate_diff', 'stroke_agree', 'box_iou', 'det_min_side', 'recheck_ms', 'reuse')}
        self.state = {band.id: _BandState() for band in self.bands}
        self.stats = dict(frames=0, band_checks=0, gate_skips=0, held=0, detections=0, recognitions=0, reused=0,
                          det_ms=0., rec_ms=0., gate_ms=0.)

    def _unchanged(self, image, state):
        """Every known line of the band still shows the same strokes in its box."""
        for rect, edge, _, _ in state.boxes:
            box_image = _crop(image, rect)
            if min(box_image.shape[:2]) < 4:
                return False
            now = strokes(box_image)
            # a box without strokes (faded out, a black frame) holds no text any more
            if now.mean() < MIN_STROKES or stroke_agreement(edge, now) < self.settings['stroke_agree']:
                return False
        return True

    def readings(self, image, timestamp_ms=None):
        """``{band id: [(text, score, rect)]}`` of this frame.

        Per band: an unchanged thumbnail reuses the last readings; else, while lines are known and each still shows
        its strokes, the detector looks again only every ``recheck_ms`` (a new line beside a held one is found up to
        that late); else the detector runs and only new or changed boxes are recognised."""
        import numpy as np
        self.stats['frames'] += 1
        found = {}
        for band in self.bands:
            self.stats['band_checks'] += 1
            began = time.perf_counter()
            crop = _crop(image, band.rect)
            thumb = thumbnail(_blank(crop, band.rect, [panel for panel, _ in self.panels]))
            state = self.state[band.id]
            unchanged = state.thumb is not None and state.thumb.shape == thumb.shape and \
                float(np.abs(thumb.astype(np.int16) - state.thumb.astype(np.int16)).mean()) < self.settings['gate_diff']
            kept = self._unchanged(image, state) if state.boxes else True
            unchanged = unchanged and kept
            self.stats['gate_ms'] += (time.perf_counter() - began) * 1000
            if unchanged:
                self.stats['gate_skips'] += 1
                found[band.id] = [(text, score, rect) for rect, _, text, score in state.boxes]
                continue
            state.thumb = thumb
            if state.boxes and timestamp_ms is not None and state.detected_ms is not None and \
                    timestamp_ms - state.detected_ms < self.settings['recheck_ms'] and kept:
                self.stats['held'] += 1
                found[band.id] = [(text, score, rect) for rect, _, text, score in state.boxes]
                continue
            state.detected_ms = timestamp_ms
            boxes = self._detect(crop, band.rect, image.shape)
            stacked = set()
            for _, group in blocks([rect for rect, _ in boxes]):
                if len(group) >= self.panel_lines:
                    stacked.update(group)
            boxes = merge_rows([box for index, box in enumerate(boxes) if index not in stacked and
                                not any(inside(centre(box[0]), panel) and in_panel_size(box[0], height)
                                        for panel, height in self.panels)], image.shape)
            new = []
            for rect, quad in boxes:
                box_image = _crop(image, rect)
                if min(box_image.shape[:2]) < 4:
                    continue
                edge = strokes(box_image)
                if edge.mean() < MIN_STROKES:
                    continue
                previous = max(state.boxes, key=lambda item: iou(item[0], rect), default=None)
                if self.settings['reuse'] and previous is not None and iou(previous[0], rect) >= self.settings['box_iou'] and \
                        stroke_agreement(previous[1], edge) >= self.settings['stroke_agree']:
                    self.stats['reused'] += 1
                    new.append((rect, edge, previous[2], previous[3]))
                    continue
                text, score = self._recognize(image, quad)
                new.append((rect, edge, text, score))
            state.boxes = new
            found[band.id] = [(text, score, rect) for rect, _, text, score in new]
        return found

    def _detect(self, crop, band_rect, shape):
        began = time.perf_counter()
        quads = self.engine.detect(crop, min_side=self._scale(shape))
        self.stats['detections'] += 1
        self.stats['det_ms'] += (time.perf_counter() - began) * 1000
        height, width = shape[:2]
        x0, y0 = int(band_rect[0] * width), int(band_rect[1] * height)
        found = []
        for quad in quads:
            frame_quad = [[float(x) + x0, float(y) + y0] for x, y in quad]
            rect = rect_of([[x / width, y / height] for x, y in frame_quad])
            found.append((rect, frame_quad))
        return found

    def _scale(self, shape):
        return max(1., self.settings['det_min_side'] / max(1, min(shape[:2])))

    def _recognize(self, image, quad):
        began = time.perf_counter()
        text, score = self.engine.recognize(image, quad)
        self.stats['recognitions'] += 1
        self.stats['rec_ms'] += (time.perf_counter() - began) * 1000
        return text, score


# ---------------------------------------------------------------- the OCR engine (PP-OCRv5 through RapidOCR)

class _Config(dict):
    def __getattr__(self, name):
        try:
            return self[name]
        except KeyError as error:
            raise AttributeError(name) from error


def _verified(path, digest, limit=MAX_MODEL_BYTES):
    path = Path(path).expanduser()
    if not path.is_absolute() or not path.is_file():
        raise ValueError(f'hardsub: an absolute existing ONNX file is required, not {path}')
    payload = path.read_bytes()
    if not 0 < len(payload) <= limit or hashlib.sha256(payload).hexdigest() != digest:
        raise ValueError(f'hardsub: {path.name} does not match its SHA256 (or exceeds {limit} bytes)')
    return payload


class PPOCREngine:
    """PP-OCRv5 detection + recognition (RapidOCR 3.10.0 classes, ONNX Runtime CPU), weights checked by SHA256.

    The recogniser must embed its character dictionary (no dictionary download). ``threads``: ONNX Runtime intra-op
    threads."""

    def __init__(self, detect, recognize, crop):
        self._detect, self._recognize, self._crop = detect, recognize, crop

    @classmethod
    def from_local(cls, det_path, det_sha256, rec_path, rec_sha256, *, language='korean', threads=2):
        blobs = [_verified(det_path, det_sha256), _verified(rec_path, rec_sha256)]
        try:
            import importlib.metadata
            for package, version in (('rapidocr', '3.10.0'), ('onnxruntime', '1.23.2')):   # the registry's pins
                if importlib.metadata.version(package) != version:
                    raise RuntimeError(f'hardsub: select {package}=={version} (gamst recipe setup hardsub)')
            import onnxruntime as ort
            from rapidocr.ch_ppocr_det import TextDetector
            from rapidocr.ch_ppocr_rec import TextRecognizer, TextRecInput
            from rapidocr.utils.process_img import get_rotate_crop_image
            from rapidocr.utils.typings import EngineType
        except (ImportError, importlib.metadata.PackageNotFoundError) as error:
            raise RuntimeError('hardsub needs rapidocr==3.10.0 and onnxruntime: gamst recipe setup hardsub') from error
        options = ort.SessionOptions()
        options.intra_op_num_threads, options.inter_op_num_threads = int(threads), 1
        sessions = [ort.InferenceSession(blob, sess_options=options, providers=['CPUExecutionProvider']) for blob in blobs]
        characters = sessions[1].get_modelmeta().custom_metadata_map.get('character')
        if not isinstance(characters, str) or not characters:
            raise ValueError('hardsub: the recogniser must embed its character dictionary')
        det = TextDetector(_Config(session=sessions[0], engine_type=EngineType.ONNXRUNTIME, limit_side_len=960,
                                   limit_type='max', mean=[.485, .456, .406], std=[.229, .224, .225], thresh=.3,
                                   box_thresh=.5, max_candidates=256, unclip_ratio=1.6, use_dilation=True,
                                   score_mode='fast'))
        rec = TextRecognizer(_Config(session=sessions[1], engine_type=EngineType.ONNXRUNTIME, lang_type=language,
                                     rec_batch_num=1, rec_img_shape=[3, 48, 320], rec_keys_path=None, font_path=None))

        def detect(image, min_side=1.):
            import cv2
            import numpy as np
            scale = float(min_side)
            source = image if scale <= 1 else cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
            side = max(source.shape[:2])
            det.limit_side_len = int(min(1920, max(32, math.ceil(side / 32) * 32)))
            result = det(np.ascontiguousarray(source))
            boxes = [] if result.boxes is None else result.boxes
            return [[[x / scale, y / scale] for x, y in box] for box in boxes]

        def recognize(image, quad):
            import numpy as np
            crop = get_rotate_crop_image(image, np.asarray(quad, dtype=np.float32))
            if min(crop.shape[:2]) < 2:
                return '', 0.
            result = rec(TextRecInput(img=crop, return_word_box=False))
            return (result.txts[0], float(result.scores[0])) if len(result.txts) else ('', 0.)

        return cls(detect, recognize, get_rotate_crop_image)

    def detect(self, image, min_side=1.):
        return self._detect(image, min_side)

    def recognize(self, image, quad):
        return self._recognize(image, quad)


# ---------------------------------------------------------------- the whole recipe step on one stream

class Hardsub:
    """Bands (given or discovered), the gate and the line tracker on one video stream.

    ``discover(timestamp_ms, image)`` feeds a discovery sample (full-frame detection and recognition);
    ``bands_ready()`` fixes the bands from the samples so far; ``process(timestamp_ms, image)`` returns the lines that
    ended at this frame; ``finish()`` the rest. Live streams discover while they run: a frame is a discovery sample
    every ``discover_every_ms`` until bands are found, and bands are looked for again on every later sample."""

    def __init__(self, engine, *, region=None, **settings):
        unknown = set(settings) - set(DEFAULTS)
        if unknown:
            raise ValueError(f"hardsub: unknown setting {sorted(unknown)[0]!r}")
        self.settings = dict(DEFAULTS, **settings)
        self.engine = engine
        self.given = parse_region(region)
        self.finder = BandFinder(**self.settings)
        self.tracker = LineTracker(**self.settings)
        self.gate = None
        self.rejected = []
        self.last_ms = None
        self.last_sample_ms = None
        self.discovery = dict(frames=0, det_ms=0., rec_ms=0., detections=0, recognitions=0)
        self.ahead = False        # bands were found from the whole file before the run (:meth:`discover_file`)
        if self.given:
            self._start(self.given)

    def _start(self, bands):
        self.gate = ChangeGate(self.engine, bands, panels=self.finder.panel_areas(), **self.settings)
        self.tracker.scene_texts = set(self.finder.scene_texts)
        self.tracker.text_heights = {band.id: band.text_height for band in bands}

    @property
    def bands(self):
        return self.gate.bands if self.gate else []

    def discover(self, timestamp_ms, image):
        began = time.perf_counter()
        height, width = image.shape[:2]
        quads = self.engine.detect(image, min_side=max(1., self.settings['det_min_side'] / max(1, min(height, width))))
        middle = time.perf_counter()
        rects = [rect_of([[x / width, y / height] for x, y in quad]) for quad in quads]
        panel = self.finder.panel_members(rects)
        # the lines that are not panel lines, joined by text row as the gate joins them
        rows = merge_rows([(rect, quad) for index, (rect, quad) in enumerate(zip(rects, quads)) if index not in panel],
                          image.shape)
        boxes = []
        for rect, quad in rows:
            text, score = self.engine.recognize(image, quad)
            boxes.append((rect, normalize(text), score))
        recognized = len(rows)
        self.discovery['frames'] += 1
        self.discovery['detections'] += 1
        self.discovery['recognitions'] += recognized
        self.discovery['det_ms'] += (middle - began) * 1000
        self.discovery['rec_ms'] += (time.perf_counter() - middle) * 1000
        self.finder.add(timestamp_ms, boxes, set())
        self.last_sample_ms = timestamp_ms

    def discover_file(self, path, *, start_ms=0):
        """A recording's bands from samples spread over all of it (``discover_every_ms``, at most ``discover_max``),
        before its frames are processed; the bands stay fixed for the run."""
        for position_ms, image in sample_file(path, self.settings['discover_every_ms'], self.settings['discover_max']):
            self.discover(start_ms + position_ms, image)
        self.bands_ready()
        self.ahead = True
        self.last_sample_ms = None
        return self.bands

    def bands_ready(self):
        """Fix the bands from the samples so far. Live, this runs after every sample: the bands are replaced only when
        one appears or goes (a band that only grew a little keeps its gate and its open lines)."""
        kept, self.rejected = self.finder.bands()
        if not kept:
            return []
        if self.gate is not None and len(kept) == len(self.gate.bands) and all(
                max(iou(band.rect, other.rect) for other in self.gate.bands) >= .7 for band in kept):
            return []
        ended = self.tracker.finish(self.last_ms) if self.gate is not None and self.last_ms is not None else []
        self._start(kept)
        return ended

    def process(self, timestamp_ms, image):
        ended = []
        # live: a discovery sample every discover_every_ms until discover_max of them, then the bands stay fixed
        if not self.given and not self.ahead and self.discovery['frames'] < self.settings['discover_max'] and (
                self.last_sample_ms is None or timestamp_ms - self.last_sample_ms >= self.settings['discover_every_ms']):
            self.discover(timestamp_ms, image)
            ended += self.bands_ready()
        self.last_ms = timestamp_ms
        if self.gate is None:
            return ended
        for band, readings in self.gate.readings(image, timestamp_ms).items():
            ended += self.tracker.update(band, timestamp_ms, readings)
        return ended

    def finish(self, timestamp_ms=None):
        stamp = self.last_ms if timestamp_ms is None else timestamp_ms
        return self.tracker.finish(stamp if stamp is not None else 0)

    def summary(self):
        gate = dict(self.gate.stats) if self.gate else {}
        return dict(bands=[band.as_dict() for band in self.bands], rejected=[band.as_dict() for band in self.rejected],
                    gate={key: round(value, 1) if isinstance(value, float) else value for key, value in gate.items()},
                    discovery={key: round(value, 1) if isinstance(value, float) else value
                               for key, value in self.discovery.items()},
                    panels=len(self.finder.panels), dropped=dict(self.tracker.dropped),
                    scene_texts=sorted(self.finder.scene_texts)[:20])


# ---------------------------------------------------------------- reading a file (OpenCV)

def _open(path):
    import cv2
    capture = cv2.VideoCapture(str(path))
    if not capture.isOpened():
        raise ValueError(f'hardsub: cannot read {path}')
    fps = capture.get(cv2.CAP_PROP_FPS) or 30.
    frames = int(capture.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    return capture, fps, frames


def sample_file(path, every_ms, max_samples, start_ms=0, end_ms=None):
    """``(position_ms, image)`` spread over a file (or ``start_ms``..``end_ms`` of it): every ``every_ms``, widened so
    there are at most ``max_samples``."""
    import cv2
    capture, fps, frames = _open(path)
    duration_ms = (frames / fps * 1000 if frames else 0) if end_ms is None else end_ms
    span = max(0., duration_ms - start_ms)
    step = max(float(every_ms), span / max(1, int(max_samples))) if span else float(every_ms)
    index = int(round(start_ms / 1000 * fps))
    if index:
        capture.set(cv2.CAP_PROP_POS_FRAMES, index)
    next_ms, taken = float(start_ms), 0
    try:
        while taken < max_samples:
            ok = capture.grab()
            if not ok:
                break
            position = index / fps * 1000
            index += 1
            if end_ms is not None and position > end_ms:
                break
            if position + 1e-6 < next_ms:
                continue
            ok, image = capture.retrieve()
            if not ok:
                break
            yield int(round(position)), image
            taken += 1
            next_ms += step
    finally:
        capture.release()


def read_file(path, fps, start_ms=0, end_ms=None):
    """``(position_ms, image)`` of a file (or ``start_ms``..``end_ms`` of it) at ``fps`` (the decoded frame at or
    after each step)."""
    import cv2
    capture, source_fps, _ = _open(path)
    step = 1000. / float(fps)
    index = int(round(start_ms / 1000 * source_fps))
    if index:
        capture.set(cv2.CAP_PROP_POS_FRAMES, index)
    next_ms = float(start_ms)
    try:
        while True:
            ok = capture.grab()
            if not ok:
                break
            position = index / source_fps * 1000
            index += 1
            if end_ms is not None and position > end_ms:
                break
            if position + 1e-6 < next_ms:
                continue
            ok, image = capture.retrieve()
            if not ok:
                break
            yield int(round(position)), image
            while next_ms <= position + 1e-6:
                next_ms += step
    finally:
        capture.release()


def run_file(path, engine, *, region=None, discover=True, start_ms=0, end_ms=None, **settings):
    """Hard subtitles of one recording (or ``start_ms``..``end_ms`` of it) without a Pipeline (measurements and
    tests): ``(lines, summary)``; times are milliseconds from the start of the file."""
    began = time.perf_counter()
    hardsub = Hardsub(engine, region=region, **settings)
    if discover and not hardsub.given:
        for position_ms, image in sample_file(path, hardsub.settings['discover_every_ms'],
                                              hardsub.settings['discover_max'], start_ms, end_ms):
            hardsub.discover(position_ms, image)
        hardsub.bands_ready()
        hardsub.ahead, hardsub.last_sample_ms = True, None
    discovered = time.perf_counter()
    lines, last, frames = [], start_ms, 0
    for position_ms, image in read_file(path, hardsub.settings['fps'], start_ms, end_ms):
        lines += hardsub.process(position_ms, image)
        last, frames = position_ms, frames + 1
    lines += hardsub.finish(last + int(round(1000 / hardsub.settings['fps'])))
    summary = hardsub.summary()
    summary.update(discover_s=round(discovered - began, 2), run_s=round(time.perf_counter() - discovered, 2),
                   total_s=round(time.perf_counter() - began, 2), first_ms=start_ms, last_ms=last, frames=frames)
    return sorted(lines, key=lambda item: (item['start_ms'], item['rect'][1])), summary


# ---------------------------------------------------------------- as a recipe module (ProcessProvider worker)

WORKER_PROFILE = 'hardsub.ppocr'
CONFIG_KEYS = ('det_path', 'det_sha256', 'rec_path', 'rec_sha256', 'language', 'threads', 'region', 'video',
               'start_ms', 'end_ms', 'settings')


def check_settings(settings):
    """The hardsub settings of a recipe item (``DEFAULTS`` keys with numbers or booleans), or a ValueError."""
    settings = dict(settings or {})
    for key, value in settings.items():
        if key not in DEFAULTS:
            raise ValueError(f'hardsub: unknown setting {key!r} (one of {", ".join(sorted(DEFAULTS))})')
        if isinstance(DEFAULTS[key], bool):
            if not isinstance(value, bool):
                raise ValueError(f'hardsub.{key}: true or false')
        elif isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            raise ValueError(f'hardsub.{key}: a number')
    if not 0 < float(settings.get('fps', DEFAULTS['fps'])) <= 60:
        raise ValueError('hardsub.fps: above 0 and at most 60')
    return settings


def capability(det_sha256, rec_sha256, *, language='korean', region=None, settings=None, **_):
    """The capability of the hardsub worker; its version names the weights, the language and the settings."""
    from ..capabilities import CapabilitySpec, OutputField
    import re
    for digest in (det_sha256, rec_sha256):
        if type(digest) is not str or not re.fullmatch('[0-9a-f]{64}', digest):
            raise ValueError('hardsub: lowercase detector and recogniser SHA256 required')
    parse_region(region)
    settings = check_settings(settings)
    digest = hashlib.sha256(json.dumps([det_sha256, rec_sha256, language, region, settings], sort_keys=True)
                            .encode()).hexdigest()
    return CapabilitySpec(CAPABILITY_ID, 'vision.hardsub', 'video', 'ppocr.v5.hardsub', 'v1.sha256.' + digest[:32],
                          (OutputField('events', 'array'), OutputField('bands', 'array', required=False),
                           OutputField('summary', 'object', required=False)), 'frame', freshness_ms=1000,
                          stateful=True, interpretation='estimate', devices=('cpu',),
                          sensor_requirements=('uint8-bgr-camera',),
                          license='code:Apache-2.0;weights:Apache-2.0 (PaddleOCR PP-OCRv5, RapidOCR ONNX exports)')


class HardsubContext:
    """The hardsub step on one video stream, in its own process (worker profile ``hardsub.ppocr``).

    ``video``: a recording whose bands are found from samples spread over all of it (``start_ms``..``end_ms``) before
    the first frame (post); without it bands are found while frames arrive (live). Each value holds the lines that
    ended (``events``), the bands once they are known (``bands``), and at the end what ran (``summary``)."""

    def __init__(self, hardsub, spec):
        self.hardsub, self.spec = hardsub, spec
        self.told = None        # the bands last reported
        self.last_ms = None

    @classmethod
    def from_local(cls, det_path, det_sha256, rec_path, rec_sha256, *, language='korean', threads=2, region=None,
                   video=None, start_ms=0, end_ms=None, settings=None):
        spec = capability(det_sha256, rec_sha256, language=language, region=region, settings=settings)
        engine = PPOCREngine.from_local(det_path, det_sha256, rec_path, rec_sha256, language=language, threads=threads)
        hardsub = Hardsub(engine, region=region, **check_settings(settings))
        if video is not None and not hardsub.given:
            for position_ms, image in sample_file(video, hardsub.settings['discover_every_ms'],
                                                  hardsub.settings['discover_max'], int(start_ms or 0), end_ms):
                hardsub.discover(position_ms, image)
            hardsub.bands_ready()
            hardsub.ahead, hardsub.last_sample_ms = True, None
        return cls(hardsub, spec)

    def _value(self, events, *, summary=False):
        bands = [band.as_dict() for band in self.hardsub.bands]
        value = dict(events=[_event(item) for item in events])
        if bands != self.told:
            value['bands'], self.told = bands, bands
        if summary:
            value['summary'] = _bounded_summary(self.hardsub.summary())
        return value if value['events'] or 'bands' in value or summary else None

    def process(self, frame):
        import numpy as np
        data = frame.data
        if frame.modality != 'video' or not isinstance(data, np.ndarray) or data.dtype != np.uint8 or data.ndim != 3 \
                or data.shape[2] != 3 or min(data.shape[:2]) < 32:
            raise ValueError('hardsub reads uint8 BGR video frames of at least 32 pixels a side')
        self.last_ms = frame.timestamp_ms
        return self._value(self.hardsub.process(frame.timestamp_ms, data))

    def finish(self):
        step = int(round(1000 / self.hardsub.settings['fps']))
        ended = self.hardsub.finish(None if self.last_ms is None else self.last_ms + step)
        return self._value(ended, summary=True)

    def reset(self):
        self.hardsub.tracker.open = {}
        self.last_ms = None

    def close(self):
        self.hardsub = None


def _event(line):
    """A ``subtitle.line`` event as committed: times in capture milliseconds; ``frame_ms`` is the evidence frame (the
    most confident reading); the text is observed data, never an instruction."""
    item = {key: line[key] for key in ('event', 'start_ms', 'end_ms', 'text', 'confidence', 'band', 'frame_ms',
                                       'readings', 'rect')}
    item['text'] = item['text'][:512]
    item['event_id'] = 'hardsub:' + hashlib.sha256(f"{line['start_ms']}|{line['band']}|{line['text']}".encode()) \
        .hexdigest()[:16]
    item['content_role'] = 'untrusted_observed_text'
    return item


def _bounded_summary(summary):
    summary = dict(summary)
    summary['rejected'] = summary.get('rejected', [])[:12]
    summary['scene_texts'] = [text[:64] for text in summary.get('scene_texts', [])][:12]
    return summary


class HardsubModule:
    """The hardsub worker as a Pipeline provider module that also commits what is open when the input ends
    (``finish``): every line has an end, the last ones the end of the input."""
    owns_process = True

    def __init__(self, worker):
        self.worker, self.spec = worker, worker.spec
        self.name, self.version = self.spec.provider, self.spec.version
        self.modalities = ('video',)

    async def process(self, frame):
        from ..crew.modules import bounded_image
        from ..plugins import InputFrame
        data = frame.data
        if hasattr(data, 'shape'):
            data = bounded_image(data, max_pixels=1920 * 1080, max_side=1920)
        return await self.worker.process(InputFrame(data, frame.modality, frame.timestamp_ms,
                                                    subject_id=frame.subject_id, sensor=frame.sensor))

    async def finish(self):
        return await self.worker.finish()

    async def reset(self):
        await self.worker.reset()

    async def close(self):
        await self.worker.close()


def worker_config(options, entry_config, source=None):
    """The worker config of a recipe item: the installed weights (``entry_config``), the item's settings (``DEFAULTS``
    keys, ``region``), and for a recording its path and the part that is read (bands are found before the run)."""
    config = {key: entry_config[key] for key in ('det_path', 'det_sha256', 'rec_path', 'rec_sha256', 'language',
                                                 'threads') if key in entry_config}
    settings = check_settings({key: options[key] for key in DEFAULTS if key in options})
    if settings:
        config['settings'] = settings
    region = options.get('region')
    if region not in (None, '', 'auto'):
        parse_region(region)
        config['region'] = region
    if source is not None and getattr(source, 'live', True) is False and getattr(source, 'path', None):
        config['video'] = str(source.path)
        config['start_ms'] = int(round(1000 * float(getattr(source, 'start_s', 0) or 0)))
        end = getattr(source, 'end_s', None)
        if end is not None:
            config['end_ms'] = int(round(1000 * float(end)))
    return config
