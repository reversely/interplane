"""Apply a frozen correction to the whole TEM collection (46 fields) and measure every field.

The collection head is the joint recipe trained on all nine annotated fields, without SBF-SEM rows, with
the threshold calibrated on those fields. The correction is applied with the parameters frozen at
submission. Annotated fields are in this head's training data, so their numbers describe the deployed
pipeline, not an evaluation; the held-out scores remain the only evaluation.
"""
import time

from . import morphology, rules, sources, training

FOLD = 'collection'


def head():
    return training.cached_fit(FOLD, sorted(sources.marked()), [])


def _brief(m):
    return dict(course_um=m['course_um'], pieces=m['pieces'], continuity=m['continuity'],
                interruptions_per_10um=m['interruptions']['per_10um'],
                thickness_median_nm=m['thickness_nm']['median'])


def apply(params, progress=None):
    """Per-field morphology with and without the correction, for every manifest field."""
    started = time.monotonic()
    _, receipt = head()
    threshold = receipt['threshold']
    marked = set(sources.marked())
    fields = {}
    names = sorted(sources.manifest()['fields'])
    for i, f in enumerate(names, 1):
        if progress:
            progress(dict(step=f'measuring {f}', detail=f'{i} of {len(names)}'))
        entry = sources.manifest()['fields'][f]
        image, _, pitch = sources.tem_field(f)
        score = training.score_map(FOLD, [], f)
        control = score >= threshold
        corrected = rules.continuity(score, threshold, pitch, **params)
        fields[f] = dict(region=entry.get('group'), role=entry['role'], pitch_nm=round(pitch, 3),
                         in_training=f in marked,
                         control=_brief(morphology.measure(image, control, pitch)),
                         corrected=_brief(morphology.measure(image, corrected, pitch)))
    return dict(fields=fields, params=params, threshold=threshold, head_sha256=receipt['head_sha256'],
                head='joint recipe on the nine annotated fields, no SBF-SEM; TEM-calibrated threshold',
                seconds=round(time.monotonic() - started, 1))
