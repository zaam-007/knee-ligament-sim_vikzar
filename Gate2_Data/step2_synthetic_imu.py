"""Step 2: Generate OpenSim 4.6 synthetic IMU orientation (.sto) files from Gait120 .trc markers.

Builds right-handed anatomical segment frames (+X anterior, +Y proximal/up, +Z right)
for pelvis, thighs, shanks, and feet, converts them to scalar-first quaternions (w, x, y, z),
and writes both clean and noise-injected .sto files ready for OpenSim IMUInverseKinematicsTool.
"""

import glob
import os
import numpy as np
from scipy.spatial.transform import Rotation


DATA_ROOT = r"C:\VIKZ\Gate2_Data\Gait120-EMG\Gait120_001_to_010"
OUT_ROOT = r"C:\VIKZ\Gate2_Data\synthetic_imu"

IMU_LABELS = [
    "pelvis_imu",
    "femur_r_imu",
    "tibia_r_imu",
    "calcn_r_imu",
    "femur_l_imu",
    "tibia_l_imu",
    "calcn_l_imu",
]


def parse_trc(trc_path):
    """Read an OpenSim .trc file and return (data_rate, times, markers_m)."""
    with open(trc_path, "r", encoding="utf-8") as f:
        lines = f.readlines()

    meta_vals = lines[2].strip().split("\t")
    data_rate = float(meta_vals[0])
    units = meta_vals[4].strip().lower() if len(meta_vals) > 4 else "mm"
    scale = 0.001 if units == "mm" else 1.0

    raw_names = lines[3].strip().split("\t")[2:]
    marker_names = [name.strip() for name in raw_names if name.strip()]

    rows = [
        [float(x) for x in line.strip().split("\t")]
        for line in lines[5:]
        if line.strip()
    ]
    arr = np.asarray(rows, dtype=np.float64)
    times = arr[:, 1]
    coords = arr[:, 2:] * scale

    markers = {
        name: coords[:, 3 * idx : 3 * idx + 3]
        for idx, name in enumerate(marker_names)
    }
    return data_rate, times, markers


def _normalize(v):
    """Normalize an (N, 3) array of 3D vectors along axis 1."""
    norms = np.linalg.norm(v, axis=1, keepdims=True)
    return v / np.maximum(norms, 1e-12)


def _make_frame_from_y_and_lat(y_vec, lat_vec, side):
    """Build (N, 3, 3) right-handed [x_fwd, y_up, z_right] matrices from proximal and lateral vectors."""
    y = _normalize(y_vec)
    # Right lateral points toward +Z; left lateral points toward -Z.
    x_raw = np.cross(y, lat_vec) if side == "r" else np.cross(lat_vec, y)
    x = _normalize(x_raw)
    z = _normalize(np.cross(x, y))
    return np.stack([x, y, z], axis=2)


def _make_foot_frame(heel, toe, ankle):
    """Build (N, 3, 3) right-handed [x_fwd, y_up, z_right] matrices for a foot segment."""
    x = _normalize(toe - heel)
    z = _normalize(np.cross(x, ankle - heel))
    y = _normalize(np.cross(z, x))
    return np.stack([x, y, z], axis=2)


