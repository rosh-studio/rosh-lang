"""The reported long line parses in time that grows in step with its length.

The same fix is tested more widely in rosh-portal/tests/test_slow_parse.py.
"""
import time

from rosh_lang.parser import parse_string


def _timed(words):
    source = "set a to " + "please " * words
    times = []
    for _ in range(3):
        started = time.perf_counter()
        programme = parse_string(source)
        times.append(time.perf_counter() - started)
        if times[-1] > 1:
            break
    assert [(s.target, s.value) for s in programme.statements] == [("a", "please")]
    return min(times)


def test_repeated_courtesies_do_not_grow_with_the_square():
    short, long = _timed(900), _timed(7_200)
    # Eight times the length: linear is about 8 times slower, quadratic 64.
    assert long < 24 * max(short, 0.005), f"{short:.4f}s -> {long:.4f}s"
