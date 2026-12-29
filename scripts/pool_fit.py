"""Approximate landmarks picked manually in P05 and P01, 1229 x 1536.
Run with scipy. Units follow pool_study.py. No physical scale calibration.
"""
import numpy as np
from scipy.optimize import least_squares

# x,y,z and image u,v. Ladder excluded from fit.
front = [
    (-1.3,1.6,2.12,112,614),(-1.3,1.6,3.85,112,299),
    (.6,1.6,2.12,490,616),(.6,1.6,3.85,490,299),
    (.8,1.4,0,577,1036),(.8,1.4,2,582,640),
    (-1.35,1.33,.91,124,881),(.6,1.6,4.97,502,78),
    (2.3,2.46,.24,796,941),(3.45,3.7,.63,1033,860)]
side = [
    (.6,1.6,2.12,104,905),(.6,1.6,3.85,104,470),
    (.8,1.4,0,221,1460),(.8,1.4,2,229,934),
    (3.45,3.7,.63,386,1093),(5.65,3.7,.63,729,1070)]
ladder = [[3.2,-2.075,.815],[3.85,-2.075,.815]]


def project(params, points):
    x,y,z,yaw,pitch,f = params
    dx,dy,dz = (np.array(points)[:,:3]-[x,y,z]).T
    right = dx*np.cos(yaw)-dy*np.sin(yaw)
    ahead = dx*np.sin(yaw)+dy*np.cos(yaw)
    up = dz*np.cos(pitch)-ahead*np.sin(pitch)
    depth = ahead*np.cos(pitch)+dz*np.sin(pitch)
    return np.array([614.5,768])+np.column_stack((right,-up))*f/depth[:,None]


def fit(points):
    def errors(p):
        return (project(p,points)-np.array(points)[:,3:]).ravel()
    result = least_squares(errors,[1,-10,1.6,0,0,2200],
                           bounds=([-12,-35,.5,-1,-.5,900],[16,-5,5,1,.5,6500]))
    print('Pose', result.x.round(4), 'RMS px per point',
          round(np.sqrt(np.sum(result.fun**2)/len(points)),1))
    print('Ladder prediction', project(result.x,ladder).round())
    return result.x


if __name__ == '__main__':
    # Use both images to refine R2, so these are in-sample residuals.
    revised = [[3.52,1.65,.385],[3.95,1.65,.385]]
    for points, observed in [(front,[[1072,966],[1158,966]]),
                             (side,[[697,1276],[777,1276]])]:
        pose = fit(points)
        for pair in (ladder,revised):
            distance = np.linalg.norm(project(pose,pair)-observed,axis=1)
            print('Mean ladder error (px)',round(distance.mean(),1))
