"""A bar of work/fused.json, read through one place (stage 2A): what each engine read in it, placed in the bar by
fuse.py (readings.py), and the version the pipeline adopted (fuse.decide, the corrections, arbitrate.py).

  reading(bar, 'audiveris' | 'homr')   one engine's events, None where that engine has no reading of the bar
  adopted(bar)                          the adopted events (None in a bar not decided yet)

The steps after fuse.py read a bar's notes only through these two, so that where they are kept can change in one
place."""

ENGINES = {'audiveris': 'a', 'homr': 'h'}


def reading(bar, engine):
    return bar.get(ENGINES[engine])


def adopted(bar):
    return bar.get('events')
