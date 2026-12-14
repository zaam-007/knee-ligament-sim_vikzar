"""Step 3: Calibrate per-subject Rajagopal IMU models and batch-run OpenSim IMUInverseKinematicsTool.

Runs across all 45 trials (S001-S005) for both 'clean' and 'noisy' synthetic IMU .sto files.
Outputs solved .mot kinematics into C:\\VIKZ\\Gate2_Data\\imu_ik_out\\{clean,noisy}\\...
"""

from concurrent.futures import ThreadPoolExecutor, as_completed
import glob
import os
import subprocess
import time
import xml.etree.ElementTree as ET
import numpy as np
from scipy.spatial.transform import Rotation


OPENSIM_CMD = r"C:\VIKZ\OpenSim 4.6\bin\opensim-cmd.exe"
SRC_MODEL = r"C:\VIKZ\OpenSim 4.6\sdk\Python\opensim\tests\calibrated_model_imu.osim"
DATA_ROOT = r"C:\VIKZ\Gate2_Data\Gait120-EMG\Gait120_001_to_010"
STO_ROOT = r"C:\VIKZ\Gate2_Data\synthetic_imu"
WORK_ROOT = r"C:\VIKZ\Gate2_Data\imu_ik_setup"
OUT_ROOT = r"C:\VIKZ\Gate2_Data\imu_ik_out"


def prepare_base_model(base_model_path):
    """Zero pre-existing *_imu orientations and clamp pelvis tilt/list to [-90, 90] deg."""
    tree = ET.parse(SRC_MODEL)
    root = tree.getroot()
    for pof in root.iter("PhysicalOffsetFrame"):
        if pof.attrib.get("name", "").endswith("_imu"):
            ori = pof.find("orientation")
            if ori is not None:
                ori.text = "0 0 0"
    for coord in root.iter("Coordinate"):
        cname = coord.attrib.get("name", "")
        if cname in ("pelvis_tilt", "pelvis_list"):
            rng = coord.find("range")
            clamped = coord.find("clamped")
            if rng is not None:
                rng.text = "-1.57079633 1.57079633"
            if clamped is not None:
                clamped.text = "true"
        elif cname == "pelvis_rotation":
            dv = coord.find("default_value")
            if dv is not None:
                dv.text = "1.57079633"
    os.makedirs(os.path.dirname(base_model_path), exist_ok=True)
    tree.write(base_model_path, encoding="utf-8", xml_declaration=True)


def calibrate_subject_model(subj, base_model_path):
    """Calibrate *_imu frame offsets once per subject using Trial01/Step01 frame 0."""
    subj_dir = os.path.join(WORK_ROOT, "models", subj)
    os.makedirs(subj_dir, exist_ok=True)
    cal_model = os.path.join(subj_dir, f"{subj}_calibrated.osim")

    ref_mot = os.path.join(DATA_ROOT, subj, "JointAngle", "LevelWalking", "Trial01", "step01.mot")
    sto_file = os.path.join(STO_ROOT, "clean", subj, "Trial01", "Step01_imu.sto")

    # Convert Gait120 negative knee flexion to Rajagopal positive flexion for BodyKinematics.
    with open(ref_mot, "r", encoding="utf-8") as f:
        lines = f.readlines()
    h = next(i for i, l in enumerate(lines) if l.strip() == "endheader")
    cols = lines[h + 1].strip().split("\t")
    arr = np.array([[float(x) for x in r.strip().split("\t")] for r in lines[h + 2 :] if r.strip()])
    for k in ("knee_angle_r", "knee_angle_l"):
        if k in cols:
            arr[:, cols.index(k)] *= -1.0

    tmp_mot = os.path.join(subj_dir, "calib_ref.mot")
    with open(tmp_mot, "w", encoding="utf-8") as f:
        f.writelines(lines[: h + 2])
        for row in arr:
            f.write("\t".join(f"{v:.8f}" for v in row) + "\n")

    bk_xml = os.path.join(subj_dir, "bk_setup.xml")
    t0 = arr[0, 0]
    with open(bk_xml, "w", encoding="utf-8") as f:
        f.write(
            f"""<?xml version="1.0" encoding="UTF-8" ?>
<OpenSimDocument Version="40600">
  <AnalyzeTool name="{subj}_bk">
    <model_file>{base_model_path}</model_file>
    <results_directory>{subj_dir}</results_directory>
    <initial_time>{t0:.6f}</initial_time>
    <final_time>{t0:.6f}</final_time>
    <coordinates_file>{tmp_mot}</coordinates_file>
    <AnalysisSet name="Analyses">
      <objects>
        <BodyKinematics name="BodyKinematics">
          <on>true</on>
          <in_degrees>true</in_degrees>
        </BodyKinematics>
      </objects>
    </AnalysisSet>
  </AnalyzeTool>
</OpenSimDocument>"""
        )
    res = subprocess.run([OPENSIM_CMD, "run-tool", bk_xml], capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"BodyKinematics failed for {subj}:\n{res.stdout}\n{res.stderr}")

    bk_sto = os.path.join(subj_dir, f"{subj}_bk_BodyKinematics_pos_global.sto")
    with open(bk_sto, "r", encoding="utf-8") as f:
        bklines = f.readlines()
    bkh = next(i for i, l in enumerate(bklines) if l.strip() == "endheader")
    bkcols = bklines[bkh + 1].strip().split("\t")
    bkvals = [float(x) for x in bklines[bkh + 2].strip().split("\t")]

    with open(sto_file, "r", encoding="utf-8") as f:
        slines = f.readlines()
    sh = next(i for i, l in enumerate(slines) if l.strip() == "endheader")
    scols = slines[sh + 1].strip().split("\t")
    svals = slines[sh + 2].strip().split("\t")

    tree = ET.parse(base_model_path)
    for pof in tree.getroot().iter("PhysicalOffsetFrame"):
        name = pof.attrib.get("name", "")
        if not name.endswith("_imu") or name not in scols:
            continue
        body = name.replace("_imu", "")
        ox, oy, oz = [bkvals[bkcols.index(f"{body}_{a}")] for a in ("Ox", "Oy", "Oz")]
        r_bone = Rotation.from_euler("XYZ", [ox, oy, oz], degrees=True)
        w, x, y, z = [float(v) for v in svals[scols.index(name)].split(",")]
        r_imu = Rotation.from_quat([x, y, z, w])
        eul = (r_bone.inv() * r_imu).as_euler("XYZ", degrees=False)
        pof.find("orientation").text = f"{eul[0]:.8f} {eul[1]:.8f} {eul[2]:.8f}"

    tree.write(cal_model, encoding="utf-8", xml_declaration=True)
    return cal_model


