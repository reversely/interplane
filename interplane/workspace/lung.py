"""Register the NOMAD lung subset as a workspace collection, through the verified source readers."""
from .. import sources
from .images import add_image


def lung(root):
    man = sources.manifest()
    records = []
    for name, entry in man['fields'].items():
        image, drawing, pitch = sources.tem_field(name)
        extra = {}
        if drawing is not None:
            extra = dict(drawing=drawing, drawing_source=entry['drawing']['path'])
        records.append(add_image(root, image, name=name, kind='TEM', source=entry['image']['path'],
                                 source_hash=entry['image']['sha256_uint8_c_order'], pitch=[pitch, pitch],
                                 calibration='NeXus axes', group=entry.get('group'), **extra))
    for plane in sources.SBF_PLANES:
        extra = {}
        if plane == '0031':
            extra = dict(drawing=sources.sbf_plane('0031_Basalamina'),
                         drawing_source=f'{sources.SBF_PREFIX}0031_Basalamina.nxs')
        records.append(add_image(root, sources.sbf_plane(plane), name=plane, kind='SBF-SEM',
                                 source=f'{sources.SBF_PREFIX}{plane}.nxs', source_hash=sources.SBF_FILES[plane],
                                 pitch=[sources.SBF_PITCH_NM] * 2, calibration='NeXus axes', **extra))
    return dict(title='Human lung · Os80_IIb', origin='https://nomad.physik.hu-berlin.de/', records=records,
                repeats=man['repeat_translations'], step_nm=None,
                depth_note='Cut step unverified (README ≈70 nm section; NeXus 0028 sample 50 nm)')
