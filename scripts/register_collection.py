"""Register every TEM field of the NOMAD upload in config/nomad_inputs.json (46 fields).

Existing entries are kept unchanged. Each new field is downloaded at native resolution, read from its
NeXus dataset, checked to be a uint8 2048 x 2048 array with a uniform nm calibration, and recorded with its
array SHA-256 (trust on first download; later reads must match). New fields have role "unannotated" and
the region (exclusion group) the manifest assigns them, or null for fields outside every annotated
region. They are never scored: no drawing exists.

    uv run python scripts/register_collection.py
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from interplane import sources  # noqa: E402

DATASET = '/entry1/measurement/event1/image1/image_2d/real'
MANIFEST = ROOT / 'config' / 'nomad_inputs.json'


def main():
    man = json.loads(MANIFEST.read_text(encoding='utf-8'))
    region = {f: g for g, members in man['exclusion_groups'].items() for f in members}
    added = []
    for n in range(1, 47):
        field = f'T{n:02d}'
        if field in man['fields']:
            continue
        relative = f'TEM_nxs_files/Os80_IIb_{n:02d}.nxs'
        path = sources.download(relative)
        data, steps = sources._read(path, DATASET, True)
        if data.dtype.name != 'uint8' or list(data.shape) != man['shape_yx']:
            raise SystemExit(f'{relative}: expected uint8 {man["shape_yx"]}, got {data.dtype} {data.shape}')
        if abs(steps[0] - steps[1]) > 1e-6 * steps[0]:
            raise SystemExit(f'{relative}: anisotropic calibration {steps}')
        man['fields'][field] = dict(group=region.get(field), role='unannotated', image=dict(
            path=relative, dataset=DATASET, sha256_uint8_c_order=sources.array_sha256(data),
            axis_i_step_nm=steps[0], axis_j_step_nm=steps[1]))
        added.append(field)
        print(f'{field} {region.get(field) or "-"} {steps[0]:.3f} nm/px', flush=True)
    man['fields'] = dict(sorted(man['fields'].items()))
    MANIFEST.write_bytes((json.dumps(man, indent=2, ensure_ascii=False) + '\n').encode('utf-8'))
    print(f'registered {len(added)} new fields; manifest has {len(man["fields"])}')


if __name__ == '__main__':
    main()
