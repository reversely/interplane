"""NOMAD reference operator. numpy, scipy. All lengths in nm. Run directly for checks."""
import numpy as np
from scipy.ndimage import map_coordinates, distance_transform_edt

def reconstruct(masks, spacing, valid=None):
    """Aligned local SBF masks z,y,x; valid marks supported voxels. Crop with margin."""
    a=np.asarray(masks,bool)
    if a.ndim!=3 or len(a)<2: raise ValueError("need serial zyx masks")
    support=np.ones_like(a) if valid is None else np.asarray(valid,bool)
    if support.shape!=a.shape: raise ValueError("support shape")
    fields=[]
    for m,v in zip(a,support):
        if not (m & v).any() or not (~m & v).any():
            fields.append(np.full(m.shape,np.nan))
            continue
        d=distance_transform_edt(~m,sampling=spacing[1:])-distance_transform_edt(m,sampling=spacing[1:])
        d[~v]=np.nan
        fields.append(d)
    return np.stack(fields)

def section(field,spacing,center,angle,pixel,slab=0,shape=(129,129),step=2):
    """center in local physical zyx. Rotate about local y. Output occupancy and support.
    Orient patch in xy so y follows trace. Slab uses midpoint quadrature.
    """
    if pixel<=0 or step<=0 or slab<0 or np.min(spacing)<=0: raise ValueError('invalid sampling')
    y,x=[(np.arange(n)-(n-1)/2)*pixel for n in shape]
    Y,X=np.meshgrid(y,x,indexing='ij')
    s,c=np.sin(np.radians(angle)),np.cos(np.radians(angle))
    n=max(1,int(np.ceil(slab/step)))
    out=np.zeros(shape); ok=np.ones(shape,bool)
    for w in ((np.arange(n)+.5)/n-.5)*slab:
        q=[(u+offset)/pitch for u,offset,pitch in zip(
            (X*s+w*c,Y,X*c-w*s),center,spacing)]
        v=map_coordinates(field,q,order=1,mode='constant',cval=np.nan)
        ok &= np.isfinite(v)
        out += v<=0
    return np.where(ok,out/n,np.nan),ok

def widths(mask,pixel):
    """Width along x of single interior run on each fully supported row. NaN = excluded."""
    a=np.asarray(mask,float)
    m=a>=.5
    k=np.count_nonzero(np.diff(m.astype(int),axis=1)==1,axis=1)
    eligible=np.isfinite(a).all(axis=1)&~m[:,0]&~m[:,-1]&(k==1)
    return np.where(eligible,m.sum(axis=1)*pixel,np.nan)

def compare(field,spacing,center,tem_mask,pixel,slab,angles=range(-60,61,5)):
    """TEM patch aligned to local tangent. Common rows for all scoreable angles."""
    t=widths(tem_mask,pixel)
    rows=[]
    for angle in angles:
        a,_=section(field,spacing,center,angle,pixel,slab,tem_mask.shape)
        w=widths(a,pixel)
        rows.append((angle,w))
    use=np.isfinite(t)
    for _,w in rows:
        if np.any(np.isfinite(t+w)): use &= np.isfinite(w)
    for angle,w in rows:
        good=use & np.isfinite(w)
        yield dict(angle_deg=int(angle),rows=int(good.sum()),
                   median_abs_delta_nm=float(np.median(np.abs(w[good]-t[good]))) if good.any() else None)

if __name__=='__main__':
    pitch=(70,2,2); origin=(210,100,400)
    m=np.zeros((7,101,401),bool); m[:,:,176:226]=True
    f=reconstruct(m,pitch)
    def cut(theta,slab=0): return section(f,pitch,origin,theta,1,slab,(51,321))[0]
    for theta in [0,30,60]:
        measured=np.median(widths(cut(theta),1))
        assert abs(measured-100/np.cos(np.radians(theta)))<=2
        print(theta,measured)
    assert np.any((cut(30,60)>0)&(cut(30,60)<1))
    assert np.isnan(section(f,pitch,(0,100,400),45,2)[0]).any()
    assert not np.isfinite(widths([[0,1,0,1,0],[1,1,0,0,0]],2)).any()
    result=list(compare(f,pitch,origin,cut(30,60),1,60))
    assert len(result)==25 and result[6]['median_abs_delta_nm']==result[18]['median_abs_delta_nm']==0
    print('25 angles, symmetric solutions, finite slab, clipping and exclusion checks passed')
