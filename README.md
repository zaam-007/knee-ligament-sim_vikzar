ACL Load Simulation Pipeline

A 21-day sprint project (compressed from the 30-day Vikzar intern brief): take a raw motion recording from a public dataset, run it through an open-source OpenSim model of the leg, and output an estimate of anterior cruciate ligament (ACL) load with a stated error.

How to read this README. Sections marked TODO are filled in as the project is built. Anything in <angle brackets> is a placeholder that must be replaced with the real value before the project is handed over. The README is deliverable 4: a person who has never seen this project must be able to run it end to end in under an hour using only this file.

1. What this project is, and what it is not

It is: a working notebook/script pipeline built on public data, with an honest, measured error.

It is not:

Injury prediction. We report a risk profile and a load, never a prediction of who will tear a ligament.
A finite element model (background reading only).
An app, API, or anything a customer sees.
A user of Vikzar's own sensor data or hardware details. Public data only.

Rule on error: we report the error we get, including the bad cases. A large, honestly reported error is a successful result. A buried error is a failure.

2. Status
Gate	Due	Goal	Status
G1	Day 5	Reproduce one published ACL force/strain curve in OpenSim, within the published range, rerunnable from notes	TODO
G2	Day 10	Public dataset through the pipeline into joint angles, plus an angle-error table against the dataset's own reference	TODO
G3	Day 15	At least 300 simulated cases (speed, cut angle, fatigue) and a first model predicting peak ACL load with stated error and worst cases	TODO
G4	Day 21	All five deliverables below, demonstrated live on a public file chosen by someone else	TODO
The five deliverables (what must exist on the last day)
#	Deliverable	Passes only if	Where
1	Pipeline: recording in, ACL load estimate and error band out	Runs on an unseen public recording in under an hour, no manual steps	<path>
2	Measured error	Stated against a named reference, on held-out subjects, with worst cases listed by name	docs/error_report.md
3	Hardware recommendation	Clear yes/no on a second (thigh) motion sensor, with sensitivity numbers and the weight/battery trade-off	docs/hardware_recommendation.md
4	This repository	A stranger runs it end to end in under an hour using only this README	this file
5	Two-page memo	Says what the model can be trusted for, what it cannot, and what to build next	docs/memo.pdf
3. Requirements
OpenSim 4.6 with Python bindings.
Python <version, e.g. 3.10>.
Python packages: numpy, pandas, scipy, matplotlib, <add others as used>.
Disk space: <estimate>; run time for one recording: <measured>.
No GPU needed.
Setting up the environment (conda)
bash
conda create -n opensim_env python=3.10
conda activate opensim_env
conda install -c opensim-org opensim
python -c "import opensim as osim; print(osim.GetVersionAndDate())"

The last command must print a version number. Then:

bash
pip install -r requirements.txt

TODO: add requirements.txt and confirm the exact versions that were used.

Platform notes (read if setup fails)
Windows on ARM: install the x86_64 Miniconda, not the ARM64 one. As far as we found, the OpenSim conda package has no native ARM64 Windows build. Check with python -c "import platform; print(platform.machine())"; it should print AMD64.
ImportError: DLL load failed ... Application Control policy has blocked this file: a Windows security policy (Smart App Control, AppLocker or WDAC) is blocking OpenSim's compiled files. Do not bypass it. Use a machine where it is allowed, or ask the machine's administrator to allow the environment folder.
ModuleNotFoundError: No module named 'opensim': the active Python is not the one with OpenSim. Run conda activate opensim_env, then check python -c "import sys; print(sys.executable)". The path must contain envs\opensim_env.
4. Repository layout

TODO: update to match what actually exists at handover.

