"""Pixel heads on W (9 native) + E (384 frozen tokens) features, and their overlap-grid scoring.

Two models are kept:

* ``linear``  W+E logistic regression on final-block tokens (the archived
  overlap baseline, 43.59% five-region Dice).
* ``joint``   16-unit tanh head on block-6 tokens, trained with course weights
  on drawn rows, ranked-difficulty weights on unmarked rows and a centerline
  penalty (48.81% five-region Dice on the same nine drawings).

Both are scored on the half-stride grid: every 224-pixel core is scored in
each tiling that contains it, the nonlinearity is applied per view, and
coincident logits are averaged.
"""
from dataclasses import dataclass

import numpy as np
from scipy import ndimage
from scipy.spatial import cKDTree
from scipy.stats import rankdata

from . import encoder, native
from .metrics import thin

DIM = native.DIM + encoder.CHANNELS
SAMPLES = 4096
WIDTH, EPOCHS, BATCH, LR, WEIGHT_DECAY = 16, 12, 1024, 1e-3, 0.01


@dataclass
class Head:
    """Standardize -> (linear | Linear(393,16)-tanh-Linear(16,1)). ``first`` is (393, k)."""
    kind: str            # 'linear' or 'tanh'
    block: str           # 'final' or 'middle'
    mean: np.ndarray
    scale: np.ndarray
    first: np.ndarray
    bias: np.ndarray
    last: np.ndarray | None = None
    intercept: np.ndarray | None = None

    @classmethod
    def load(cls, path, kind, block):
        with np.load(path, allow_pickle=False) as a:
            if kind == 'linear':
                return cls('linear', block, a['mean'], a['scale'], a['coefficients'].T.astype(np.float64),
                           a['intercept'].astype(np.float64))
            return cls('tanh', block, a['mean'], a['scale'], a['first'], a['bias'], a['last'], a['intercept'])

    def save(self, path):
        if self.kind == 'linear':
            np.savez_compressed(path, method=np.array('W+E'), mean=self.mean, scale=self.scale,
                                coefficients=self.first.T, intercept=self.bias, iterations=np.array([0]))
        else:
            np.savez_compressed(path, mean=self.mean, scale=self.scale, first=self.first, bias=self.bias,
                                last=self.last, intercept=self.intercept)

    def rows(self, x):
        """Logits for already-assembled W+E rows (N x 393)."""
        hidden = ((x - self.mean) / self.scale) @ self.first + self.bias
        return self._out(hidden.astype(np.float32))

    def _out(self, hidden):
        if self.kind == 'linear':
            return hidden[..., 0].astype(np.float32)
        return (np.tanh(hidden) @ self.last + self.intercept[0]).astype(np.float32)


def overlap_scores(head: Head, image, pitch_nm):
    """Dense logit map on the stride-112 grid (per-view nonlinearity, then mean of coincident views)."""
    tokens = encoder.tokens(image, head.block, encoder.STRIDE)
    feats = native.features(image, pitch_nm)
    w = head.first / head.scale[:, None]
    b = head.bias - head.mean @ w
    k = w.shape[1]
    total = np.zeros(image.shape, np.float64)
    count = np.zeros(image.shape, np.uint8)
    for i, (y, x) in enumerate(encoder.origins(image.shape, encoder.STRIDE)):
        h, wd = min(encoder.CORE, image.shape[0] - y), min(encoder.CORE, image.shape[1] - x)
        region = np.s_[y:y + h, x:x + wd]
        projected = np.asarray(tokens[i]).transpose(1, 2, 0) @ w[native.DIM:]
        hidden = feats[region].reshape(-1, native.DIM) @ w[:native.DIM]
        hidden += encoder.expand(projected, h, wd).reshape(-1, k)
        hidden += b
        total[region] += head._out(hidden.astype(np.float32)).reshape(h, wd)
        count[region] += 1
    if not count.all() or not np.isfinite(total).all():
        raise ValueError('Incomplete or nonfinite score map')
    return (total / count).astype(np.float32)


# ---------------------------------------------------------------- training rows

def sample_indices(mask, seed):
    """4096 drawn + 4096 unmarked flat indices, without replacement."""
    rng = np.random.default_rng(seed)
    flat = mask.ravel()
    pos, neg = np.flatnonzero(flat), np.flatnonzero(~flat)
    return np.concatenate((rng.choice(pos, min(SAMPLES, len(pos)), replace=False),
                           rng.choice(neg, min(SAMPLES, len(neg)), replace=False)))


def assemble(image, pitch_nm, indices, block):
    """W+E rows at flat indices, tokens taken from the non-overlapping stride-224 grid."""
    feats = native.features(image, pitch_nm).reshape(-1, native.DIM)[indices]
    toks = encoder.sample(encoder.tokens(image, block, encoder.CORE), image.shape, indices)
    return np.column_stack((feats, toks))


def field_seed(field, offset=0):
    return int(field[1:]) + offset


