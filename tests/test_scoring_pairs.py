"""An event's end is found by its track and its start, not by its index within the track: with the upstream person-track
lane, L1 and every L2 interval keep the same track ids and each lane numbers its matches from 1, so (track, index) held
2-5 ends and the scorer stretched events by 4-10 s (docs/measurements/counting-gaps-analysis-2026-12-01.md). The
same for ``counting.event_rows``: two tracks can start a match on the same frame."""
import unittest

from gamst.counting import event_rows
from gamst.eval import multi_person as M


def matched(track, start, end, index=1, **extra):
    return dict(event='exemplar.matched', track_id=track, track_index=index, index=index, start_ms=start, end_ms=end,
                who='P', **extra)


def ended(track, start, end, index=1):
    return dict(event='exemplar.ended', track_id=track, track_index=index, index=index, start_ms=start, end_ms=end)


class Occurrences(unittest.TestCase):
    def test_lanes_that_share_a_track_and_restart_their_index_do_not_stretch_events(self):
        # L1 counts two matches of person-1 (index 1 and 2); an L2 interval on the same track numbers its own from 1
        events = [matched('person-1', 1000, 1300, 1), ended('person-1', 1000, 1500, 1),
                  matched('person-1', 4000, 4300, 2), ended('person-1', 4000, 4600, 2),
                  matched('person-1', 9000, 9200, 1), ended('person-1', 9000, 9400, 1)]
        found = M.occurrences(events, 0)
        self.assertEqual([(item['start'], item['end']) for item in found], [(1., 1.5), (4., 4.6), (9., 9.4)])

    def test_one_start_has_one_end_and_a_match_without_one_keeps_its_own(self):
        events = [matched('a', 1000, 1300), ended('a', 1000, 1700), ended('a', 1000, 1500),
                  matched('b', 1000, 1250)]          # two lanes ended the same match: the earliest end
        found = {item['track_id']: (item['start'], item['end']) for item in M.occurrences(events, 0)}
        self.assertEqual(found, dict(a=(1., 1.5), b=(1., 1.25)))


class EventRows(unittest.TestCase):
    def test_two_tracks_that_start_on_the_same_frame_keep_their_own_ends(self):
        record = dict(id='r1', subject_id='u', timestamp_ms=1,
                      observation=dict(capability=dict(id='temporal.exemplar_events'),
                                       value=dict(events=[matched('a', 1000, 1100, reference='slam'),
                                                          matched('b', 1000, 1100, reference='slam'),
                                                          dict(ended('b', 1000, 1900), reference='slam'),
                                                          dict(ended('a', 1000, 1400), reference='slam')])))
        rows = event_rows([record], event='exemplar.matched')
        self.assertEqual({row['track_id']: row['end_ms'] for row in rows}, dict(a=1400, b=1900))
        self.assertEqual(len(event_rows([record])), 2)      # the ends are folded into their rows


if __name__ == '__main__':
    unittest.main()