.
|-- README.md
|-- requirements.txt
|-- models/              OpenSim model files (see section 5)
|-- data/
|   |-- raw/             downloaded public datasets (or links + download script)
|   |-- processed/       cleaned, resampled, filtered data
|   `-- splits/          list of subjects/files held out of training
|-- src/                 pipeline code
|-- scripts/             one-off and batch-run scripts
|-- notebooks/           demo notebook(s)
|-- results/             tables, figures, simulated dataset
|-- experiments/         one short note per experiment (what changed, what happened)
`-- docs/                error report, hardware recommendation, memo
5. Models
File	What it is	Notes
ModelwithKneeLigaments.osim	Full-body OpenSim model (internal name Hang_3R_3T) with 20 knee ligaments (10 per leg: aACL, pACL, aPCL, pPCL, LCL, MCL bundles)	Written in the old OpenSim 2.x file format; save a converted copy in the 4.6 format on first open. Uses OpenSim's built-in Ligament class, so no plugin is needed.
Subject_01.osim	Four-body subject model with ACL, PCL, LCL and MCL bundles	Uses a CustomLigament class that is not built into OpenSim 4.6 (see below).

Knee degrees of freedom: the knee in ModelwithKneeLigaments.osim has six free coordinates (flexion, rotation, adduction, and three translations). The ligaments are what stop the joint sliding, and the model has no femur-tibia contact. That is fine for kinematics-driven analysis, but not for a free forward simulation.

Ligament force: computed from a generic force-versus-strain curve scaled by 1500 N (the ACL bundles). It is not a Blankevoort-type ligament model. Any comparison to a published ACL curve must state this.

Known issues with Subject_01.osim
Duplicate force names. aACL and pACL are defined twice in the ForceSet: once as disabled Thelen2003Muscle placeholders and once as the real ligaments. Delete the two Thelen2003Muscle blocks named aACL and pACL (lines 2343-2488 in the version reviewed) and keep the CustomLigament blocks. Duplicate names can stop OpenSim 4.x from loading the model and cause the wrong object to be read.
object type 'CustomLigament' is not a registered Object! It will be ignored. The model needs a plugin that defines CustomLigament. The UW Ligament plugin we found targets OpenSim 3.3 and is not compatible with 4.6. Options: use ModelwithKneeLigaments.osim instead, or replace the ACL bundles with OpenSim 4.6's Blankevoort1991Ligament (parameters must be converted and the choice recorded, because it changes ACL numbers).
Other ligaments disabled. In the version reviewed, every ligament except aACL and pACL has isDisabled=true.

TODO: record which model is used for the final pipeline and why.

6. Data

Public datasets only. Never Vikzar sensor data.

Dataset	Used for	Reference/ground truth	Licence	Link
<OpenSim sample data / OpenCap / AddBiomechanics>	Gate 1 / pipeline development	<reference kinematics>	<licence>	<url>
<public IMU dataset with optical ground truth>	Gate 2 error measurement	<optical capture>	<licence>	<url>

Held-out data rule: split by subject (or by region of the case grid), never randomly by trial. The held-out list lives in data/splits/ and must never be used during development or tuning.

TODO: add a download script and checksums.

7. How to run

TODO: replace every command below with the real one and test it on a clean machine.

Quick run on one recording
bash
conda activate opensim_env
python src/run_pipeline.py --input <path/to/recording> --output results/<name>

Expected output in results/<name>/:

joint_angles.<ext>: joint angles from the recording
acl_load.csv: ACL load over time and its peak
summary.json: peak ACL load and the error band
log.txt: every warning from the run (see section 9)

Expected time: <minutes>. Expected peak ACL load for the example file: <value> +/- <error>.

Reproducing each stage
Stage	Command	Produces
Gate 1: reproduce published curve	TODO	results/gate1/
Gate 2: dataset to joint angles and error table	TODO	results/gate2/
Gate 3: simulated dataset (300+ cases)	TODO	results/gate3/
Gate 3: first model	TODO	results/model/
Final: error report and hardware sensitivity	TODO	docs/
8. How the pipeline works
Load and clean the recording: time sync, resampling, filtering, unit and coordinate-frame conversion.
Inverse kinematics in OpenSim to get joint angles (for IMU data: sensor-to-segment calibration first).
Simulate with the knee-ligament model and read the ACL bundle forces.
Estimate peak ACL load, with a surrogate model trained on the simulated case grid (speed, cut angle, fatigue).
Attach an error band built from the measured angle errors (Gate 2) and the surrogate model's held-out error (Gate 3).

