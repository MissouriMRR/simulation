# launcher/

`mrrsim`: starts the whole simulator from one command and shuts it down in the right order.
Python 3.11+, standard library only, so it freezes small with PyInstaller (`build.cmd`). Scripts
do **not** run on this interpreter; they run on Python 3.12 inside a container.

## Run it

From the repo root, no install needed:

```powershell
.\mrrsim.cmd doctor
```

Or install it into a venv: `pip install -e launcher` gives you an `mrrsim` command.

| Command | What it does |
|---|---|
| `mrrsim doctor` | read-only checks: Windows/RAM/GPU/disk, WSL distro + mirrored networking, podman, images, Unreal build, scene file, script, free ports |
| `mrrsim doctor --device 192.168.4.30` | the checks of a hardware run: no script, and the firewall rules that let the devices connect, and whether each device is reached through a Private network |
| `mrrsim images build [sitl\|script\|all]` | build the container images inside WSL (needs network) |
| `mrrsim images list` | which images exist |
| `mrrsim images test` | offline smoke test of each image: SITL starts, DroneKit/pymavlink and the Project AirSim client import |
| `mrrsim gui` | open the window: pick a script, set vehicles / cameras / window size, Run (or Run IARC: the file as IARC-10's flight code, one drone per `drones_in_mission` entry of its `mission_config.json`, at the Huntsville field) and Stop (installed as `MRRSimulatorGUI.exe`) |
| `mrrsim scripts` | list the examples and the scripts picked from your projects in the window, by group |
| `mrrsim run takeoff_land.py` | run one script (a name from `scripts`, or a path); picks the right image and vehicle count from the file |
| `mrrsim run flight\mission.py --project C:\code\proj` | run a file of an existing project folder: the whole folder is mounted at `/work` and importable, whatever depth the file is at (the window's Scripts panel, **Add Script**: choose the project's root folder, tick its files and name each one) |
| `mrrsim run fly.py --project C:\code\proj --vehicles 4 --per-vehicle` | for a program that flies ONE vehicle and takes its number as `-i N`: start one copy per vehicle (`containers/script/mrrsim_fleet.py`), output shown as `[drone N] ...` |
| `mrrsim pip install tqdm` | install Python packages the script images lack into `Documents\MRRSimulator\packages` (needs the internet once; also `pip remove NAME`, `pip list`, `pip reset`) |
| `mrrsim designs` | list your vehicle designs (made in the Vehicle window: View > Vehicle) and the provided vehicle |
| `mrrsim run script.py --design NAME` | fly a vehicle design instead of the provided vehicle: every vehicle of the run is a copy of it (see VEHICLE_SETTINGS.md) |
| `mrrsim run script.py --home 34.6251269,-86.8091462` | start somewhere else: the simulator's home point and ArduPilot's for this run (instead of `[sitl] home`; LAT,LON keeps its altitude and heading) |
| `mrrsim up` | start Unreal, load the scene, start SITL, run the script, shut down |
| `mrrsim up --vehicles 2 --script takeoff_land_all.py` | 2 vehicles: a scene with one robot per vehicle is generated from the single-vehicle one (`--scene` to use your own; checked in preflight) |
| `mrrsim up --no-cameras` | load a copy of the scene with every camera sensor disabled (opt-in; never automatic) |
| `mrrsim up --resolution 960x540` | smaller Unreal window and render (also `[unreal] width/height`); `--fullscreen` makes the simulator window fill the screen |
| `mrrsim wsl-config` | write the `[wsl] memory` / `processors` caps into `%USERPROFILE%\.wslconfig` (backup kept); apply with `wsl --shutdown` |
| `mrrsim up --script my.py --keep` | a different script, leave the sim running afterwards |
| `mrrsim wsl-config [--only-networking]` | write `networkingMode=mirrored` and the `[wsl]` memory / processor caps into `.wslconfig` (backup kept); `--only-networking` skips the caps |
| `mrrsim up --no-script` | simulator only; connect your own tools to `tcp:127.0.0.1:5762` |
| `mrrsim up --device 192.168.4.30 --device 192.168.4.31` | hardware in the loop: one vehicle per device on your network, no script; each device connects to its vehicle's MAVLink port at this PC's address and gets its vehicle's camera pictures (in the window: Run settings, **Fly with hardware**) |
| `tools\hil_firewall.ps1 add` (as administrator) | the firewall rules hardware in the loop needs (Windows Defender and WSL's Hyper-V firewall, Private networks only); also `remove`, and `check` without admin rights. The installer's "Let devices on my network connect" task runs `add` |
| `mrrsim up --dry-run` | print every container command instead of running it |

`mrrsim run` and `mrrsim up` show Unreal inside a window of their own, as the GUI's Simulator panel does; closing it
stops the run, like Ctrl+C. The camera keys are the same in both, once the simulator is clicked:

| Key | Camera |
|---|---|
| Tab / Shift+Tab | the next / previous of Free camera, Chase camera (behind the first drone; a run starts on it) and Drone camera (the first drone's own camera, skipped when it is not shown in the window) |
| W A S D, Q / E | fly Free camera; down / up |
| right mouse button held | turn Free camera |
| scroll wheel, Ctrl held | Free camera's speed; faster while Ctrl is held |

Free camera starts behind the drone each time. Every scene gets the free camera, a scene of your own (`--scene`) in a
generated copy next to it.
| `mrrsim status` | processes, containers, and a live heartbeat check per vehicle |
| `mrrsim logs [name] [-f]` | `launcher`, `unreal`, `scene`, `sitl-0`, `script` of the latest session |
| `mrrsim down` | stop anything a crashed run left behind |
| `mrrsim bundle` | zip logs + diagnostics for a bug report |

Exit codes: `0` ok, `1` doctor found failures, `2` configuration or startup error, `130` interrupted;
when a script runs, its own exit code is returned.

## What happens on `mrrsim up`

```text
preflight (doctor) -> reap leftover containers (label mrrsim)
  -> Unreal (native Windows, in a kill-on-close Job Object) ... wait for tcp 8989/8990
  -> wait until a process inside WSL can connect to Unreal (the first run of a new exe location makes
     Windows Firewall ask "Allow?"; WSL is refused until someone clicks Allow)
  -> scene-loader container (--hold) ... wait for "Scene loaded" in its log
  -> one SITL container per vehicle ... wait for a MAVLink heartbeat on tcp 5763+10i from the right sysid
  -> script container (attached) ... its output is shown as [script] and saved
stop: script -> scene -> Unreal -> SITL
```

ArduPilot's flight logs (`.BIN`) are copied to `logs/<session>/sitl-<i>/` under the folder you ran
`mrrsim` from (`[sitl] save_logs`, `log_dir`). Everything else is logged to `%LOCALAPPDATA%\MRRSimulator\sessions\<timestamp>\`
(or the `DataDir` from the installer's `install.ini`, or `MRRSIM_DATA_DIR`).

## Layout

Everything is in the `mrrsim` package (`launcher/mrrsim/`), grouped by what it is for. Entry points: `__main__.py`
(`python -m mrrsim`), `cli.py` (the command-line launcher), and `ui/app.py` (the window). The built exes start from
`launcher/run_mrrsim.py` and `launcher/run_gui.py`.

| Folder / File | Role |
|---|---|
| `cli.py` | argument parsing and commands (`run`, `up`, `down`, `doctor`, `pip`, ...) |
| `core/config.py` | `mrrsim.toml` loading; unknown keys are errors with a "did you mean" hint |
| `core/paths.py` | where the config, user data, sessions and the repository live |
| `core/ports.py` | the per-vehicle port scheme |
| `core/hardware.py` | hardware in the loop: device addresses, this PC's address and networks, who is connected to which vehicle |
| `core/inifile.py`, `core/log.py` | reading `.ini`/`.wslconfig` style files; logging |
| `runtime/session.py` | the start/stop state machine, `down`, `status` |
| `runtime/podman.py` | podman-in-WSL wrapper; labels containers so they can always be reaped; `--dry-run` support |
| `runtime/wsl.py` | `wsl.exe --exec` helper, distro list, `.wslconfig` parsing, Windows -> `/mnt/c` paths |
| `runtime/unreal.py` | start/stop the packaged build, readiness wait |
| `runtime/winproc.py` | Job Object (`KILL_ON_JOB_CLOSE`), the installer's two mutexes, pid helpers |
| `runtime/health.py` | TCP wait and a stdlib MAVLink heartbeat detector |
| `runtime/doctor.py`, `runtime/bundle.py` | the checks (also the start of every run) and the support bundle |
| `scene/scenegen.py`, `scene/scenecheck.py` | generate an N-vehicle scene from the single-vehicle one; check a scene has one robot per vehicle |
| `scene/poseargs.py` | `--position`/`--rotation`/`--vehicle-pose` in the script arguments: where the vehicles spawn |
| `scene/camerastream.py` | the camera's "stream pictures to the script (UDP)" setting: which streams a design asks for, and removing the setting from the robot configs the simulator reads |
| `userscripts/scripts.py` | finds student scripts and reads what they need (imports `projectairsim` -> airsim image; `# mrrsim: vehicles=2`) |
| `userscripts/projects.py` | the scripts picked from project folders, by group (`Documents\MRRSimulator\scripts.json`; an older `projects.json` is converted), and the scan that lists a project's runnable files |
| `userscripts/pipinstall.py` | `mrrsim pip install`: runs pip in the script image into one folder and import-tests the result |
| `designs/vehicle_schema.py` | the catalog of every Project AirSim robot-config setting (types, ranges, defaults, help, where docs and code disagree) |
| `designs/vehicle_design.py` | a vehicle design as blocks: add/remove/rename with references, undo, validation, and the folder of saved designs |
| `ui/app.py` | the window shell: Tk window, fonts, menu, toolbar, status bar, the panels, the launcher process, and what the panels share |
| `ui/dock/` | the dockable panels: the layout as data (`model.py`), its file (`store.py`), the areas, tabs and dragging (`dock.py`) |
| `ui/preferences/` | Edit > Preferences: the window's colors and their file, `Documents\MRRSimulator\colors.json`, and the themes (Light, Dark, and those made with "Create theme...", kept in `themes.json`) (`appearance.py`; without the files, the colors of `ui/common/colors.py`, which are Light), and the window that changes them (`preferences_window.py`) |
| `ui/run/` | the Scripts panel (`scripts_panel.py`) and its checklist of a project's files (`script_picker.py`), Run settings (`run_settings.py`), the toolbar (`toolbar.py`), what its buttons do (`run_controller.py`), and the commands they send and the answers they read (`commands.py`) |
| `ui/vehicles/` | the Vehicle window (`vehicle_window.py`, View > Vehicle) and the designer in it (`vehicle_tab.py`: the parts tree, the settings form made from the catalog, the problems), its wireframe 3D model (`model3d.py`, drawn by `view3d.py`) and the tiles of the Parts panel (`parts_grid.py`) |
| `ui/simulator/` | the simulator with the camera keys (`view.py`), shown in the Simulator panel (`simulator_panel.py`) and in the command line's window (`sim_window.py`); Unreal's window embedding (`embed.py`) and flying the free camera (`freecam.py`) |
| `ui/common/` | what the panels share: `launcher_process.py` (the process the window runs), `output.py` (the Console), `values.py` (value boxes), `files.py`, `colors.py` (every color), `theme.py` (draws the widgets in a theme's colors when they aren't Light's), `menubar.py` (the menu bar and menus drawn in those colors), `panels.py` (the tab strip of a panel, shared by the dock and the Vehicle window) |

The window runs `mrrsim run ...` as a background process and shows its output; it never starts the simulator itself.

Tests (no WSL or podman needed):

```powershell
cd launcher; python -m unittest discover -s tests -t .
```