def run_single_imu_ik(task):
    """Write XML setup and execute opensim-cmd IMUInverseKinematicsTool for one .sto file."""
    mode, subj, trial, step_name, sto_path, cal_model = task
    out_dir = os.path.join(OUT_ROOT, mode, subj, trial)
    os.makedirs(out_dir, exist_ok=True)
    out_mot_name = f"{step_name}_imu_ik.mot"

    with open(sto_path, "r", encoding="utf-8") as f:
        lines = f.readlines()
    h = next(i for i, l in enumerate(lines) if l.strip() == "endheader")
    t0 = float(lines[h + 2].split("\t")[0])
    t1 = float(lines[-1].split("\t")[0])

    setup_dir = os.path.join(WORK_ROOT, "runs", mode, subj, trial)
    os.makedirs(setup_dir, exist_ok=True)
    setup_xml = os.path.join(setup_dir, f"{step_name}_ik_setup.xml")

    with open(setup_xml, "w", encoding="utf-8") as f:
        f.write(
            f"""<?xml version="1.0" encoding="UTF-8" ?>
<OpenSimDocument Version="40600">
  <IMUInverseKinematicsTool name="{subj}_{trial}_{step_name}_{mode}">
    <results_directory>{out_dir}</results_directory>
    <model_file>{cal_model}</model_file>
    <constraint_weight>Inf</constraint_weight>
    <accuracy>1e-05</accuracy>
    <time_range>{t0:.6f} {t1:.6f}</time_range>
    <output_motion_file>{out_mot_name}</output_motion_file>
    <report_errors>false</report_errors>
    <sensor_to_opensim_rotations>0 0 0</sensor_to_opensim_rotations>
    <orientations_file>{sto_path}</orientations_file>
    <OrientationWeightSet name="orientation_weights">
      <objects />
      <groups />
    </OrientationWeightSet>
  </IMUInverseKinematicsTool>
</OpenSimDocument>"""
        )

    res = subprocess.run([OPENSIM_CMD, "run-tool", setup_xml], capture_output=True, text=True)
    out_mot_path = os.path.join(out_dir, out_mot_name)
    ok = (res.returncode == 0) and os.path.isfile(out_mot_path)
    return (mode, subj, trial, step_name, ok, res.stderr[-250:] if not ok else "")


def main():
    t_start = time.time()
    base_model_path = os.path.join(WORK_ROOT, "rajagopal_imu_zeroed.osim")
    prepare_base_model(base_model_path)

    subjects = sorted(
        d for d in os.listdir(DATA_ROOT) if d.startswith("S") and os.path.isdir(os.path.join(DATA_ROOT, d))
    )
    cal_models = {subj: calibrate_subject_model(subj, base_model_path) for subj in subjects}
    print(f"Calibrated {len(cal_models)} subject models: {', '.join(subjects)}")

    tasks = []
    for mode in ("clean", "noisy"):
        for sto_path in sorted(glob.glob(os.path.join(STO_ROOT, mode, "S*", "Trial*", "Step*_imu.sto"))):
            rel = os.path.relpath(sto_path, os.path.join(STO_ROOT, mode))
            subj, trial, fname = rel.split(os.sep)
            step_name = fname.replace("_imu.sto", "")
            tasks.append((mode, subj, trial, step_name, sto_path, cal_models[subj]))

    print(f"Launching {len(tasks)} IMU IK runs across 4 workers...")
    ok_count = 0
    failures = []
    with ThreadPoolExecutor(max_workers=4) as pool:
        futures = [pool.submit(run_single_imu_ik, t) for t in tasks]
        for fut in as_completed(futures):
            mode, subj, trial, step_name, ok, err = fut.result()
            if ok:
                ok_count += 1
            else:
                failures.append((mode, subj, trial, step_name, err))

    elapsed = time.time() - t_start
    print(f"Completed {ok_count}/{len(tasks)} IMU IK runs in {elapsed:.1f}s")
    if failures:
        print("Failures:")
        for f in failures[:5]:
            print(" ", f)


if __name__ == "__main__":
    main()
