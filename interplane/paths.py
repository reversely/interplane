"""Repository and local-state locations. Local state lives under .state/ (git-ignored)."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATE = Path(os.environ.get('INTERPLANE_STATE', ROOT / '.state'))
DATA = STATE / 'inputs' / 'nomad'          # mirrors the NOMAD upload's raw/ layout
WEIGHTS = STATE / 'weights' / 'dinov2_vits14_pretrain.pth'
TOKENS = STATE / 'tokens'                  # frozen encoder tokens, content-addressed
RUNS = STATE / 'runs'                      # fitted heads, score maps, receipts
MANIFEST = ROOT / 'config' / 'nomad_inputs.json'
ENCODER_CONFIG = ROOT / 'config' / 'encoder.json'
MODELS = ROOT / 'models'
