import glob
import os
import subprocess
import sys
import xml.etree.ElementTree as ET
import numpy as np
import pandas as pd

# === CONFIG ===
OPENSIM_CMD = r"C:\VIKZ\OpenSim 4.6\bin\opensim-cmd.exe"  # <-- match your OpenSim install folder
BASE_DIR = r"C:\VIKZ\Knee_Model_V2"
PASSIVE_DIR = os.path.join(BASE_DIR, "Passive_Flexion")
SETUP_XML = os.path.join(PASSIVE_DIR, "FD_Setup.xml")
GUI_SAMPLE_MOT = r"C:\VIKZ\Knee_Model_V2\Passive_Flexion\sample.mot"  # <-- update if stored elsewhere
OUT_DIR = os.path.join(PASSIVE_DIR, "py_verify_out")
MATCH_GUI_END_TIME = True

os.makedirs(OUT_DIR, exist_ok=True)
print(f"Python: {sys.version.split()[0]}")
ver = subprocess.run([OPENSIM_CMD, "--version"], capture_output=True, text=True)
print("OpenSim CLI:", (ver.stdout or ver.stderr).strip())

def read_sto_mot(path):
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        lines = f.readlines()
    hdr = next(i for i, l in enumerate(lines) if l.strip().lower() == "endheader")
    in_deg = "indegrees=yes" in "".join(lines[: hdr + 1]).lower()
    df = pd.read_csv(path, sep=r"\s+", skiprows=hdr + 1)
    return df, in_deg

# 1. Read GUI reference end time
gui_df, gui_in_deg = read_sto_mot(GUI_SAMPLE_MOT)
gui_t_end = float(gui_df["time"].iloc[-1])
print(f"GUI reference: {len(gui_df)} rows, time 0 -> {gui_t_end:.6f} s (inDegrees={gui_in_deg})")

# 2. Build a run-specific copy of FD_Setup.xml with ForceReporter enabled
tree = ET.parse(SETUP_XML)
root = tree.getroot()
ft = root.find(".//ForwardTool")

res_el = ft.find("results_directory")
if res_el is None:
    res_el = ET.SubElement(ft, "results_directory")
res_el.text = OUT_DIR

if MATCH_GUI_END_TIME:
    ft_end = ft.find("final_time")
    if ft_end is None:
        ft_end = ET.SubElement(ft, "final_time")
    ft_end.text = f"{gui_t_end:.8f}"

aset = ft.find("AnalysisSet")
if aset is None:
    aset = ET.SubElement(ft, "AnalysisSet", {"name": "Analyses"})
objs = aset.find("objects")
if objs is None:
    objs = ET.SubElement(aset, "objects")
if objs.find("ForceReporter") is None:
    fr = ET.SubElement(objs, "ForceReporter", {"name": "ForceReporter"})
    ET.SubElement(fr, "on").text = "true"
    ET.SubElement(fr, "step_interval").text = "1"
    ET.SubElement(fr, "in_degrees").text = "true"
    ET.SubElement(fr, "include_constraint_forces").text = "false"

run_xml = os.path.join(PASSIVE_DIR, "FD_Setup_py_verify.xml")
tree.write(run_xml, encoding="utf-8", xml_declaration=True)

# 3. Execute Forward Dynamics via opensim-cmd from Passive_Flexion working directory
print("Running Forward Dynamics via opensim-cmd...")
proc = subprocess.run([OPENSIM_CMD, "run-tool", run_xml], cwd=PASSIVE_DIR, text=True)
if proc.returncode != 0:
    raise RuntimeError(f"opensim-cmd failed with exit code {proc.returncode}")

# 4. Load Python-run states and compare against GUI sample.mot
cand = glob.glob(os.path.join(OUT_DIR, "*_states_degrees.mot")) or glob.glob(
    os.path.join(OUT_DIR, "*_states.sto")
)
if not cand:
    raise FileNotFoundError(f"No states file found in {OUT_DIR}")
py_mot_path = cand[0]
py_df, py_in_deg = read_sto_mot(py_mot_path)
print(f"\nScript output: {py_mot_path} ({len(py_df)} rows, time 0 -> {py_df['time'].iloc[-1]:.6f} s)")

print("\n=== GUI vs Script Comparison (Knee 6-DOF) ===")
knee_cols = [
    ("/jointset/knee_r/knee_angle_r/value", True),
    ("/jointset/knee_r/knee_add_r/value",   True),
    ("/jointset/knee_r/knee_rot_r/value",   True),
    ("/jointset/knee_r/knee_tx_r/value",    False),
    ("/jointset/knee_r/knee_ty_r/value",    False),
    ("/jointset/knee_r/knee_tz_r/value",    False),
]
t_common = gui_df["time"].values
max_deg_err = 0.0
for col, is_angle in knee_cols:
    if col not in py_df.columns or col not in gui_df.columns:
        print(f"  MISSING column: {col}")
        continue
    py_vals = np.interp(t_common, py_df["time"].values, py_df[col].values)
    if is_angle and gui_in_deg and not py_in_deg:
        py_vals = np.degrees(py_vals)
    diff = np.abs(py_vals - gui_df[col].values)
    unit = "deg" if is_angle else "m"
    if is_angle:
        max_deg_err = max(max_deg_err, diff.max())
    print(f"  {col.split('/')[-2]:14s}: max_abs_diff = {diff.max():.6f} {unit} | rmse = {np.sqrt(np.mean(diff**2)):.6f} {unit}")

print("VERDICT:", "MATCH" if max_deg_err < 1e-3 else "MISMATCH")

# 5. Extract ACL forces from ForceReporter output
fr_files = glob.glob(os.path.join(OUT_DIR, "*ForceReporter_forces.sto"))
if fr_files:
    fr_df, _ = read_sto_mot(fr_files[0])
    a_acl = fr_df["aACL_muscle"].values
    p_acl = fr_df["pACL_muscle"].values
    tot_acl = a_acl + p_acl
    print(f"\n=== ACL Force Output ({os.path.basename(fr_files[0])}) ===")
    print(f"  aACL_muscle : min={a_acl.min():.2f} N, max={a_acl.max():.2f} N")
    print(f"  pACL_muscle : min={p_acl.min():.2f} N, max={p_acl.max():.2f} N")
    print(f"  Total ACL   : min={tot_acl.min():.2f} N, max={tot_acl.max():.2f} N")
else:
    print(f"\nNo ForceReporter file found in {OUT_DIR}")