def compute_segment_rotations(markers):
    """Compute (N, 3, 3) world-to-segment orientation matrices for 7 lower-body segments."""
    m_asi = 0.5 * (markers["RASI"] + markers["LASI"])
    m_psi = 0.5 * (markers["RPSI"] + markers["LPSI"])

    # Pelvis frame (+X fwd, +Y up, +Z right)
    z_pelv_raw = markers["RASI"] - markers["LASI"]
    v_fwd = m_asi - m_psi
    y_pelv = _normalize(np.cross(z_pelv_raw, v_fwd))
    x_pelv = _normalize(np.cross(y_pelv, z_pelv_raw))
    z_pelv = _normalize(np.cross(x_pelv, y_pelv))
    r_pelvis = np.stack([x_pelv, y_pelv, z_pelv], axis=2)

    # Approximate hip joint centers in the pelvis frame (Bell/Davis-style proportions)
    pelvis_width = np.linalg.norm(markers["RASI"] - markers["LASI"], axis=1, keepdims=True)
    pelvis_depth = np.linalg.norm(m_asi - m_psi, axis=1, keepdims=True)
    hip_r = m_asi - 0.24 * pelvis_depth * x_pelv - 0.30 * pelvis_width * y_pelv + 0.36 * pelvis_width * z_pelv
    hip_l = m_asi - 0.24 * pelvis_depth * x_pelv - 0.30 * pelvis_width * y_pelv - 0.36 * pelvis_width * z_pelv

    return {
        "pelvis_imu": r_pelvis,
        "femur_r_imu": _make_frame_from_y_and_lat(hip_r - markers["RKNE"], markers["RTHI"] - markers["RKNE"], "r"),
        "tibia_r_imu": _make_frame_from_y_and_lat(markers["RKNE"] - markers["RANK"], markers["RTIB"] - markers["RANK"], "r"),
        "calcn_r_imu": _make_foot_frame(markers["RHEE"], markers["RTOE"], markers["RANK"]),
        "femur_l_imu": _make_frame_from_y_and_lat(hip_l - markers["LKNE"], markers["LTHI"] - markers["LKNE"], "l"),
        "tibia_l_imu": _make_frame_from_y_and_lat(markers["LKNE"] - markers["LANK"], markers["LTIB"] - markers["LANK"], "l"),
        "calcn_l_imu": _make_foot_frame(markers["LHEE"], markers["LTOE"], markers["LANK"]),
    }


def add_imu_noise(rot_mats, dt, rng, mounting_sd_deg=2.0, drift_deg_per_s=0.05, noise_sd_deg=0.3):
    """Inject realistic mounting misalignment, cumulative yaw drift, and white jitter in SO(3)."""
    n = len(rot_mats)
    mount_rot = Rotation.from_euler("xyz", rng.normal(0.0, mounting_sd_deg, size=3), degrees=True)

    yaw_rates = rng.normal(drift_deg_per_s, drift_deg_per_s * 0.2, size=n)
    yaw_drift = np.cumsum(yaw_rates * dt)
    drift_rot = Rotation.from_euler("y", yaw_drift[:, None], degrees=True)

    jitter_rot = Rotation.from_euler("xyz", rng.normal(0.0, noise_sd_deg, size=(n, 3)), degrees=True)
    # Apply world-frame yaw drift and sensor-frame mounting/jitter errors.
    return (drift_rot * Rotation.from_matrix(rot_mats) * mount_rot * jitter_rot).as_matrix()


def matrices_to_opensim_quats(rot_mats):
    """Convert (N, 3, 3) rotation matrices to sign-continuous (N, 4) [w, x, y, z] quaternions."""
    xyzw = Rotation.from_matrix(rot_mats).as_quat()
    wxyz = xyzw[:, [3, 0, 1, 2]].copy()
    for i in range(1, len(wxyz)):
        if np.dot(wxyz[i], wxyz[i - 1]) < 0.0:
            wxyz[i] *= -1.0
    return wxyz


def write_imu_sto(out_path, data_rate, times, quat_dict):
    """Write an OpenSim 4.6 DataType=Quaternion .sto file."""
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(f"DataRate={data_rate:.6f}\n")
        f.write("DataType=Quaternion\n")
        f.write("version=3\n")
        f.write("OpenSimVersion=4.6\n")
        f.write("endheader\n")
        f.write("time\t" + "\t".join(IMU_LABELS) + "\n")
        for i, t in enumerate(times):
            cells = [",".join(f"{val:.8f}" for val in quat_dict[label][i]) for label in IMU_LABELS]
            f.write(f"{t:.6f}\t" + "\t".join(cells) + "\n")


