# PyQuakeLoc 1.0 — macOS graphical interface

## Start

1. Extract the complete ZIP into a writable folder, for example `~/Software/PyQuakeLoc-v1.0`.
2. Double-click **PyQuakeLoc.app**, including on the very first start. The package already contains the native Intel + Apple silicon applet generated and confirmed working on the user's Mac. No launcher generation, separate repair tool, or first-run Terminal command is required. Keep the app beside `config`, `launcher`, and `pyquakeloc`; move the complete folder together.
3. If no usable environment has been saved, the native macOS chooser offers:
   - **Use an existing Python environment**: choose the environment folder containing `bin/python`. Python 3.12 is required. Complete verification runs without installing dependencies; an incomplete environment reports an error. It is not repaired automatically.
   - **Create a complete environment**: choose a parent folder and environment name. The installer downloads native Python and workflow dependencies, then verifies them.
   - **Repair an existing environment**: explicitly supplement missing or incompatible dependencies. This may change related packages in that selected environment.
4. For installation or repair, choose **Official** (default), **Tsinghua mirror**, or **Custom URLs**. Custom sources require both a conda-forge channel URL and a pip index URL.
5. Verification/installation progress opens in Terminal. After complete verification succeeds, the selected interpreter is saved and the graphical application opens. Later app starts reuse that interpreter without reinstalling dependencies.

The installer detects Apple silicon or Intel using the current process architecture and downloads the corresponding dependencies. A shell running through Rosetta selects Intel packages. This ZIP contains no Linux Python runtime and no offline dependency bundle.

If macOS asks for permission to control Terminal, that permission is used only to show the explicit verification/installation command. Canceling a picker cancels setup. Installation and repair begin only after the final Continue action.

The bundled native app retains its original ad-hoc signature and all original signed files byte-for-byte. This is not an Apple Developer ID signature or Apple notarization. The package does not disable Gatekeeper or remove quarantine attributes. The underlying r2 applet was confirmed to start on the user's Mac; the repackaged ZIP has passed archive, resource-hash and scientific-file checks on Linux. A fresh extraction/start test of this ZIP on macOS is still pending.

You can also run the same integrated startup from this program folder:

```bash
bash start_launcher.sh
```

To reopen the native setup chooser:

```bash
bash launcher/start_macos.sh --setup
```

Existing terminal entry and explicit installation commands remain available:

```bash
bash start_terminal.sh
bash setup_online.sh --env "/Users/yourname/Software/PyQuakeLoc-env"
bash setup_online.sh --python "/Users/yourname/Software/PyQuakeLoc-env/bin/python" --reuse
```

## Edit and run

- **Basic settings**: paths, data source, time range, region, method selection, and stage switches. Path fields accept typing and native folder/file selection.
- **Advanced settings**: parameters grouped by stage; select `05 Relative location` and expand Cross-correlation or ph2dt / hypoDD. `Location quality` appears below `03 Absolute location`.
- **Versions**: choose which existing stage outputs to use; changing downstream parameters does not require rebuilding the earlier stages.
- **Run and logs**: select first and last stages, review the selected Python interpreter, preview, and start. The progress and logs use the existing workflow; opening the interface does not run calculations.
- **Checks and changes**: validate and review parameter changes before running.
- **Results**: inspect and open existing output folders.

### Copy, paste, and font size

Click a parameter input, then use **Command+A**, **Command+C**, **Command+V**, **Command+X**, and **Command+Z**. The native **Edit** menu provides the same actions. List values must retain YAML syntax, for example `[0, 20]`; native ph2dt/hypoDD blocks retain their column format. Save with **Command+S** or **Save settings**.

Use **View → Text size…** to choose 90–150%; Larger text, Smaller text and Default text size are also available. Font scale and window geometry are saved locally for this package location. Moving the package starts a separate set of window preferences. Physical model values, scientific settings, and result files are not affected by display preferences.

**Environment → Choose or repair environment…** opens the shared graphical environment manager. Opening it does not install packages. A successfully selected environment is also used by the workflow subprocesses.

## Files and logs

- Parameter files: `config/basic.yaml`, `config/advanced.yaml`, `config/velocity_model.yaml`.
- Paths are resolved relative to the configuration file as in the existing release.
- Startup logs: `~/Library/Logs/PyQuakeLoc/`.
- Installation logs: `test-results/online-install/` in this package.
- Output directory: `project.output_dir`; the original layout and stage version system are unchanged.
- Python is installed into the chosen external environment folder; it is not hidden in this app bundle.

## Validation status

Linux offscreen checks exercise the actual Qt interface, menus, copy/paste/undo/redo, parameter saving, font persistence, all 43 relative-location parameters, and stage navigation. ZIP/config/source checks confirm the scientific source and three configuration files are unchanged relative to the corresponding current release or test package.

The current developer machine is Linux. The r2-generated applet has been confirmed by the user to start on a real Mac. A fresh download/extraction of the new ZIP, native dependency installation on a new environment and the full real-waveform workflow have **not** been validated together in this build. Static app metadata and Linux/offscreen tests are not a substitute for those checks.

The alternative `Start-PyQuakeLoc.command` remains available and opens the same graphical interface without rebuilding the app. If needed, open Terminal, type `bash` and a space, drag that command file into Terminal, and press Return. The normal entry is **PyQuakeLoc.app**.

On a real Mac, validate launcher script syntax and generate interface previews with:

```bash
bash ci/check_macos_gui.sh
```

That check does not download dependencies or run seismic processing. It requires an already verified environment saved by setup. Then manually open the app and run the mainshock test package.

References for the desktop wrapper: [Apple app bundle executable](https://developer.apple.com/documentation/bundleresources/information-property-list/cfbundleexecutable), [Apple high resolution support](https://developer.apple.com/documentation/bundleresources/information-property-list/nshighresolutioncapable), [Qt macOS menus](https://doc.qt.io/qt-6.5/macos-issues.html).