TODO: add a diagram and the exact method for the error band.

Gut check built into the pipeline

The pipeline must be able to tell a straight-line sprint from a side-step cut. If it cannot, the problem is upstream of the physics, in how data reaches the model.

How fatigue and cut angle are represented in the simulated cases

TODO: write the assumptions here. Fatigue is not directly measurable, so state exactly how it is modelled.

9. Warnings and checks to read on every run

Never treat "it ran" as "it worked". Check each of these and write down what you did about any problem:

Units and frames: mm vs m, degrees vs radians, sampling rate, lab axes vs OpenSim axes.
OpenSim log: warnings, non-converged or failed solves, large marker/orientation errors in inverse kinematics, coordinates hitting their limits.
Ligament output: a slack ligament reads zero; a taut one reads positive. All zeros at every pose, or thousands of newtons at default pose, means something is wrong (points, slack length, units, or knee translation values).
Plausibility: ACL loads should be in the range of the published reference. Negative or absurd values are bugs.
Failed runs: never silently dropped. They are logged and counted.
Leakage: held-out subjects must not appear in training.
Worst cases: always listed by name, never averaged away.
10. Results and error

TODO: fill in from docs/error_report.md.

Quantity	Reference used	Held-out subjects	Error (RMSE / bias)	Worst cases
Knee flexion angle	<reference>	<n>	<value>	<names>
Knee ab/adduction (valgus)	<reference>	<n>	<value>	<names>
Knee rotation	<reference>	<n>	<value>	<names>
Peak ACL load	<reference>	<n>	<value>	<names>

Expected limitation (stated up front): the dangerous knee motions, sideways collapse and twist, are the hardest to infer from sensors on the shin, and an IMU can barely see knee translation. Errors in these will be larger than for flexion. ACL load from this model depends strongly on those small coordinates, so the way secondary knee coordinates are set (locked, taken from published values, or solved) is stated in docs/error_report.md.

11. What the model can and cannot be trusted for

TODO: final wording goes in docs/memo.pdf; summarise here.

Can be trusted for: <fill in>
Cannot be trusted for: <fill in>
Next steps: <fill in>
12. Working conventions
Daily: before starting, post two lines in the project channel: what you are doing today and what is blocking you.
Two-hour rule: stuck for two hours, ask for help.
Commit daily. Every number shown in a demo must have the script that produced it in the repository.
One short note per experiment in experiments/: what changed and what happened.
Wednesday risk call: if a gate is at risk, say so on the Wednesday and decide what scope to cut. Dates do not move.
Language: write "risk profile" and "load", never "prediction".
13. Glossary
ACL: anterior cruciate ligament, one of the main ligaments stabilising the knee.
IMU: inertial measurement unit, a chip that senses movement and rotation.
EMG: electrical signal a muscle produces when it fires, read through the skin.
Kinematics / kinetics: where body parts are / the forces that put them there.
Degree of freedom: one independent way a joint can move. The model's knee has six.
Valgus: the knee collapsing inward towards the other leg, the classic ACL-risk position.
Ground truth: the trusted answer a model is checked against.
Surrogate model: a fast model trained on many simulation results to approximate them.
14. References

TODO: add full citations.

OpenSim knee-ligament model documentation (SimTK)
OpenCap (PLOS Computational Biology, 2023)
ACL loading in side-step cutting (Frontiers in Bioengineering and Biotechnology, 2023)
Real-time IMU inverse kinematics (OpenSimLive)
15. Licence and data use

TODO: state the licence of this repository and confirm the licence of every dataset and model file used.

Only public datasets are used. No proprietary sensor data, athlete data, or hardware design details are included in this repository.