def read_mot_column(mot_path, col_name):
    """Read time and a single named column from an OpenSim .mot file."""
    with open(mot_path, "r", encoding="utf-8") as f:
        lines = f.readlines()
    header_end = next(i for i, l in enumerate(lines) if l.strip() == "endheader")
    cols = lines[header_end + 1].strip().split("\t")
    rows = np.array([[float(x) for x in r.strip().split("\t")] for r in lines[header_end + 2 :] if r.strip()])
    return rows[:, 0], rows[:, cols.index(col_name)]


def main():
    trc_files = sorted(glob.glob(os.path.join(DATA_ROOT, "S*", "MotionCapture", "LevelWalking", "TRC", "Trial*", "Step*.trc")))
    if not trc_files:
        raise FileNotFoundError(f"No TRC files found under {DATA_ROOT}")

    rng = np.random.default_rng(42)
    clean_count = 0
    noisy_count = 0

    for trc_path in trc_files:
        rel = os.path.relpath(trc_path, DATA_ROOT)
        parts = rel.split(os.sep)  # [S001, MotionCapture, LevelWalking, TRC, Trial01, Step01.trc]
        subj, trial, step_file = parts[0], parts[4], os.path.splitext(parts[5])[0]

        data_rate, times, markers = parse_trc(trc_path)
        dt = float(np.median(np.diff(times)))
        seg_rots = compute_segment_rotations(markers)

        clean_quats = {lbl: matrices_to_opensim_quats(seg_rots[lbl]) for lbl in IMU_LABELS}
        clean_out = os.path.join(OUT_ROOT, "clean", subj, trial, f"{step_file}_imu.sto")
        write_imu_sto(clean_out, data_rate, times, clean_quats)
        clean_count += 1

        noisy_quats = {
            lbl: matrices_to_opensim_quats(add_imu_noise(seg_rots[lbl], dt, rng))
            for lbl in IMU_LABELS
        }
        noisy_out = os.path.join(OUT_ROOT, "noisy", subj, trial, f"{step_file}_imu.sto")
        write_imu_sto(noisy_out, data_rate, times, noisy_quats)
        noisy_count += 1

    print(f"Generated {clean_count} clean and {noisy_count} noisy .sto files in {OUT_ROOT}")

    # Sanity check on S001 / Trial01 / Step01: compare relative thigh-shank Z-axis angle vs reference knee_angle_r
    sample_trc = os.path.join(DATA_ROOT, "S001", "MotionCapture", "LevelWalking", "TRC", "Trial01", "Step01.trc")
    sample_mot = os.path.join(DATA_ROOT, "S001", "JointAngle", "LevelWalking", "Trial01", "step01.mot")
    _, _, markers = parse_trc(sample_trc)
    seg_rots = compute_segment_rotations(markers)
    # Relative rotation R_rel = R_femur^T * R_tibia; sagittal flexion is rotation around Z (column/row 2).
    r_rel = np.einsum("nji,njk->nik", seg_rots["femur_r_imu"], seg_rots["tibia_r_imu"])
    euler_zxy = Rotation.from_matrix(r_rel).as_euler("zxy", degrees=True)
    triad_knee_deg = euler_zxy[:, 0]

    _, ref_knee_deg = read_mot_column(sample_mot, "knee_angle_r")
    # Remove static anatomical-frame offset at t=0 to compare waveform tracking
    triad_centered = triad_knee_deg - triad_knee_deg[0]
    ref_centered = ref_knee_deg - ref_knee_deg[0]
    corr = float(np.corrcoef(triad_centered, ref_centered)[0, 1])
    rmse_centered = float(np.sqrt(np.mean((triad_centered - ref_centered) ** 2)))
    print(
        f"Sanity check (S001 Trial01 Step01, t0-aligned knee flexion): "
        f"Pearson r = {corr:.4f}, dynamic RMSE = {rmse_centered:.2f} deg"
    )
    print(f"  Ref range  : {ref_knee_deg.min():.2f} to {ref_knee_deg.max():.2f} deg")
    print(f"  Triad range: {triad_knee_deg.min():.2f} to {triad_knee_deg.max():.2f} deg")


if __name__ == "__main__":
    main()
