"""Trusted local tree parameters, without deserializing executable model objects."""
import math,struct
def predict(model,features):
    values=[struct.unpack('f',struct.pack('f',features[key]))[0] for key in model['features']]
    logit=model['base']
    for tree in model['trees']:
        row=tree[0]
        while len(row)>1:
            idx,bound,l,r,missing_left=row
            x=values[idx]
            left=missing_left if math.isnan(x) else x<=bound
            row=tree[l if left else r]
        logit+=row[0]
    return 1/(1+math.exp(-model['intercept']-model['slope']*logit))
