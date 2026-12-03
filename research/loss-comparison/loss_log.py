"""Joint negative log likelihood on the complete canonical timing distribution."""
import numpy as np

def loss_and_grad(p,y,K):
    p=np.asarray(p,dtype=np.float64);y=np.asarray(y,dtype=int);K=np.asarray(K,dtype=int)
    if p.ndim!=2 or p.shape[1]!=129 or y.shape!=(len(p),) or K.shape!=(len(p),):raise ValueError('Shape mismatch')
    if np.any((K<1)|(K>128)) or np.any(~((y==128)|((y>=0)&(y<K)))):raise ValueError('Invalid target/grid')
    v=p[np.arange(len(p)),y]
    if np.any(~np.isfinite(v)) or np.any(v<=0):raise ValueError('Invalid realized probability')
    g=np.zeros_like(p);g[np.arange(len(p)),y]=-1/v
    return -np.log(v),g
