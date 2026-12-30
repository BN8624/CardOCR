"""Independent original row-position veto; not a value correctness proof."""
from statistics import median
def physical_bands(columns,tolerance=.0045):
    events=sorted((float(y),k) for k,ys in columns.items() for y in ys)
    groups=[]
    for y,k in events:
        if groups and y-groups[-1][0][0]<=tolerance:groups[-1].append((y,k))
        else:groups.append([(y,k)])
    out=[];ambiguous=[]
    for g in groups:
        channels={k for y,k in g}
        y=float(median(q for q,k in g))
        if len(channels)>=2:
            out.append(y)
            if len(channels)!=len(g):ambiguous.append(y)
        else:ambiguous.append(y) # single-lane orphan is not an inventory proof
    return out,ambiguous

def match_positions(physical,extracted,tolerance=.0065):
    # Every physical/extracted row must have exactly one position match.
    physical=list(map(float,physical));extracted=list(map(float,extracted))
    left=[sum(abs(a-b)<=tolerance for b in extracted) for a in physical]
    right=[sum(abs(a-b)<=tolerance for a in physical) for b in extracted]
    return dict(ok=all(n==1 for n in left+right),missing=sum(n==0 for n in left),extra=sum(n==0 for n in right),ambiguous=sum(n>1 for n in left+right),physical=len(physical),extracted=len(extracted))

def inventory_ids(page,height,physical,extracted,tolerance=.0065):
    """Generate all inventory IDs from physical centroids, never extracted rows."""
    ids=[f"p{page}:y{round(float(y)*height)}" for y in physical]
    links=[]
    for y in extracted:
        matches=[ident for pos,ident in zip(physical,ids) if abs(float(y)-float(pos))<=tolerance]
        links.append(matches[0] if len(matches)==1 else None)
    return ids,links
