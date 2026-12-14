import scipy.io
import numpy as np
import os

# 1. Load one JointAngle .mot (reference)
def read_mot(path):
    with open(path) as f:
        lines = f.readlines()
    header_end = next(i for i,l in enumerate(lines) if l.strip()=='endheader')
    cols = lines[header_end+1].strip().split('\t')
    data = np.array([[float(x) for x in row.strip().split('\t')]
                     for row in lines[header_end+2:] if row.strip()])
    return cols, data

cols, data = read_mot(
    r'C:\VIKZ\Gate2_Data\Gait120-EMG\Gait120_001_to_010\S001\JointAngle\LevelWalking\Trial01\step01.mot'
)
print("Columns:", cols)
print("Shape:", data.shape)   # (n_frames, 40)
print("Time range:", data[:,0].min(), '→', data[:,0].max(), 's')
print("Knee angle R range:", data[:, cols.index('knee_angle_r')].min(),
      '→', data[:, cols.index('knee_angle_r')].max(), '°')

# 2. Peek EMG
emg = scipy.io.loadmat(
    r'C:\VIKZ\Gate2_Data\Gait120-EMG\Gait120_001_to_010\S001\EMG\ConvertedData.mat'
)
print("\nEMG keys:", [k for k in emg.keys() if not k.startswith('_')])