def course_weights(mask, indices):
    """Drawn rows weighted by inverse occupancy of their nearest skeleton site (same component).

    Thick or heavily sampled stretches of a drawing count no more than thin ones;
    total drawn mass is unchanged. Unmarked rows keep weight 1.
    """
    positive = mask.ravel()[indices]
    count = int(positive.sum())
    labels, _ = ndimage.label(mask, structure=np.ones((3, 3), bool))
    skeleton = thin(mask)
    sites = np.argwhere(skeleton)
    site_comp = labels[skeleton]
    points = np.column_stack(np.unravel_index(indices[positive], mask.shape))
    comps = labels.ravel()[indices[positive]]
    mapped = np.empty(count, np.int64)
    for c in np.unique(comps):
        rows = comps == c
        avail = np.flatnonzero(site_comp == c)
        if not len(avail):
            raise ValueError('A sampled drawn component has no skeleton')
        s = sites[avail]
        dist, idx = cKDTree(s).query(points[rows], k=min(2, len(s)))
        if idx.ndim == 1:
            sel = idx
        else:
            sel = idx[:, 0].copy()
            for j in np.flatnonzero(dist[:, 0] == dist[:, 1]):   # exact ties -> first site in row-major order
                d = s - points[rows][j]
                sel[j] = np.argmin(np.einsum('ij,ij->i', d, d))
        mapped[rows] = avail[sel]
    occupancy = np.bincount(mapped, minlength=len(sites))
    represented = np.count_nonzero(occupancy)
    w = np.ones(len(indices))
    w[positive] = (count / represented) / occupancy[mapped]
    return w


def difficulty_weights(teacher_logits, labels):
    """Unmarked rows weighted by (2*rank - 1)/n of a teacher logit; mean weight stays 1.

    Equals the expected weight when each unmarked row competes in a uniform pair
    and the higher-scoring row is kept. Drawn rows keep weight 1.
    """
    w = np.ones(len(labels))
    ranks = rankdata(teacher_logits[~labels], method='average')
    w[~labels] = (2 * ranks - 1) / len(ranks)
    return w


def centerline_penalty(site_logits_by_field):
    """Mean over training drawings of (1 - mean sigmoid(logit) on that drawing's skeleton)."""
    import torch
    return torch.stack([1.0 - z.sigmoid().mean() for z in site_logits_by_field]).mean()


# ---------------------------------------------------------------- fitting

def fit_linear(x, y, block='final'):
    from sklearn.linear_model import LogisticRegression
    from sklearn.preprocessing import StandardScaler
    scaler = StandardScaler().fit(x)
    model = LogisticRegression(C=1, solver='lbfgs', max_iter=1000, random_state=0)
    model.fit(scaler.transform(x), y.astype(int))
    if model.n_iter_[0] >= model.max_iter:
        raise ValueError('Logistic fit did not converge')
    return Head('linear', block, scaler.mean_, scaler.scale_, model.coef_.T.astype(np.float64),
                model.intercept_.astype(np.float64))


def fit_tanh(x, y, weights, sites, lengths, seed=0, penalty=True, progress=None):
    """Weighted BCE (+ centerline penalty over all training skeleton sites every step)."""
    import torch
    from sklearn.preprocessing import StandardScaler
    scaler = StandardScaler().fit(x)
    xs = torch.from_numpy(scaler.transform(x).astype(np.float32))
    ys = torch.from_numpy(y.astype(np.float32))
    ws = torch.from_numpy(weights.astype(np.float32))
    ss = torch.from_numpy(scaler.transform(sites).astype(np.float32))
    torch.set_num_threads(2)
    torch.use_deterministic_algorithms(True)
    with torch.random.fork_rng(devices=[]):
        torch.random.default_generator.manual_seed(seed)
        model = torch.nn.Sequential(torch.nn.Linear(x.shape[1], WIDTH), torch.nn.Tanh(), torch.nn.Linear(WIDTH, 1))
        order = torch.Generator().manual_seed(seed)
        opt = torch.optim.AdamW(model.parameters(), lr=LR, weight_decay=WEIGHT_DECAY)
        history = []
        for epoch in range(EPOCHS):
            total = extra = 0.
            for ids in torch.randperm(len(ys), generator=order).split(BATCH):
                opt.zero_grad(set_to_none=True)
                loss = torch.nn.functional.binary_cross_entropy_with_logits(
                    model(xs[ids]).flatten(), ys[ids], weight=ws[ids])
                term = centerline_penalty(model(ss).flatten().split(lengths)) if penalty else torch.zeros(())
                (loss + term).backward()
                opt.step()
                total += loss.item() * len(ids)
                extra += term.item() * len(ids)
            history.append(dict(epoch=epoch + 1, bce=total / len(ys), penalty=extra / len(ys)))
            if progress:
                progress(history[-1])
        first, last = model[0], model[2]
        head = Head('tanh', 'middle', scaler.mean_, scaler.scale_, first.weight.detach().numpy().T.astype(np.float32),
                    first.bias.detach().numpy(), last.weight.detach().numpy().ravel(), last.bias.detach().numpy())
    return head, history
